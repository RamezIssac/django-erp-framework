"""
Registered reports and ad-hoc dynamic reports as read-only MCP tools.

Mix :class:`ReportToolsMixin` into a django-admin-api-mcp ``AdminMcpSite`` (``ERPMcpSite`` already
does)::

    class MyMcpSite(ReportToolsMixin, AdminMcpSite):
        report_max_rows = 100

The tools are ``list_reports``, ``describe_report``, ``run_report``, ``list_dynamic_report_models``
and ``run_dynamic_report``; docs/source/topics/api.rst ("Reports over MCP", "Row policy and help lines")
describes them, the catalog in ``run_report``'s description and the ``help`` lines of a result. This module
requires django-admin-api-mcp and django-slick-reporting; erp_framework itself does not.
"""

import collections
import copy
import datetime
import difflib
import json
import re
import statistics

from django import forms
from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.exceptions import (
    NON_FIELD_ERRORS,
    FieldDoesNotExist,
    ImproperlyConfigured,
    PermissionDenied,
    ValidationError,
)
from django.utils.translation import gettext

from admin_api_mcp import scopes
from admin_api_mcp.changelist import get_columns
from admin_api_mcp.detail import detail_fields
from admin_api_mcp.custom_views import InvalidParams
from admin_api_mcp.errors import NotFound, PermissionDeniedError
from admin_api_mcp.jsonschema import form_object_schema
from admin_api_mcp.mcp.resolve import is_excluded
from admin_api_mcp.mcp.sites import DEFAULT_INSTRUCTIONS
from admin_api_mcp.mcp.handlers import READ as READ_ONLY
from admin_api_mcp.mcp.tools import ToolSpec, obj
from slick_reporting.dynamic_report import (
    DYNAMIC_REPORT_SPEC_SCHEMA,
    FILTER_LOOKUPS,
    MAX_COMPUTED_COLUMNS,
    MAX_CROSSTAB_IDS,
    MAX_TIME_SERIES_PERIODS,
    REPORTABLE_METHODS,
    TIME_SERIES_DELTAS,
    describe_dynamic_report_models,
    run_dynamic_report,
)
from slick_reporting.fields import ComputationField, FirstBalanceField
from slick_reporting.generator import ReportGenerator
from slick_reporting.helpers import compact_response, get_field_from_query_text, public_column_name
from slick_reporting.registry import field_registry
from slick_reporting.views import SlickReportingListViewMixin

from erp_framework.base import app_settings
from erp_framework.reporting.registry import report_registry

REPORT_TOOL_NAMES = frozenset(
    {"list_reports", "describe_report", "run_report", "list_dynamic_report_models", "run_dynamic_report"}
)

REPORTS_ITEM = "\n7. Reports: "
REPORT_INSTRUCTIONS = REPORTS_ITEM + """\
run_report's description lists the reports you may run (else call list_reports). Run one \
with run_report, passing resolve_entities IDs as lists: {'client_id': [5]}; when none fits, \
run_dynamic_report. For a top N or 'which X' question, run a report grouped by X with order_by ('-key' \
for highest first) and a small max_rows, not detail rows to rank yourself. Name reports by title, columns by label.
Note: run the report for a kind of record ('sales by client'), not resolve_entities or describe_model, \
because it groups by it.
Note: answer totals and balances with a report, not summed list_objects rows, because hand sums hide \
what the report leaves out."""

# Catalog detail levels, richest first: run_report's description uses the first that fits. {dates} is DEFAULT_DATES
# with the dates most reports share. A '[code prefix]' line heads a group with the params all its reports take.
CATALOG_INTRO = "Reports you may run, grouped under '[code prefix]shared params' (code = prefix + name; "
BALANCE_MARK = "balance = includes all before start_date"
ORDER_KEYS = "^order_by keys, none without ^"
CATALOG_HEADERS = {
    "questions": f"{CATALOG_INTRO}name|question|shape|own params|^order_by key=label, none without ^|"
    f"{BALANCE_MARK}).{{dates}}",
    "short": f"{CATALOG_INTRO}name|question|shape|own params|{ORDER_KEYS}|{BALANCE_MARK}).{{dates}}",
    "brief": f"{CATALOG_INTRO}name|question|shape|own params|{BALANCE_MARK}; list_reports has the order_by keys)."
    "{dates}",
    "params": f"{CATALOG_INTRO}name|shape|own params|{ORDER_KEYS}|{BALANCE_MARK}; list_reports has the questions)."
    "{dates}",
    "codes": "Reports you may run, grouped under '[code prefix]' (code = prefix + name; "
    f"name|{BALANCE_MARK}; list_reports has questions, params and order_by keys):",
}
DEFAULT_DATES = " Without dates a report covers {dates}; any other window works."

RUN_REPORT_DESCRIPTION = (
    "Run a report listed below (or by list_reports) directly; describe_report only adds columns. 'params' "
    "takes the listed params as lists of IDs (omitted: every record) plus start_date and end_date as "
    "YYYY-MM-DD; 'order_by' takes one listed key, '-key' for highest first (omitted: the report's "
    "own order). A top N or 'which X' is the report by X with order_by and max_rows N. Returns 'columns', "
    "positional 'rows', 'totals' over all rows even when 'truncated', row_count, date_window and, when rows "
    "are cut or none match, 'help'."
)

SPEC_SCHEMA = {k: v for k, v in DYNAMIC_REPORT_SPEC_SCHEMA.items() if k != "$schema"}
SPEC_GUIDE = (
    "kind 'aggregate' (default) computes columns per group_by value, 'list' returns matching rows. columns are "
    f"field paths or {{method, field, name}} aggregations, method one of {', '.join(sorted(REPORTABLE_METHODS))} "
    "(Count on the primary key, e.g. 'id', counts rows); optional: date_field with start_date/end_date, "
    f"time_series_pattern ({', '.join(sorted(TIME_SERIES_DELTAS))}) with time_series_columns, "
    "crosstab_field with crosstab_columns (both lists of {method, field, name}), "
    "filters {'<field path>__<lookup>': value}."
)
# spec_example() appends an example over a kind of record the user may read.
RUN_DYNAMIC_REPORT_DESCRIPTION = (
    "Run an ad-hoc report spec when no registered report fits. Returns the same shape as run_report; with "
    "group_by, each row starts with its group's label. order_by takes a column name, '-name' for highest "
    "first. A top N or 'which X' is an aggregate by X with order_by and max_rows N, not a list. "
    f"Spec: {SPEC_GUIDE}"
)
# Dynamic catalog detail levels, richest first: run_dynamic_report's description uses the first that fits.
FIELD_MARKS = "# number, @ date, > relation to the kind after it or of its name"
DYNAMIC_CATALOG_HEADERS = {
    "fields": f"Kinds of record you may report on (report_model (name): fields|description; {FIELD_MARKS}):",
    "reportable": "Kinds of record you may report on (report_model (name): number, date, relation fields"
    f"|description; {FIELD_MARKS}):",
    "fields_only": f"Kinds of record you may report on (report_model (name): fields; {FIELD_MARKS}; "
    "list_dynamic_report_models has their descriptions):",
    "models": "Kinds of record you may report on (report_model (name)|description; list_dynamic_report_models "
    "has their fields):",
    "names": "Kinds of record you may report on (list_dynamic_report_models has their fields and descriptions):",
}

