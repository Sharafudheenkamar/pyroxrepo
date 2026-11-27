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

import json
from decimal import Decimal
from functools import wraps

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.views import redirect_to_login
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Count, Sum
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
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
from apps.collection.models import (
    ALLOWED_TRANSITIONS,
    CollectionRequest,
    CollectionRequestStatus,
    Route,
    StatusEvent,
)
from apps.collection.routing import plan_route, reorder_route
from apps.collection.serializers import (
    CollectionRequestCreateSerializer,
    CollectionRequestSerializer,
)
from apps.collection.services import assign_request, maybe_complete_route
from apps.credits.models import EcoCreditRule
from apps.credits.services import approve_rule
from apps.plants.faiss_service import (
    index_status as faiss_index_status,
)
from apps.plants.faiss_service import (
    recommend as faiss_recommend,
)
from apps.plants.faiss_service import (
    recommend_for_submission as faiss_recommend_submission,
)
from apps.plants.models import (
    CapacityProvenance,
    CapacitySnapshot,
    Plant,
    PlantAcceptedMaterial,
    PlantApprovalStatus,
    PlantOperatingStatus,
)
from apps.waste.models import (
    PLASTIC_SLUGS,
    REPORT_STATUS_TRANSITIONS,
    ReportStatus,
    WasteCategory,
    WasteReport,
    WasteSubmission,
)
from apps.waste.serializers import WasteSubmissionCreateSerializer

from .forms import (
    CapacitySnapshotForm,
    CollectionAssignForm,
    CollectionTransitionForm,
    PlantForm,
    PlantMaterialsForm,
    ReportStatusActionForm,
    RoutePlanForm,
    WebLoginForm,
    WebUserCreateForm,
)

# --- brute-force protection for the HTML login (DRF throttles only
# cover /api/v1/, and are disabled under the test runner, so the web
# form keeps its own cache-based limiter). ------------------------------
LOGIN_ATTEMPT_LIMIT = 10
LOGIN_ATTEMPT_WINDOW_SECONDS = 300

# Rows shown on the list pages (the full counts stay visible above).
COLLECTION_PAGE_SIZE = 100
REVIEW_QUEUE_PAGE_SIZE = 100
REPORTS_PAGE_SIZE = 100
ROUTES_PAGE_SIZE = 100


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
# Password reset (Phase D): the emailed link lands on these two pages.
# The API under /api/v1/ shares the same token generator, so a link
# requested from the app opens here and vice versa.
# --------------------------------------------------------------------------
from django.contrib.auth.tokens import default_token_generator  # noqa: E402
from django.core.mail import send_mail  # noqa: E402
from django.utils.encoding import force_bytes  # noqa: E402
from django.utils.http import (  # noqa: E402
    urlsafe_base64_decode,
    urlsafe_base64_encode,
)

_RESET_GENERIC_MESSAGE = (
    "If that address has an account, a reset link has been sent."
)


@never_cache
@require_http_methods(["GET", "POST"])
def password_reset_request(request: HttpRequest) -> HttpResponse:
    """GET renders the email form; POST sends the link (generic answer)."""
    error = None
    if request.method == "POST":
        email = str(request.POST.get("email", "")).strip()
        user = User.objects.filter(email__iexact=email).first() if email else None
        if user is not None:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            reset_url = request.build_absolute_uri(
                reverse(
                    "web:password-reset-confirm",
                    args=[uid, token],
                )
            )
            send_mail(
                subject="PyroX password reset",
                message=(
                    "Someone asked to reset the password for this PyroX "
                    "account. If it was you, open this link to choose a "
                    f"new one:\n\n{reset_url}\n\nIf it was not you, ignore "
                    "this message -- the password stays unchanged."
                ),
                from_email=None,
                recipient_list=[user.email],
                fail_silently=False,
            )
        messages.success(request, _RESET_GENERIC_MESSAGE)
        return redirect("web:password-reset-request")
    return render(request, "web/password_reset.html", {"error": error})


