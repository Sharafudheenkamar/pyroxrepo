"""Root URL configuration.

* ``/api/v1/`` -- JSON API for the Flutter app (JWT auth).
* ``/dashboard/`` -- server-rendered pages for administrators and plant
  managers (session auth + CSRF, docs/DECISIONS.md D-006).
* ``/admin/`` -- Django's built-in administration site (staff-gated).
* ``/`` -- convenience redirect to the dashboard sign-in page.
"""
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from config.views import health, ready

handler404 = "config.api.json_404"
handler405 = "config.api.json_405"
handler500 = "config.api.json_500"

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="web:login"), name="home"),
    path("admin/", admin.site.urls),
    path("dashboard/", include("apps.web.urls")),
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
    path("api/v1/", include("apps.optimization.urls")),
]