# The first word of a report name with its separator, e.g. "client-" of "client-net-sales".
NAME_WORD = re.compile(r"[^-_]+[-_](?=.)")

# list_reports fields: the defaults route a question to a run, the others come with 'fields'.
DEFAULT_ENTRY_FIELDS = ("report", "question", "params", "order_by")
CATALOG_ENTRY_FIELDS = ("report", "description", "question", "shape", "params", "order_by", "balance", "dates")

REPORT_ARG = {
    "type": "string",
    "description": "Report code: its group's prefix + its name in run_report's description, or as list_reports "
    "gives it (e.g. 'client.balances'). "
    "Tell the user the report's title, not its code.",
}


class ReportToolsMixin:
    """Adds the report tools to an ``AdminMcpSite`` subclass.

    A report is listed and runnable when ``is_report_exposed`` allows it (default: its base model's
    admin is exposed through MCP), ``report_access_function(request, "view", report)`` passes, and the
    token scopes allow ``view`` on the report's base model.
    """

    report_max_rows = 50
    report_max_rows_cap = 1000
    report_summary_rows = 10
    report_catalog_max = 40
    # Claude Code keeps 4,096 characters of a tool description (16,384 once loaded through tool search).
    report_tool_description_max_chars = 4096
    # The currency of money amounts, e.g. "EUR": report results name it under 'currency'.
    report_currency = None
    instructions = DEFAULT_INSTRUCTIONS + REPORT_INSTRUCTIONS

    # --- policy hooks (override in a subclass) -------------------------------------------------
    def is_report_exposed(self, report_class) -> bool:
        """Default: the report's base model is exposed (a report without a base model is kept)."""
        base_model = getattr(report_class, "base_model", None)  # pragma: no mutate
        return base_model is None or self.is_model_exposed(base_model)

    def is_model_exposed(self, model) -> bool:
        """The model is registered on the admin site and its admin is exposed."""
        model_admin = self.api_site.admin_site._registry.get(model)
        return model_admin is not None and self.is_exposed(model_admin)

    def get_report_description(self, report_class, request) -> str:
        """The report's ``report_description``, else its class docstring, else its title."""
        description = report_class.report_description or (report_class.__doc__ or "").strip()
        return str(description or report_class.get_report_title())

    def get_report_question(self, report_class, request) -> str:
        """The short catalog question (5 to 8 words): ``report_question``, else the title."""
        return str(getattr(report_class, "report_question", "") or report_class.get_report_title())  # pragma: no mutate

    def has_report_permission(self, request, report_class) -> bool:
        """Whether the user may run the report: ``report_access_function`` and the token's view scope."""
        if not app_settings.report_access_function(request, "view", report_class):
            return False
        model = getattr(report_class, "base_model", None) or report_class.get_report_model()
        return scopes.request_allows(request, model._meta, "view")

    def get_dynamic_report_models(self, request) -> dict:
        """``{model: model_admin}`` a dynamic report may read: the MCP-exposed models the user may view,
        except ``excluded_models`` and the user model (its rows hold password hashes)."""
        user_model = get_user_model()
        return {
            model: model_admin
            for model, model_admin in self.api_site.exposed_admins()
            if model is not user_model
            and not is_excluded(self, model)
            and self.is_exposed(model_admin)
            and model_admin.has_view_or_change_permission(request)
        }

    def get_report_catalog(self, request, room: int) -> str:
        """The reports ``request``'s user may run, at the richest ``CATALOG_HEADERS`` level that fits in
        ``room`` characters; empty without a user, above ``report_catalog_max`` or when none fits."""
        if not getattr(getattr(request, "user", None), "is_authenticated", False):  # pragma: no mutate
            return ""
        with self.translation_override(request):
            reports = self.get_reports(request)
            if not reports or len(reports) > self.report_catalog_max:
                return ""
            entries = [report_entry(self, request, report_class, CATALOG_ENTRY_FIELDS) for report_class in reports]
        dates = statistics.mode(entry["dates"] for entry in entries)
        for entry in entries:
            entry["dates"] = None if entry["dates"] == dates else entry["dates"]
        window = "" if dates == "all" else DEFAULT_DATES.format(dates=dates)
        headers = {detail: header.format(dates=window) for detail, header in CATALOG_HEADERS.items()}
        return fit_catalog(headers, lambda detail: catalog_lines(entries, detail), room)

    def get_dynamic_report_description(self, request) -> str:
        """run_dynamic_report's description for ``request``'s user: the spec grammar, an example over a kind of
        record they may read and those kinds at the richest ``DYNAMIC_CATALOG_HEADERS`` level that fits."""
        models = []
        if getattr(getattr(request, "user", None), "is_authenticated", False):  # pragma: no mutate
            with self.translation_override(request):
                models = list_dynamic_report_models(self, request, {})["models"]  # pragma: no mutate
        example = spec_example(models)
        description = RUN_DYNAMIC_REPORT_DESCRIPTION
        if example:
            description += f" Example: {json.dumps(example, separators=(',', ':'))}"
        room = self.report_tool_description_max_chars - len(description) - 2
        catalog = fit_catalog(DYNAMIC_CATALOG_HEADERS, lambda detail: dynamic_catalog_lines(models, detail), room)
        if not (models and catalog):
            return f"{description} list_dynamic_report_models gives the kinds of record."
        return f"{description}\n\n{catalog}"

    def get_instructions(self, request) -> str:
        """The instructions with the reports item numbered after the items ahead of it: a site may send
        fewer than the six of ``DEFAULT_INSTRUCTIONS`` (a read-only one drops the write items)."""
        head, item, tail = super().get_instructions(request).partition(REPORTS_ITEM)
        number = len(re.findall(r"^\d+\. ", head, re.MULTILINE)) + 1
        return f"{head}\n{number}. Reports: {tail}" if item else head

    # --- registry ------------------------------------------------------------------------------
    def get_reports(self, request, code=None) -> list:
        """The exposed reports the user may run, narrowed to ``code`` when given."""
        reports = report_registry.get_all_reports(admin_site=self.api_site.admin_site.name)
        if code is not None:
            reports = [r for r in reports if r.get_report_code() == code]
        return [r for r in reports if self.is_report_exposed(r) and self.has_report_permission(request, r)]

    def get_report(self, request, code: str):
        """The report with ``code`` the user may run; raises ``NotFound`` otherwise."""
        reports = self.get_reports(request, code)
        if reports:
            return reports[0]
        codes = [report_class.get_report_code() for report_class in self.get_reports(request)]
        prefixes = code_prefixes(codes)
        named = [found for found in codes if code in (found.rpartition(".")[2], found[len(prefixes[found]):])]
        if len(named) == 1:
            return self.get_reports(request, named[0])[0]
        closest = difflib.get_close_matches(code, codes)
        if named:
            help_line = gettext("Reports of that name: %(codes)s; pass one with its prefix.") % {
                "codes": ", ".join(named)
            }
        elif closest:
            help_line = gettext("Closest report: run_report(report='%(code)s').") % {"code": closest[0]}
        else:
            help_line = gettext("Call list_reports for the codes you may run.")
        raise NotFound(f"Unknown report {code!r}; call list_reports for the available codes.", help=[help_line])

    # --- tools ---------------------------------------------------------------------------------
    def get_tools(self, request=None) -> list:
        """The admin tools plus the report tools."""
        return super().get_tools(request) + self.get_report_tools(request)

    def get_tool(self, name: str, request=None):
        """Look a tool up by name without building the per-user catalogs of the report tool descriptions."""
        tools = self.get_report_tools() if name in REPORT_TOOL_NAMES else super().get_tools(request)
        return next((tool for tool in tools if tool.name == name), None)

    def get_view_tools(self, request=None, *, reserved=()) -> list:
        """The custom view tools, with the report tool names reserved."""
        return super().get_view_tools(request, reserved={*reserved, *REPORT_TOOL_NAMES})

    def get_report_tools(self, request=None) -> list:
        """The ``ToolSpec`` of each report tool."""
        room = self.report_tool_description_max_chars - len(RUN_REPORT_DESCRIPTION) - 2
        catalog = self.get_report_catalog(request, room)
        max_rows = {
            "type": "integer",
            "minimum": 1,
            "maximum": self.report_max_rows_cap,
            "default": self.report_max_rows,
            "description": "Rows to return. 'totals' and 'row_count' always cover every row.",
        }
        return [
            ToolSpec(
                name="list_reports",
                title="List reports",
                description="The reports you may run, when run_report's description lists none: code "
                "('report'), 'question', 'params' (each parameter that picks records, with the kind of record "
                "its IDs come from) and 'order_by' (the keys run_report sorts by, with labels). 'fields' adds "
                "more; 'balance' means balance columns include everything before start_date.",
                input_schema=obj(
                    {
                        "fields": {
                            "type": "array",
                            "items": {"enum": [name for name in ENTRY_FIELDS if name not in DEFAULT_ENTRY_FIELDS]},
                        }
                    }
                ),
                handler=list_reports,
                annotations=READ_ONLY,
            ),
            ToolSpec(
                name="describe_report",
                title="Describe a report",
                description="A report's columns and its parameters as JSON Schema ('params_schema'), plus the "
                "group by, time series pattern and crosstab field its run_report line shows as shape.",
                input_schema=obj({"report": REPORT_ARG}, required=["report"]),
                handler=describe_report,
                annotations=READ_ONLY,
            ),
            ToolSpec(
                name="run_report",
                title="Run a report",
                description=f"{RUN_REPORT_DESCRIPTION}\n\n{catalog}" if catalog else RUN_REPORT_DESCRIPTION,
                input_schema=obj(
                    {
                        "report": REPORT_ARG,
                        "params": {
                            "type": "object",
                            "description": "Report parameters, e.g. {'client_id': [5], 'start_date': '2026-01-01'}.",
                        },
                        "order_by": {
                            "type": "string",
                            "description": "A key of the report's order_by (list_reports, or '^' in its catalog line); "
                            "prefix '-' for highest first.",
                        },
                        "max_rows": max_rows,
                    },
                    required=["report"],
                ),
                handler=run_report,
                annotations=READ_ONLY,
            ),
            ToolSpec(
                name="list_dynamic_report_models",
                title="List models for dynamic reports",
                description="The kinds of record a run_dynamic_report spec may read, with their fields: name, "
                "verbose_name, type, whether it is numeric, a date or a relation, and the related kind of record; "
                "plus the spec grammar ('spec_schema', 'spec_guide', 'spec_example'). Name each kind of record "
                "and field by its verbose_name.",
                input_schema=obj({}),
                handler=list_dynamic_report_models,
                annotations=READ_ONLY,
            ),
            ToolSpec(
                name="run_dynamic_report",
                title="Create and run a report",
                description=self.get_dynamic_report_description(request),
                input_schema=obj(
                    {
                        "spec": {"type": "object", "description": "The report spec ('spec_schema')."},
                        "order_by": {
                            "type": "string",
                            "description": "A column name of the result, e.g. '-sales' for highest first.",
                        },
                        "max_rows": max_rows,
                    },
                    required=["spec"],
                ),
                handler=dynamic_report,
                annotations=READ_ONLY,
            ),
        ]