@never_cache
@require_http_methods(["GET", "POST"])
def password_reset_confirm(
    request: HttpRequest, uidb64: str, token: str
) -> HttpResponse:
    """GET renders the new-password form; POST applies it."""
    user = None
    link_valid = False
    try:
        user_pk = urlsafe_base64_decode(uidb64).decode()
        candidate = User.objects.get(pk=user_pk)
        link_valid = default_token_generator.check_token(candidate, token)
        if link_valid:
            user = candidate
    except (ValueError, TypeError, UnicodeDecodeError, User.DoesNotExist):
        link_valid = False

    if request.method == "POST":
        if user is None:
            messages.error(
                request,
                "This reset link has expired or was already used. "
                "Request a new one.",
            )
            return redirect("web:password-reset-request")
        password1 = str(request.POST.get("password1", ""))
        password2 = str(request.POST.get("password2", ""))
        if not password1 or password1 != password2:
            messages.error(request, "Both password fields are required and must match.")
            return render(
                request,
                "web/password_reset_confirm.html",
                {"link_valid": True, "error": None},
            )
        try:
            from django.contrib.auth.password_validation import validate_password

            validate_password(password1, user=user)
        except DjangoValidationError as exc:
            return render(
                request,
                "web/password_reset_confirm.html",
                {"link_valid": True, "error": " ".join(exc.messages)},
            )
        user.set_password(password1)
        user.save(update_fields=["password"])
        # A changed password must end every old session (Phase D).
        from apps.accounts.views import _revoke_all_refresh_tokens

        _revoke_all_refresh_tokens(user)
        messages.success(
            request, "Password reset. Sign in with your new password."
        )
        return redirect("web:login")

    return render(
        request,
        "web/password_reset_confirm.html",
        {"link_valid": link_valid, "error": None},
    )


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


@admin_required
@require_POST
def plant_approval(request: HttpRequest, pk: int) -> HttpResponse:
    """Admin approve/reject of a plant registration (spec section 9).

    Only approved plants enter the FAISS index; the index rebuilds on
    the next search (content hash), so no manual step is needed.
    """
    plant = get_object_or_404(Plant, pk=pk)
    target = request.POST.get("approval_status")
    if target not in {
        PlantApprovalStatus.APPROVED,
        PlantApprovalStatus.REJECTED,
    }:
        messages.error(request, "Unknown approval target.")
        return redirect("web:plants")
    plant.approval_status = target
    plant.save(update_fields=["approval_status", "updated_at"])
    messages.success(
        request, f"Plant '{plant.name}' marked {target}."
    )
    return redirect("web:plants")


@dashboard_required
@require_GET
def plant_requests(request: HttpRequest, pk: int) -> HttpResponse:
    """Plant dashboard (spec section 8): profile, accepted plastics,
    available capacity and incoming requests grouped by status."""
    plant = get_object_or_404(Plant, pk=pk)
    materials = list(
        plant.accepted_materials.select_related("category")
    )
    incoming = list(
        plant.incoming_requests.select_related(
            "requested_by", "submission"
        ).order_by("-created_at")
    )
    groups = [
        {
            "status": status,
            "label": label,
            "rows": [r for r in incoming if r.status == status],
        }
        for status, label in CollectionRequestStatus.choices
    ]
    return render(
        request,
        "web/plant_requests.html",
        {
            "plant": plant,
            "materials": materials,
            "latest": plant.latest_capacity_snapshot(),
            "incoming": incoming,
            "groups": groups,
        },
    )


