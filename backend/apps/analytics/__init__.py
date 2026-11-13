"""Analytics: real database aggregations for the dashboard (Phase 7).

No models live here -- every number is computed from persisted records
(``WasteReport`` / ``ClassificationJob`` / ``ClassificationCorrection``)
at request time. There is no cached or hardcoded chart data anywhere in
this app (MASTER section 5.10).
"""