def report_kind(report_class) -> str:
    """The report's kind: ``list``, ``crosstab``, ``series`` or ``group``."""
    if issubclass(report_class, SlickReportingListViewMixin):
        return "list"
    if report_class.crosstab_field:
        return "crosstab"
    if report_class.time_series_pattern or report_class.time_series_selector:
        return "series"
    return "group"


def model_label(model) -> str | None:
    """The model's ``app_label.model_name``, or None."""
    return model._meta.label_lower if model is not None else None


def model_name(model) -> str | None:
    """The model's verbose name, or None."""
    return str(model._meta.verbose_name) if model is not None else None


def column_name(column) -> str:
    """The name of a report column given as a string, a tuple or a field class."""
    if isinstance(column, (list, tuple)):
        column = column[0]
    return column if isinstance(column, str) else getattr(column, "name", None) or column.__name__


def computation_classes(column):
    """The computation field classes ``column`` names, with every class they require."""
    if isinstance(column, (list, tuple)):
        column = column[0]
    if isinstance(column, str):
        if column not in field_registry.get_all_report_fields_names():
            return
        column = field_registry.get_field_by_name(column)
    if not (isinstance(column, type) and issubclass(column, ComputationField)):
        return
    pending, seen = [column], set()
    while pending:
        klass = pending.pop()
        if klass not in seen:
            seen.add(klass)
            yield klass
            pending.extend(klass._get_required_classes())


def all_columns(report_class) -> list:
    """The report's columns, time series columns and crosstab columns."""
    return [
        *(report_class.columns or []),
        *(report_class.time_series_columns or []),
        *(report_class.crosstab_columns or []),
    ]


def balance_columns(report_class) -> list:
    """The report's columns that count everything before start_date: a first balance or one built on it."""
    return [
        column
        for column in all_columns(report_class)
        if any(issubclass(klass, FirstBalanceField) for klass in computation_classes(column))
    ]


def record_params(site, view) -> dict:
    """``{param: related model label}`` of the form fields that pick records resolve_entities can find:
    an MCP-exposed model outside ``excluded_models``."""
    return {
        name: model_label(field.queryset.model)
        for name, field in view.get_form_class().base_fields.items()
        if isinstance(field, forms.ModelChoiceField)
        and site.is_model_exposed(field.queryset.model)
        and not is_excluded(site, field.queryset.model)
    }