# --- FAISS demonstration page (spec section 11) --------------------------
def _manual_payload(post) -> dict:
    """Manual composition fields -> WasteSubmissionCreateSerializer data."""
    payload: dict = {
        "location_text": post.get("location_text", "").strip(),
        "description": post.get("description", "").strip(),
        "collection_required": post.get("collection_required") == "true",
        "prefill_source": "manual",
        "contamination_percent": post.get("contamination_percent") or "0",
    }
    for slug in PLASTIC_SLUGS:
        raw = (post.get(f"{slug}_kg") or "0").strip() or "0"
        payload[f"{slug}_kg"] = raw
    lat = (post.get("latitude") or "").strip()
    lon = (post.get("longitude") or "").strip()
    if lat:
        payload["latitude"] = lat
    if lon:
        payload["longitude"] = lon
    return payload


def _manual_values(post) -> dict:
    """Repopulate the manual inputs after a POST round-trip."""
    values = {
        slug: post.get(f"{slug}_kg") or "" for slug in PLASTIC_SLUGS
    }
    values.update(
        {
            "location_text": post.get("location_text", ""),
            "description": post.get("description", ""),
            "contamination_percent": post.get(
                "contamination_percent", ""
            ),
            "latitude": post.get("latitude", ""),
            "longitude": post.get("longitude", ""),
            "collection_required": (
                post.get("collection_required") == "true"
            ),
        }
    )
    return values


@dashboard_required
@require_http_methods(["GET", "POST"])
def faiss_demo(request: HttpRequest) -> HttpResponse:
    """Academic FAISS demonstration page (spec section 11).

    GET shows the waste input form and the live index status. POST
    either RUNS the recommendation (6-step trace, all values read from
    the real implementation) or CREATES a collection request for a
    selected recommended plant (linking the submission; demo plants
    get an explicit academic-demonstration notice).
    """
    context: dict = {
        "submissions": list(
            WasteSubmission.objects.select_related("created_by").order_by(
                "code", "-created_at"
            )
        ),
        "index": faiss_index_status(),
        "plastic_slugs": PLASTIC_SLUGS,
    }

    if request.method == "POST":
        action = request.POST.get("action")
        submission_id = (request.POST.get("submission") or "").strip()
        stored = (
            WasteSubmission.objects.filter(pk=submission_id).first()
            if submission_id
            else None
        )

        if action == "run":
            try:
                if stored is not None:
                    trace = faiss_recommend_submission(stored, top_n=3)
                    context["selected_submission"] = stored.pk
                else:
                    composition = {
                        slug: Decimal(
                            request.POST.get(f"{slug}_kg") or "0"
                        )
                        for slug in PLASTIC_SLUGS
                    }
                    total = sum(composition.values(), Decimal("0"))
                    if total <= 0:
                        raise ValueError(
                            "Select a stored submission or enter at "
                            "least one quantity above zero."
                        )
                    lat_raw = (
                        request.POST.get("latitude") or ""
                    ).strip()
                    lon_raw = (
                        request.POST.get("longitude") or ""
                    ).strip()
                    if bool(lat_raw) != bool(lon_raw):
                        raise ValueError(
                            "latitude and longitude must be given "
                            "together."
                        )
                    trace = faiss_recommend(
                        composition=composition,
                        total_kg=total,
                        contamination_percent=Decimal(
                            request.POST.get("contamination_percent")
                            or "0"
                        ),
                        latitude=Decimal(lat_raw) if lat_raw else None,
                        longitude=Decimal(lon_raw) if lon_raw else None,
                        location_text=request.POST.get(
                            "location_text", ""
                        ).strip(),
                        collection_required=(
                            request.POST.get("collection_required")
                            == "true"
                        ),
                        top_n=3,
                    )
                context["trace"] = trace
            except (ValueError, DjangoValidationError) as exc:
                messages.error(request, str(exc))

        elif action == "request":
            plant_id = (request.POST.get("plant_id") or "").strip()
            if not plant_id:
                messages.error(
                    request,
                    "Select one of the recommended plants first "
                    "(run the recommendation).",
                )
            else:
                payload = {"plant": int(plant_id), "note": (
                    "Created from the FAISS demonstration page."
                )}
                if stored is not None:
                    payload["submission"] = stored.pk
                else:
                    # Manual flow: persist the submission first so the
                    # request links to it (duplicate rules apply).
                    sub_serializer = WasteSubmissionCreateSerializer(
                        data=_manual_payload(request.POST),
                        context={"request": request},
                    )
                    if not sub_serializer.is_valid():
                        messages.error(
                            request,
                            "Submission not saved: "
                            + "; ".join(
                                f"{k}: {'; '.join(map(str, v))}"
                                for k, v in sub_serializer.errors.items()
                            ),
                        )
                        sub_serializer = None
                    if sub_serializer is not None:
                        new_sub = sub_serializer.save()
                        payload["submission"] = new_sub.pk
                        stored = new_sub
                if "submission" in payload:
                    serializer = CollectionRequestCreateSerializer(
                        data=payload, context={"request": request}
                    )
                    if serializer.is_valid():
                        instance = serializer.save(
                            requested_by=request.user
                        )
                        StatusEvent.objects.create(
                            request=instance,
                            from_status=None,
                            to_status=instance.status,
                            actor=request.user,
                            note="request created (FAISS demo page)",
                        )
                        context["created_request"] = instance
                        messages.success(
                            request,
                            f"Collection request #{instance.pk} created "
                            f"with status '{instance.get_status_display()}'.",
                        )
                    else:
                        messages.error(
                            request,
                            "; ".join(
                                f"{k}: {'; '.join(map(str, v))}"
                                for k, v in serializer.errors.items()
                            ),
                        )
                if stored is not None:
                    context["trace"] = faiss_recommend_submission(
                        stored, top_n=3
                    )
                    context["selected_submission"] = stored.pk

        context["index"] = faiss_index_status()

    context["form_values"] = _manual_values(request.POST) if (
        request.method == "POST"
    ) else {slug: "" for slug in PLASTIC_SLUGS}
    if request.method == "POST":
        context["form_values"].setdefault("location_text", "")
        context["form_values"].setdefault("description", "")
        context["form_values"].setdefault("contamination_percent", "")
        context["form_values"].setdefault("latitude", "")
        context["form_values"].setdefault("longitude", "")
        context["form_values"].setdefault("collection_required", False)
    # One row per plastic so the template can render the inputs (a
    # template cannot index a dict by a loop variable).
    context["form_rows"] = [
        {"slug": slug, "value": context["form_values"].get(slug, "")}
        for slug in PLASTIC_SLUGS
    ]
    return render(request, "web/faiss_demo.html", context)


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


