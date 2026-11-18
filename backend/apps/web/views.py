"""PyroX web dashboards: server-rendered pages under ``/dashboard/``.

Scope (docs/DECISIONS.md D-006, superseded by the explicit request for
web dashboards for administrators and plant managers): only
``administrator`` and ``plant_manager`` sessions may open these pages.
Citizens and collectors are refused by the BACKEND with 403 on every
view -- the nav bar merely hides links, which is not security.

Honesty rules honoured here (MASTER_PROMPT section 5.10):

* every figure comes from ``apps.analytics.services`` or a live ORM
  aggregate executed during this request; nothing is cached, seeded or
  written into the template;
* weights keep their provenance labels (measured vs self-reported vs
  unknown) and are never merged;
* no synthetic AI output: the stored classifier state (e.g.
  ``not_configured``) is shown as-is;
* the login form never reveals whether an address exists -- unknown
  email and wrong password return the identical message.

Session auth here is independent from the JWT API: a dashboard session
grants access to these HTML pages only, never to ``/api/v1/``.
"""
from __future__ import annotations

from functools import wraps

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.views import redirect_to_login
from django.core.cache import cache
from django.db.models import Count, Sum
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import (
    require_GET,
    require_POST,
    require_http_methods,
)

from apps.accounts.models import User
from apps.analytics import services as analytics
from apps.classification.models import ClassificationJob
from apps.collection.models import CollectionRequest, CollectionRequestStatus
from apps.credits.models import EcoCreditRule
from apps.credits.services import approve_rule
from apps.plants.models import Plant, PlantOperatingStatus

from .forms import WebLoginForm, WebUserCreateForm

# --- brute-force protection for the HTML login (DRF throttles only
# cover /api/v1/, and are disabled under the test runner, so the web
# form keeps its own cache-based limiter). ------------------------------
LOGIN_ATTEMPT_LIMIT = 10
LOGIN_ATTEMPT_WINDOW_SECONDS = 300

# Rows shown on the list pages (the full counts stay visible above).
COLLECTION_PAGE_SIZE = 100
REVIEW_QUEUE_PAGE_SIZE = 100


# --------------------------------------------------------------------------
# Access control (the security boundary lives here, not in the templates)
# --------------------------------------------------------------------------
def _dashboard_role(user) -> bool:
    """True only for an authenticated administrator / plant manager."""
    return bool(
        user
        and user.is_authenticated
        and (user.is_administrator or user.is_plant_manager)
    )


def dashboard_required(view_func):
    """Session must belong to an administrator or plant manager."""

    @wraps(view_func)
    def wrapper(request: HttpRequest, *args, **kwargs) -> HttpResponse:
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), reverse("web:login"))
        if not _dashboard_role(request.user):
            return render(request, "web/forbidden.html", status=403)
        return view_func(request, *args, **kwargs)

    return wrapper


def admin_required(view_func):
    """Session must belong to an administrator (admin-only pages)."""

    @wraps(view_func)
    def wrapper(request: HttpRequest, *args, **kwargs) -> HttpResponse:
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), reverse("web:login"))
        if not request.user.is_administrator:
            return render(request, "web/forbidden.html", status=403)
        return view_func(request, *args, **kwargs)

    return wrapper


# --------------------------------------------------------------------------
# Live data helpers (ORM aggregates only -- never a stored dashboard value)
# --------------------------------------------------------------------------
def _review_queue_qs():
    """Same worklist as ``ClassificationReviewQueueView`` (API).

    Flagged jobs that no correction has resolved yet, oldest first --
    reviewer roles only, which are exactly the two dashboard roles.
    """
    return (
        ClassificationJob.objects.filter(
            needs_human_review=True, corrections__isnull=True
        )
        .select_related("user")
        .order_by("created_at")
    )


def _collection_stats() -> dict:
    counts = {
        row["status"]: row["n"]
        for row in CollectionRequest.objects.values("status").annotate(
            n=Count("id")
        )
    }
    total = sum(counts.values())
    terminal = {
        CollectionRequestStatus.COMPLETED,
        CollectionRequestStatus.CANCELLED,
    }
    estimated = CollectionRequest.objects.aggregate(
        total=Sum("estimated_weight_kg")
    )["total"]
    return {
        "total": total,
        "open": total
        - sum(n for status, n in counts.items() if status in terminal),
        # The estimate column is USER-ENTERED, never a measurement.
        "estimated_kg": estimated if estimated is not None else 0,
        "by_status": [
            {"status": status, "label": label, "count": counts.get(status, 0)}
            for status, label in CollectionRequestStatus.choices
        ],
    }


def _plant_stats() -> dict:
    return {
        "total": Plant.objects.count(),
        "active": Plant.objects.filter(
            operating_status=PlantOperatingStatus.ACTIVE
        ).count(),
    }


