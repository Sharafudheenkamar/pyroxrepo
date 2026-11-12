# PyroX backend (Django)

Status: **skeleton -- Phase 1 in progress.**

Planned layout (see `AGENTS.md` and `docs/SYSTEM_ARCHITECTURE.md`):

``` text
backend/
  manage.py
  config/            settings.py, urls.py, wsgi/asgi
  apps/
    accounts/        custom user, profile, roles, auth
    waste/           categories, reports, images, bin rules
    classification/  jobs, detections, OCR, hybrid decisions, corrections
    collection/      requests, assignments, vehicles, routes, status
    plants/          plant profiles, accepted materials, recommendations
    credits/         eco-credit rules, accounts, ledger
    analytics/       dashboard aggregations
    notifications/   notification records
    audit/           audit log
  ai/                model service adapters (detection, ocr, hybrid,
                     recyclability, routing, forecasting, common)
  tests/             project-level tests
  requirements/      pinned dependency sets
  media/             private upload storage (git-ignored contents)
```

Commands: see root `AGENTS.md` §4.