def params_schema(site, view) -> dict:
    """The report form's JSON Schema plus the report's ``extra_params``."""
    schema = form_object_schema(view.get_form_class(), required=True)
    shown = record_params(site, view)
    schema["properties"] = {
        name: prop
        for name, prop in schema["properties"].items()
        if "x-related-model" not in prop or name in shown
    }
    schema["required"] = [name for name in schema.get("required", []) if name in schema["properties"]]
    schema["properties"].update(view.extra_params or {})
    return schema


def report_view(request, report_class):
    """A report view instance set up for ``request``."""
    view = report_class()
    view.setup(request)
    return view


def report_shape(report_class) -> str:
    """The catalog's shape of the report's rows: 'list', else 'by <last field of group_by>' in words
    ('by service category'), 'x <crosstab_field>' and the time series pattern."""
    kind = report_kind(report_class)
    parts = [
        f"by {report_class.group_by.rpartition('__')[2].replace('_', ' ')}" if report_class.group_by else "",
        f"x {report_class.crosstab_field}" if report_class.crosstab_field else "",
        str(report_class.time_series_pattern or ("series" if kind == "series" else "")),
    ]
    return " ".join(part for part in parts if part) or kind


def default_dates(request, report_class) -> str:
    """The start_date and end_date a run takes when params omit them, e.g. '2026-01-01 to today'."""
    if not (report_class.date_field or (report_class.start_date_field_name and report_class.end_date_field_name)):
        return "all"
    view = report_view(request, report_class)
    initial, fields = view.get_initial(), view.get_form_class().base_fields
    bounds = []
    for name in ("start_date", "end_date"):
        value = initial.get(name, fields[name].initial) if name in fields else None
        value = value() if callable(value) else value
        value = value.date() if isinstance(value, datetime.datetime) else value
        bounds.append("today" if value == datetime.date.today() else str(value or "any"))
    return " to ".join(bounds)


def report_entry(site, request, report_class, fields) -> dict:
    """What ``list_reports`` and the run_report catalog say about a report: ``fields`` of ``ENTRY_FIELDS``."""
    return {name: ENTRY_FIELDS[name](site, request, report_class) for name in ENTRY_FIELDS if name in fields}


def parse_columns(report_class, columns) -> list | None:
    """slick's parsed ``columns`` of the report (name, verbose_name, source), or None when they do not parse."""
    try:
        parsed = ReportGenerator.check_columns(
            report_class,
            list(columns),
            report_class.group_by,
            report_class.get_report_model(),
            container_class=report_class,  # pragma: no mutate
            group_by_custom_querysets=report_class.group_by_custom_querysets,
        )
    except (FieldDoesNotExist, ImproperlyConfigured):
        return None
    return [column for column in parsed if column["name"] != "__index__"]


def column_labels(report_class, columns=None) -> list:
    """The labels of ``columns``, by default the report's columns, time series columns and crosstab columns."""
    columns = all_columns(report_class) if columns is None else columns
    parsed = parse_columns(report_class, columns)
    if parsed is None:
        return [column_name(column) for column in columns]
    return [str(column["verbose_name"]) for column in parsed]


def order_columns(report_class) -> dict:
    """``{key: label}`` of the computed columns slick can sort a grouped report's rows by (not list reports), keyed
    by their names in results ('__balance__')."""
    if report_kind(report_class) == "list":
        return {}
    parsed = parse_columns(report_class, report_class.columns or []) or []
    return {
        column["name"]: str(column["verbose_name"])
        for column in parsed
        if column["source"] == "magic_field"
    }


ENTRY_FIELDS = {
    "report": lambda site, request, report_class: report_class.get_report_code(),
    "title": lambda site, request, report_class: str(report_class.get_report_title()),
    "description": lambda site, request, report_class: site.get_report_description(report_class, request),
    "question": lambda site, request, report_class: site.get_report_question(report_class, request),
    "base_model": lambda site, request, report_class: model_label(report_class.base_model),
    "base_model_name": lambda site, request, report_class: model_name(report_class.base_model),
    "kind": lambda site, request, report_class: report_kind(report_class),
    "shape": lambda site, request, report_class: report_shape(report_class),
    "dates": lambda site, request, report_class: default_dates(request, report_class),
    "date_filter": lambda site, request, report_class: bool(report_class.date_field),
    "params": lambda site, request, report_class: record_params(site, report_view(request, report_class)),
    "balance": lambda site, request, report_class: bool(balance_columns(report_class)),
    "columns": lambda site, request, report_class: column_labels(report_class),
    "order_by": lambda site, request, report_class: order_columns(report_class),
}


def catalog_line(entry, detail="questions") -> str:
    """The report's catalog line at ``detail``, one of ``CATALOG_HEADERS``: enough for a plain run. Its
    ``dates`` are None when the header names them."""
    balance = ["balance"] if entry["balance"] else []
    if detail == "codes":
        return "|".join([entry["report"], *balance])
    parts = [entry["report"]]
    if detail in ("questions", "short", "brief"):
        text = entry["description"] if detail == "questions" else entry["question"].rstrip("?")
        parts.append(" ".join(text.split()))
    parts.append(entry["shape"])
    if entry["params"]:
        parts.append(",".join(entry["params"]))
    if entry["order_by"] and detail != "brief":
        keys = entry["order_by"].items() if detail == "questions" else ((key, None) for key in entry["order_by"])
        parts.append("^" + ",".join(key if label is None else f"{key}={label}" for key, label in keys))
    parts += balance
    if entry["dates"]:
        parts.append(f"dates {entry['dates']}")
    return "|".join(parts)


def code_prefixes(codes) -> dict:
    """``{code: prefix}`` the catalog prints once per group: the namespace with its dot, plus the first word of
    the name ('client-') when another name of the namespace starts with it."""
    heads = {}
    for code in codes:
        namespace, dot, name = code.rpartition(".")
        word = NAME_WORD.match(name)
        heads[code] = (namespace + dot, word.group() if word else "")
    shared = collections.Counter(heads.values())
    return {code: namespace + word * (shared[namespace, word] > 1) for code, (namespace, word) in heads.items()}


def catalog_lines(entries, detail) -> list:
    """The catalog at ``detail``: each group under a '[code prefix]' line carrying the params all its reports
    take, then its reports by the rest of their code with their own params; codes without a prefix come first."""
    prefixes = code_prefixes([entry["report"] for entry in entries])
    groups = {}
    for entry in entries:
        groups.setdefault(prefixes[entry["report"]], []).append(entry)
    lines = []
    for prefix, group in sorted(groups.items(), key=lambda item: bool(item[0])):
        shared = [
            name
            for name in group[0]["params"]
            if prefix and detail != "codes" and all(name in entry["params"] for entry in group)
        ]
        lines += [f"[{prefix}]{','.join(shared)}"] if prefix else []
        for entry in group:
            own = [name for name in entry["params"] if name not in shared]
            lines.append(catalog_line({**entry, "report": entry["report"][len(prefix):], "params": own}, detail))
    return lines


