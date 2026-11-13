from django.apps import AppConfig


class RecyclabilityConfig(AppConfig):
    """Stateless app -- intentionally no models and no migrations."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.recyclability"
    label = "recyclability"
    verbose_name = "Recyclability assessment"
