"""PyroX web dashboards: server-rendered pages under ``/dashboard/``.

Session-authenticated HTML for the two operational roles
(``administrator`` and ``plant_manager``). The JSON API under
``/api/v1/`` is untouched -- this app renders the SAME live ORM
aggregations (``apps.analytics.services``) and reuses the SAME services
(``apps.credits.services.approve_rule``), so web and mobile can never
display different numbers.

Intentionally no models and no migrations (same pattern as
``apps.analytics``): nothing here is stored, cached or precomputed, so
no dashboard figure can go stale (MASTER_PROMPT section 5.10).
"""