def _model_versions() -> list[dict]:
    """Stored classifier provenance -- shown verbatim, never re-labelled."""
    return list(
        ClassificationJob.objects.values("model_version")
        .annotate(n=Count("id"))
        .order_by("-n", "model_version")
    )


def _role_counts() -> list[dict]:
    """Account counts per role (zero-filled, from a live GROUP BY)."""
    counts = {
        row["role"]: row["n"]
        for row in User.objects.values("role").annotate(n=Count("id"))
    }
    return [
        {"role": role, "label": label, "n": counts.get(role, 0)}
        for role, label in User.Role.choices
    ]


def _trends() -> tuple[dict, list[dict]]:
    """Zero-filled 30-day series + display rows sized against its peak.

    The bar widths are derived from the same counts shown next to them
    (no separate, hand-typed chart data).
    """
    data = analytics.trends()
    peak = max(
        (max(p["reports"], p["classifications"]) for p in data["series"]),
        default=0,
    ) or 1
    rows = [
        {
            "date": point["date"],
            "reports": point["reports"],
            "classifications": point["classifications"],
            "reports_pct": round(100 * point["reports"] / peak, 1),
            "classifications_pct": round(
                100 * point["classifications"] / peak, 1
            ),
        }
        for point in data["series"]
    ]
    return data, rows


# --------------------------------------------------------------------------
# Login / logout
# --------------------------------------------------------------------------
def _client_ip(request: HttpRequest) -> str:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    return request.META.get("REMOTE_ADDR", "unknown")


def _attempt_key(ip: str) -> str:
    return f"web-login-attempts:{ip}"


def _throttle_reached(ip: str) -> bool:
    """Count one attempt in a fixed window; True when the limit is past."""
    key = _attempt_key(ip)
    cache.add(key, 0, LOGIN_ATTEMPT_WINDOW_SECONDS)
    try:
        count = cache.incr(key)
    except ValueError:  # key expired between add() and incr()
        cache.set(key, 1, LOGIN_ATTEMPT_WINDOW_SECONDS)
        count = 1
    return count > LOGIN_ATTEMPT_LIMIT


def _login_form_page(
    request: HttpRequest,
    form: WebLoginForm,
    error: str | None = None,
    status: int = 200,
) -> HttpResponse:
    return render(
        request,
        "web/login.html",
        {"form": form, "error": error, "next": request.POST.get("next", "")},
        status=status,
    )


def _handle_login_post(request: HttpRequest) -> HttpResponse:
    ip = _client_ip(request)
    form = WebLoginForm(request.POST)

    if _throttle_reached(ip):
        minutes = LOGIN_ATTEMPT_WINDOW_SECONDS // 60
        return _login_form_page(
            request,
            form,
            error=(
                "Too many sign-in attempts from this device. "
                f"Please wait about {minutes} minutes and try again."
            ),
            status=429,
        )

    if not form.is_valid():
        return _login_form_page(
            request,
            form,
            error="Enter a valid email address and your password.",
            status=400,
        )

    email = form.cleaned_data["email"].strip()
    password = form.cleaned_data["password"]

    # Case-insensitive match, exactly like the API login serializer:
    # auto-capitalised input must not fail after the user typed the
    # right address. Unknown addresses pass through unchanged and fail
    # inside authenticate() with the SAME message as a bad password.
    stored = (
        User.objects.filter(email__iexact=email)
        .values_list("email", flat=True)
        .first()
    )
    user = authenticate(request, username=stored or email, password=password)

    if user is None:
        return _login_form_page(
            request, form, error="Invalid email or password.", status=401
        )

    if not _dashboard_role(user):
        # Credentials were valid, so naming the missing capability is
        # safe -- this account simply cannot use the web dashboard.
        return _login_form_page(
            request,
            form,
            error=(
                "This account does not have web dashboard access. "
                "Citizens and collectors use the PyroX mobile app; the "
                "dashboard is limited to administrators and plant "
                "managers."
            ),
            status=403,
        )

    login(request, user)
    cache.delete(_attempt_key(ip))  # successful sign-in resets the window

    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}
    ):
        return redirect(next_url)
    return redirect("web:overview")


@never_cache
@require_http_methods(["GET", "POST"])
def login_view(request: HttpRequest) -> HttpResponse:
    """GET renders the form; POST authenticates and starts a session."""
    if request.method == "POST":
        return _handle_login_post(request)
    if _dashboard_role(request.user):
        return redirect("web:overview")
    form = WebLoginForm(initial={"email": request.GET.get("email", "")})
    return render(
        request,
        "web/login.html",
        {"form": form, "error": None, "next": request.GET.get("next", "")},
    )


@never_cache
@require_POST
def logout_view(request: HttpRequest) -> HttpResponse:
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("web:login")


