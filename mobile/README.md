# PyroX mobile (Flutter)

Status: **skeleton -- Phase 2 in progress.** The real Flutter project
is created with `flutter create` during Phase 2 (the generated
platform folders are not hand-written).

Planned layout:

``` text
mobile/
  pubspec.yaml
  lib/
    app/          app entry, router, theme
    core/         api client, models, storage, errors, widgets
    features/     auth, report, classification, history, collection,
                  plants, credits, notifications, profile, dashboard
  test/           widget and unit tests
```

Commands: `flutter pub get`, `flutter analyze`, `flutter test`
(see root `AGENTS.md` §4).