# --------------------------------------------------------------------------
# Phase A: operational pages (waste reports, collection actions, routes,
# plant management). These moved here from the mobile app so the app can
# be scoped to citizen + collector (docs/DECISIONS.md D-025).
# --------------------------------------------------------------------------
def _flash_validation(request: HttpRequest, exc, prefix: str) -> None:
    """Turn a Django ``ValidationError`` into one honest flash message.

    ``exc.messages`` flattens dict-shaped errors to their messages, so
    field codes never leak into the page -- only what went wrong.
    """
    messages.error(request, f"{prefix} {' '.join(exc.messages)}")


@dashboard_required
@require_http_methods(["GET", "POST"])
def reports(request: HttpRequest) -> HttpResponse:
    """Waste-report worklist for both dashboard roles.

    GET is a read-only list with an optional ``?status=`` filter and
    live per-status counts. Moving a report through its lifecycle is an
    **administrator-only** POST validated against
    ``REPORT_STATUS_TRANSITIONS`` (the same table the API enforces);
    plant managers get the identical page with no action controls and a
    403 from the backend if they POST anyway.
    """
    if request.method == "POST":
        if not request.user.is_administrator:
            return render(request, "web/forbidden.html", status=403)
        return _handle_report_status_post(request)

    status_filter = request.GET.get("status", "")
    if status_filter not in ReportStatus.values:
        status_filter = ""  # unknown filter -> unfiltered, never a 500
    qs = (
        WasteReport.objects.select_related("owner", "category")
        .prefetch_related("images")
        .order_by("-created_at")
    )
    if status_filter:
        qs = qs.filter(status=status_filter)

    counts = {
        row["status"]: row["n"]
        for row in WasteReport.objects.values("status").annotate(
            n=Count("id")
        )
    }
    labels = dict(ReportStatus.choices)
    can_act = request.user.is_administrator

    rows = []
    for report in qs[:REPORTS_PAGE_SIZE]:
        targets = []
        if can_act:
            targets = [
                (value, labels[value])
                for value in sorted(REPORT_STATUS_TRANSITIONS[report.status])
            ]
        rows.append({"report": report, "targets": targets})

    return render(
        request,
        "web/reports.html",
        {
            "rows": rows,
            "can_act": can_act,
            "filter_status": status_filter,
            "by_status": [
                {
                    "status": status,
                    "label": label,
                    "count": counts.get(status, 0),
                }
                for status, label in ReportStatus.choices
            ],
            "total": WasteReport.objects.count(),
            "shown": len(rows),
        },
    )


