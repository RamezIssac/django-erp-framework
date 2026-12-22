# Changelog
All notable changes to this project are/will be documented in this file.

## [Unreleased]
### Added
- `ERP_FRAMEWORK_SETTINGS["hidden_reports"]`: report codes (`"<base model name>.<report slug>"`) hidden for every user, superusers included. The report registry applies the list on each read: the report leaves the menu, the MCP report tools and the report permission choices, its URL answers 404, `{% get_report %}` returns `None`, and `{% get_widget %}` and `{% get_html_panel %}` render nothing. `report_registry.get()` raises `ReportHidden` (a `NotRegistered`); `get_all_reports(include_hidden=True)` returns the full list.
- `ERP_FRAMEWORK_SETTINGS["report_menu_groups"]`: named groups of the reports menu, each a dict of `title` and `reports` (report codes in menu order). Reports no group names keep their base model group, after the named groups. The menu templates read the new `report_groups` context variable (dicts of `slug`, `title`, `reports`, `is_active`).
- Report group pages on each admin site: `reports/` (URL name `reports`) lists every report group with its reports and their descriptions, `reports/<group slug>/` (URL name `report_group`) lists one group. Both show the reports the user may view, without hidden reports; a group with none answers 404. A named group's slug is `group-<position>` or its optional `slug` key, a base model group's slug is the model name. In the sidebar the "Reports" heading links to `reports/` and a click on a group title opens the group page; the rest of the row expands the group.
- Report breadcrumbs read Home > Reports > group > report, with "Reports" and the group as links. The group is the report's named group of `report_menu_groups`, else its base model group; the report view passes it to the template as `report_group`.
- `erp_framework.reporting.menu.report_groups(request, admin_site)` returns the user's report groups. The menu, the group pages and the breadcrumbs read it, and the report permissions are read once per request.
- A report's `report_description` shows under the title on the report page (`{% block report_description %}` of `erp_framework/report.html`) and as the `title` of its menu link, in the active language.
- System checks `erp_framework.W002` and `W003`: `hidden_reports` or a group of `report_menu_groups` names a code that matches no registered report.
- Report filter form widgets: select2 on every foreign key filter (the admin's select2) and one date range picker (daterangepicker) on "From date" that fills both dates, with presets (today, this week, this month, last month, this year). Labels, month and day names follow the active language and both widgets mirror right to left; Arabic translations for the new strings. The assets load on report pages only. `ERP_FRAMEWORK_SETTINGS["report_form_widgets"]` turns each widget off and replaces its `js`, `css`, `options` and the picker's `presets` and `format`; `window.erpReportFormWidgets` and the `erp:report-form-ready` event are the JavaScript hooks; `{% block report_form_widgets %}` and `erp_framework/report_form_widgets.html` are the template override points.
- `TransactionModel.doc_type_effects = {"<fk field>": PLUS | MINUS | None}`: how a transaction class moves each entity it points to, inherited and merged along the MRO. `erp_framework.doc_types.for_entity(entity, field_name=None)` returns the `DocTypes(plus, minus)` lists for reports; `get_effects(model)` returns one class's merged declaration.
- System checks: `erp_framework.W001` (transaction FK to an entity with no declared effect), `E004` (declaration is not a dict or names a non-FK), `E005` (effect is not `PLUS`, `MINUS` or `None`), `E006` (one document type with opposite signs for the same entity).
- Movements views: `erp_framework.movements.entity_movements(entity, name=None, include_numeric=False, columns=None, exclude=None, sources=None)` returns an unmanaged model `name` (default `<Entity>Movements`) over the view `erp_movements_<app>_<name>` of the calling app, a UNION ALL of the source tables (default: every transaction table with a foreign key to the entity, MTI parents joined), with the entity FK for `group_by`. `include_numeric` adds every numeric source field except `exclude`; `columns` adds named fields, as a list or as `{column: {source: field}}`; a source without the field gives a typed NULL. Several movements models per entity work side by side. The SQL is generated from model metadata for PostgreSQL and SQLite.
- System checks for movements models: `erp_framework.E007` (column not numeric on a source, or on no source), `E008` (one column with different types on two sources), `E009` (mapping names a model that is not a source), `E010` (declared source without the entity FK, or two declared sources sharing rows).
- A report whose `report_model` (or `base_model`) is a movements model gets the entity as `base_model`: it shows in the entity's reports group with the entity's URL namespace and view permission.
- A report on a movements model that sets neither `doc_type_plus_list` nor `doc_type_minus_list` derives them per request from `for_entity()` of the view's entity, through `ReportView.get_doc_types_q_filters()`. The lists apply to every computation column and filter the view's `type` column, whether derived or set on the report. A side with no type adds 0, and an entity with no declared effect gets no filter. `with_type = False` turns the filter off.
- `pre_migrate` drops every `erp_movements_*` view and `post_migrate` recreates them; migrations alter source tables with movements views present on both vendors. Sources not migrated yet are left out and reported. `manage.py rebuild_movement_views [--database] [--sql]` rebuilds or prints them.
- Version footer: with `erp_framework.admin.jazzy_tabler_integration`, the admin footer shows the project version, the registered component versions and a "What's new" link, next to the copyright line. It fills django-jazzy-tabler's `footer` block (`erp_framework/includes/version_footer.html`). The project version comes from `ERP_PROJECT_VERSION`, else a `VERSION` file in `BASE_DIR`, else `git describe --tags --always` in `BASE_DIR`. Packages register with `erp_framework.versions.register(name, version)` from `AppConfig.ready()`; erp_framework registers itself as "ERP Framework".
- `erp_docs` release notes: pages under `whats-new/` (one per version, per-language subdirectories and `perms` as for any page) render together on the What's new page (`erp_docs:whats_new`), newest version first, with one "What's new" entry in the page list. Arabic translations for the new strings.
- Install extras for the admin theme: `django-erp-framework[jazzy-tabler]` and `django-erp-framework[jazzmin]` (django-jazzmin 3.0 or later).
- System check `erp_framework.E011`: a theme integration app (`erp_framework.admin.jazzy_tabler_integration`, `erp_framework.admin.jazzmin_integration`) is installed without its theme app.
- `erp_framework.reporting.mcp.ReportToolsMixin`, mixed into `ERPMcpSite`: read-only MCP tools `list_reports`, `describe_report`, `run_report`, `list_dynamic_report_models` and `run_dynamic_report`, scoped by `report_access_function`, token scopes and each model admin's `get_queryset(request)` and shown fields. They need django-slick-reporting's headless runner, `compact_response` and `dynamic_report`; without them `ERPMcpSite` publishes the admin tools only. See the API docs, "Reports over MCP".
- The report tools' server instructions send foreign-key report parameters to `resolve_entities` with `models` set to the parameter's `x-related-model`.
- `run_dynamic_report` and `list_dynamic_report_models` honour the MCP site's `excluded_models` (also passed to slick as `excluded_models`).
- `list_objects` rows of entity admins carry `name`: `EntityAdmin.get_list_display` swaps `get_enhanced_obj_title` for `name` on API and MCP requests.
- `list_reports` and `describe_report` return `base_model_name` (and `report_model_name`), the verbose names next to the model paths; `list_dynamic_report_models` entries already carry `verbose_name`.
- The report tools' instructions ask the agent to name reports by title, columns by label, kinds of record by name and records by label.
- Report tool messages use verbose names and no model paths: a hidden field reads "Field 'Value' of Sales is not available.", and permission refusals carry a plain `detail` ("You may not view this report.").
- Sheet autosave retries: a row send with no response (network error, 20 s timeout) is retried with backoff (2 s growing to 30 s) and at once on the browser's `online` event; a 5xx is retried five times. The row waits at the head of the queue, amber with "Not saved yet: waiting for the connection.", and the status line reads "Connection lost, retrying…", apart from "N rows not saved" for rows rejected by validation. A 400 is not retried. Arabic translations for the sheet status messages.
- Sheet "Save" holds while the browser is offline or a row waits on a retry, and submits with the same button once the rows are through. One submit guard per form serves all its autosave grids.
- Save shortcuts on every admin form: `Alt+E` Save, `Alt+C` Save and continue editing, `Alt+N` Save and add another. They press the page's own button (`erp_framework/js/save_shortcuts.js`, loaded by `erp_framework/includes/save_shortcuts.html` from `erp_framework/js_resources.html` and the theme-neutral `erp_framework/base_site.html`).
- `ReportView.required_filters`: form fields a report needs before it runs (e.g. `("client_id",)` on an account statement). The page waits for Filter, marks the fields required, and a run without them answers 400 with the form errors, shown under each field (`erpReportFormWidgets.showErrors`, the report's fail callback).
- Report results show the `type` column, and the report's `doc_type_field_name` column, by label: the verbose name of the transaction model with that `get_doc_type()`, then `ERP_FRAMEWORK_SETTINGS["doc_type_labels"]` (default `opening_balance`: "Opening balance"); unknown codes show as they are. `erp_framework.doc_types.doc_type_labels()` returns the map.
- Report print page `erp_framework/print_report.html` (`erp_framework.reporting.printing.ReportPrint`, the new `ReportView.print_export_class`): company (the admin site's `site_header`), report title, period, chosen filters and a totals row of the columns the screen totals; blank for empty cells, numbers with the column's `number_format`, dates in local time. `{% block print_header %}` is the override point.
- Date range presets yesterday, last week and last 7 days; the weeks start on the calendar's first day.
- Arabic translations of the report page strings: Share, Copied!, the period labels (From ... to ..., From ..., As of ..., All time), Debit/Credit/Balance Value and Qty, the product and store filter labels, Total, Opening balance and the new presets.

### Changed
- The date range picker shows a range of whole days as dates only (no 00:00:00 and 23:59:59), and a date-only "To date" reads as the end of that day.
- CI runs the test suite on PostgreSQL 17 next to SQLite. `DB_BACKEND=postgresql` runs it on PostgreSQL locally, with the connection from libpq's `PGHOST`, `PGUSER`, `PGPASSWORD` and `PGDATABASE`.
- Requires Django 5.2 or later (`setup.cfg` said `django>=3.2`); supported are the current LTS and the latest release, 5.2 and 6.1.
- The in-app user guide (`erp_framework.docs`) no longer needs django-jazzy-tabler: it renders `erp_docs/themes/jazzy_tabler.html` (the Tabler look) when `jazzy_tabler` is installed, and the theme-neutral `erp_docs/base.html` otherwise. `erp_docs/base.html` gains the `theme_head`, `branding_logo` and `theme_js` blocks; `erp_docs/index.html`, `erp_docs/page.html` and `erp_docs/whats_new.html` extend the `docs_base_template` context variable.
- The release notes page of the Sphinx documentation is this changelog.
- CI tests against django-slick-reporting develop (beb9d78). `run_report` names a time series column by the period's first day (`__total__2026_02_01`), not by its end (`__total__TS20260301`), and reports run fewer queries.

### Deprecated
- django-jazzy-tabler as a package requirement. It stays in `install_requires` for 1.9 and is removed in 1.10. A project on that theme installs `django-erp-framework[jazzy-tabler]`.

### Fixed
- Two documents of one type no longer get the same number. The add page suggests the next number and `EntityAdmin.save_model` checks it again at save: a number left as suggested that another save took meanwhile gets the next free one, named in a message ("Number 1965 was already taken: this Sale got number 1966."). Save as new does the same with the copied number. A number typed by hand is kept as typed. On PostgreSQL the numbering of a document type is locked until the save commits (`erp_framework.base.helpers.lock_serial`), and `TransactionModel.save` numbers a blank `slug` under the same lock: two saves at the same moment get two numbers. API and MCP adds no longer default `slug` to the suggested number; a document created without one is numbered at save. The grid autosave response carries the document's `slug` and the add page shows it.
- A report URL of no registered report answers 404; it raised `NotRegistered` and answered 500, and the debug page listed every report code.
- `report_registry.unregister(report_class, erp_admin_sites_names=None)` removes the report from the given admin sites (default: every site); it raised `AttributeError` on `report_class.namespace`.
- The sidebar shows the "Reports" heading only to a user with a report (jazzy-tabler and jazzmin integrations).
- The menu group of the report on screen is marked active; the templates compared the report's model with its options and never matched.
- Prepopulated sheets: a Save or autosave from a page loaded earlier no longer reverts rows changed elsewhere since (another tab, a server-side update such as a re-pricing). Each editable cell renders its original value (`show_hidden_initial`); a saved row takes only the cells changed on the page, and a cell changed both on the page and in the database is refused with "Changed by someone else after this page was loaded. Open the document again to see the saved value." After an autosave the saved values become the cells' originals and show in cells left as drawn. A full Save locks the document row, as autosave does.
- `GridAutosaveAdminMixin`: two first-row autosaves creating the same document no longer end in `IntegrityError`; the create runs in a savepoint and the loser continues on the saved document (`header_lookup_fields`).
- Prepopulated sheets: the page sends one native Save until it is shown again (a double Enter or double click no longer posts twice), and Enter in a header input moves to the next header input, and from the last one to the first cell of the sheet (`enter_as_tab`).
- Tutorial part 1 failed at its first import ([#46](https://github.com/RamezIssac/django-erp-framework/issues/46)): it now registers on `erp_admin_site` from `erp_framework.sites` and declares `doc_type_effects`. Its code is the `tests/tutorial_tests` app, which the suite runs.
- Documentation: the admin themes page (`topics/theming`) and the JSON API page are in the table of contents.

### Removed
- `ReportRegistry.unregister_namespace()` and the `w_other_namespaces` argument of `unregister()`: both read registry shapes that no longer exist and raised.
- The unused top-level `requirements.txt`. It listed `pytz`, `simplejson`, `dateutils` and `django-compressor`, dropped in 1.7.0.
- `erp_framework.doc_types.DocType`, `DocTypeRegistry` and `doc_type_registry`. Nothing read the registry, and registering a `DocType` raised. Effects are declared with `doc_type_effects` on the transaction class.

## [1.8.1] - 2026-12-03
### Changed
- `EntityAdmin` no longer sets `list_select_related = True` (deprecated in Django 6.1). The changelist joins the foreign keys named in `list_display`; set `list_select_related` on a subclass whose callables read `owner` or `lastmod_user`.
- `EntityAdmin.get_actions()` accepts Django 6.1's `action_location` argument.
- `erp_framework.api` needs django-admin-api-mcp 0.1.0a4 or later, which renamed its import package and app label from `admin_api` to `admin_api_mcp`: settings use `INSTALLED_APPS += ["admin_api_mcp"]` and `admin_api_mcp.middleware.ApiRequestMiddleware`. Install it with the new `api` extra (`django-erp-framework[api]`).
- MCP dry runs validate only: they run the form, the inlines and `whole_changeform_validation` through the new `EntityAdmin.validate_changeform`, and skip `pre_save`, `post_save` and the `changeform_saved` signal.

### Fixed
- `erp_framework.api` works with the released django-admin-api-mcp 0.1.0: 1.8.0 imported `admin_api` and failed with `ModuleNotFoundError: No module named 'admin_api'`.
- `erp_framework.reporting` sets `default_auto_field = BigAutoField` to match its migrations: projects on `DEFAULT_AUTO_FIELD = AutoField` no longer get a pending migration for `GroupReportPermission.id` and `UserReportPermission.id`.
- Report pages, the reversion recover list and the reversion object history fill the `content_title` block: themes that render the page heading only from that block (django-jazzy-tabler) now show the report or page title.

## [1.8.0] - 2026-11-19
### Security
- Report `_export=csv` and `_export=print` requests require the report's `export` / `print` permission through `report_access_function`; a denied request gets HTTP 403. Other `_export` actions require `export`.
- Report URLs are wrapped in the admin site's `admin_view`: non-staff users are redirected to the admin login, and a custom `admin_site_access_permission` now applies to reports.
- `admin_site_access_permission` requires an active staff user in every mode; `DEBUG=True` no longer admits every authenticated user.
- `EntityAdmin.get_by_slug` requires view or change permission on the model (HTTP 403 otherwise) and looks the object up through `get_queryset(request)`.
- Entity names are HTML-escaped in the admin changelist title and statistics columns (`get_enhanced_obj_title`, `get_stats_icon`), both built with `format_html`. Thanks to p-w for the fix ([#63](https://github.com/RamezIssac/django-erp-framework/pull/63)).
- Removed the unused `erp_framework/print_base.html` template.

### Added
- `erp_framework.docs` (label `erp_docs`): an in-app user guide of Markdown pages rendered per request for logged-in staff, no build step. Pages come from installed apps' `docs/` directories plus `ERP_DOCS_SOURCE_DIRS` (later sources shadow earlier ones). They support YAML front-matter (`title`, `order`, `perms` with any-of semantics; no perms = staff-only; denied URLs answer 404), a per-language subdirectory, and images/files served through the same gated view. Whole-guide access is set with `ERP_DOCS_ACCESS_FUNCTION` (mirrors `report_access_function`).
- `erp_docs` pages render in a standalone full-page layout: a left sidebar with the docs page list, a slim top bar with the guide title and a "Back to the application" link, the jazzy_tabler admin's Tabler/Bootstrap 5 assets and theme mode, RTL-aware and responsive. Override `erp_docs/base.html` blocks (`title`, `branding`, ...) to brand it.
- "User guide" link (book icon, `ERP_DOCS_TITLE` label, new tab) in the admin top navbar for users who pass the docs access function, when `erp_docs` is installed and `erp_framework.admin.jazzy_tabler_integration` is active. It uses django-jazzy-tabler's `navbar_extra` hook (`jazzy_tabler/includes/navbar_extra.html`); disable with `ERP_DOCS_SHOW_ADMIN_LINK = False`.
- `erp_framework.admin.prepopulated`: `PrepopulatedInlineMixin` (one inline row per entity, locked sheet, read-only entity widget, live computed fields, sticky totals, Enter-as-Tab) and `HeaderLookupAdminMixin` (htmx redirect to an existing document when its header is chosen). Ships htmx 2.0.4.
- Prepopulated sheets behave like a spreadsheet: arrow keys move between cells/rows (RTL aware), Enter/Shift+Enter, PageUp/PageDown, Ctrl+Up/Down, F2 to edit in a cell, Escape to revert. Numeric cells are `inputmode="decimal"` text inputs (arrows/wheel never change values), the header row and entity column are frozen, and a keyboard-shortcuts note shows under the sheet.
- `PrepopulatedInlineMixin.fast_rendering` (default on for locked sheets): lean grid template with rows rendered in Python (`erp_grid` tag). A 526-row journal renders in ~0.3 s / 1.6 MB instead of ~1.1 s / 6.4 MB.
- `PrepopulatedInlineMixin.autosave` + `GridAutosaveAdminMixin`: each row is saved (htmx) when a cell is committed, through the admin's own `save_formset`; on the add page the first save creates the document.
- `erp_framework.api.erp_api_site`: an optional JSON API over `erp_admin_site` through django-admin-api-mcp (`admin_api`), with the same permissions, forms, inlines and actions as the admin. Requires `django-admin-api-mcp` (import name `admin_api`); erp_framework itself does not.
- `erp_framework.api.erp_mcp_site`: MCP access to the ERP admins for AI agents (`django-admin-api-mcp`), with the same permissions and hooks as the admin and the JSON API. The `changeform_saved` signal also sends `request=request`, so receivers can skip side effects during an MCP dry run (`request.is_dry_run`).
- `EntityAdmin.process_changeform(request, obj, change)`: validation and saving (`whole_changeform_validation`, `pre_save`, `save_model`, `save_related`, `post_save`, `changeform_saved`, LogEntry) extracted from `_changeform_view`; it returns a `ChangeformResult` and is the pipeline the JSON API and MCP writes run.
- `description` on every framework admin base (`EntityAdmin`, `TransactionAdmin`, the prepopulated admins and the activity `LogEntryAdmin`) through the new `DescriptionMixin`; each passes it to the changelist context, `None` by default.

### Changed
- Requires `django-slick-reporting>=1.5.1`.
- New dependencies: `markdown-it-py`, `mdit-py-plugins`, `PyYAML` (for `erp_docs`).
- Requires `django-jazzy-tabler>=0.3.0`, which ships the `navbar_extra` hook used by the User guide link.
- The jazzy_tabler integration no longer ships its own `admin/base.html` (a copy of the theme's 0.1.1 template); the theme's `base.html` is used.
- `PrepopulatedAdmin` / `RaPrePopulatedAdmin` are deprecated (they override Django's private `_create_formsets`); use `PrepopulatedInlineMixin`.
- Saving a prepopulated sheet never duplicates rows: a new row whose entity is already saved updates that item.
- Read the Docs build modernized (Ubuntu 24.04, Python 3.12, Sphinx 8.2.3); the package is installed from the checkout.

### Fixed
- `erp_framework/js/select2_compat.js` (listed in `EntityAdmin.Media`) was missing from the repository, which made admin pages raise "Missing staticfiles manifest entry" (HTTP 500) under `ManifestStaticFilesStorage`.
- The admin layout with django-jazzy-tabler 0.2.0 (main sidebar not visible), caused by the copied `admin/base.html`.
- The jazzy_tabler integration's `jazzy_tabler/includes/sidebar_bottom.html` loaded the nonexistent `erp_tags` template library, which crashed every admin page unless the project overrode that include.
- A JS error on pages without an active sidebar link.

## [1.7.0] - 2026-10-14
- Swapped the hard admin-theme dependency from `django-jazzmin` to `django-jazzy-tabler>=0.1.1`; `erp_framework.admin.jazzmin_integration` stays available as an opt-in integration (install `django-jazzmin` yourself to use it)
- Dropped unused dependencies: `pytz`, `simplejson`, `dateutils`, `django-compressor`
- Fixed stale reporting test fixtures so the suite runs green for the release workflow (PR #51: report registry namespace, naive datetimes under `USE_TZ=True`, django-slick-reporting 1.4 alignment)
- Refreshed package metadata: `python_requires >= 3.10`, Django 5.2/6.1-era classifiers, corrected project URLs

## [1.6.0] - 2026-09-21
- Fixed MANIFEST.in so the package actually ships erp_framework templates, static files and locale (the v1.5.2 PyPI package shipped none: its manifest still pointed at the retired `ra/` layout)
- Added jazzy_tabler admin integration alongside the existing jazzmin one, and added `ar` locale
- Added system logs and a stats view fix
- Added an option to customize model `__str__` globally or per model
- Enhanced user/report permissions; added autocomplete and report menu icon
- Enabled save_as by default; report start/end dates are now dynamic; fixed CSV export encoding
- Changed report registry namespace (and report URLs) to `<base_model_name>/<report_slug>` (was `<app_label>/<report_slug>`)
- Compatibility with Django 5.2 and django-slick-reporting 1.4.0
- Fixes: IndexError "pop from empty list" on activity changelists, report title, slug generation, duplicated slick-reporting js inclusion, scroll-into-view navigation

## [1.5.2] - 2023-06-07
- Added Jazzmin integration as an option
- Added settings for custom dashboard base template, admin_site_access_permission, report_access_function 
- Simplified creating a widget for a report
- Simplified integrating erp framework with your project
- Align own ReportView to Slick Reporting ReportView
- Removed ReportList View, top_search app, and unused js plugins
- Changed report URL to be app_label/report_lug
- Enhanced demo app and documentation

## [1.5.0] - 2023-05-28
- A makeover and renaming the project to django-erp-framework. A breaking release: it is not compatible with earlier versions.


## [1.2.0] - 2020-11-24
- Update slick_reporting to version >= 0.4

## [1.1.1]
### Updated
- Fixed duplicated `jazzmin` in installed apps in the project skeleton

## [1.1.0]
### Updated
- Fixed issues with documentation and project skeleton.

## [1.0.0]
### Added
- Reporting Engine is moved to its own new package [Slick Reporting](https://github.com/ra-systems/django-slick-reporting).
- Framework no longer depends Postgres Database specifically.
- Update underlying AdminLTE Theme to 3.0.5
- Dropped the in-house AdminLTE implementation in favor of `django-jazzmin`.
- Highcharts support, the default charting library.
- Reorganized documentation.


## [v0.1.1] - 2020-01-12
### Added
- Documentation for Ra Settings
- Removal of unneeded css styles, correcting GitHub linguist
- Added setting `RA_DEFAULT_TO_DATETIME` which defaults to start of current year + 1


## [0.0.9] - 2019-12-25
### Added
- Added changelog, docs/faq
- Drop Use of Django Braces
- Support For Django 3
- Upgrade Django to >= 2.2.9


## [0.0.8] - 2019-12-18
### Added
- Activity Tests
- Data generator for tutorial

### Changed
- Enhance documentation and tutorial
- Fix UI around Chart list

### Removed
- Different Legacy Code


## [0.0.7] 2019-12-17
### Added
- Travis CI

### Removed
- `django-compressor` dependency


## [0.0.6] 2019-12-14
### Changed
- Use setup.cfg
- Use Select2 instead of own widget developed for Django 1.11

## [0.0.5] 2019-12-13
### Changed
- Update Tutorial

## [0.0.4] 2019-12-11
### Added
- First release on Github

### Changed
- Upgrade to Python 3 and Django 2.2