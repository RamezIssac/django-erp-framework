# Changelog
All notable changes to this project are/will be documented in this file.

## [Unreleased]
### Added
- A search field at the top of the reports page (`reports/`) and the group pages filters the listed reports while typing: every word, in any order, in a report's title, description or group title. Arabic matches as typed (ة and ه, أ إ آ and ا, ى and ي are the same letter; tatweel and diacritics are ignored), Latin letters in any case. Groups without a hit disappear, no hit at all shows one line, the number found is announced to screen readers. Enter opens a lone hit, Escape clears; the field takes the focus except on touch screens. It runs in the browser over the listed reports (`erp_framework/js/report_search.js`); without JavaScript the page shows no field. Arabic translations for the new strings.
- Prepopulated sheets: `PrepopulatedInlineMixin.trim_trailing_zeros` (default `False`) shows numbers without the zeros after the decimal point (165.000 reads 165, 4.30 reads 4.3) in loaded cells, read-only cells of the fast grid, computed cells and totals; a typed value reads trimmed once its row is saved and the cell is left. Display only: the cell originals, saves and computations keep the full value. The grid config carries it as `trimZeros`.
- `ERP_FRAMEWORK_SETTINGS["hidden_reports"]`: report codes (`"<base model name>.<report slug>"`) hidden for every user, superusers included. The report registry applies the list on each read: the report leaves the menu, the MCP report tools and the report permission choices, its URL answers 404, `{% get_report %}` returns `None`, and `{% get_widget %}` and `{% get_html_panel %}` render nothing. `report_registry.get()` raises `ReportHidden` (a `NotRegistered`); `get_all_reports(include_hidden=True)` returns the full list.
- `ERP_FRAMEWORK_SETTINGS["report_menu_groups"]`: named groups of the reports menu, each a dict of `title` and `reports` (report codes in menu order). Reports no group names keep their base model group, after the named groups. The menu templates read the new `report_groups` context variable (dicts of `slug`, `title`, `reports`, `is_active`).
- Report group pages on each admin site: `reports/` (URL name `reports`) lists every report group with its reports and their descriptions, `reports/<group slug>/` (URL name `report_group`) lists one group. Both show the reports the user may view, without hidden reports; a group with none answers 404. A named group's slug is `group-<position>` or its optional `slug` key, a base model group's slug is the model name. In the sidebar the "Reports" heading links to `reports/` and a click on a group title opens the group page; the rest of the row expands the group.
- Report breadcrumbs read Home > Reports > group > report, with "Reports" and the group as links. The group is the report's named group of `report_menu_groups`, else its base model group; the report view passes it to the template as `report_group`.
- `erp_framework.reporting.menu.report_groups(request, admin_site)` returns the user's report groups. The menu, the group pages and the breadcrumbs read it, and the report permissions are read once per request.
- A report's `report_description` shows under the title on the report page (`{% block report_description %}` of `erp_framework/report.html`) and as the `title` of its menu link, in the active language.
- System checks `erp_framework.W002` and `W003`: `hidden_reports` or a group of `report_menu_groups` names a code that matches no registered report.
- Report filter form widgets: select2 on every foreign key filter (the admin's select2) and one date range picker (daterangepicker) on "From date" that fills both dates, with presets (today, this week, this month, last month, this year). Labels, month and day names follow the active language and both widgets mirror right to left; Arabic translations for the new strings. The assets load on report pages only. `ERP_FRAMEWORK_SETTINGS["report_form_widgets"]` turns each widget off and replaces its `js`, `css`, `options` and the picker's `presets` and `format`; `window.erpReportFormWidgets` and the `erp:report-form-ready` event are the JavaScript hooks; `{% block report_form_widgets %}` and `erp_framework/report_form_widgets.html` are the template override points.
- `run_report`'s catalog prints each namespace once (`client.` on its own line, then its reports by name) and marks `balance` at every detail level; a new level keeps the questions without the `order_by` keys. `run_report` takes a report's name alone when one report has it.
- `run_dynamic_report`'s description lists every field without the model descriptions when the descriptions do not fit, ahead of the level without fields.
- `run_report` results carry `notes` when a report with a balance column runs over a date window with a start ("Balance to date, not only the date window: ..."), and `filters`: the labels of the records each parameter picked.
- `run_report` refuses a `start_date` passed after the `end_date` with the swapped call in `help`, names the date format for a date that does not parse, and applies the dynamic report caps (120 periods, 50 crosstab IDs, 500 computed columns) before it queries rows, with `help` naming the narrower call.
- `run_report`'s `help` for an unknown parameter names only parameters the user sees, keeps the value for the same kind of record only, and swaps a name for the `['<id from resolve_entities>']` placeholder.
- `report_currency` on the MCP site adds `currency` to `run_report` and `run_dynamic_report` results.
- The dynamic report example (`spec_example`, also in `run_dynamic_report`'s description) is built from a kind of record the user may read; an `unknown_field` error lists the fields of the spec's kind of record and of the one it groups by.
- A report's catalog shape names the last field of `group_by` (`by client` for `movement__client`).
- `erp_framework.reporting.mcp.ReportToolsMixin`, mixed into `ERPMcpSite`: read-only MCP tools `list_reports`, `describe_report`, `run_report`, `list_dynamic_report_models` and `run_dynamic_report`, scoped by `report_access_function`, token scopes and each model admin's `get_queryset(request)` and shown fields. They need django-slick-reporting's headless runner, `compact_response` and `dynamic_report`; without them `ERPMcpSite` publishes the admin tools only. See the API docs, "Reports over MCP".
- The report tools' server instructions send foreign-key report parameters to `resolve_entities` with `models` set to the parameter's model (`params` in `list_reports`, `x-related-model` in `describe_report`).
- `run_dynamic_report` and `list_dynamic_report_models` honour the MCP site's `excluded_models` (also passed to slick as `excluded_models`).
- `list_objects` rows of entity admins carry `name`: `EntityAdmin.get_list_display` swaps `get_enhanced_obj_title` for `name` on API and MCP requests.
- `list_reports` and `describe_report` return `base_model_name` (and `report_model_name`), the verbose names next to the model paths; `list_dynamic_report_models` entries already carry `verbose_name`.
- The report tools' instructions ask the agent to name reports by title, columns by label, kinds of record by name and records by label.
- `list_reports` entries carry `params` (each parameter that picks records mapped to its model), `balance` (a column adds everything before `start_date`), `columns` (the column labels) and `question` (`report_question`, a 5 to 8 word question for the catalog, else the title; hook `get_report_question`). Parameters whose model is not exposed through MCP, or is in the site's `excluded_models`, are left out of `params` and of `describe_report`'s `params_schema`.
- `run_report`'s description ends with a catalog of the reports the user may run (`get_report_catalog(request, room)`), at most `report_catalog_max` (40) lines, at the richest detail level that keeps the description within `report_tool_description_max_chars` (4096).
- `run_report` reads a single ID for a list-of-IDs parameter as a one-item list.
- `run_report` row policy: `max_rows` defaults to 50 (`report_max_rows`) and goes to slick's `run(max_rows=...)`: a list report builds at most that many rows and counts and totals all rows in the database. A report may declare slick's `total_columns` (the columns `totals` covers; list reports returned `totals: {}`) and `summary_report` (the code or class of the report that aggregates its rows). A list report with `total_columns` run without `max_rows` over more than `report_max_rows` rows returns its totals and first `report_summary_rows` (10) rows.
- `run_report` results and errors carry `help` lines naming the next call when no row matches, the default `max_rows` cut the rows, or a report code, parameter, ID or `order_by` key is wrong (see the API docs, "Row policy and help lines").
- `list_reports` returns `report`, `question`, `params` and `order_by` by default; its `fields` argument adds `title`, `description`, `base_model`, `base_model_name`, `kind`, `shape`, `date_filter`, `dates`, `balance` and `columns`.
- `list_dynamic_report_models` returns the spec grammar (`spec_schema`, `spec_guide`, `spec_example`); `run_dynamic_report`'s input schema takes `spec` as a plain object.
- `run_dynamic_report`'s description carries the spec grammar (aggregation methods, time series patterns), the spec example and the models and fields the user may read (`get_dynamic_report_description(request)`), at the richest detail level that fits `report_tool_description_max_chars`: a dynamic question needs no discovery call.
- `run_report` takes `order_by`: one of the report's computed column keys (`list_reports` `order_by`, keyed by their names in results, e.g. `-__balance__` for highest first), passed to slick as `default_order_by`; with `max_rows` it gives a top N. List reports and other keys are refused with the accepted keys. The catalog lines carry the keys (with labels at the description level). On a time series, `period` (or `__period__`) is accepted and keeps the period columns oldest first.
- `run_dynamic_report` takes `order_by`: a result column name, `-name` for highest first, empty cells last; with `max_rows` it gives a top N. Its description states it, and its spec example is a monthly time series with `time_series_columns` given as `{method, field, name}` objects. A spec with `time_series_pattern` accepts `period` as `run_report` does.
- A `run_dynamic_report` `unknown_field` error carries `help` with the corrected call: each name in `time_series_columns` or `crosstab_columns` becomes the `columns` aggregation of that name, else a `Sum` of that field.
- `run_report`'s catalog lines carry the report's shape (`by client monthly`, `by service category` for `service_category`, `by client x product`, `list`) and its header names the default dates most reports share as a default ("Without dates a report covers 2026-01-01 to today; any other window works."); a report with other default dates names them on its line. `list_reports` `fields` adds `shape` and `dates`. `run_dynamic_report`'s description says each group_by row starts with its group's label (django-slick-reporting PR 134).
- `run_dynamic_report`'s catalog lines end with each model's description (the site's `get_model_description`, one line), also in `list_dynamic_report_models` entries; the levels without all fields keep the descriptions, the last level drops them. A line names the model's verbose name only when it is not the model name in words.
- `run_report`'s catalog lines separate their parts with `|` without spaces and print the params without a `params` label.
- `run_report`'s and `run_dynamic_report`'s descriptions and the report instructions send a top N or "which X" question to a report grouped by X with `order_by` and a small `max_rows`, not detail rows. Neither description grew.
- `run_report` and `run_dynamic_report` add `help` whenever rows are cut, except for a top N asked with `order_by` and `max_rows`: its first line is the row count (`2 of 4094 rows shown; totals cover all 4094.`), then `order_by` and `max_rows` for a top N (for a `list` spec, the `aggregate` spec with a `Sum` column; for a list report without `summary_report`, a `run_dynamic_report` aggregate on its report model); "For more rows" only follows a cut by the default `max_rows`.
- The report tools name models by the lowercase `app_label.model_name` of `list_models` and `resolve_entities`: `list_dynamic_report_models` identifiers and relations, the `run_dynamic_report` catalog and spec example, and `run_report`'s help.
- `EntityAdmin.validate_changeform(request, obj, change)` runs the change form, its inlines and `whole_changeform_validation` without saving; `process_changeform` saves after it. django-admin-api-mcp's validate-only dry run (django-admin-api PR 16) calls it: a dry run refuses what the write refuses and runs no `pre_save`, `post_save` or `changeform_saved`.
- The report instructions are one routing item: run a report listed in `run_report`'s description with `resolve_entities` IDs, else `run_dynamic_report`; answer totals and balances with a report, not summed `list_objects` rows.
- `TransactionModel.doc_type_effects = {"<fk field>": PLUS | MINUS | None}`: how a transaction class moves each entity it points to, inherited and merged along the MRO. `erp_framework.doc_types.for_entity(entity, field_name=None)` returns the `DocTypes(plus, minus)` lists for reports; `get_effects(model)` returns one class's merged declaration.
- System checks: `erp_framework.W001` (transaction FK to an entity with no declared effect), `E004` (declaration is not a dict or names a non-FK), `E005` (effect is not `PLUS`, `MINUS` or `None`), `E006` (one document type with opposite signs for the same entity).
- Movements views: `erp_framework.movements.entity_movements(entity, name=None, include_numeric=False, columns=None, exclude=None, sources=None)` returns an unmanaged model `name` (default `<Entity>Movements`) over the view `erp_movements_<app>_<name>` of the calling app, a UNION ALL of the source tables (default: every transaction table with a foreign key to the entity, MTI parents joined), with the entity FK for `group_by`. `include_numeric` adds every numeric source field except `exclude`; `columns` adds named fields, as a list or as `{column: {source: field}}`; a source without the field gives a typed NULL. Several movements models per entity work side by side. The SQL is generated from model metadata for PostgreSQL and SQLite.
- System checks for movements models: `erp_framework.E007` (column not numeric on a source, or on no source), `E008` (one column with different types on two sources), `E009` (mapping names a model that is not a source), `E010` (declared source without the entity FK, or two declared sources sharing rows).
- A report whose `report_model` (or `base_model`) is a movements model gets the entity as `base_model`: it shows in the entity's reports group with the entity's URL namespace and view permission.
- A report on a movements model that sets neither `doc_type_plus_list` nor `doc_type_minus_list` derives them per request from `for_entity()` of the view's entity, through `ReportView.get_doc_types_q_filters()`. The lists apply to every computation column and filter the view's `type` column, whether derived or set on the report. A side with no type adds 0, and an entity with no declared effect gets no filter. `with_type = False` turns the filter off.
- View-backed movement sources: an unmanaged `TransactionModel` with a classmethod `movement_view_sql(connection)` returning `(sql, params)` (a compiled queryset over a table of the project) is a source of the movements views. `post_migrate` creates its view, parameters inlined, before the movements views, and `pre_migrate` drops it after them. A view whose table is not migrated yet is left out and reported. `rebuild_movement_views --sql` prints these views first. See "View-backed sources" in the document types topic.
- `pre_migrate` drops every `erp_movements_*` view and `post_migrate` recreates them; migrations alter source tables with movements views present on both vendors. Sources not migrated yet are left out and reported. `manage.py rebuild_movement_views [--database] [--sql]` rebuilds or prints them.
- Version footer: with `erp_framework.admin.jazzy_tabler_integration`, the admin footer shows the project version, the registered component versions and a "What's new" link, next to the copyright line. It fills django-jazzy-tabler's `footer` block (`erp_framework/includes/version_footer.html`). The project version comes from `ERP_PROJECT_VERSION`, else a `VERSION` file in `BASE_DIR`, else `git describe --tags --always` in `BASE_DIR`. Packages register with `erp_framework.versions.register(name, version)` from `AppConfig.ready()`; erp_framework registers itself as "ERP Framework".
- `erp_docs` release notes: pages under `whats-new/` (one per version, per-language subdirectories and `perms` as for any page) render together on the What's new page (`erp_docs:whats_new`), newest version first, with one "What's new" entry in the page list. Arabic translations for the new strings.
- Install extras for the admin theme: `django-erp-framework[jazzy-tabler]` and `django-erp-framework[jazzmin]` (django-jazzmin 3.0 or later).
- System check `erp_framework.E011`: a theme integration app (`erp_framework.admin.jazzy_tabler_integration`, `erp_framework.admin.jazzmin_integration`) is installed without its theme app.
- Sheet autosave retries: a row send with no response (network error, 20 s timeout) is retried with backoff (2 s growing to 30 s) and at once on the browser's `online` event; a 5xx is retried five times. The row waits at the head of the queue, amber with "Not saved yet: waiting for the connection.", and the status line reads "Connection lost, retrying…", apart from "N rows not saved" for rows rejected by validation. A 400 is not retried. Arabic translations for the sheet status messages.
- Sheet "Save" holds while the browser is offline or a row waits on a retry, and submits with the same button once the rows are through. One submit guard per form serves all its autosave grids.
- Save shortcuts on every admin form: `Alt+E` Save, `Alt+C` Save and continue editing, `Alt+N` Save and add another. They press the page's own button (`erp_framework/js/save_shortcuts.js`, loaded by `erp_framework/includes/save_shortcuts.html` from `erp_framework/js_resources.html` and the theme-neutral `erp_framework/base_site.html`).
- `ReportView.required_filters`: form fields a report needs before it runs (e.g. `("client_id",)` on an account statement). The page waits for Filter, marks the fields required, and a run without them answers 400 with the form errors, shown under each field (`erpReportFormWidgets.showErrors`, the report's fail callback).
- Report results show the `type` column, and the report's `doc_type_field_name` column, by label: the verbose name of the transaction model with that `get_doc_type()`, then `ERP_FRAMEWORK_SETTINGS["doc_type_labels"]` (default `opening_balance`: "Opening balance"); unknown codes show as they are. `erp_framework.doc_types.doc_type_labels()` returns the map.
- Report print page `erp_framework/print_report.html` (`erp_framework.reporting.printing.ReportPrint`, the new `ReportView.print_export_class`): company (the admin site's `site_header`), report title, period, chosen filters and a totals row of the columns the screen totals; blank for empty cells, numbers as the report screen formats them, dates in local time. `{% block print_header %}` is the override point.
- Date range presets yesterday, last week and last 7 days; the weeks start on the calendar's first day.
- Arabic translations of the report page strings: Share, Copied!, the period labels (From ... to ..., From ..., As of ..., All time), Debit/Credit/Balance Value and Qty, the product and store filter labels, Total, Opening balance and the new presets.

### Changed
- The date range picker shows a range of whole days as dates only (no 00:00:00 and 23:59:59), and a date-only "To date" reads as the end of that day.
- `run_report`'s catalog takes fewer characters: a group line prints each code prefix once in brackets, the namespace plus the first word two names share (`[client.client-]`), with the params every report of the group takes; report lines are `name|question|shape|own params|^order_by keys|balance`, with `,` between params and keys, `^` for `order_by` and nothing for a report without keys. A 35-report catalog whose codes repeat their namespace goes from 4,638 to 3,519 characters at the level with questions and `order_by` keys, inside the 3,570 the 4096-character description leaves. `run_report` takes a report by its name as the catalog prints it when one report has it; `help` lists the codes when several do.
- `run_dynamic_report`'s catalog takes fewer characters: the fields every listed model has come once on an `every kind:` line, a relation to the model of the field's name prints as `client>`, fields are separated by `,` and the example spec is compact JSON. The `unknown_field` help line uses the same notation.
- The reports item of the MCP instructions is numbered after the items ahead of it (`ReportToolsMixin.get_instructions`): `7.` after the six default items, `5.` on a read-only site whose instructions carry four.
- Report tool messages use verbose names and no model paths: a hidden field reads "Field 'Value' of Sales is not available.", and permission refusals carry a plain `detail` ("You may not view this report.") instead of an empty or slick-worded one.
- The report instruction item about foreign-key parameters says "IDs" in place of primary keys.
- Report instructions are one item, 7 (579 characters, item 8 folded in), and route questions to reports: run a report listed in `run_report`'s description (or call `list_reports`), passing the IDs `resolve_entities` returns as lists, else `run_dynamic_report`; for a top N, `order_by` and `max_rows`. Two Notes: run the report for a kind of record, and answer totals and balances with a report, not summed `list_objects` rows. The detail on compact results, verbose names, comparing reports and `list_dynamic_report_models` lives in the tool descriptions.
- `tests/runtests.py` detects django-admin-api-mcp with `importlib.util.find_spec`; importing `admin_api` before Django settings exist raises `ImproperlyConfigured`.
- Movements views, for a project on a commit from before the views were named per app: `makemigrations` writes one `AlterModelTable` per movements model (no table changes) and `migrate` rebuilds the views as `erp_movements_<app>_<name>`; `extra_columns=[...]` becomes `columns=[...]`, and a source without the field gives `NULL` where it gave `0`. See "Movements views" in the document types topic.
- CI runs the test suite on PostgreSQL 17 next to SQLite. `DB_BACKEND=postgresql` runs it on PostgreSQL locally, with the connection from libpq's `PGHOST`, `PGUSER`, `PGPASSWORD` and `PGDATABASE`.
- Requires Django 5.2 or later (`setup.cfg` said `django>=3.2`); supported are the current LTS and the latest release, 5.2 and 6.1.
- The in-app user guide (`erp_framework.docs`) no longer needs django-jazzy-tabler: it renders `erp_docs/themes/jazzy_tabler.html` (the Tabler look) when `jazzy_tabler` is installed, and the theme-neutral `erp_docs/base.html` otherwise. `erp_docs/base.html` gains the `theme_head`, `branding_logo` and `theme_js` blocks; `erp_docs/index.html`, `erp_docs/page.html` and `erp_docs/whats_new.html` extend the `docs_base_template` context variable.
- The release notes page of the Sphinx documentation is this changelog.
- CI tests against django-slick-reporting develop (beb9d78). `run_report` names a time series column by the period's first day (`__total__2026_02_01`), not by its end (`__total__TS20260301`), and reports run fewer queries.

### Deprecated
- django-jazzy-tabler as a package requirement. It stays in `install_requires` for 1.9 and is removed in 1.10. A project on that theme installs `django-erp-framework[jazzy-tabler]`.

### Fixed
- An entity's change, view-only and popup change pages carry the object as `subtitle`, as Django's change form does (`EntityAdmin.render_change_form`); the jazzy-tabler header prints it under the title. Add pages carry none, and a `subtitle` from `extra_context` stays.
- Arabic for the words the package prints on admin and guide pages: System Log and System Logs, the footer's Copyright and All rights reserved, View Statistics, View on site, Report code, Yes and No, the sheet keyboard help and the sheet's "Changed by someone else" message. The reporting app reads "Reports" and its model "Report" (migration `reporting.0003_verbose_names`, options only).
- The log pages show an action by Django's own label (Addition, Change, Deletion; Arabic إضافة, تعديل, حذف). The Action filter offered "Update", untranslated, for Change.
- A guide admonition written without a title (`:::tip`) is titled in the active language: Note, Tip, Important, Warning, Danger, Caution. It read the marker capitalized, in English.
- A movements model with the default name (`entity_movements(Client)`) reads "<entity> movements" in the active language (Arabic "حركات <entity>"). `makemigrations` writes one `AlterModelOptions` per such model (no table change). A model given a `name` keeps the name Django derives from it.
- Report results show a choice column by its label and a boolean column as Yes or No (Arabic نعم and لا), on the report screen, the print page, the CSV export and `run_report` alike (`ReportView.label_values`, `erp_framework.reporting.views.value_labels`). A choice value with no label shows as stored. Printed and exported values that change:
  - A choice field: its stored code becomes its label, e.g. a status `draft` reads "Draft", a cost kind `direct` reads "Direct", in the active language.
  - A boolean field, also through a relation (`user__is_active`) or on a group-by report: `True` and `False` read "Yes" and "No" (the screen showed `true` and `false`).
  - The `type` column of a transaction model is headed "Type" (Arabic النوع), the new `verbose_name` of `TransactionModel.type`; it was headed `type`. `makemigrations` writes one `AlterField` per concrete transaction model (no table change).
  - `ReportView.label_doc_types` is renamed `label_values`.
- Printed reports show each number as the report screen does: `erp_framework/print_report.html` formats them with the screen's formatter, django-slick-reporting's `$.slick_reporting.formatNumber`. Printed figures that change:
  - A half rounds as on screen: 164.285 prints 164.29 (was 164.28) and 1,234.565 prints 1,234.57 (was 1,234.56), in cells, group totals and the totals row. With `NUMBER_FORMAT["use_locale"]` off, both round with JavaScript's `toFixed` (164.285 reads 164.28, 1,234.565 reads 1,234.57).
  - A list report's model number fields print as the screen shows them, the stored number without trailing zeros: a quantity of 2.125 prints 2.125 (was 2.12), 10.00 prints 10 (was 10.00), an integer 1500 prints 1500 (was 1,500.00). Their totals keep the number format as on screen: quantities of 2.125 and 1 total 3.13.
  - With `use_locale` (the default), digits and separators follow the browser's locale as on screen: in an Arabic browser 1,398.85 prints ١٬٣٩٨٫٨٥. A `thousands_separator` applies only with `use_locale` off, as on screen: with `"thousands_separator": "'"` and the locale on, 1234.56 prints 1,234.56 in an English browser (was 1'234.56).
  - The CSV export is unchanged: it writes the stored numbers (1234.50).
- `ReportPrint`'s context hands the numbers to the page unformatted: `headers` items are `(verbose name, is number, number format JSON)`, number cells of `rows` hold the number as the screen receives it (`1234.5`), `totals` items are `(sum, number format JSON)`. `erp_framework.reporting.printing.format_number` is removed; `get_number_format(column)` returns a column's format.
- `ERP_FRAMEWORK_SETTINGS["site_header"]` sets the ERP admin site's header (the page header and the company line of a printed report); it was read from `site_name`. Unset, the header is `site_name` as before. A project that copied the documented block with its own `site_name` and the sample `"site_header": "ERP Framework System"` now shows that sample: set `site_header` to the header wanted, or remove it.
- Getting started names the setting `ERP_FRAMEWORK_SETTINGS` (it read `ERP_FRAMEWORK_SETTING_DEFAULT`, a name the framework does not read).
- The statistics page (`AdminViewMixin.view_view`) shows each field as the change form shows a read-only field (Django's `AdminReadonlyField`). An admin method or callable named in `fields` or `view_fields` answered 500, and an admin with `fieldsets` and no `fields` too; a foreign key showed its raw id and now shows the record as a link to its change page. Values take Django's read-only display: a choice shows its label, a boolean an icon, and 0 reads 0 (it read `-`). `get_view_fields` reads `get_fieldsets`.
- A multi-table child of a model with a unique `slug` (an `EntityModel`) no longer gets a number its parent holds: a payroll expense added after expense 1 got 1, and the save failed with `UNIQUE constraint failed` on the parent's `slug`. The child keeps its own next number while the parent's table has it free, else it gets the parent's next number (expenses 1 to 5: the first payroll expense gets 6). `erp_framework.base.helpers.serial_owner(model)` names the model where the number is unique; `get_next_serial`, `lock_serial` and the number check of `EntityAdmin.save_model` read it. A child of a model whose `slug` is not unique (a `TransactionModel`) counts its own rows as before. See the admin docs, "Document numbers".
- Prepopulated sheets: in a right-to-left page a negative number read with the minus after it (11453.30-) in the totals bar, computed cells and number inputs. Numbers now read left to right with the minus in front, and number inputs stand at the right, as in a left-to-right page.
- `TransactionAdmin` forms show Notes, and every other text box, 2 rows high as `EntityAdmin` does; it was 10. A subclass's own `formfield_overrides` applies as before.
- Two documents of one type no longer get the same number. The add page suggests the next number and `EntityAdmin.save_model` checks it again at save: a number left as suggested that another save took meanwhile gets the next free one, named in a message ("Number 1965 was already taken: this Sale got number 1966."). Save as new does the same with the copied number. A number typed by hand is kept as typed. On PostgreSQL the numbering of a document type is locked until the save commits (`erp_framework.base.helpers.lock_serial`), and `TransactionModel.save` numbers a blank `slug` under the same lock: two saves at the same moment get two numbers. API and MCP adds no longer default `slug` to the suggested number; a document created without one is numbered at save. The grid autosave response carries the document's `slug` and the add page shows it.
- A report served at a project URL outside the admin sites (`path("balances/", ClientBalances.as_view())`) answers 200 when Django's default admin is mounted too: `ReportView.setup` sets `request.current_app` to the report's `admin_site_name` and its breadcrumb and menu link to that site. It raised `NoReverseMatch` for `reports`.
- A report URL of no registered report answers 404; it raised `NotRegistered` and answered 500, and the debug page listed every report code.
- `report_registry.unregister(report_class, erp_admin_sites_names=None)` removes the report from the given admin sites (default: every site); it raised `AttributeError` on `report_class.namespace`.
- The sidebar shows the "Reports" heading only to a user with a report (jazzy-tabler and jazzmin integrations).
- The menu group of the report on screen is marked active; the templates compared the report's model with its options and never matched.
- Prepopulated sheets: a Save or autosave from a page loaded earlier no longer reverts rows changed elsewhere since (another tab, a server-side update such as a re-pricing). Each editable cell renders its original value (`show_hidden_initial`); a saved row takes only the cells changed on the page, and a cell changed both on the page and in the database is refused with "Changed by someone else after this page was loaded. Open the document again to see the saved value." After an autosave the saved values become the cells' originals and show in cells left as drawn. A full Save locks the document row, as autosave does.
- `GridAutosaveAdminMixin`: two first-row autosaves creating the same document no longer end in `IntegrityError`; the create runs in a savepoint and the loser continues on the saved document (`header_lookup_fields`).
- Prepopulated sheets: the page sends one native Save until it is shown again (a double Enter or double click no longer posts twice), and Enter in a header input moves to the next header input, and from the last one to the first cell of the sheet (`enter_as_tab`).
- Dynamic reports accept `Count` on `id` for a multi-table inheritance child: every concrete primary key field, the parent's included, counts as shown by the admin.
- `run_report`'s empty-result help names an open-ended date window by slick's label ("now: From 2001-01-01", "now: As of 2001-01-31"); it read "now 2001-01-01 to " with `end_date` null and gave no widen line with `start_date` null.
- A tool call looks its tool up by name without building the per-user catalogs of the `run_report` and `run_dynamic_report` descriptions (`ReportToolsMixin.get_tool`).
- Report pages, the reversion recover list and the reversion object history fill the `content_title` block: themes that render the page heading only from that block (django-jazzy-tabler) now show the report or page title.
- Tutorial part 1 failed at its first import ([#46](https://github.com/RamezIssac/django-erp-framework/issues/46)): it now registers on `erp_admin_site` from `erp_framework.sites` and declares `doc_type_effects`. Its code is the `tests/tutorial_tests` app, which the suite runs.
- Documentation: the admin themes page (`topics/theming`) and the JSON API page are in the table of contents.
- Print pages rendered by `HTMLPrintingClass` name the print and the site in the browser tab and in the file name Chrome proposes for "Save as PDF": `get_response` passes `title` (the response's `report_title`, else the report's title) and `site_title` (the ERP admin site's). The tab read ` | Django ERP Framework`. A caller's `extra_context` still overrides both.
- An entity's add, change and view-only pages carry `title` ("Add client", "Change client", "View client"), as Django's own change form does: the tab read ` | <site name>` and django-jazzy-tabler's page heading was empty. `name` keeps the same text.
- Documentation: `site_name` in the settings page, with where it shows and how the themes' own `site_title` falls back to an admin site.

### Removed
- `ReportRegistry.unregister_namespace()` and the `w_other_namespaces` argument of `unregister()`: both read registry shapes that no longer exist and raised.
- The unused top-level `requirements.txt`. It listed `pytz`, `simplejson`, `dateutils` and `django-compressor`, dropped in 1.7.0.
- `erp_framework.doc_types.DocType`, `DocTypeRegistry` and `doc_type_registry`. Nothing read the registry, and registering a `DocType` raised. Effects are declared with `doc_type_effects` on the transaction class.
### Security
- Saving a change form now needs the change permission, as in Django; before, a signed-in staff user with view permission alone could change values on an admin page whose own `get_form` returns a plain form.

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