def _handle_report_status_post(request: HttpRequest) -> HttpResponse:
    """Administrator-only status move (role checked by the caller)."""
    form = ReportStatusActionForm(request.POST)
    if not form.is_valid():
        messages.error(
            request, "Report not updated. Choose a valid target status."
        )
        return redirect("web:reports")

    report = get_object_or_404(WasteReport, pk=form.cleaned_data["report_id"])
    target = form.cleaned_data["status"]
    labels = dict(ReportStatus.choices)
    if target not in REPORT_STATUS_TRANSITIONS[report.status]:
        messages.error(
            request,
            f"Report #{report.pk} cannot move from "
            f"'{report.get_status_display()}' to '{labels[target]}'.",
        )
        return redirect("web:reports")

    report.status = target
    report.save(update_fields=["status", "updated_at"])
    messages.success(
        request, f"Report #{report.pk} is now {labels[target]}."
    )
    return redirect("web:reports")


@dashboard_required
@require_http_methods(["GET", "POST"])
def collection_detail(request: HttpRequest, pk: int) -> HttpResponse:
    """One collection request: details, actions and audit history.

    Both dashboard roles are dispatchers here: they may assign a
    collector and apply any LEGAL transition; ``assign_request`` and
    ``transition_to`` (the same services the API uses) reject illegal
    moves with a ``ValidationError`` that is flashed, never applied.
    """
    collection_request = get_object_or_404(
        CollectionRequest.objects.select_related(
            "requested_by", "waste_report", "waste_report__category"
        ).prefetch_related("status_events__actor"),
        pk=pk,
    )
    if request.method == "POST":
        return _handle_collection_action_post(request, collection_request)

    active = (
        collection_request.assignments.filter(active=True)
        .select_related("collector", "assigned_by")
        .first()
    )
    labels = dict(CollectionRequestStatus.choices)
    return render(
        request,
        "web/collection_detail.html",
        {
            "collection_request": collection_request,
            "active_assignment": active,
            "assignments": list(collection_request.assignments.all()),
            "events": list(collection_request.status_events.all()),
            "assign_form": CollectionAssignForm(),
            "allowed_targets": [
                (value, labels[value])
                for value in sorted(
                    ALLOWED_TRANSITIONS[collection_request.status]
                )
            ],
        },
    )


