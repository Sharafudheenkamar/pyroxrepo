"""Forms for the server-rendered dashboard.

The form only collects credentials; WHO may use the dashboard is decided
after authentication in ``views.dashboard_required`` /
``views.admin_required`` (the backend is the security boundary).
"""
from django import forms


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