# --------------------------------------------------------------------------
# Pages (every one guarded independently -- links are not security)
# --------------------------------------------------------------------------
@dashboard_required
@require_GET
def overview(request: HttpRequest) -> HttpResponse:
    """Live operations overview shared by both dashboard roles."""
    summary = analytics.dashboard_summary()
    trends, trend_rows = _trends()
    context = {
        "summary": summary,
        "trends": trends,
        "trend_rows": trend_rows,
        "collection": _collection_stats(),
        "plants": _plant_stats(),
        "review_queue_count": _review_queue_qs().count(),
        "model_versions": _model_versions(),
        "generated_at": summary["generated_at"],
    }
    if request.user.is_administrator:
        context["user_count"] = User.objects.count()
        context["role_counts"] = _role_counts()
        context["pending_rules"] = EcoCreditRule.objects.filter(
            approved_at__isnull=True
        ).count()
        context["rule_count"] = EcoCreditRule.objects.count()
    return render(request, "web/overview.html", context)


@dashboard_required
@require_GET
def collection(request: HttpRequest) -> HttpResponse:
    stats = _collection_stats()
    rows = (
        CollectionRequest.objects.select_related("requested_by", "waste_report")
        .order_by("-created_at")[:COLLECTION_PAGE_SIZE]
    )
    return render(
        request,
        "web/collection.html",
        {
            # get_status_display / get_priority_display keep the labels
            # authoritative in the model, not copied into the template.
            "requests": list(rows),
            "stats": stats,
            "shown": len(rows),
        },
    )


@dashboard_required
@require_GET
def plants(request: HttpRequest) -> HttpResponse:
    plants_qs = list(
        Plant.objects.prefetch_related("capacity_snapshots").order_by("name")
    )
    rows = []
    for plant in plants_qs:
        snapshots = sorted(
            plant.capacity_snapshots.all(),
            key=lambda s: (s.snapshot_date, s.created_at),
            reverse=True,
        )
        rows.append({"plant": plant, "latest": snapshots[0] if snapshots else None})
    return render(
        request,
        "web/plants.html",
        {"rows": rows, "stats": _plant_stats()},
    )


@dashboard_required
@require_GET
def review_queue(request: HttpRequest) -> HttpResponse:
    queue = _review_queue_qs()
    jobs = list(queue[:REVIEW_QUEUE_PAGE_SIZE])
    return render(
        request,
        "web/review.html",
        {"jobs": jobs, "total": queue.count(), "shown": len(jobs)},
    )


@admin_required
@require_http_methods(["GET", "POST"])
def users(request: HttpRequest) -> HttpResponse:
    """Accounts page: administrator only (GET) + account creation (POST).

    The POST branch is the ONLY in-app workflow that assigns a
    non-citizen role -- the public register
    endpoint always forces ``citizen`` (mass-assignment protection), so
    role assignment lives behind an administrator-only POST.
    Validation (unique email, password strength, role must be a real
    choice) happens in ``WebUserCreateForm``; failures come back as a
    flash message and nothing is written.
    """
    if request.method == "POST":
        form = WebUserCreateForm(request.POST)
        if form.is_valid():
            user = form.save()
            messages.success(
                request,
                f"Account {user.email} created as {user.get_role_display()}.",
            )
        else:
            details = " ".join(
                str(error)
                for error_list in form.errors.values()
                for error in error_list
            )
            messages.error(request, f"Account not created. {details}")
        return redirect("web:users")
    role_counts = _role_counts()
    return render(
        request,
        "web/users.html",
        {
            "users": list(User.objects.order_by("email")),
            "total": User.objects.count(),
            "role_counts": role_counts,
            "roles": User.Role.choices,
        },
    )


@admin_required
@require_GET
def credits(request: HttpRequest) -> HttpResponse:
    """Credit rules page: administrator only (approval is POST-only)."""
    rules = EcoCreditRule.objects.select_related(
        "scope_category", "approved_by"
    ).order_by("name", "-version")
    return render(
        request,
        "web/credits.html",
        {
            "rules": list(rules),
            "total": rules.count(),
            "pending": rules.filter(approved_at__isnull=True).count(),
        },
    )


@admin_required
@require_POST
def credit_rule_approve(request: HttpRequest, pk: int) -> HttpResponse:
    """POST /dashboard/credits/{id}/approve/ -- administrator approval.

    Delegates to ``credits.services.approve_rule`` (the same service the
    API uses), so web and API approvals behave identically: who/when is
    stamped, the rule becomes active and older versions of the same name
    are deactivated.
    """
    rule = get_object_or_404(EcoCreditRule, pk=pk)
    if rule.approved_at is not None:
        messages.warning(
            request,
            f"'{rule.name}' v{rule.version} was already approved -- "
            "left untouched.",
        )
    else:
        approve_rule(rule, approver=request.user)
        messages.success(
            request,
            f"'{rule.name}' v{rule.version} approved and activated.",
        )
    return redirect("web:credits")