def _handle_collection_action_post(
    request: HttpRequest, collection_request: CollectionRequest
) -> HttpResponse:
    """Assign or transition one request (POST-only, CSRF-protected)."""
    redirect_to = redirect("web:collection-detail", pk=collection_request.pk)
    action = request.POST.get("action")
    labels = dict(CollectionRequestStatus.choices)

    if action == "assign":
        form = CollectionAssignForm(request.POST)
        if not form.is_valid():
            messages.error(
                request, "Assignment failed. Choose a collector."
            )
            return redirect_to
        if collection_request.status in {
            CollectionRequestStatus.COMPLETED,
            CollectionRequestStatus.CANCELLED,
        }:
            messages.error(
                request, "A terminal request cannot be assigned."
            )
            return redirect_to
        collector = form.cleaned_data["collector"]
        try:
            assign_request(
                collection_request, collector, actor=request.user
            )
        except DjangoValidationError as exc:
            _flash_validation(request, exc, "Assignment failed.")
            return redirect_to
        messages.success(
            request,
            f"Request #{collection_request.pk} assigned to "
            f"{collector.email}.",
        )
        return redirect_to

    if action == "transition":
        form = CollectionTransitionForm(request.POST)
        if not form.is_valid():
            messages.error(
                request,
                "Status not changed. Choose a valid target status.",
            )
            return redirect_to
        target = form.cleaned_data["to_status"]
        try:
            collection_request.transition_to(
                target,
                actor=request.user,
                note=form.cleaned_data.get("note", ""),
            )
        except DjangoValidationError as exc:
            _flash_validation(request, exc, "Status not changed.")
            return redirect_to
        # Same honest route-completion rule as the API: a route whose
        # stops are all collected completes itself.
        for route in Route.objects.filter(
            stops__request=collection_request,
            status=Route.Status.PLANNED,
        ).distinct():
            maybe_complete_route(route)
        messages.success(
            request,
            f"Request #{collection_request.pk} is now {labels[target]}.",
        )
        return redirect_to

    messages.error(request, "Unknown action.")
    return redirect_to


@dashboard_required
@require_http_methods(["GET", "POST"])
def routes(request: HttpRequest) -> HttpResponse:
    """Route list + plan form (dispatcher pages moved from the app).

    POST delegates to ``routing.plan_route``: every routable request
    not already on a planned route is taken, ordered by the documented
    nearest-neighbour baseline, and recorded with its assumptions.
    """
    if request.method == "POST":
        form = RoutePlanForm(request.POST)
        if not form.is_valid():
            messages.error(
                request,
                "Route not planned. Choose a collector and a service date.",
            )
            return redirect("web:routes")
        try:
            route = plan_route(
                collector=form.cleaned_data["collector"],
                service_date=form.cleaned_data["service_date"],
                created_by=request.user,
            )
        except DjangoValidationError as exc:
            _flash_validation(request, exc, "Route not planned.")
            return redirect("web:routes")
        messages.success(
            request,
            f"Route #{route.pk} planned for {route.collector.email} on "
            f"{route.service_date} with {len(route.stops.all())} stop(s).",
        )
        return redirect("web:route-detail", pk=route.pk)

    rows = list(
        Route.objects.select_related("collector", "vehicle", "created_by")
        .prefetch_related("stops")
        .order_by("-service_date", "-pk")[:ROUTES_PAGE_SIZE]
    )
    return render(
        request,
        "web/routes.html",
        {
            "routes": rows,
            "plan_form": RoutePlanForm(),
            "total": Route.objects.count(),
            "shown": len(rows),
        },
    )


@dashboard_required
@require_http_methods(["GET", "POST"])
def route_detail(request: HttpRequest, pk: int) -> HttpResponse:
    """One planned route: stops, assumptions, violations, reordering.

    Reordering is POST-only and delegates to ``routing.reorder_route``,
    which recomputes ALL derived geometry from the route's own recorded
    assumptions and appends an immutable audit event.
    """
    route = get_object_or_404(
        Route.objects.select_related("collector", "vehicle", "created_by")
        .prefetch_related(
            "stops__request__requested_by", "audit_events__actor"
        ),
        pk=pk,
    )
    if request.method == "POST":
        return _handle_route_reorder_post(request, route)

    stops = list(route.stops.all())  # Meta ordering: sequence asc
    audit_rows = []
    for event in route.audit_events.all():
        audit_rows.append(
            {
                "event": event,
                "before_json": json.dumps(
                    event.before, indent=2, sort_keys=True
                ),
                "after_json": json.dumps(
                    event.after, indent=2, sort_keys=True
                ),
            }
        )
    return render(
        request,
        "web/route_detail.html",
        {
            "route": route,
            "stops": stops,
            "reorderable": (
                route.status == Route.Status.PLANNED and len(stops) > 1
            ),
            "assumptions_json": json.dumps(
                route.assumptions, indent=2, sort_keys=True
            ),
            "audit_rows": audit_rows,
        },
    )


