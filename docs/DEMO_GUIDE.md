# PyroX Demo Guide (Phase 11)

A walkthrough for demonstrating the platform against **real data
only** -- every screen, chart, ledger row and recommendation shown in
a demo comes from actual database records or the honest model status.
There is no placeholder content anywhere in the app.

## 1. Seed the demo data

```powershell
cd backend
..\.venv\Scripts\python.exe manage.py seed_demo
```

The command is **idempotent** (safe to re-run; it prints `0` for
anything already present) and creates:

| What | Details |
| --- | --- |
| 4 users | `demo.admin@`, `demo.manager@`, `demo.collector@`, `demo.citizen@` `pyrox.example`, password `DemoPass2026!` (override with `--password`) |
| 3 waste reports | Real `WasteReport` rows owned by the demo citizen |
| 1 collection request | User-entered 12.50 kg estimate (provenance: `user_entered_estimate`) |
| 1 plant | Active, explicit accept/reject material decisions, a provenance-carrying capacity snapshot |
| 1 credit rule | `factor_x_quantity_v1`, factor 2.5, admin-approved + one rule-derived ledger posting (12.5000 credits, idempotent key) |
| 1 forecast | `baseline-naive-v1` over the REAL report series (or an honest `insufficient_data` row) |
| 1 carbon methodology | Demo baseline/factor (labelled DEMO in `factor_source`), admin-approved so estimates compute |

It deliberately creates **no** classification results, fuel numbers or
ML predictions -- those endpoints honestly report
`not_trained`/`not_configured` until real models and labelled datasets
exist. Do not "spice up" a demo with invented predictions; showing the
honest status is part of the story.

Start the API (port 8010 on this machine):

```powershell
python manage.py runserver 127.0.0.1:8010
```

## 2. API tour (curl or the browsable docs)

Open `http://127.0.0.1:8010/api/v1/docs/` and walk through:

1. **Register/login** -- `POST /auth/register/` (role is forced to
   `citizen`; try sending `"role": "administrator"` and show it being
   ignored) then `POST /auth/login/`.
2. **Report + classification** -- `POST /waste-reports/` with a photo,
   then `POST /classifications/`: the response carries the REAL
   adapter status (`not_configured` without weights) and empty
   detections -- no fabricated boxes.
3. **Collection** -- `POST /collection-requests/` (consent-gated
   coordinates), then the dispatcher flow (assign, transition) with a
   manager/admin token.
4. **Plants** -- `GET /plants/recommend/?material=pet&latitude=...&longitude=...`
   shows the explainable include/exclude reasons and
   `"faiss": {"used": false}`.
5. **EcoCredits** -- admin creates + approves a rule, posts a
   rule-derived transaction (server computes the amount), citizen
   reads `/credits/account/` and `/credits/transactions/` with
   provenance labels. Retry the same `idempotency_key` to show it
   returns the original row without double-crediting.
6. **Predictions** -- `GET /predictions/` and
   `GET /system/model-status/` (four models, honest states),
   `POST /predictions/forecasts/` (baseline vs `insufficient_data`),
   `POST /carbon/estimates/` (full provenance chain: baseline,
   factor, source, geography, approver).
7. **Refusals** -- anonymous requests get 401, a citizen posting
   credits gets 403, an oversized/fake image gets a normalized 400.

## 3. Flutter app tour (physical device)

```powershell
adb reverse tcp:8010 tcp:8010
cd mobile
flutter run --dart-define=API_BASE_URL=http://127.0.0.1:8010
```

Login as `demo.citizen@pyrox.example` / `DemoPass2026!` and walk:
Home (real profile) -> Report waste (photo upload + honest
classification state) -> History -> Collection request -> Plants
(list, recommend with reasons) -> EcoCredits (served balance, ledger
provenance, explicit formula) -> Statistics dashboard (real
aggregations). Log in as the admin to see the admin-only entries.

Every screen has loading / empty / error+Retry states -- disconnect
the API mid-demo to show the error state and hit Retry to recover.

## 4. Talking points (honesty by design)

-   **No fake AI:** an untrained model reports `not_trained`; missing
    configuration reports `not_configured`; a short series reports
    `insufficient_data` with zero values. Numbers only appear with
    provenance.
-   **No hardcoded dashboards:** every figure is an aggregate over
    persisted rows (try adding a report and re-opening Statistics).
-   **Credits are auditable:** one explicit formula
    (`credits = factor * quantity_kg`), versioned and admin-approved,
    immutable idempotent ledger, signed `balance_after`.
-   **Carbon needs a source:** without an approved methodology the
    estimate is refused (`methodology_not_configured`); with one, the
    response carries baseline/factor/source/geography/approver.
-   **Backend enforces everything:** hiding UI buttons is cosmetic;
    role checks, ownership and IDOR protection are server-side
    (see `docs/HARDENING.md`).

## 5. Reset / cleanup

-   Re-run `seed_demo` any time (idempotent).
-   To wipe demo data: drop and recreate the dev database
    (`dropdb`/`createdb` on port 5440, then `manage.py migrate`), or
    delete the demo accounts (cascades remove their reports,
    requests and ledger rows).
-   Backups before a live demo: see the backup/restore drill in
    `docs/DEPLOYMENT_GUIDE.md`.
