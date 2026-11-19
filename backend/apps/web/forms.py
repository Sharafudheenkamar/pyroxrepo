"""Forms for the server-rendered dashboard.

The form only collects credentials; WHO may use the dashboard is decided
after authentication in ``views.dashboard_required`` /
``views.admin_required`` (the backend is the security boundary).
"""
from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.accounts.models import User
from apps.collection.models import CollectionRequestStatus, Vehicle
from apps.plants.models import CapacitySnapshot, Plant
from apps.waste.models import ReportStatus, WasteCategory

#: Collector-role accounts offered by every assignment/route form.
COLLECTOR_QUERYSET = User.objects.filter(
    role=User.Role.COLLECTOR
).order_by("email")


class WebLoginForm(forms.Form):
    """Email + password, mirroring the API's email-as-username model."""

    email = forms.EmailField(
        label="Email",
        max_length=254,
        widget=forms.EmailInput(
            attrs={
                "autocomplete": "username",
                "placeholder": "you@pyrox.example",
                "autofocus": True,
                "spellcheck": "false",
            }
        ),
    )
    password = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "current-password",
                "placeholder": "Your password",
            }
        ),
    )


class WebUserCreateForm(forms.Form):
    """Administrator creating an account with an explicit role.

    Why this exists: self-registration (``POST /api/v1/auth/register/``
    and the app's Create-account screen) ALWAYS creates a citizen --
    ``role`` is read-only there by mass-assignment protection. Roles
    other than citizen must therefore be assigned by an administrator;
    this form is that workflow for the dashboard. It is reachable only
    from an ``administrator`` session (``views.admin_required``).

    The password runs through Django's same validators as public
    registration, and the email is checked case-insensitively because
    the web login treats addresses case-insensitively.
    """

    email = forms.EmailField(
        label="Email",
        max_length=254,
        widget=forms.EmailInput(
            attrs={
                "placeholder": "name@company.com",
                "spellcheck": "false",
            }
        ),
    )
    first_name = forms.CharField(label="First name", max_length=150, required=False)
    last_name = forms.CharField(label="Last name", max_length=150, required=False)
    role = forms.ChoiceField(label="Role", choices=User.Role.choices)
    password = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "new-password",
                "placeholder": "Temporary password for the new user",
            }
        ),
    )

    def clean_email(self) -> str:
        email = self.cleaned_data["email"].strip()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email already exists.")
        return email

    def clean_password(self) -> str:
        password = self.cleaned_data["password"]
        # Same strength rules as the public register endpoint.
        validate_password(password)
        return password

    def save(self) -> User:
        data = self.cleaned_data
        return User.objects.create_user(
            email=data["email"],
            password=data["password"],
            first_name=data["first_name"],
            last_name=data["last_name"],
            role=data["role"],
        )


# --------------------------------------------------------------------------
# Phase A: dashboard operations (waste reports, collection actions, route
# planning, plant management). Every form only collects input; WHO may
# submit it is decided by the view decorator and re-checked against the
# state machine / model invariants.
# --------------------------------------------------------------------------
class ReportStatusActionForm(forms.Form):
    """Administrator action: move one report to another lifecycle state.

    The view validates the move against ``REPORT_STATUS_TRANSITIONS``;
    this form only guarantees the target is a real status.
    """

    report_id = forms.IntegerField(min_value=1, widget=forms.HiddenInput())
    status = forms.ChoiceField(label="Move to", choices=ReportStatus.choices)


class CollectionAssignForm(forms.Form):
    """Dispatcher action: assign (or reassign) a collector."""

    collector = forms.ModelChoiceField(
        label="Collector",
        queryset=COLLECTOR_QUERYSET,
        empty_label="Choose a collector",
    )


class CollectionTransitionForm(forms.Form):
    """Dispatcher action: apply one state-machine transition."""

    to_status = forms.ChoiceField(
        label="Move to", choices=CollectionRequestStatus.choices
    )
    note = forms.CharField(
        label="Note",
        required=False,
        max_length=500,
        widget=forms.TextInput(
            attrs={
                "placeholder": "Optional note recorded in the audit trail",
            }
        ),
    )


class RoutePlanForm(forms.Form):
    """Plan a route for one collector on one service date.

    With no explicit stop selection the planner takes every routable
    request that is not already on a planned route (the same behaviour
    as ``POST /api/v1/routes/`` without ``request_ids``).
    """

    collector = forms.ModelChoiceField(
        label="Collector",
        queryset=COLLECTOR_QUERYSET,
        empty_label="Choose a collector",
    )
    service_date = forms.DateField(
        label="Service date",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    vehicle = forms.ModelChoiceField(
        label="Vehicle",
        queryset=Vehicle.objects.filter(active=True).order_by("plate_number"),
        required=False,
        empty_label="No vehicle (no capacity check)",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            self.initial.setdefault("service_date", timezone.localdate())


class PlantForm(forms.ModelForm):
    """Administrator create/edit form for a plant profile.

    Field validation (coordinate ranges, nameplate minimum, unique
    name) comes from the model, so a plant saved here is identical to
    one saved through ``POST /api/v1/plants/``.
    """

    class Meta:
        model = Plant
        fields = [
            "name",
            "latitude",
            "longitude",
            "address",
            "contact_email",
            "contact_phone",
            "operating_status",
            "daily_capacity_kg",
            "receiving_constraints",
        ]
        widgets = {
            "latitude": forms.NumberInput(attrs={"step": "any"}),
            "longitude": forms.NumberInput(attrs={"step": "any"}),
            "daily_capacity_kg": forms.NumberInput(attrs={"step": "0.01"}),
            "receiving_constraints": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": (
                        "Gate hours, pre-approval requirements, "
                        "hazard limits..."
                    ),
                }
            ),
        }


class CapacitySnapshotForm(forms.ModelForm):
    """Record one availability reading (admin or plant manager).

    ``available_kg <= total_kg`` is a model invariant and is validated
    by the form (``ModelForm`` runs ``model.clean()``); the snapshot is
    stamped with the submitting user as ``recorded_by`` in the view.
    """

    class Meta:
        model = CapacitySnapshot
        fields = [
            "snapshot_date",
            "available_kg",
            "total_kg",
            "provenance",
            "note",
        ]
        widgets = {
            "snapshot_date": forms.DateInput(attrs={"type": "date"}),
            "note": forms.TextInput(
                attrs={"placeholder": "Optional context for the reading"}
            ),
        }


class PlantMaterialsForm(forms.Form):
    """Replace-all editor for a plant's accepted-material decisions.

    A category may be accepted or explicitly rejected, never both; a
    category in neither list stays UNSPECIFIED (the recommender treats
    unspecified as incompatible rather than guessing).
    """

    accepted = forms.ModelMultipleChoiceField(
        label="Accepted materials",
        queryset=WasteCategory.objects.all().order_by("name"),
        required=False,
        widget=forms.CheckboxSelectMultiple(
            attrs={"class": "materials-grid"}
        ),
    )
    rejected = forms.ModelMultipleChoiceField(
        label="Explicitly rejected",
        queryset=WasteCategory.objects.all().order_by("name"),
        required=False,
        widget=forms.CheckboxSelectMultiple(
            attrs={"class": "materials-grid"}
        ),
    )

    def clean(self):
        cleaned = super().clean()
        accepted = cleaned.get("accepted") or []
        rejected = cleaned.get("rejected") or []
        both = set(accepted) & set(rejected)
        if both:
            names = ", ".join(sorted(category.name for category in both))
            raise ValidationError(
                f"{names} cannot be both accepted and rejected."
            )
        return cleaned