def _handle_route_reorder_post(
    request: HttpRequest, route: Route
) -> HttpResponse:
    """Move one stop up/down, then recompute the whole route."""
    redirect_to = redirect("web:route-detail", pk=route.pk)
    if route.status != Route.Status.PLANNED:
        messages.error(
            request,
            "Only planned routes can be reordered "
            f"(this route is {route.get_status_display().lower()}).",
        )
        return redirect_to

    direction = request.POST.get("direction")
    if direction not in {"up", "down"}:
        messages.error(request, "Unknown reorder action.")
        return redirect_to
    try:
        stop_request_id = int(request.POST.get("request_id", ""))
    except (TypeError, ValueError):
        messages.error(request, "Missing stop to move.")
        return redirect_to

    ordered = [stop.request_id for stop in route.stops.all()]
    if stop_request_id not in ordered:
        messages.error(request, "That stop is not on this route.")
        return redirect_to
    index = ordered.index(stop_request_id)
    swap_with = index - 1 if direction == "up" else index + 1
    if not 0 <= swap_with < len(ordered):
        messages.warning(
            request,
            "The stop is already at the "
            + ("top." if direction == "up" else "bottom."),
        )
        return redirect_to
    ordered[index], ordered[swap_with] = ordered[swap_with], ordered[index]

    try:
        reorder_route(
            route,
            ordered,
            actor=request.user,
            note="Reordered from the web dashboard.",
        )
    except DjangoValidationError as exc:
        _flash_validation(request, exc, "Order not changed.")
        return redirect_to
    messages.success(
        request,
        f"Route #{route.pk} stop order updated; distances and arrival "
        "times were recomputed from the route's recorded assumptions.",
    )
    return redirect_to


@admin_required
@require_http_methods(["GET", "POST"])
def plant_new(request: HttpRequest) -> HttpResponse:
    """Administrator-only plant creation (same rules as the API).

    Registration records the minimum details (2026-11-20): the chosen
    accepted plastic types become explicit ``PlantAcceptedMaterial``
    rows and the entered available capacity becomes the plant's FIRST
    ``CapacitySnapshot`` with ``user_entered`` provenance and the
    submitting user as ``recorded_by`` -- availability is never stored
    as a bare number on the profile.
    """
    if request.method == "POST":
        form = PlantForm(request.POST, registration=True)
        if form.is_valid():
            plant = form.save()
            for category in form.cleaned_data["accepted_materials"]:
                PlantAcceptedMaterial.objects.create(
                    plant=plant,
                    category=category,
                    is_accepted=True,
                )
            available = form.cleaned_data["available_kg"]
            if available is not None:
                CapacitySnapshot.objects.create(
                    plant=plant,
                    snapshot_date=timezone.localdate(),
                    available_kg=available,
                    total_kg=plant.daily_capacity_kg,
                    provenance=CapacityProvenance.USER_ENTERED,
                    recorded_by=request.user,
                    note="Initial availability recorded at registration.",
                )
            messages.success(request, f"Plant '{plant.name}' created.")
            return redirect("web:plants")
        messages.error(request, "Plant not created. Fix the errors below.")
    else:
        form = PlantForm(registration=True)
    return render(
        request, "web/plant_form.html", {"form": form, "plant": None}
    )