def catalog_fields(entry, detail) -> list:
    """The fields of a kind of record as the dynamic catalog prints them at ``detail``: 'value#', 'date@',
    'client>' for a relation to the kind of its name, 'category>app.kind' for one to another kind."""
    fields = []
    for field in entry["fields"] if detail in ("fields", "reportable", "fields_only") else ():
        mark = "#" if field["is_numeric"] else "@" if field["is_date"] else ">" * field["is_relation"]
        related = field.get("related_model", "") if mark == ">" else ""
        if mark or detail != "reportable":
            fields.append(field["name"] + mark + related * (not related.endswith(f".{field['name']}")))
    return fields


def dynamic_catalog_line(entry, detail, every=()) -> str:
    """A kind of record's line in run_dynamic_report's description at ``detail``, one of ``DYNAMIC_CATALOG_HEADERS``,
    without the fields in ``every``; the name only when it is not the model's own name in words."""
    line = entry["identifier"]
    if entry["verbose_name"].replace(" ", "").lower() != line.rpartition(".")[2]:  # pragma: no mutate
        line += f" ({entry['verbose_name']})"
    names = [field for field in catalog_fields(entry, detail) if field not in every]
    line = f"{line}: {','.join(names)}" if names else line
    description = entry.get("description") if detail in ("fields", "reportable", "models") else None
    return f"{line}|{' '.join(description.split())}" if description else line


def dynamic_catalog_lines(models, detail) -> list:
    """The dynamic catalog at ``detail``: an 'every kind:' line with the fields all of ``models`` have, then a
    line per kind with its other fields."""
    fields = [catalog_fields(entry, detail) for entry in models]
    every = [field for field in fields[0] if all(field in other for other in fields)] if len(models) > 1 else []
    head = [f"every kind: {','.join(every)}"] if every else []
    return head + [dynamic_catalog_line(entry, detail, every) for entry in models]


def spec_example(models) -> dict | None:
    """An example spec over the first of ``models`` (list_dynamic_report_models entries) with a number field, a
    date field and a relation to another of them; None without one."""
    readable = {entry["identifier"] for entry in models}
    for entry in models:
        fields = [field for field in entry["fields"] if "AutoField" not in field["type"]]
        number = next((f["name"] for f in fields if f["is_numeric"] and not f["is_relation"]), None)
        date = next((f["name"] for f in fields if f["is_date"]), None)
        relation = next((f["name"] for f in fields if f.get("related_model") in readable), None)
        if number and date and relation:
            total = {"method": "Sum", "field": number, "name": "total"}
            year = datetime.date.today().year
            return {
                "report_model": entry["identifier"],
                "group_by": relation,
                "columns": [total],
                "date_field": date,
                "start_date": f"{year}-01-01",
                "end_date": f"{year}-03-31",
                "time_series_pattern": "monthly",
                "time_series_columns": [total],
            }
    return None


def fit_catalog(headers, lines, room) -> str:
    """The first of ``headers`` (richest first) whose catalog of ``lines(detail)`` fits in ``room``, else ""."""
    for detail, header in headers.items():
        catalog = "\n".join([header, *lines(detail)])
        if len(catalog) <= room:
            return catalog
    return ""


def _max_rows(site, args) -> int:
    value = args.get("max_rows", site.report_max_rows)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise InvalidParams("'max_rows' must be a positive integer.")
    return min(value, site.report_max_rows_cap)


def _report_code(args) -> str:
    code = args.get("report")
    if not isinstance(code, str) or not code:
        raise InvalidParams("'report' is required.")
    return code


def _validation_error(exc: ValidationError, detail: str) -> InvalidParams:
    if not hasattr(exc, "error_dict"):
        return InvalidParams(detail, non_field_errors=list(exc.messages))
    fields = {
        name: [{"message": message, "code": error.code} for error in errors for message in error.messages]
        for name, errors in exc.error_dict.items()
    }
    non_field = [e["message"] for e in fields.pop(NON_FIELD_ERRORS, [])]
    extra = {"fields": fields} if fields else {}
    if non_field:
        extra["non_field_errors"] = non_field
    return InvalidParams(detail, **extra)


# --- handlers: handler(mcp_site, request, arguments) -> dict --------------------------------------
def list_reports(site, request, args) -> dict:
    """Handler of ``list_reports``: the reports the user may run."""
    extra = args.get("fields") or []
    unknown = [name for name in extra if name not in ENTRY_FIELDS] if isinstance(extra, list) else [extra]
    if unknown:
        known = ", ".join(name for name in ENTRY_FIELDS if name not in DEFAULT_ENTRY_FIELDS)
        raise InvalidParams(f"Unknown fields {unknown!r}.", help=[f"'fields' takes any of: {known}."])
    fields = {*DEFAULT_ENTRY_FIELDS, *extra}
    return {
        "reports": [report_entry(site, request, report_class, fields) for report_class in site.get_reports(request)]
    }


def describe_report(site, request, args) -> dict:
    """Handler of ``describe_report``: a report's parameters, columns and grouping."""
    report_class = site.get_report(request, _report_code(args))
    view = report_view(request, report_class)
    return {
        "report": report_class.get_report_code(),
        "title": str(report_class.get_report_title()),
        "description": site.get_report_description(report_class, request),
        "base_model": model_label(report_class.base_model),
        "base_model_name": model_name(report_class.base_model),
        "report_model": model_label(report_class.get_report_model()),
        "report_model_name": model_name(report_class.get_report_model()),
        "kind": report_kind(report_class),
        "group_by": report_class.group_by or None,
        "date_field": report_class.date_field or None,
        "time_series_pattern": report_class.time_series_pattern or None,
        "crosstab_field": report_class.crosstab_field or None,
        "columns": [column_name(c) for c in report_class.columns or []],
        "params_schema": params_schema(site, view),
    }


def check_related_params(site, request, report_class, params) -> dict:
    """``{param: labels}`` of the records the foreign-key params pick; raises ``InvalidParams`` when one names a
    row its model admin hides from the user."""
    errors, labels = {}, {}
    for name, field in report_view(request, report_class).get_form_class().base_fields.items():
        if name not in params or not isinstance(field, forms.ModelChoiceField):
            continue
        opts = field.queryset.model._meta
        model_admin = site.api_site.get_model_admin(opts.app_label, opts.model_name)
        if model_admin is None:
            continue
        visible_field = copy.deepcopy(field)
        visible_field.queryset = model_admin.get_queryset(request)
        try:
            picked = visible_field.clean(params[name])
        except ValidationError as exc:
            errors[name] = exc.error_list
            continue
        records = picked if isinstance(field, forms.ModelMultipleChoiceField) else filter(None, [picked])
        if names := [str(record) for record in records]:
            labels[name] = names
    if errors:
        raise _validation_error(ValidationError(errors), "Invalid report parameters.")
    return labels


def fixed_call(code, **args) -> str:
    """A run_report call to retry with, for an error's ``help``."""
    return "run_report(" + ", ".join(f"{name}={value!r}" for name, value in {"report": code, **args}.items()) + ")"


