# Project agent memory

This file is the project's committed home for project-intrinsic agent knowledge: build, test, release, architecture, and sharp-edge notes that should travel with the code.

- Add durable project-specific notes here as they are discovered through real work.

## Maintaining this file

Keep this file for knowledge useful to almost every future agent session in this project.
Do not repeat what the codebase already shows; point to the authoritative file or command instead.
Prefer rewriting or pruning existing entries over appending new ones.
When updating this file, preserve this bar for all agents and keep entries concise.

## Tests

- Run the suite from the repo root: `python tests/runtests.py --noinput`. Deps: `pip install -e . -r tests/requirements.txt`; `pylibmc` needs system `libmemcached-dev` and `pywatchman` is optional — both can be skipped, this suite never touches memcached/watchman.
- `tests/test_postgres.py` runs SQLite by default; `DB_BACKEND=postgresql` switches to PostgreSQL, with the connection from libpq's `PGHOST`/`PGUSER`/`PGPASSWORD`/`PGDATABASE`. CI runs both (`.github/workflows/tests.yml`).
- Note: give a test app with models a `migrations/` package (`migration_tests` checks it for drift), not an unmigrated app, because PostgreSQL creates its foreign keys to `auth_user` before `auth` has migrated and the test database fails to build.
- Note: drain `response.streaming_content` in tests to close a `FileResponse`, not `response.close()`, because `close()` fires `request_finished` and drops the PostgreSQL connection inside a `TestCase`.
- Note: look up report rows by name in asserts, not by position, because a report without `order_by` returns rows in a backend-dependent order.
- `runtests.py` escalates `RuntimeWarning` to errors, so under Django >= 5 (default `USE_TZ=True`) naive datetimes in test fixtures are fatal. Suite convention: naive-datetime tests opt out per class/method with `@override_settings(USE_TZ=False)` (see `tests/reporting_tests/test_generator.py`); do not flip `USE_TZ` globally — `test_time_series_columns_inclusion` needs it `True`.
- Report registry/URL namespace is `<base_model_name>/<report_slug>` (commit 717f7ba re-keyed it from app_label; announced in the v1.6.0 CHANGELOG). Test fixtures must reverse/get with the base-model name (`client`, `product`), never `reporting_tests`.
- With django-slick-reporting >= 1.3: list reports (`group_by=None`) must subclass `ListReportView` (plain `ReportView` returns a single empty totals row), and time-series reports must set `date_field` explicitly.

- Tutorial part 1's code is the `tests/tutorial_tests` app, pulled into `docs/source/tutorial/tutorial_1.rst` with `literalinclude`: edit the app, not the rst.
- Core templates stay theme-neutral (no `{% load jazzy_tabler %}` / `jazzmin`); theme markup lives in the integration apps or `erp_docs/themes/`. `tests/theme_tests` renders the admin and the guide with `jazzy_tabler` removed.

## Release

- Version lives only in `erp_framework/__init__.py` (`setup.cfg` reads it via `attr:`).
- Pushing a `v*` tag runs `.github/workflows/release.yml`: tests, `python -m build`, PyPI publish via OIDC trusted publishing (needs a PyPI trusted publisher for workflow `release.yml` + a GitHub `release` environment), GitHub Release notes from `scripts/extract_changelog.py`, then merges the tag back into `develop`.

## Admin grid (prepopulated sheets)

- jazzy_tabler's change-form layouts render each inline's `management_form` and the inline template renders it again, so `<prefix>-INITIAL_FORMS` exists twice (Django reads the last). JS that edits management-form values must update every copy (`prepopulated_inline.js` `markSaved`).
- `erp_grid.render_bound_field` must stay byte-equivalent to Django's widget templates; `TestPrepopulatedSheet.test_fast_renderer_matches_django_widgets` guards it.
