"""Forms for the server-rendered dashboard.

The form only collects credentials; WHO may use the dashboard is decided
after authentication in ``views.dashboard_required`` /
``views.admin_required`` (the backend is the security boundary).
"""
from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from apps.accounts.models import User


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