def record_name(param) -> str:
    """The kind of record a param name stands for: 'client' for 'client_id', 'clients' and 'client_ids'."""
    return param.lower().removesuffix("s").removesuffix("_id").removesuffix("s")


def is_ids(value) -> bool:
    """Whether ``value`` is an ID or a list of IDs (whole numbers, also as text)."""
    values = value if isinstance(value, list) else [value]
    return bool(values) and all(not isinstance(v, bool) and str(v).isdigit() for v in values)


ID_LIST = ["<id from resolve_entities>"]


def renamed_param(name, value, known, record) -> dict | None:
    """``{param: value}`` under the closest of the ``known`` params, None without one or when it picks another
    kind of record than ``name``; a value that is no ID becomes ``ID_LIST`` for a ``record`` param."""
    closest = next(iter(difflib.get_close_matches(name, known)), None)
    if closest not in record:
        return {closest: value} if closest else None
    if record_name(closest) != record_name(name):
        return None
    return {closest: value if is_ids(value) else ID_LIST}


def params_help(site, view, code, params, error: InvalidParams) -> list:
    """``help`` for refused params: the call under the param's right name for an unknown one (else the report's
    params), the ID list shape for a bad ID, the format for a bad date."""
    form_fields = view.get_form_class().base_fields
    known, record = list(params_schema(site, view)["properties"]), record_params(site, view)
    lines = []
    for name, errors in error.extra.get("fields", {}).items():
        if any(e["code"] == "unknown_parameter" for e in errors):
            renamed = renamed_param(name, params[name], known, record)
            lines.append(
                fixed_call(code, params=renamed)
                if renamed
                else gettext("Parameters of this report: %(names)s.") % {"names": ", ".join(known)}
            )
        elif isinstance(form_fields.get(name), forms.ModelChoiceField):
            lines.append(fixed_call(code, params={name: ID_LIST}))
        elif isinstance(form_fields.get(name), (forms.DateField, forms.DateTimeField)):
            lines.append(
                gettext("%(name)s takes a date as YYYY-MM-DD, e.g. '%(example)s'.")
                % {"name": name, "example": datetime.date.today().isoformat()}
            )
    return lines


def cut_help(site, result, args, lines) -> list:
    """``help`` for cut rows: the row count, ``lines``, then ``max_rows`` when the default cut them; none for a
    top N asked with order_by and max_rows."""
    by_default = "max_rows" not in args
    if args.get("order_by") and not by_default:
        return []
    counts = {"shown": len(result["rows"]), "count": result["row_count"]}
    if result["totals"]:
        shown = gettext("%(shown)s of %(count)s rows shown; totals cover all %(count)s.") % counts
    else:
        shown = gettext("%(shown)s of %(count)s rows shown.") % counts
    cap = site.report_max_rows_cap
    if by_default and counts["shown"] < cap:
        lines = [*lines, gettext("For more rows pass max_rows (up to %(cap)s).") % {"cap": cap}]
    return [shown, *lines]


def no_rows_help(result, params, record) -> list:
    """The next calls when no row matches: a wider date window, then dropping the ``record`` filters in ``params``."""
    window = result["date_window"]
    lines = [gettext("No rows match.")]
    if window["start"] or window["end"]:
        lines.append(gettext("Widen start_date and end_date in params (now: %(window)s).") % {"window": window["label"]})
    picked = [name for name in params if name in record]
    if picked:
        lines.append(gettext("Or drop the %(names)s filter.") % {"names": ", ".join(picked)})
    return lines


def run_report_help(site, request, report_class, result, *, params, args) -> list:
    """The next calls when none match or rows are cut, from the report's order_by keys, params and
    ``summary_report``."""
    if result["row_count"] == 0:
        return no_rows_help(result, params, record_params(site, report_view(request, report_class)))
    if not result["truncated"]:
        return []
    code = report_class.get_report_code()
    lines = []
    keys = order_columns(report_class)
    if keys and not args.get("order_by"):
        lines.append(
            gettext("For a top N pass order_by='-%(key)s' and max_rows=<n> (order_by keys: %(keys)s).")
            % {"key": next(iter(keys)), "keys": ", ".join(keys)}
        )
    record = record_params(site, report_view(request, report_class))
    base = model_label(report_class.base_model)
    name = next((name for name, label in record.items() if label == base), next(iter(record), None))
    if name and name not in params:
        lines.append(
            gettext("For one record pass params {'%(name)s': [<id>]} with an ID from resolve_entities.")
            % {"name": name}
        )
    summary = getattr(report_class, "summary_report", None)
    if summary is not None and not isinstance(summary, str):
        summary = summary.get_report_code()
    summary_class = next(iter(site.get_reports(request, summary)), None) if summary and summary != code else None
    if summary_class is not None:
        lines.append(
            gettext("For totals run %(code)s (%(title)s).")
            % {"code": summary, "title": summary_class.get_report_title()}
        )
    if not keys and summary_class is None:
        lines.append(
            gettext("For a top N or totals per group run_dynamic_report on %(model)s with kind 'aggregate', group_by, "
                    "order_by and max_rows=<n>.")
            % {"model": model_label(report_class.get_report_model())}
        )
    return cut_help(site, result, args, lines)


def drop_period_order(args, series) -> dict:
    """``args`` without an order_by of 'period' on a time series: its period columns already run oldest first."""
    return {**args, "order_by": None} if series and str(args.get("order_by")).strip("_") == "period" else args


def check_order_by(order_by, keys, retry=None) -> None:
    """Raise ``InvalidParams`` unless ``order_by`` is one of ``keys``, '-' prefixed for highest first; its
    ``help`` is ``retry(key)`` with the closest key, given ``retry``."""
    if isinstance(order_by, str) and order_by.removeprefix("-") in keys:
        return
    message = (
        gettext("Sort by one of: %(keys)s; prefix '-' for highest first.") % {"keys": ", ".join(keys)}
        if keys
        else gettext("This report cannot be sorted.")
    )
    error = InvalidParams("Invalid report parameters.", fields={"order_by": [{"message": message, "code": "invalid"}]})
    if retry:
        closest = difflib.get_close_matches(str(order_by).removeprefix("-"), keys, cutoff=0)
        error.extra["help"] = [retry(f"-{closest[0]}" if closest else None)]
    raise error


def present(**keys) -> dict:
    """``keys`` that have a value: the optional keys of a result."""
    return {key: value for key, value in keys.items() if value}


def balance_notes(report_class, start) -> list:
    """The note naming the report's balance columns when its date window has a ``start``, else no note."""
    labels = column_labels(report_class, balance_columns(report_class)) if start else []
    note = gettext("Balance to date, not only the date window: %(labels)s (includes everything before %(start)s).")
    return [note % {"labels": ", ".join(dict.fromkeys(labels)), "start": start}] if labels else []


def checked_generator(generator_class, check):
    """``generator_class`` running ``check(generator)`` on its parsed dates and columns before it queries rows."""

    class CheckedGenerator(generator_class):
        def __init__(self, *args, **kwargs):
            """Parse the report, then check it."""
            super().__init__(*args, **kwargs)
            check(self)

    return CheckedGenerator


