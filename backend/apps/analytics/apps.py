from django.apps import AppConfig


class AnalyticsConfig(AppConfig):
    """Stateless aggregation app -- intentionally no models/migrations."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.analytics"
    label = "analytics"
    verbose_name = "Analytics"
