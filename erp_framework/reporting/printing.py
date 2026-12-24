# from __future__ import unicode_literals
import datetime
import json
import logging

import csv
from decimal import Decimal
from django import forms
from django.db.models import QuerySet
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.utils.formats import date_format
from slick_reporting.app_settings import SLICK_REPORTING_SETTINGS
from slick_reporting.generator import ReportGenerator
from slick_reporting.helpers import normalize_column_type
from slick_reporting.views import PrintHTMLExport


logger = logging.getLogger(__name__)


class ReportPrint(PrintHTMLExport):
    """The print page: company, report title, period, chosen filters, the rows and a totals row."""

    template_name = "erp_framework/print_report.html"

    def __init__(self, request, report_data, report_title, view=None):
        """Keep the report ``view``: its form holds the chosen filters."""
        super().__init__(request, report_data, report_title)
        self.view = view

    def get_response(self):
        """Render the print page."""
        from erp_framework.sites import erp_admin_site

        columns = [col for col in self.report_data["columns"] if col.get("visible", True)]
        rows = ReportGenerator.columns_to_rows(self.report_data["data"])
        context = {
            "company": erp_admin_site.site_header,
            "report_title": self.report_title,
            "period": self.report_data["metadata"]["date_window"]["label"],
            "filters": self.get_filters(),
            "headers": [
                (col["verbose_name"], is_number(col), get_number_format(col) if col.get("type") == "number" else "")
                for col in columns
            ],
            "rows": [[(format_cell(row[col["name"]], col), is_number(col)) for col in columns] for row in rows],
            "totals": get_totals(columns, rows),
        }
        return render(self.request, self.template_name, context)

    def get_filters(self):
        """Return ``(label, value)`` of each filter the user chose; the dates show as the period."""
        form = getattr(self.view, "form", None)
        filters = []
        for name, field in form.fields.items() if form else ():
            value = form.cleaned_data.get(name)
            if name in ("start_date", "end_date") or isinstance(value, bool):
                continue
            if isinstance(value, (QuerySet, list, tuple)):
                value = ", ".join(str(item) for item in value)
            elif isinstance(field, forms.ChoiceField) and not isinstance(field, forms.ModelChoiceField):
                value = dict(field.choices).get(value)
            if value:
                filters.append((form[name].label, value))
        return filters


def is_number(column):
    """True when ``column`` holds numbers."""
    return normalize_column_type(column.get("type")) == "number"


def get_number_format(column):
    """Return, as JSON, the ``number_format`` the report screen formats ``column``'s numbers with."""
    return json.dumps(column.get("number_format") or SLICK_REPORTING_SETTINGS["NUMBER_FORMAT"])


def format_cell(value, column):
    """Return the printed text of a cell: blank for None, local dates, text as is.
    Numbers come as the report screen receives them (``10.00`` reads ``10``), for the page to format."""
    if value is None:
        return ""
    if isinstance(value, datetime.datetime):
        return date_format(timezone.localtime(value) if timezone.is_aware(value) else value, "Y-m-d H:i")
    if isinstance(value, datetime.date):
        return date_format(value, "Y-m-d")
    if is_number(column) and not isinstance(value, (bool, str)):
        return format(Decimal(str(value)).normalize(), "f")  # pragma: no mutate
    return value


def get_totals(columns, rows):
    """Return the totals row as ``(sum, number format)``: each summable number column, blank elsewhere; None when none sums."""
    summed = [col.get("is_summable") is True and is_number(col) for col in columns]
    if not any(summed):
        return None
    return [
        (str(sum(row[col["name"]] or 0 for row in rows)), get_number_format(col)) if is_summed else ("", "")
        for col, is_summed in zip(columns, summed)
    ]


def regroup_data(obj_list, header_report, key):
    values = {}
    for line in obj_list:
        key_value = line[key]
        if key_value not in values:
            values[key_value] = []
        values[key_value].append(line)
    return values


class HTMLPrintingClass(object):
    def __init__(
        self,
        request,
        form_settings,
        response,
        header_report=None,
        header_group=None,
        report_view=None,
        print_settings=None,
    ):
        self.reverse_when_bidi = True
        self.request = request
        self.response = response
        self.form_settings = form_settings
        self.get_group = True
        self.header_report = header_report
        self.group_by = form_settings.get("group_by", "")
        self.header_group = header_group
        self.report_view = report_view
        self.print_settings = print_settings
        self.report_title = (
            self.report_view.get_report_title()
            if getattr(report_view, "get_report_title", False)
            else ""
        )
        self.template_name = f"erp_framework/print_base.html"

    def get_response(self, template_name=None, extra_context=None):
        """Render the print page, titled with the response's ``report_title`` (else the report's) and the site title."""
        from erp_framework.sites import erp_admin_site

        context = {
            "response": self.response,
            "is_print": True,
            "title": self.response.get("report_title") or self.report_title,
            "site_title": erp_admin_site.site_title,
            **(extra_context or {}),
        }
        return render(self.request, template_name or self.template_name, context)


class ExportToCSV(object):
    def get_filename(self):
        return (
            self.report_view.get_report_title()
            if getattr(self.report_view, "get_report_title", False)
            else ""
        )

    def get_response(self, template_name=None, extra_context=None):
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = (
            'attachment; filename="%s.csv"' % self.get_filename()
        )

        writer = csv.writer(response)
        # for col_name in response['data']:
        # writer.writerow()
        col, col_names = self.get_columns(extra_context)
        writer.writerow(col_names)
        for line in self.response["data"]:
            export_line = []
            for c in col:
                export_line.append(line[c])

            writer.writerow(export_line)

        return response

    def get_columns(self, extra_context=None):
        cols, col_names = list(
            zip(*[(x["name"], x["verbose_name"]) for x in self.response["columns"]])
        )
        # col_names = self.response['column_names']
        result_cols = []
        result_col_names = []
        for i, c in enumerate(cols):
            if "_id" not in c and c != "_control_":
                result_cols.append(c)
                result_col_names.append(col_names[i])
        return result_cols, result_col_names

    def __init__(
        self,
        request,
        form_settings,
        response,
        header_report=None,
        header_group=None,
        report_view=None,
        print_settings=None,
    ):
        self.reverse_when_bidi = True
        self.request = request
        self.response = response
        self.form_settings = form_settings
        self.get_group = True
        self.header_report = header_report
        self.group_by = form_settings.get("group_by", "")
        self.header_group = header_group
        self.report_view = report_view
        self.print_settings = print_settings
        self.report_title = (
            self.report_view.get_report_title()
            if getattr(report_view, "get_report_title", False)
            else ""
        )