def check_run(site, view, params, generator) -> None:
    """Raise ``InvalidParams`` for a start_date passed after the end_date, or for more period, crosstab or
    computed columns than a dynamic report may have; ``help`` names the narrower call."""
    window = generator.get_date_window()
    passed = params.get("start_date") and params.get("end_date") and window["start"] and window["end"]
    if passed and window["start"] > window["end"]:
        message = gettext("start_date (%(start)s) is after end_date (%(end)s).") % window
        swapped = {**params, "start_date": params["end_date"], "end_date": params["start_date"]}
        raise InvalidParams(
            "Invalid report parameters.",
            fields={"start_date": [{"message": message, "code": "invalid"}]},
            help=[fixed_call(view.get_report_code(), params=swapped)],
        )
    series, crosstab = generator.get_time_series_parsed_columns(), generator.get_crosstab_parsed_columns()
    periods = len({column["end_date"] for column in series})
    crosstab_ids = len({column["id"] for column in crosstab if not column["is_remainder"]})
    computed = len(series) + len(crosstab)
    if periods <= MAX_TIME_SERIES_PERIODS and crosstab_ids <= MAX_CROSSTAB_IDS and computed <= MAX_COMPUTED_COLUMNS:
        return
    help_lines = []
    if periods > 1:
        help_lines.append(
            gettext("Narrow start_date and end_date in params to at most %(max)s periods (now: %(periods)s, %(window)s).")
            % {"max": MAX_TIME_SERIES_PERIODS, "periods": periods, "window": window["label"]}
        )
    if crosstab:
        crosstab_field = get_field_from_query_text(view.crosstab_field, view.get_report_model())
        for name, label in record_params(site, view).items():
            if label == model_label(crosstab_field.related_model):
                help_lines.append(
                    gettext("Pass params {'%(name)s': [<ids>]} with at most %(max)s IDs from resolve_entities.")
                    % {"name": name, "max": MAX_CROSSTAB_IDS}
                )
    raise InvalidParams(
        gettext("The report would return %(count)s computed columns; narrow it.") % {"count": computed},
        code="too_large",
        help=help_lines or [gettext("describe_report gives the parameters that narrow this report.")],
    )


def run_report(site, request, args) -> dict:
    """Handler of ``run_report``: runs a report and returns compact rows and totals."""
    report_class = site.get_report(request, _report_code(args))
    code = report_class.get_report_code()
    args = drop_period_order(args, report_kind(report_class) == "series")
    params = args.get("params") or {}
    if not isinstance(params, dict):
        raise InvalidParams("'params' must be an object.")
    max_rows = _max_rows(site, args)
    view = report_view(request, report_class)
    form_fields = view.get_form_class().base_fields
    many = {name for name, field in form_fields.items() if isinstance(field, forms.ModelMultipleChoiceField)}
    params = {
        name: [value] if name in many and not isinstance(value, list) else value for name, value in params.items()
    }
    try:
        filters = check_related_params(site, request, report_class, params)
    except InvalidParams as error:
        error.extra["help"] = params_help(site, view, code, params, error)  # pragma: no mutate
        raise
    order_by = args.get("order_by") or ""
    if order_by:
        check_order_by(
            order_by, order_columns(report_class), lambda key: fixed_call(code, **({"order_by": key} if key else {}))
        )
    generator_class = checked_generator(
        report_class.report_generator_class,
        lambda generator: check_run(site, view, params, generator),
    )
    try:
        full_response = report_class.run(
            request,
            params,
            max_rows=max_rows,
            report_generator_class=generator_class,
            **present(default_order_by=order_by),
        )
    except PermissionDenied as exc:
        raise PermissionDeniedError(gettext("You may not view this report.")) from exc
    except ValidationError as exc:
        error = _validation_error(exc, "Invalid report parameters.")
        error.extra["help"] = params_help(site, view, code, params, error)
        raise error from exc
    result = compact_response(full_response, max_rows=max_rows)
    summary_first = report_kind(report_class) == "list" and getattr(report_class, "total_columns", None)  # pragma: no mutate
    if result["truncated"] and "max_rows" not in args and summary_first:
        result["rows"] = result["rows"][: site.report_summary_rows]
    help_lines = run_report_help(site, request, report_class, result, params=params, args=args)
    return {
        "report": code,
        "title": str(report_class.get_report_title()),
        **result,
        **present(
            currency=site.report_currency,
            filters=filters,
            notes=balance_notes(report_class, result["date_window"]["start"]),
            help=help_lines,
        ),
    }


class AdminScope:
    """The field names each model admin shows ``request``'s user. A dynamic report spec may only use
    those fields; its rows come from each admin's ``get_queryset(request)``."""

    def __init__(self, request, admins):
        self.request = request
        self.admins = admins
        self._visible = {}

    def base_querysets(self) -> dict:
        """Each model's admin ``get_queryset(request)``, for slick's ``base_querysets``."""
        return {model: model_admin.get_queryset(self.request) for model, model_admin in self.admins.items()}

    def visible_fields(self, model) -> set:
        """The field names the model's admin shows the user, minus ``get_exclude``."""
        if model not in self._visible:
            model_admin, request = self.admins[model], self.request
            names, _explicit = detail_fields(model_admin, request, None)
            shown = {
                *names,
                *model_admin.get_readonly_fields(request),
                *(column.name for column in get_columns(model_admin, request) if column.kind == "field"),
                *(field.name for field in model._meta.concrete_fields if field.primary_key),
            }
            self._visible[model] = shown - set(model_admin.get_exclude(request) or ())
        return self._visible[model]

    def check_path(self, model, path, key, errors) -> None:
        """Record in ``errors`` the first field of ``path`` that its model's admin hides."""
        if not isinstance(path, str) or not path:
            return
        for part in path.split("__"):
            if model not in self.admins:
                return
            try:
                field = model._meta.get_field(part)
            except FieldDoesNotExist:
                return
            if field.name not in self.visible_fields(model):
                message = gettext("Field '%(field)s' of %(model)s is not available.") % {
                    "field": getattr(field, "verbose_name", field.name),
                    "model": model._meta.verbose_name_plural,
                }
                errors.setdefault(key, []).append(ValidationError(message, code="hidden_field"))
                return
            if field.related_model is None:
                return
            model = field.related_model

    def check_computation(self, report_model, column, key, errors) -> None:
        """Record in ``errors`` a hidden field read by a computation column or its required fields."""
        if isinstance(column, dict):
            self.check_path(report_model, column.get("field"), key, errors)
        elif isinstance(column, str):
            for klass in computation_classes(column):
                own_queryset = getattr(klass, "queryset", None)
                field_model = klass.report_model or (own_queryset.model if own_queryset is not None else report_model)
                self.check_path(field_model, klass.calculation_field, key, errors)

    def check_spec(self, spec) -> None:
        """Raise ``InvalidParams`` naming each spec key whose field path uses a field an admin hides."""
        label = str(spec.get("report_model") or "").lower()  # pragma: no mutate
        report_model = next((model for model in self.admins if model._meta.label_lower == label), None)
        if report_model is None:
            return
        errors = {}
        for key in ("date_field", "group_by", "crosstab_field"):
            self.check_path(report_model, spec.get(key), key, errors)
        try:
            group_by_model = get_field_from_query_text(spec.get("group_by"), report_model).related_model
        except (AttributeError, FieldDoesNotExist):
            group_by_model = None  # pragma: no mutate
        column_prefix = f"{spec['group_by']}__" if spec.get("kind") != "list" and group_by_model else ""
        for column in _as_list(spec.get("columns")):
            if isinstance(column, str) and column not in field_registry.get_all_report_fields_names():
                self.check_path(report_model, f"{column_prefix}{column}", "columns", errors)
            else:
                self.check_computation(report_model, column, "columns", errors)
        for key in ("time_series_columns", "crosstab_columns"):
            for column in _as_list(spec.get(key)):
                self.check_computation(report_model, column, key, errors)
        filters = spec.get("filters")
        for name in filters if isinstance(filters, dict) else ():
            self.check_path(report_model, name, "filters", errors)  # stops at the lookup, which is no field
        if errors:
            raise _validation_error(ValidationError(errors), "Invalid report spec.")


