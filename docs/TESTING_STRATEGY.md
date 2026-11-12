# PyroX Testing Strategy

## Backend

-   Unit tests for model validation and business services.
-   API tests for authentication, ownership and role permissions.
-   Upload tests for MIME, size, corrupt image and access control.
-   Classification tests for no detection, OCR absent, conflicting
    evidence and unknown state.
-   Recyclability tests for model unavailable, missing features and
    trained model.
-   Correction immutability and audit tests.
-   Collection state transition and credit ledger idempotency tests.

## Flutter

-   Unit tests for API repositories, DTO parsing and validators.
-   Widget tests for login, report upload, classification result and
    history.
-   Permission-denied, offline, timeout, retry, loading and empty-state
    tests.
-   Run `dart format`, `flutter analyze` and `flutter test`.

## ML

-   Validate dataset paths, labels, bounding boxes and class mapping.
-   Detect duplicate/near-duplicate leakage where possible.
-   Keep test data untouched during tuning.
-   Save training configuration, random seed, package versions and
    metrics.
-   Test CPU inference and missing-artifact behavior.
-   Report class-wise metrics and sample counts.
-   Verify probability calibration before exposing probabilities as
    confidence.

## Release gate

A feature cannot be marked DONE unless its tests pass or a precise
blocker is recorded. Never convert a skipped test into a passing test.
