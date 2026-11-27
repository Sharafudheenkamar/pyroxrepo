"""URL routes for the server-rendered dashboards (``/dashboard/``).

Everything is a plain Django view + session auth + CSRF token; the JWT
API under ``/api/v1/`` shares no route, no auth mechanism and no
template with these pages.
"""
from django.urls import path

from . import forecast_views, optimization_views, views

app_name = "web"

urlpatterns = [
    path("", views.overview, name="overview"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path(
        "password-reset/",
        views.password_reset_request,
        name="password-reset-request",
    ),
    path(
        "password-reset/confirm/<str:uidb64>/<str:token>/",
        views.password_reset_confirm,
        name="password-reset-confirm",
    ),
    path("collection/", views.collection, name="collection"),
    path(
        "collection/<int:pk>/",
        views.collection_detail,
        name="collection-detail",
    ),
    path("reports/", views.reports, name="reports"),
    path("routes/", views.routes, name="routes"),
    path("routes/<int:pk>/", views.route_detail, name="route-detail"),
    path("plants/", views.plants, name="plants"),
    path("plants/new/", views.plant_new, name="plant-new"),
    path("plants/<int:pk>/edit/", views.plant_edit, name="plant-edit"),
    path(
        "plants/<int:pk>/capacity/",
        views.plant_capacity,
        name="plant-capacity",
    ),
    path(
        "plants/<int:pk>/materials/",
        views.plant_materials,
        name="plant-materials",
    ),
    path(
        "plants/<int:pk>/requests/",
        views.plant_requests,
        name="plant-requests",
    ),
    path(
        "plants/<int:pk>/approval/",
        views.plant_approval,
        name="plant-approval",
    ),
    # Academic FAISS demonstration (spec section 11).
    path("faiss-demo/", views.faiss_demo, name="faiss-demo"),
    # AI-based waste collection optimization (DBSCAN / GNN / DRL).
    path(
        "optimization/",
        optimization_views.optimization,
        name="optimization",
    ),
    # XGBoost fuel prediction + TFT waste forecast / carbon savings.
    path("fuel/", forecast_views.fuel, name="fuel"),
    path("forecast/", forecast_views.forecast, name="forecast"),
    path("review/", views.review_queue, name="review"),
    # Administrator-only pages (also guarded inside the views).
    path("users/", views.users, name="users"),
    path("credits/", views.credits, name="credits"),
    path(
        "credits/<int:pk>/approve/",
        views.credit_rule_approve,
        name="credit-rule-approve",
    ),
]