def _as_list(value) -> list:
    return value if isinstance(value, list) else []


def list_dynamic_report_models(site, request, args) -> dict:
    """Handler of ``list_dynamic_report_models``: the models and visible fields a spec may use."""
    admins = site.get_dynamic_report_models(request)
    scope = AdminScope(request, admins)
    catalog = describe_dynamic_report_models(
        request, allowed_models=list(admins), excluded_models=site.excluded_models
    )
    for entry in catalog:
        model = apps.get_model(entry["identifier"])
        entry["identifier"] = model_label(model)
        visible = scope.visible_fields(model)
        entry["fields"] = [field for field in entry["fields"] if field["name"] in visible]
        for field in entry["fields"]:
            if field.get("related_model"):
                field["related_model"] = field["related_model"].lower()
        description = site.get_model_description(admins[model], request)
        if description:
            entry["description"] = description
    example = spec_example(catalog)
    return {
        "models": catalog,
        "spec_schema": SPEC_SCHEMA,
        "spec_guide": SPEC_GUIDE,
        **({"spec_example": example} if example else {}),
    }


def dynamic_report(site, request, args) -> dict:
    """Handler of ``run_dynamic_report``: checks the spec against the admins and runs it."""
    spec = args.get("spec")
    if not isinstance(spec, dict):
        raise InvalidParams("'spec' must be an object.")
    args = drop_period_order(args, bool(spec.get("time_series_pattern")))
    max_rows = _max_rows(site, args)
    admins = site.get_dynamic_report_models(request)
    if not admins:
        raise PermissionDeniedError(gettext("You may not view any kind of record a dynamic report could read."))
    scope = AdminScope(request, admins)
    scope.check_spec(spec)
    try:
        full_response = run_dynamic_report(
            spec,
            request,
            allowed_models=list(admins),
            excluded_models=site.excluded_models,
            base_querysets=scope.base_querysets(),
        )
    except PermissionDenied as exc:
        raise PermissionDeniedError(gettext("You may not view one of the kinds of record in this report.")) from exc
    except ValidationError as exc:
        error = _validation_error(exc, "Invalid report spec.")
        fields = error.extra.get("fields", {})
        unknown = [key for key, errors in fields.items() if any(e["code"] == "unknown_field" for e in errors)]
        if unknown:
            error.extra["help"] = corrected_spec_help(site, request, spec, unknown)
        raise error from exc
    order_by = args.get("order_by")
    if order_by:
        shown = [c for c in full_response["columns"] if c.get("visible", True) is not False]  # pragma: no mutate
        names = {public_column_name(c["name"], c.get("period")): c["name"] for c in shown}
        check_order_by(order_by, list(names))
        data, descending = full_response["data"], order_by.startswith("-")
        values = data[names[order_by.removeprefix("-")]]
        filled, empty = [], []
        for index, value in enumerate(values):
            (empty if value in (None, "") else filled).append(index)
        order = sorted(filled, key=values.__getitem__, reverse=descending) + empty
        full_response["data"] = {name: [column[index] for index in order] for name, column in data.items()}
    result = compact_response(full_response, max_rows=max_rows)
    help_lines = dynamic_report_help(site, spec, result, args)
    return {**result, **present(currency=site.report_currency, help=help_lines)}


def dynamic_report_help(site, spec, result, args) -> list:
    """``help`` for cut rows: a top N by the first number column (an aggregate for a list)."""
    if not result["truncated"]:
        return []
    lines = []
    number = next((c["name"] for c in result["columns"] if c["type"] == "number"), None)
    if spec.get("kind") == "list":
        column = number or "<number field>"
        lines.append(
            gettext(
                "For a top N or totals per group use kind 'aggregate' with group_by and the column "
                "{'method': 'Sum', 'field': '%(column)s', 'name': '%(column)s'}, then order_by='-%(column)s' "
                "and max_rows=<n>."
            )
            % {"column": column}
        )
    elif number and not args.get("order_by"):
        lines.append(gettext("For a top N pass order_by='-%(name)s' and max_rows=<n>.") % {"name": number})
    return cut_help(site, result, args, lines)


def corrected_spec_help(site, request, spec, keys) -> list:
    """``help`` for ``unknown_field`` errors on ``keys``: the spec with each name in time_series_columns or
    crosstab_columns swapped for the ``columns`` aggregation of that name, else a Sum of that field; without
    such a swap, the fields of the spec's kind of record and of the kind it groups by."""
    named = {column.get("name"): column for column in _as_list(spec.get("columns")) if isinstance(column, dict)}
    fixed = dict(spec)
    for key in {"time_series_columns", "crosstab_columns"}.intersection(keys):
        fixed[key] = [
            named.get(column, {"method": "Sum", "field": column, "name": column})
            if isinstance(column, str) and column not in field_registry.get_all_report_fields_names()
            else column
            for column in _as_list(spec[key])
        ]
    if fixed != spec:
        return [f"run_dynamic_report(spec={json.dumps(fixed)})"]
    listed = list_dynamic_report_models(site, request, {})["models"]  # pragma: no mutate
    models = {entry["identifier"]: entry for entry in listed}
    entry = models.get(str(spec.get("report_model")).lower(), {"fields": []})
    grouped = next((f.get("related_model") for f in entry["fields"] if f["name"] == spec.get("group_by")), None)
    lines = [
        gettext("Fields (%(marks)s) of %(line)s")
        % {"marks": FIELD_MARKS, "line": dynamic_catalog_line(found, "fields_only")}
        for found in (entry, models.get(grouped))
        if found and found["fields"]
    ]
    return lines or [gettext("list_dynamic_report_models gives the fields of each kind of record.")]