@admin_required
@require_http_methods(["GET", "POST"])
def plant_edit(request: HttpRequest, pk: int) -> HttpResponse:
    """Administrator-only plant profile edit."""
    plant = get_object_or_404(Plant, pk=pk)
    if request.method == "POST":
        form = PlantForm(request.POST, instance=plant)
        if form.is_valid():
            form.save()
            messages.success(request, f"Plant '{plant.name}' updated.")
            return redirect("web:plants")
        messages.error(request, "Plant not saved. Fix the errors below.")
    else:
        form = PlantForm(instance=plant)
    return render(
        request, "web/plant_form.html", {"form": form, "plant": plant}
    )


@dashboard_required
@require_http_methods(["GET", "POST"])
def plant_capacity(request: HttpRequest, pk: int) -> HttpResponse:
    """Record a capacity snapshot (administrator or plant manager).

    The reading is stamped with the submitting user and its provenance;
    availability shown elsewhere is always derived from the LATEST
    snapshot, never from this form's inputs directly.
    """
    plant = get_object_or_404(Plant, pk=pk)
    snapshots = list(
        plant.capacity_snapshots.select_related("recorded_by")[:50]
    )
    if request.method == "POST":
        form = CapacitySnapshotForm(request.POST)
        if form.is_valid():
            snapshot = form.save(commit=False)
            snapshot.plant = plant
            snapshot.recorded_by = request.user
            try:
                snapshot.save()  # model clean(): available <= total
            except DjangoValidationError as exc:
                _flash_validation(request, exc, "Snapshot not recorded.")
            else:
                messages.success(
                    request,
                    f"Capacity snapshot for {plant.name} on "
                    f"{snapshot.snapshot_date} recorded as "
                    f"'{snapshot.get_provenance_display()}'.",
                )
                return redirect("web:plant-capacity", pk=plant.pk)
        else:
            messages.error(
                request,
                "Snapshot not recorded. Fix the errors below.",
            )
    else:
        form = CapacitySnapshotForm()
    return render(
        request,
        "web/plant_capacity.html",
        {
            "plant": plant,
            "form": form,
            "snapshots": snapshots,
            "latest": plant.latest_capacity_snapshot(),
        },
    )


@admin_required
@require_http_methods(["GET", "POST"])
def plant_materials(request: HttpRequest, pk: int) -> HttpResponse:
    """Replace-all editor for a plant's accepted-material decisions.

    Administrator only (reference data); the submitted set replaces the
    stored set exactly -- categories left unchecked become UNSPECIFIED,
    which the recommender treats as incompatible rather than guessing.
    """
    plant = get_object_or_404(Plant, pk=pk)
    current = list(plant.accepted_materials.select_related("category"))
    if request.method == "POST":
        form = PlantMaterialsForm(request.POST)
        if form.is_valid():
            accepted = list(form.cleaned_data["accepted"])
            rejected = list(form.cleaned_data["rejected"])
            with transaction.atomic():
                plant.accepted_materials.all().delete()
                PlantAcceptedMaterial.objects.bulk_create(
                    [
                        PlantAcceptedMaterial(
                            plant=plant,
                            category=category,
                            is_accepted=True,
                        )
                        for category in accepted
                    ]
                    + [
                        PlantAcceptedMaterial(
                            plant=plant,
                            category=category,
                            is_accepted=False,
                        )
                        for category in rejected
                    ]
                )
            messages.success(
                request,
                f"{plant.name}: {len(accepted)} accepted, "
                f"{len(rejected)} rejected, "
                f"{WasteCategory.objects.count() - len(accepted) - len(rejected)} "
                "left unspecified.",
            )
            return redirect("web:plant-materials", pk=plant.pk)
        messages.error(
            request, "Materials not saved. Fix the errors below."
        )
    else:
        form = PlantMaterialsForm(
            initial={
                "accepted": [
                    row.category_id for row in current if row.is_accepted
                ],
                "rejected": [
                    row.category_id
                    for row in current
                    if not row.is_accepted
                ],
            }
        )
    return render(
        request,
        "web/plant_materials.html",
        {"plant": plant, "form": form, "rows": current},
    )
