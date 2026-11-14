from django.apps import AppConfig


class WebConfig(AppConfig):
    """Server-rendered dashboard app -- intentionally no models/migrations."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.web"
    label = "web"
    verbose_name = "Web dashboard"
