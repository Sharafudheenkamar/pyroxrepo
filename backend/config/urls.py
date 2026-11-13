"""Root URL configuration. All API routes live under /api/v1/."""
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from config.views import health, ready

handler404 = "config.api.json_404"
handler405 = "config.api.json_405"
handler500 = "config.api.json_500"

urlpatterns = [
    path("api/v1/system/health/", health, name="system-health"),
    path("api/v1/system/ready/", ready, name="system-ready"),
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),
    path(
        "api/v1/docs/",
        SpectacularSwaggerView.as_view(url_name="schema"),
        name="swagger-ui",
    ),
    path("api/v1/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.waste.urls")),
    path("api/v1/", include("apps.classification.urls")),
    path("api/v1/", include("apps.recyclability.urls")),
    path("api/v1/", include("apps.analytics.urls")),
    path("api/v1/", include("apps.collection.urls")),
    path("api/v1/", include("apps.plants.urls")),
    path("api/v1/", include("apps.credits.urls")),
    path("api/v1/", include("apps.predictions.urls")),
]
