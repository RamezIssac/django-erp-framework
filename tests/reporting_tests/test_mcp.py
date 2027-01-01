"""MCP report tools (erp_framework.reporting.mcp) over the registered test reports."""

import importlib.util
import json
import sys
import unittest
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import Permission
from django.core.exceptions import NON_FIELD_ERRORS, PermissionDenied, ValidationError
from django.test import RequestFactory, TestCase, override_settings

from erp_framework.reporting.models import UserReportPermission

from .admin import ClientAdmin, ProductAdmin, SimpleSalesAdmin
from .models import Client, Product, RushOrder, SimpleSales
from .reports import ClientDetailedStatement, ClientTotalBalance
from .tests import SALES_WINDOW, BaseTestData, today, year

HAS_ADMIN_API = importlib.util.find_spec("admin_api_mcp") is not None
# What list_reports says of the default window, 1 January to today.
DEFAULT_DATES = "today to today" if (today.month, today.day) == (1, 1) else f"{year}-01-01 to today"
PRODUCT_TOKEN = type("Token", (), {"scopes": ["reporting_tests.product:view"], "prefix": "t"})()


@unittest.skipUnless(HAS_ADMIN_API, "needs django-admin-api-mcp")
@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class ReportToolsTests(BaseTestData, TestCase):
    def call(self, name, arguments=None, user=None, token=None, site=None):
        from erp_framework.api import erp_mcp_site

        request = RequestFactory().post("/mcp/")
        request.user = user or self.user
        if token is not None:
            request.api_token = token
        result = (site or erp_mcp_site).call_tool(request, name, arguments or {})
        return result.data, result.is_error

    def run_report(self, report, params=None, site=None, **kwargs):
        out, err = self.call("run_report", {"report": report, "params": params or {}, **kwargs}, site=site)
        self.assertFalse(err, out)
        return out

    def column_names(self, out):
        return [c["name"] for c in out["columns"]]

    def test_tools_are_listed_read_only(self):
        from erp_framework.api import erp_mcp_site
        from erp_framework.reporting.mcp import REPORT_TOOL_NAMES

        tools = {t.name: t for t in erp_mcp_site.get_tools()}
        for name in REPORT_TOOL_NAMES:
            self.assertTrue(tools[name].annotations["readOnlyHint"], name)
            self.assertFalse(tools[name].writes, name)

    def test_list_reports_entry_carries_params_and_balance(self):
        fields = [
            "title", "description", "base_model", "base_model_name", "kind", "shape", "date_filter", "balance", "columns",
            "dates",
        ]
        out, err = self.call("list_reports", {"fields": fields})
        self.assertFalse(err, out)
        reports = {r["report"]: r for r in out["reports"]}
        self.assertEqual(
            reports["client.balances"],
            {
                "report": "client.balances",
                "title": "Clients Balances",
                "description": "Clients Balances",
                "question": "Clients Balances",
                "base_model": "reporting_tests.client",
                "base_model_name": "Client",
                "kind": "group",
                "shape": "by client",
                "date_filter": False,
                "params": {"client_id": "reporting_tests.client", "product_id": "reporting_tests.product"},
                "balance": True,
                "columns": ["Identifier slug", "Name", "Closing Total", "Sum of value"],
                "order_by": {"__balance__": "Closing Total", "__total__": "Sum of value"},
                "dates": "all",
            },
        )
        self.assertEqual(reports["client.clientsalesmonthlyseries"]["dates"], DEFAULT_DATES)
        self.assertEqual(reports["client.clientsalesmonthlyseries"]["shape"], "by client monthly")
        self.assertEqual(reports["product.productclientsalesmatrix"]["shape"], "by client x client")
        self.assertEqual(reports["client.clientdetailedstatement"]["shape"], "list")
        self.assertFalse(reports["client.clientdetailedstatement"]["balance"])
        self.assertEqual(reports["client.clientdetailedstatement"]["order_by"], {})
        self.assertTrue(reports["product.productsalesmonthlyseries"]["balance"])
        # owner_id and lastmod_user_id pick users, a model resolve_entities skips (excluded_models)
        self.assertEqual(
            reports["client.client_sales_of_products"]["params"],
            {"client_id": "reporting_tests.client", "product_id": "reporting_tests.product"},
        )
        self.assertEqual(reports["product.productclientsalesmatrix"]["kind"], "crosstab")
        self.assertEqual(reports["client.clientsalesmonthlyseries"]["kind"], "series")
        self.assertEqual(reports["client.clientdetailedstatement"]["kind"], "list")

    def test_describe_report(self):
        out, err = self.call("describe_report", {"report": "product.productclientsalesmatrix"})
        self.assertFalse(err, out)
        self.assertEqual(out["kind"], "crosstab")
        self.assertEqual((out["base_model_name"], out["report_model_name"]), ("Product", "Sale"))
        self.assertEqual(out["crosstab_field"], "client")
        self.assertEqual(out["group_by"], "client")
        self.assertEqual(out["columns"], ["slug", "name"])
        properties = out["params_schema"]["properties"]
        self.assertEqual(properties["client_id"]["x-related-model"], "reporting_tests.client")
        self.assertIn("crosstab_compute_remainder", properties)

    def test_run_group_report_with_filter(self):
        out = self.run_report("client.balances", {"client_id": [self.client1.pk]})
        self.assertEqual(self.column_names(out), ["slug", "name", "__balance__", "__total__"])
        self.assertEqual(out["row_count"], 1)
        self.assertEqual(out["rows"][0][1], "Client 1")
        self.assertFalse(out["truncated"])

    def test_totals_cover_all_rows_when_truncated(self):
        full = self.run_report("client.balances")
        truncated = self.run_report("client.balances", max_rows=1)
        self.assertGreater(full["row_count"], 1)
        self.assertEqual(len(truncated["rows"]), 1)
        self.assertTrue(truncated["truncated"])
        self.assertEqual(truncated["row_count"], full["row_count"])
        self.assertEqual(truncated["totals"], full["totals"])

    def test_run_time_series_report_with_date_range(self):
        out = self.run_report(
            "client.clientsalesmonthlyseries",
            {"client_id": [self.client1.pk], "start_date": f"{year}-02-01", "end_date": f"{year}-03-31"},
        )
        # A period column ends with the period's first day: __total__{year}_02_01 is February.
        periods = {n.rpartition("__")[2] for n in self.column_names(out) if n.startswith("__total__")}
        self.assertEqual(periods, {f"{year}_02_01", f"{year}_03_01"})
        self.assertEqual(out["row_count"], 1)

    def test_run_crosstab_report(self):
        out = self.run_report("product.productclientsalesmatrix", {"client_id": [self.client1.pk]})
        self.assertIn(f"__total__CT{self.client1.pk}", self.column_names(out))
        self.assertIn("__total__CT----", self.column_names(out))

    def test_run_list_report_honors_date_range(self):
        out = self.run_report(
            "client.clientdatedstatement", {"start_date": f"{year}-02-01", "end_date": f"{year}-02-28"}
        )
        date_index = self.column_names(out).index("date")
        self.assertEqual(out["row_count"], 3)
        self.assertTrue(all(row[date_index].startswith(f"{year}-02") for row in out["rows"]), out["rows"])

    def test_unknown_param_is_invalid(self):
        out, err = self.call("run_report", {"report": "client.balances", "params": {"client": [self.client1.pk]}})
        self.assertTrue(err)
        self.assertEqual(out["error"], "invalid_params")

    def test_bad_value_returns_field_errors(self):
        out, err = self.call("run_report", {"report": "client.balances", "params": {"client_id": ["x"]}})
        self.assertTrue(err)
        self.assertEqual(out["error"], "invalid_params")
        self.assertIn("client_id", out["fields"])

    def test_max_rows_above_cap_is_capped(self):
        from erp_framework.api import ERPMcpSite, erp_api_site

        class OneRowSite(ERPMcpSite):
            report_max_rows_cap = 1

        out = self.run_report("client.balances", max_rows=10_000, site=OneRowSite(erp_api_site, name="one_row_mcp"))
        self.assertEqual(len(out["rows"]), 1)
        self.assertTrue(out["truncated"])

    def test_foreign_key_param_hidden_by_the_admin_is_refused(self):
        one_client = Client.objects.filter(pk=self.client1.pk)
        with mock.patch.object(ClientAdmin, "get_queryset", lambda admin, request: one_client):
            out, err = self.call("run_report", {"report": "client.balances", "params": {"client_id": [self.client2.pk]}})
            self.assertTrue(err, out)
            self.assertEqual(out["error"], "invalid_params")
            self.assertIn("client_id", out["fields"])
            out = self.run_report("client.balances", {"client_id": [self.client1.pk]})
        self.assertEqual([row[1] for row in out["rows"]], ["Client 1"])

    def test_param_check_leaves_the_report_form_alone(self):
        from erp_framework.reporting.mcp import report_view

        form_class = report_view(RequestFactory().get("/"), ClientTotalBalance).get_form_class()
        one_client = Client.objects.filter(pk=self.client1.pk)
        with (
            mock.patch.object(ClientTotalBalance, "form_class", form_class),
            mock.patch.object(ClientAdmin, "get_queryset", lambda admin, request: one_client),
        ):
            self.run_report("client.balances", {"client_id": [self.client1.pk]})
        self.assertEqual(form_class.base_fields["client_id"].widget.choices.queryset.count(), Client.objects.count())

    def test_report_permission_denied_is_permission_denied(self):
        with mock.patch.object(ClientTotalBalance, "run", side_effect=PermissionDenied("slick says no")):
            out, err = self.call("run_report", {"report": "client.balances"})
        self.assertTrue(err, out)
        self.assertEqual(out["error"], "permission_denied")

    def test_instructions_route_questions_to_reports(self):
        from erp_framework.api import erp_mcp_site

        instructions = erp_mcp_site.instructions
        self.assertIn("7. Reports: run_report's description lists the reports you may run", instructions)
        self.assertIn("passing resolve_entities IDs as lists", instructions)
        self.assertIn("when none fits, run_dynamic_report", instructions)
        self.assertIn("Note: run the report for a kind of record ('sales by client')", instructions)
        self.assertIn("Note: answer totals and balances with a report, not summed list_objects rows", instructions)
        self.assertNotIn("look them up with list_objects", instructions)
        for item in ("1.", "2.", "3.", "4.", "5.", "6.", "7."):
            self.assertEqual(instructions.count(f"\n{item} "), 1, item)
        self.assertNotIn("\n8. ", instructions)
        self.assertNotIn("primary key", instructions)

    def test_resolved_id_runs_the_report_within_the_admin_scope(self):
        one_client = Client.objects.filter(pk=self.client1.pk)
        with mock.patch.object(ClientAdmin, "get_queryset", lambda admin, request: one_client):
            out, err = self.call(
                "resolve_entities", {"terms": [{"text": "client", "models": ["reporting_tests.client"]}]}
            )
            self.assertFalse(err, out)
            objects = out["results"][0]["objects"]
            self.assertEqual(objects["status"], "unique", objects)
            self.assertEqual([c["id"] for c in objects["candidates"]], [self.client1.pk])

            report = self.run_report("client.balances", {"client_id": [objects["candidates"][0]["id"]]})
        self.assertEqual([row[1] for row in report["rows"]], ["Client 1"])

    def test_order_by_and_max_rows_give_a_top_n(self):
        balance = self.column_names(self.run_report("client.balances")).index("__balance__")
        full = self.run_report("client.balances")["rows"]
        by_balance = sorted(full, key=lambda row: Decimal(row[balance]), reverse=True)
        top = self.run_report("client.balances", order_by="-__balance__", max_rows=2)
        self.assertEqual(top["rows"], by_balance[:2])
        self.assertTrue(top["truncated"])
        self.assertEqual(top["row_count"], len(full))
        lowest = self.run_report("client.balances", order_by="__balance__", max_rows=1)
        self.assertEqual(lowest["rows"], by_balance[-1:])

    def test_order_by_is_checked_against_the_report_keys(self):
        out, err = self.call("run_report", {"report": "client.balances", "order_by": "-name"})
        self.assertTrue(err)
        self.assertEqual(out["error"], "invalid_params")
        self.assertEqual(
            out["fields"]["order_by"][0]["message"],
            "Sort by one of: __balance__, __total__; prefix '-' for highest first.",
        )
        out, err = self.call("run_report", {"report": "client.clientdetailedstatement", "order_by": "value"})
        self.assertTrue(err)
        self.assertEqual(out["fields"]["order_by"][0]["message"], "This report cannot be sorted.")

    def test_single_id_runs_like_a_list(self):
        out = self.run_report("client.balances", {"client_id": self.client1.pk})
        self.assertEqual([row[1] for row in out["rows"]], ["Client 1"])

    def test_unknown_report_is_not_found(self):
        out, err = self.call("run_report", {"report": "client.nope"})
        self.assertTrue(err)
        self.assertEqual(out["error"], "not_found")

    def test_user_without_view_permission_sees_no_reports(self):
        out, err = self.call("list_reports", user=self.limited_user)
        self.assertFalse(err, out)
        self.assertEqual(out["reports"], [])
        out, err = self.call("run_report", {"report": "client.balances"}, user=self.limited_user)
        self.assertTrue(err)
        self.assertEqual(out["error"], "not_found")

    def test_report_permission_row_grants_one_report(self):
        UserReportPermission.objects.create(
            user=self.limited_user, report_code=ClientTotalBalance.get_report_code(), view=True
        )
        out, err = self.call("list_reports", user=self.limited_user)
        self.assertFalse(err, out)
        self.assertEqual([r["report"] for r in out["reports"]], ["client.balances"])

    def test_model_view_permission_grants_its_reports(self):
        view_client = Permission.objects.get(codename="view_client", content_type__app_label="reporting_tests")
        self.limited_user.user_permissions.add(view_client)
        out, err = self.call("list_reports", {"fields": ["base_model"]}, user=self.limited_user)
        self.assertFalse(err, out)
        self.assertTrue(out["reports"])
        self.assertTrue(all(r["base_model"] == "reporting_tests.client" for r in out["reports"]))

    def test_token_scope_narrows_reports(self):
        out, err = self.call("list_reports", {"fields": ["base_model"]}, token=PRODUCT_TOKEN)
        self.assertFalse(err, out)
        self.assertTrue(out["reports"])
        self.assertTrue(all(r["base_model"] == "reporting_tests.product" for r in out["reports"]))

    def test_token_scope_checks_report_model_without_base_model(self):
        with mock.patch.object(ClientTotalBalance, "base_model", None):
            out, err = self.call("list_reports", {"fields": ["base_model"]}, token=PRODUCT_TOKEN)
        self.assertFalse(err, out)
        self.assertTrue(all(r["base_model"] == "reporting_tests.product" for r in out["reports"]), out["reports"])

    def test_is_report_exposed_hides_reports(self):
        from erp_framework.api import ERPMcpSite, erp_api_site

        class ProductOnlySite(ERPMcpSite):
            def is_report_exposed(self, report_class):
                return report_class.get_base_model_name() == "product"

        out, err = self.call("list_reports", site=ProductOnlySite(erp_api_site, name="product_only_mcp"))
        self.assertFalse(err, out)
        self.assertTrue(all(r["report"].startswith("product.") for r in out["reports"]))

    def test_report_tool_input_schemas(self):
        from erp_framework.api import erp_mcp_site
        from erp_framework.reporting.mcp import SPEC_SCHEMA

        schemas = {t.name: t.input_schema for t in erp_mcp_site.get_tools()}
        max_rows = {"type": "integer", "minimum": 1, "maximum": 1000, "default": 50}
        self.assertEqual(set(schemas["list_reports"]["properties"]), {"fields"})
        self.assertEqual(schemas["list_reports"]["properties"]["fields"]["type"], "array")
        self.assertEqual(schemas["describe_report"]["required"], ["report"])
        self.assertEqual(schemas["describe_report"]["properties"]["report"]["type"], "string")
        self.assertIn("description", schemas["describe_report"]["properties"]["report"])
        run = schemas["run_report"]
        self.assertEqual(run["required"], ["report"])
        self.assertEqual(set(run["properties"]), {"report", "params", "order_by", "max_rows"})
        self.assertEqual(run["properties"]["params"]["type"], "object")
        self.assertEqual(run["properties"]["order_by"]["type"], "string")
        self.assertIn("prefix '-' for highest first", run["properties"]["order_by"]["description"])
        self.assertNotIn("balance", run["properties"]["order_by"]["description"])
        self.assertIn("description", run["properties"]["params"])
        self.assertEqual({k: run["properties"]["max_rows"][k] for k in max_rows}, max_rows)
        self.assertIn("description", run["properties"]["max_rows"])
        dynamic = schemas["run_dynamic_report"]
        self.assertEqual(dynamic["required"], ["spec"])
        self.assertEqual(dynamic["properties"]["max_rows"], run["properties"]["max_rows"])
        self.assertEqual(dynamic["properties"]["spec"]["type"], "object")
        self.assertIs(self.call("list_dynamic_report_models")[0]["spec_schema"], SPEC_SCHEMA)
        self.assertNotIn("$schema", SPEC_SCHEMA)
        self.assertEqual(SPEC_SCHEMA["type"], "object")

    def test_instructions_add_the_report_items(self):
        from erp_framework.api import erp_mcp_site
        from erp_framework.reporting.mcp import DEFAULT_INSTRUCTIONS, REPORT_INSTRUCTIONS

        self.assertEqual(erp_mcp_site.instructions, DEFAULT_INSTRUCTIONS + REPORT_INSTRUCTIONS)

    def test_reports_item_is_numbered_after_the_items_ahead_of_it(self):
        from erp_framework.api import ERPMcpSite, erp_api_site
        from erp_framework.reporting.mcp import REPORT_INSTRUCTIONS

        request = RequestFactory().post("/mcp/")
        request.user = self.user

        def sent(instructions):
            return ERPMcpSite(erp_api_site, name="numbered_mcp", instructions=instructions).get_instructions(request)

        four = "Read only.\n1. list_models.\n2. describe_model.\n3. Views.\n4. Resolve names: 12. is no item."
        text = sent(four + REPORT_INSTRUCTIONS + "\n9. Stays as written.")
        self.assertEqual(text, four + REPORT_INSTRUCTIONS.replace("\n7. Reports: ", "\n5. Reports: ") + "\n9. Stays as written.")
        self.assertIn("\n5. Reports: run_report's description lists the reports you may run", text)
        self.assertEqual(sent("No items." + REPORT_INSTRUCTIONS), "No items." + REPORT_INSTRUCTIONS.replace("7.", "1.", 1))
        self.assertEqual(sent(four), four)

    def test_report_description_falls_back_from_attribute_to_docstring_to_title(self):
        def description():
            out, err = self.call("list_reports", {"fields": ["description"]})
            return {r["report"]: r["description"] for r in out["reports"]}["client.balances"]

        with mock.patch.object(ClientTotalBalance, "__doc__", "  Balance per client.  "):
            self.assertEqual(description(), "Balance per client.")
            with mock.patch.object(ClientTotalBalance, "report_description", "What each client owes."):
                self.assertEqual(description(), "What each client owes.")
        self.assertEqual(description(), "Clients Balances")

    def test_describe_report_payload(self):
        out, err = self.call("describe_report", {"report": "client.clientsalesmonthlyseries"})
        self.assertFalse(err, out)
        schema = out.pop("params_schema")
        self.assertEqual(
            out,
            {
                "report": "client.clientsalesmonthlyseries",
                "title": "Client Sales Monthly",
                "description": "Client Sales Monthly",
                "base_model": "reporting_tests.client",
                "base_model_name": "Client",
                "report_model": "reporting_tests.simplesales",
                "report_model_name": "Sale",
                "kind": "series",
                "group_by": "client",
                "date_field": "date",
                "time_series_pattern": "monthly",
                "crosstab_field": None,
                "columns": ["slug", "name"],
            },
        )
        self.assertEqual(set(schema["properties"]), {"start_date", "end_date", "client_id", "product_id"})
        self.assertIn("default", schema["properties"]["start_date"])

    def test_describe_report_column_names(self):
        from erp_framework.reporting.mcp import column_name

        computation = type("Computation", (), {"name": "__sales__"})
        self.assertEqual(column_name("slug"), "slug")
        self.assertEqual(column_name(("name", {"verbose_name": "Name"})), "name")
        self.assertEqual(column_name(computation), "__sales__")
        self.assertEqual(column_name(type("Unnamed", (), {"name": None})), "Unnamed")

    def test_error_details(self):
        cases = [
            ({"report": "client.nope"}, "not_found", "Unknown report 'client.nope'; call list_reports for the available codes."),
            ({"report": 5}, "invalid_params", "'report' is required."),
            ({"report": ""}, "invalid_params", "'report' is required."),
            ({"report": "client.balances", "params": ["x"]}, "invalid_params", "'params' must be an object."),
        ]
        for max_rows in (True, 0, "5"):
            cases.append(
                ({"report": "client.balances", "max_rows": max_rows}, "invalid_params", "'max_rows' must be a positive integer.")
            )
        for arguments, error, detail in cases:
            with self.subTest(arguments=arguments):
                out, err = self.call("run_report", arguments)
                self.assertTrue(err, out)
                self.assertEqual((out["error"], out["detail"]), (error, detail))

    def test_foreign_key_param_hidden_by_the_admin_names_the_choice(self):
        one_client = Client.objects.filter(pk=self.client1.pk)
        with mock.patch.object(ClientAdmin, "get_queryset", lambda admin, request: one_client):
            out, err = self.call("run_report", {"report": "client.balances", "params": {"client_id": [self.client2.pk]}})
        self.assertEqual(out["detail"], "Invalid report parameters.")
        self.assertEqual(
            out["fields"],
            {
                "client_id": [
                    {"message": f"Select a valid choice. {self.client2.pk} is not one of the available choices.", "code": "invalid_choice"}
                ]
            },
        )

    def test_every_foreign_key_param_is_checked(self):
        from erp_framework.api import erp_api_site

        one_product = Product.objects.filter(pk=self.product1.pk)
        hidden_product = {"product_id": [self.product2.pk]}
        get_model_admin = erp_api_site.get_model_admin

        def no_client_admin(app_label, model_name):
            return None if model_name == "client" else get_model_admin(app_label, model_name)
        with mock.patch.object(ProductAdmin, "get_queryset", lambda admin, request: one_product):
            for params, patch in (
                (hidden_product, mock.patch.object(erp_api_site, "get_model_admin", get_model_admin)),
                ({"client_id": [self.client1.pk], **hidden_product}, mock.patch.object(erp_api_site, "get_model_admin", no_client_admin)),
            ):
                with self.subTest(params=params), patch:
                    out, err = self.call("run_report", {"report": "client.balances", "params": params})
                    self.assertTrue(err, out)
                    self.assertEqual(set(out["fields"]), {"product_id"})

    def test_run_report_names_the_report(self):
        out = self.run_report("client.balances")
        self.assertEqual((out["report"], out["title"]), ("client.balances", "Clients Balances"))

    def test_report_form_errors_keep_detail(self):
        with mock.patch.object(ClientTotalBalance, "run", side_effect=ValidationError("Dates are reversed.")):
            out, err = self.call("run_report", {"report": "client.balances"})
        self.assertEqual(out["detail"], "Invalid report parameters.")
        self.assertEqual(out["non_field_errors"], ["Dates are reversed."])

    def test_validation_error_splits_field_and_non_field_errors(self):
        from erp_framework.reporting.mcp import _validation_error

        error = _validation_error(
            ValidationError({NON_FIELD_ERRORS: ["Whole form."], "start_date": [ValidationError("Bad date.", code="invalid")]}),
            "Invalid.",
        )
        self.assertEqual(error.detail, "Invalid.")
        self.assertEqual(error.extra["fields"], {"start_date": [{"message": "Bad date.", "code": "invalid"}]})
        self.assertEqual(error.extra["non_field_errors"], ["Whole form."])
        self.assertNotIn("non_field_errors", _validation_error(ValidationError({"f": ["x"]}), "Invalid.").extra)


@unittest.skipUnless(HAS_ADMIN_API, "needs django-admin-api-mcp")
@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class RowPolicyTests(BaseTestData, TestCase):
    """run_report's row policy: declared totals, summary-first list reports, help lines and error help."""

    call = ReportToolsTests.call
    run_report = ReportToolsTests.run_report
    column_names = ReportToolsTests.column_names

    def small_site(self, token=None, **attrs):
        from erp_framework.api import ERPMcpSite, erp_api_site

        site = type("SmallSite", (ERPMcpSite,), attrs)(erp_api_site, name="small_mcp")

        def call(name, arguments):
            out, err = self.call(name, arguments, token=token, site=site)
            self.assertFalse(err, out)
            return out

        return call

    def test_default_max_rows_is_50(self):
        from erp_framework.api import erp_mcp_site

        self.assertEqual(erp_mcp_site.report_max_rows, 50)
        tools = {t.name: t for t in erp_mcp_site.get_tools()}
        self.assertEqual(tools["run_report"].input_schema["properties"]["max_rows"]["default"], 50)

    def test_declared_total_columns_are_totalled_alone(self):
        out = self.run_report("client.clientdetailedstatement")
        value = self.column_names(out).index("value")
        expected = sum(Decimal(row[value]) for row in out["rows"])
        self.assertEqual(out["totals"], {"value": format(expected, "f")})

    def test_row_limit_reaches_the_list_report_generator(self):
        from slick_reporting.generator import ListViewReportGenerator

        full = self.run_report("client.clientdetailedstatement")
        database_totals = ListViewReportGenerator.get_database_totals
        with mock.patch.object(
            ListViewReportGenerator, "get_database_totals", autospec=True, side_effect=database_totals
        ) as totals:
            out = self.run_report("client.clientdetailedstatement", max_rows=2)
        totals.assert_called_once()
        self.assertEqual(len(out["rows"]), 2)
        self.assertEqual((out["row_count"], out["totals"]), (full["row_count"], full["totals"]))

    def test_summary_first_for_a_list_report_over_the_default(self):
        call = self.small_site(report_max_rows=2, report_summary_rows=1)
        full = self.run_report("client.clientdetailedstatement")
        out = call("run_report", {"report": "client.clientdetailedstatement"})
        self.assertEqual(len(out["rows"]), 1)
        self.assertTrue(out["truncated"])
        self.assertEqual((out["row_count"], out["totals"]), (full["row_count"], full["totals"]))
        self.assertEqual(
            out["help"],
            [
                f"1 of {full['row_count']} rows shown; totals cover all {full['row_count']}.",
                "For one record pass params {'client_id': [<id>]} with an ID from resolve_entities.",
                "For totals run client.balances (Clients Balances).",
                "For more rows pass max_rows (up to 1000).",
            ],
        )
        explicit = call("run_report", {"report": "client.clientdetailedstatement", "max_rows": 3})
        self.assertEqual(len(explicit["rows"]), 3)

    def test_a_report_without_total_columns_keeps_its_rows(self):
        call = self.small_site(report_max_rows=2, report_summary_rows=1)
        out = call("run_report", {"report": "client.clientdatedstatement", "params": SALES_WINDOW})
        self.assertEqual(len(out["rows"]), 2)
        self.assertEqual(out["totals"], {})

    def test_truncated_group_report_names_top_n_and_one_record(self):
        out = self.small_site(report_max_rows=1)("run_report", {"report": "client.balances"})
        self.assertEqual(
            out["help"],
            [
                "1 of 3 rows shown; totals cover all 3.",
                "For a top N pass order_by='-__balance__' and max_rows=<n> (order_by keys: __balance__, __total__).",
                "For one record pass params {'client_id': [<id>]} with an ID from resolve_entities.",
                "For more rows pass max_rows (up to 1000).",
            ],
        )
        top = self.run_report("client.balances", order_by="-__balance__", max_rows=1)
        self.assertTrue(top["truncated"])
        self.assertNotIn("help", top)
        self.assertNotIn("help", self.run_report("client.balances"))

    def test_empty_result_says_so_and_names_the_window(self):
        out = self.run_report(
            "client.clientdatedstatement",
            {"client_id": [self.client1.pk], "start_date": "2001-01-01", "end_date": "2001-01-31"},
        )
        self.assertEqual(out["rows"], [])
        self.assertEqual(
            out["help"],
            [
                "No rows match.",
                "Widen start_date and end_date in params (now: From 2001-01-01 to 2001-01-31).",
                "Or drop the client_id filter.",
            ],
        )

    def test_empty_result_with_an_open_ended_window(self):
        def empty_help(start_date, end_date):
            params = {"client_id": [self.client1.pk], "start_date": start_date, "end_date": end_date}
            return self.run_report("client.clientdatedstatement", params)["help"]

        self.assertEqual(
            empty_help("2999-01-01", None),
            ["No rows match.", "Widen start_date and end_date in params (now: From 2999-01-01).", "Or drop the client_id filter."],
        )
        self.assertEqual(
            empty_help(None, "2001-01-31"),
            ["No rows match.", "Widen start_date and end_date in params (now: As of 2001-01-31).", "Or drop the client_id filter."],
        )

    def test_summary_report_the_user_may_not_run_is_not_named(self):
        token = type("Token", (), {"scopes": ["reporting_tests.client:view"], "prefix": "t"})()
        scoped = self.small_site(token=token, report_max_rows=2, report_summary_rows=1)
        call = self.small_site(report_max_rows=2, report_summary_rows=1)
        with mock.patch.object(ClientDetailedStatement, "summary_report", "product.total_sales"):
            out = scoped("run_report", {"report": "client.clientdetailedstatement"})
            self.assertFalse([line for line in out["help"] if "product.total_sales" in line])
            out = call("run_report", {"report": "client.clientdetailedstatement"})
        self.assertIn("For totals run product.total_sales (Product Sales).", out["help"])

    def test_unknown_report_names_the_closest_code(self):
        out, err = self.call("run_report", {"report": "client.balance"})
        self.assertTrue(err)
        self.assertEqual(out["help"], ["Closest report: run_report(report='client.balances')."])
        out, err = self.call("run_report", {"report": "zzz"})
        self.assertEqual(out["help"], ["Call list_reports for the codes you may run."])

    def test_bad_params_carry_the_fixed_call(self):
        out, err = self.call("run_report", {"report": "client.balances", "params": {"client": [1]}})
        self.assertTrue(err)
        self.assertEqual(out["help"], ["run_report(report='client.balances', params={'client_id': [1]})"])
        out, err = self.call("run_report", {"report": "client.balances", "params": {"client_id": ["x"]}})
        self.assertEqual(
            out["help"], ["run_report(report='client.balances', params={'client_id': ['<id from resolve_entities>']})"]
        )
        out, err = self.call("run_report", {"report": "client.balances", "order_by": "-balanc"})
        self.assertEqual(out["help"], ["run_report(report='client.balances', order_by='-__balance__')"])

    def test_period_order_on_a_time_series_keeps_the_rows(self):
        report = {"report": "client.clientsalesmonthlyseries", "params": SALES_WINDOW}
        plain, err = self.call("run_report", report)
        for order_by in ("period", "__period__"):
            with self.subTest(order_by=order_by):
                self.assertEqual(self.call("run_report", {**report, "order_by": order_by}), (plain, False))
        out, err = self.call("run_report", {**report, "order_by": "-period"})
        self.assertEqual(out["fields"]["order_by"][0]["message"], "This report cannot be sorted.")
        out, err = self.call("run_report", {"report": "client.balances", "order_by": "period"})
        self.assertEqual((err, out["error"]), (True, "invalid_params"))

    def test_list_reports_defaults_to_four_fields(self):
        out, err = self.call("list_reports")
        self.assertFalse(err, out)
        self.assertEqual(
            {r["report"]: r for r in out["reports"]}["client.balances"],
            {
                "report": "client.balances",
                "question": "Clients Balances",
                "params": {"client_id": "reporting_tests.client", "product_id": "reporting_tests.product"},
                "order_by": {"__balance__": "Closing Total", "__total__": "Sum of value"},
            },
        )
        out, err = self.call("list_reports", {"fields": ["kind"]})
        self.assertEqual({r["report"]: r for r in out["reports"]}["client.balances"]["kind"], "group")
        out, err = self.call("list_reports", {"fields": ["nope"]})
        self.assertTrue(err)
        self.assertEqual(out["error"], "invalid_params")
        self.assertIn("'fields' takes any of: title, description", out["help"][0])

    def test_row_policy_defaults(self):
        from erp_framework.api import erp_mcp_site

        self.assertEqual((erp_mcp_site.report_max_rows, erp_mcp_site.report_summary_rows), (50, 10))

    def test_unknown_list_field_names_the_choices(self):
        from erp_framework.api import erp_mcp_site
        from erp_framework.reporting.mcp import DEFAULT_ENTRY_FIELDS, ENTRY_FIELDS

        extra = [name for name in ENTRY_FIELDS if name not in DEFAULT_ENTRY_FIELDS]
        schema = {t.name: t.input_schema for t in erp_mcp_site.get_tools()}["list_reports"]
        self.assertEqual(schema["properties"]["fields"]["items"], {"enum": extra})
        out, err = self.call("list_reports", {"fields": ["nope"]})
        self.assertEqual(out["detail"], "Unknown fields ['nope'].")
        self.assertEqual(out["help"], [f"'fields' takes any of: {', '.join(extra)}."])

    def test_unmatched_param_lists_the_report_params(self):
        out, err = self.call("run_report", {"report": "client.balances", "params": {"zzzzzz": [1]}})
        self.assertTrue(err)
        self.assertEqual(out["help"], ["Parameters of this report: client_id, product_id."])

    def test_empty_result_names_every_filter(self):
        out = self.run_report(
            "client.clientdetailedstatement", {"client_id": [self.clientIdle.pk], "product_id": [self.product1.pk]}
        )
        self.assertEqual(out["help"], ["No rows match.", "Or drop the client_id, product_id filter."])

    def test_truncated_help_follows_the_base_model_params_and_cap(self):
        out = self.small_site(report_max_rows=1)("run_report", {"report": "product.productclientsalesmatrix"})
        self.assertIn("For one record pass params {'product_id': [<id>]} with an ID from resolve_entities.", out["help"])
        clients = [self.client1.pk, self.client2.pk]
        out = self.small_site(report_max_rows=1)("run_report", {"report": "client.balances", "params": {"client_id": clients}})
        self.assertFalse([line for line in out["help"] if line.startswith("For one record")])
        out = self.small_site(report_max_rows=2, report_max_rows_cap=2)("run_report", {"report": "client.balances"})
        self.assertFalse([line for line in out["help"] if line.startswith("For more rows")])

    def test_summary_report_as_a_class_and_never_itself(self):
        call = self.small_site(report_max_rows=2, report_summary_rows=1)
        with mock.patch.object(ClientDetailedStatement, "summary_report", ClientTotalBalance):
            out = call("run_report", {"report": "client.clientdetailedstatement"})
        self.assertIn("For totals run client.balances (Clients Balances).", out["help"])
        with mock.patch.object(ClientDetailedStatement, "summary_report", "client.clientdetailedstatement"):
            out = call("run_report", {"report": "client.clientdetailedstatement"})
        self.assertFalse([line for line in out["help"] if line.startswith("For totals")])

    def test_explicit_max_rows_over_the_cap_names_the_row_count_and_top_n(self):
        out = self.small_site(report_max_rows_cap=2)("run_report", {"report": "client.balances", "max_rows": 200})
        self.assertEqual(
            out["help"],
            [
                "2 of 3 rows shown; totals cover all 3.",
                "For a top N pass order_by='-__balance__' and max_rows=<n> (order_by keys: __balance__, __total__).",
                "For one record pass params {'client_id': [<id>]} with an ID from resolve_entities.",
            ],
        )
        call = self.small_site(report_max_rows=1)
        out = call("run_report", {"report": "client.balances", "order_by": "-__balance__"})
        self.assertEqual(out["help"][0], "1 of 3 rows shown; totals cover all 3.")
        self.assertFalse([line for line in out["help"] if line.startswith("For a top N")])

    def test_row_count_line_without_totals(self):
        call = self.small_site(report_max_rows=2)
        out = call("run_report", {"report": "client.clientdatedstatement", "params": SALES_WINDOW})
        self.assertEqual(
            out["help"],
            [
                f"2 of {out['row_count']} rows shown.",
                "For one record pass params {'client_id': [<id>]} with an ID from resolve_entities.",
                "For a top N or totals per group run_dynamic_report on reporting_tests.simplesales with kind "
                "'aggregate', group_by, order_by and max_rows=<n>.",
                "For more rows pass max_rows (up to 1000).",
            ],
        )

    def test_truncated_dynamic_report_names_the_row_count_and_top_n(self):
        call = self.small_site(report_max_rows=1)
        out = call("run_dynamic_report", {"spec": SALES_BY_CLIENT})
        shown = f"1 of {out['row_count']} rows shown; totals cover all {out['row_count']}."
        more = "For more rows pass max_rows (up to 1000)."
        self.assertEqual(out["help"], [shown, "For a top N pass order_by='-sales' and max_rows=<n>.", more])
        out = call("run_dynamic_report", {"spec": SALES_BY_CLIENT, "order_by": "-sales"})
        self.assertEqual(out["help"], [shown, more])
        out = call("run_dynamic_report", {"spec": SALES_BY_CLIENT, "max_rows": 1})
        self.assertEqual(out["help"], [shown, "For a top N pass order_by='-sales' and max_rows=<n>."])
        top = call("run_dynamic_report", {"spec": SALES_BY_CLIENT, "order_by": "-sales", "max_rows": 1})
        self.assertNotIn("help", top)
        names = call("run_dynamic_report", {"spec": {**SALES_BY_CLIENT, "columns": ["name"]}, "max_rows": 1})
        self.assertEqual(names["help"], [f"1 of {names['row_count']} rows shown."])
        self.assertNotIn("help", self.small_site()("run_dynamic_report", {"spec": SALES_BY_CLIENT}))

    def test_truncated_dynamic_list_points_to_an_aggregate(self):
        call = self.small_site()
        spec = {"report_model": "reporting_tests.SimpleSales", "kind": "list", "columns": ["slug", "value"]}
        out = call("run_dynamic_report", {"spec": spec, "max_rows": 2})
        self.assertEqual(
            out["help"][1:],
            [
                "For a top N or totals per group use kind 'aggregate' with group_by and the column "
                "{'method': 'Sum', 'field': 'value', 'name': 'value'}, then order_by='-value' and max_rows=<n>."
            ],
        )
        out = call("run_dynamic_report", {"spec": {**spec, "columns": ["slug"]}, "max_rows": 2})
        self.assertIn("'field': '<number field>'", out["help"][1])

    def test_top_n_routing_within_the_description_budget(self):
        from erp_framework.reporting import mcp

        self.assertIn("For a top N or 'which X' question, run a report grouped by X with order_by", mcp.REPORT_INSTRUCTIONS)
        self.assertLessEqual(len(mcp.RUN_REPORT_DESCRIPTION), 642)
        self.assertLessEqual(len(mcp.RUN_DYNAMIC_REPORT_DESCRIPTION), 1160)


@unittest.skipUnless(HAS_ADMIN_API, "needs django-admin-api-mcp")
@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class ReportRoutingTests(BaseTestData, TestCase):
    call = ReportToolsTests.call

    def test_hidden_base_model_hides_its_reports_and_params(self):
        with mock.patch.object(ProductAdmin, "mcp_enabled", False, create=True):
            out, err = self.call("list_reports")
            self.assertFalse(err, out)
            reports = {r["report"]: r for r in out["reports"]}
            self.assertTrue(reports)
            self.assertFalse([code for code in reports if code.startswith("product.")])
            self.assertEqual(reports["client.balances"]["params"], {"client_id": "reporting_tests.client"})
            out, err = self.call("describe_report", {"report": "client.balances"})
            self.assertFalse(err, out)
            self.assertNotIn("product_id", out["params_schema"]["properties"])
            self.assertIn("client_id", out["params_schema"]["properties"])
            out, err = self.call("run_report", {"report": "product.productsalesmonthlyseries"})
        self.assertTrue(err)
        self.assertEqual(out["error"], "not_found")

    def run_report_description(self, site=None, user=None):
        from erp_framework.api import erp_mcp_site

        request = RequestFactory().post("/mcp/")
        request.user = user or self.user
        return next(t for t in (site or erp_mcp_site).get_tools(request) if t.name == "run_report").description

    def catalog(self, description):
        """The catalog lines in a run_report description, or None without a catalog."""
        _, _, catalog = description.partition("\n\nReports you may run")
        return catalog.splitlines()[1:] if catalog else None

    def test_catalog_prints_each_prefix_once_with_its_shared_params(self):
        lines = self.catalog(self.run_report_description())
        groups = [line for line in lines if line.startswith("[")]
        self.assertEqual(groups, ["[client.]client_id,product_id", "[product.]client_id,product_id"])
        self.assertEqual(lines.index(groups[0]), 0)
        self.assertFalse([line for line in lines if line.startswith(("client.b", "product.t"))])
        self.assertIn("\ntotal_sales|Product Sales|by product|^", "\n".join(lines))

    def test_a_report_runs_by_its_name_alone_when_one_report_has_it(self):
        out, err = self.call("run_report", {"report": "balances"})
        self.assertFalse(err, out)
        self.assertEqual(out["report"], "client.balances")
        from erp_framework.api import erp_mcp_site

        request = RequestFactory().post("/mcp/")
        request.user = self.user
        twin = type("Twin", (ClientTotalBalance,), {"get_report_code": classmethod(lambda cls: "product.balances")})
        reports = [*erp_mcp_site.get_reports(request), twin]

        def with_twin(site, request, code=None):
            return [report for report in reports if code in (None, report.get_report_code())]

        with mock.patch.object(type(erp_mcp_site), "get_reports", with_twin):
            out, err = self.call("run_report", {"report": "balances"})
            self.assertEqual((err, out["error"]), (True, "not_found"))
            self.assertEqual(
                out["help"], ["Reports of that name: client.balances, product.balances; pass one with its prefix."]
            )
            self.assertEqual(self.call("run_report", {"report": "product.balances"})[0]["report"], "product.balances")
        self.assertEqual(self.call("run_report", {"report": "total_sales"})[0]["report"], "product.total_sales")
        dotted = type("Dotted", (ClientTotalBalance,), {"get_report_code": classmethod(lambda cls: "a.b.only")})
        reports.append(dotted)
        with mock.patch.object(type(erp_mcp_site), "get_reports", with_twin):
            self.assertEqual(self.call("run_report", {"report": "only"})[0]["report"], "a.b.only")

    def test_a_report_runs_by_its_catalog_name_under_a_shared_prefix(self):
        from erp_framework.api import erp_mcp_site

        codes = ("client.client-dues", "client.client-sales", "product.product-dues", "product.product-sold",
                 "stock.in.item-count", "stock.in.item-value")
        reports = [
            type("Named", (ClientTotalBalance,), {"get_report_code": classmethod(lambda cls, code=code: code)})
            for code in codes
        ]

        def named(site, request, code=None):
            return [report for report in reports if code in (None, report.get_report_code())]

        with mock.patch.object(type(erp_mcp_site), "get_reports", named):
            self.assertEqual(self.call("run_report", {"report": "sales"})[0]["report"], "client.client-sales")
            self.assertEqual(self.call("run_report", {"report": "client-sales"})[0]["report"], "client.client-sales")
            self.assertEqual(self.call("run_report", {"report": "item-count"})[0]["report"], "stock.in.item-count")
            out, err = self.call("run_report", {"report": "dues"})
        self.assertEqual((err, out["error"]), (True, "not_found"))
        self.assertEqual(
            out["help"], ["Reports of that name: client.client-dues, product.product-dues; pass one with its prefix."]
        )

    def test_catalog_lines_split_on_the_last_dot_and_put_bare_codes_first(self):
        from erp_framework.reporting.mcp import catalog_lines

        codes = ("client.x", "a.b.c", "plain", "client.y")
        entries = [{"report": code, "params": {"client_id": None}, "balance": code == "plain"} for code in codes]
        self.assertEqual(catalog_lines(entries, "codes"), ["plain|balance", "[client.]", "x", "y", "[a.b.]", "c"])

    def test_code_prefix_takes_a_first_word_two_names_share(self):
        from erp_framework.reporting.mcp import code_prefixes

        prefixes = {
            "client.client-dues": "client.client-",
            "client.client-net_sales": "client.client-",
            "client.income-tax": "client.",
            "client.client": "client.",
            "tax_due": "tax_",
            "tax_paid": "tax_",
            "solo-x": "",
            "stock.x-": "stock.",
            "stock.x-y": "stock.",
        }
        self.assertEqual(code_prefixes(list(prefixes)), prefixes)

    def test_catalog_group_line_carries_the_params_all_its_reports_take(self):
        from erp_framework.reporting.mcp import catalog_lines

        def entry(code, params, order_by=()):
            return {
                "report": code,
                "description": "All about it.",
                "question": "How much of X?",
                "shape": "by client",
                "params": dict.fromkeys(params),
                "order_by": dict.fromkeys(order_by, "Total"),
                "balance": False,
                "dates": None,
            }

        entries = [
            entry("client.client-dues", ("store_id", "client_id", "agent_id", "area_id"), ("due", "paid")),
            entry("client.client-sales", ("client_id", "store_id")),
            entry("plain", ("client_id",)),
        ]
        self.assertEqual(
            catalog_lines(entries, "short"),
            [
                "plain|How much of X|by client|client_id",
                "[client.client-]store_id,client_id",
                "dues|How much of X|by client|agent_id,area_id|^due,paid",
                "sales|How much of X|by client",
            ],
        )
        self.assertEqual(catalog_lines(entries, "questions")[2], "dues|All about it.|by client|agent_id,area_id|^due=Total,paid=Total")
        self.assertEqual(catalog_lines(entries, "codes"), ["plain", "[client.client-]", "dues", "sales"])

    def test_run_report_description_lists_the_users_reports(self):
        from erp_framework.api import erp_mcp_site
        from erp_framework.reporting.mcp import RUN_REPORT_DESCRIPTION

        description = self.run_report_description()
        self.assertTrue(
            description.startswith(
                RUN_REPORT_DESCRIPTION + "\n\nReports you may run, grouped under '[code prefix]shared params' "
                "(code = prefix + name; name|question|shape|own params|^order_by key=label, none without ^|"
                "balance = includes all before start_date)."
            )
        )
        self.assertLessEqual(len(description), 4096)
        self.assertIn("Run a report listed below (or by list_reports) directly; describe_report only adds", description)
        self.assertIn("A top N or 'which X' is the report by X with order_by and max_rows N.", description)
        self.assertIn("(omitted: every record)", description)
        self.assertNotIn("Without dates", description)  # most reports here have no default dates
        self.assertIn("(omitted: the report's own order)", description)
        lines = self.catalog(description)
        named = [line for line in lines if not line.startswith("[")]
        self.assertEqual(len(named), len(self.call("list_reports")[0]["reports"]))
        self.assertIn("balances|Clients Balances|by client|^__balance__=Closing Total,__total__=Sum of value|balance", lines)
        self.assertIn(f"clientdatedstatement|Client dated statement|list|dates {DEFAULT_DATES}", lines)
        self.assertIn(
            f"clientsalesmonthlyseries|Client Sales Monthly|by client monthly|balance|dates {DEFAULT_DATES}",
            lines,
        )
        request = RequestFactory().post("/mcp/")
        request.user = self.user
        self.assertEqual(erp_mcp_site.get_instructions(request), erp_mcp_site.instructions)
        self.assertNotIn("Reports you may run", erp_mcp_site.instructions)

    def test_short_question_is_report_question_else_title(self):
        with mock.patch.object(ClientTotalBalance, "report_question", "Who owes us money?", create=True):
            reports = {r["report"]: r for r in self.call("list_reports")[0]["reports"]}
        self.assertEqual(reports["client.balances"]["question"], "Who owes us money?")
        self.assertEqual(reports["client.clientdetailedstatement"]["question"], "Client statement")

    def test_report_shape_and_default_dates_edges(self):
        import datetime

        from erp_framework.reporting.mcp import default_dates, report_shape

        from .reports import ClientSalesMonthlySeries

        request = RequestFactory().post("/mcp/")
        request.user = self.user
        with mock.patch.object(ClientTotalBalance, "time_series_selector", True):
            self.assertEqual(report_shape(ClientTotalBalance), "by client series")
        with mock.patch.object(ClientTotalBalance, "group_by", None):
            self.assertEqual(report_shape(ClientTotalBalance), "group")
        with mock.patch.object(ClientTotalBalance, "group_by", "service_category"):
            self.assertEqual(report_shape(ClientTotalBalance), "by service category")
        with mock.patch.object(ClientTotalBalance, "group_by", "movement__client"):
            self.assertEqual(report_shape(ClientTotalBalance), "by client")
        with mock.patch.multiple(ClientTotalBalance, start_date_field_name="date", end_date_field_name="date"):
            self.assertEqual(default_dates(request, ClientTotalBalance), DEFAULT_DATES)
        own = {"start_date": datetime.date(2025, 1, 1), "end_date": None}
        with mock.patch.object(ClientSalesMonthlySeries, "get_initial", lambda view: own):
            self.assertEqual(default_dates(request, ClientSalesMonthlySeries), "2025-01-01 to any")

    def test_catalog_drops_detail_to_fit(self):
        from erp_framework.api import erp_mcp_site

        dates = " Without dates a report covers 2026-01-01 to today; any other window works.\n"
        shared = "client_id,product_id"
        budget = len(self.run_report_description()) - 1
        with mock.patch.object(ClientTotalBalance, "report_question", "Who owes us money?", create=True), \
                mock.patch("erp_framework.reporting.mcp.default_dates", return_value="2026-01-01 to today"):
            self.assertIn("|balance = includes all before start_date)." + dates, self.run_report_description())
            intro = "Reports you may run, grouped under '[code prefix]shared params' (code = prefix + name; "
            mark = "balance = includes all before start_date"
            keys = "^order_by keys, none without ^"
            for header, line, group in (
                (
                    f"{intro}name|question|shape|own params|{keys}|{mark})." + dates,
                    "balances|Who owes us money|by client|^__balance__,__total__|balance",
                    shared,
                ),
                (
                    f"{intro}name|question|shape|own params|{mark}; list_reports has the order_by keys)." + dates,
                    "balances|Who owes us money|by client|balance",
                    shared,
                ),
                (
                    f"{intro}name|shape|own params|{keys}|{mark}; list_reports has the questions)." + dates,
                    "balances|by client|^__balance__,__total__|balance",
                    shared,
                ),
                (
                    "Reports you may run, grouped under '[code prefix]' (code = prefix + name; "
                    f"name|{mark}; list_reports has questions, params and order_by keys):",
                    "balances|balance",
                    "",
                ),
            ):
                with mock.patch.object(type(erp_mcp_site), "report_tool_description_max_chars", budget):
                    description = self.run_report_description()
                self.assertIn("\n\n" + header, description)
                self.assertLessEqual(len(description), budget)
                self.assertEqual(self.catalog(description)[:2], [f"[client.]{group}", line])
                budget = len(description) - 1

    def test_sized_catalog_keeps_its_questions_and_order_by_keys(self):
        from erp_framework.api import erp_mcp_site
        from erp_framework.reporting.mcp import CATALOG_HEADERS

        from . import sized_catalog

        entries = sized_catalog.reports()
        reports = [ClientTotalBalance] * len(entries)
        with mock.patch.object(type(erp_mcp_site), "get_reports", lambda site, request, code=None: reports), \
                mock.patch("erp_framework.reporting.mcp.report_entry", side_effect=entries):
            description = self.run_report_description()
        self.assertLessEqual(len(description), 4096)
        dates = " Without dates a report covers 2026-01-01 to today; any other window works."
        self.assertIn("\n\n" + CATALOG_HEADERS["short"].format(dates=dates) + "\n", description)
        lines = self.catalog(description)
        self.assertEqual(len([line for line in lines if not line.startswith("[")]), 35)
        self.assertEqual(
            lines[:2],
            ["[client.client-]client_id", "net-sales|Net sales per client, inside the date window|by client|^net_sales,balance|balance"],
        )
        self.assertIn("service-sales|Which services did a client buy from us|by service|service_id|^net_sales_value", lines)
        self.assertIn("[expense.expense-]treasury_id,expense_id,liability_id", lines)
        self.assertIn("daily|How did spending move day by day|by expense daily|dates 2026-12-01 to today", lines)
        self.assertEqual(
            lines[lines.index("[expense.]"):][:2],
            [
                "[expense.]",
                "income-expenses-profit-monthly|What were income, expenses and profit each month|monthly"
                "|^net_sales,other_income,expenses,profit",
            ],
        )

    def test_catalog_lists_only_reports_the_user_may_run(self):
        UserReportPermission.objects.create(
            user=self.limited_user, report_code=ClientTotalBalance.get_report_code(), view=True
        )
        lines = self.catalog(self.run_report_description(user=self.limited_user))
        self.assertEqual(
            lines,
            [
                "[client.]client_id,product_id",
                "balances|Clients Balances|by client|^__balance__=Closing Total,__total__=Sum of value|balance",
            ],
        )

    def test_catalog_is_left_out_when_it_does_not_fit_or_without_a_user(self):
        from django.contrib.auth.models import AnonymousUser

        from erp_framework.api import erp_mcp_site
        from erp_framework.reporting.mcp import RUN_REPORT_DESCRIPTION

        reports = self.call("list_reports")[0]["reports"]
        with mock.patch.object(type(erp_mcp_site), "report_catalog_max", len(reports) - 1):
            self.assertEqual(self.run_report_description(), RUN_REPORT_DESCRIPTION)
        budget = len(RUN_REPORT_DESCRIPTION) + 50
        with mock.patch.object(type(erp_mcp_site), "report_tool_description_max_chars", budget):
            self.assertEqual(self.run_report_description(), RUN_REPORT_DESCRIPTION)
        self.assertEqual(self.run_report_description(user=AnonymousUser()), RUN_REPORT_DESCRIPTION)
        tools = {tool.name: tool for tool in erp_mcp_site.get_tools()}
        self.assertEqual(tools["run_report"].description, RUN_REPORT_DESCRIPTION)

    def test_catalog_kept_at_exact_fit_and_report_limit(self):
        from erp_framework.api import erp_mcp_site

        self.assertEqual((erp_mcp_site.report_catalog_max, erp_mcp_site.report_tool_description_max_chars), (40, 4096))
        description = self.run_report_description()
        reports = self.call("list_reports")[0]["reports"]
        with mock.patch.object(type(erp_mcp_site), "report_tool_description_max_chars", len(description)), \
                mock.patch.object(type(erp_mcp_site), "report_catalog_max", len(reports)):
            self.assertEqual(self.run_report_description(), description)

    def test_catalog_needs_a_request_user(self):
        from erp_framework.api import erp_mcp_site
        from erp_framework.reporting.mcp import RUN_REPORT_DESCRIPTION

        tools = {tool.name: tool for tool in erp_mcp_site.get_tools(RequestFactory().post("/mcp/"))}
        self.assertEqual(tools["run_report"].description, RUN_REPORT_DESCRIPTION)

    def test_order_by_error_shape(self):
        out, err = self.call("run_report", {"report": "client.balances", "order_by": "-name"})
        self.assertEqual(out["detail"], "Invalid report parameters.")
        self.assertEqual(
            out["fields"],
            {"order_by": [{"message": "Sort by one of: __balance__, __total__; prefix '-' for highest first.", "code": "invalid"}]},
        )

    def test_required_params_follow_the_shown_params(self):
        from erp_framework.reporting import mcp

        form_object_schema = mcp.form_object_schema

        def all_required(form_class, **kwargs):
            return {**form_object_schema(form_class, **kwargs), "required": ["client_id", "product_id"]}

        def required():
            out, err = self.call("describe_report", {"report": "client.balances"})
            self.assertFalse(err, out)
            return out["params_schema"]["required"]

        self.assertEqual(required(), [])
        with mock.patch.object(mcp, "form_object_schema", all_required):
            self.assertEqual(required(), ["client_id", "product_id"])
            with mock.patch.object(ProductAdmin, "mcp_enabled", False, create=True):
                self.assertEqual(required(), ["client_id"])

    def test_balance_and_labels_read_every_column_shape(self):
        from erp_framework.reporting.mcp import balance_columns, column_labels, computation_classes

        columns = {"columns": [("slug", {}), ("__balance__", {"verbose_name": "Balance"})], "time_series_columns": None}
        tuple_columns = type("TupleColumns", (ClientTotalBalance,), columns)
        self.assertEqual(balance_columns(tuple_columns), [columns["columns"][1]])
        self.assertEqual(column_labels(tuple_columns, balance_columns(tuple_columns)), ["Balance"])
        self.assertEqual(list(computation_classes(int)), [])
        custom_groups = type(
            "CustomGroups",
            (ClientTotalBalance,),
            {"group_by": None, "group_by_custom_querysets": [SimpleSales.objects.all()], "columns": ["__total__"]},
        )
        self.assertEqual(column_labels(custom_groups), ["Sum of value"])


SALES_BY_CLIENT = {
    "report_model": "reporting_tests.simplesales",
    "group_by": "client",
    "columns": ["name", {"method": "Sum", "field": "value", "name": "sales"}],
}


# The key fact comes last, over two lines: the catalog keeps the whole description on one line.
FIELD_MARKS = "# number, @ date, > relation to the kind after it or of its name"
SALES_LINE = "reporting_tests.simplesales (Sale): slug,date@,value#,quantity#,price#,client>,product>"
SALES_FIELDS = f"Fields ({FIELD_MARKS}) of {SALES_LINE.replace(': ', ': id#,')}"
SPEC_EXAMPLE = (
    'Example: {"report_model": "reporting_tests.invoice", "group_by": "client", "columns": [{"method": "Sum", '
    '"field": "value", "name": "total"}], "date_field": "date", '
    f'"start_date": "{year}-01-01", "end_date": "{year}-03-31", "time_series_pattern": "monthly", '
    '"time_series_columns": [{"method": "Sum", "field": "value", "name": "total"}]}'
)


def listed_example(test) -> str:
    """The example in run_dynamic_report's description: the one list_dynamic_report_models returns."""
    example = test.call("list_dynamic_report_models")[0]["spec_example"]
    return "Example: " + json.dumps(example, separators=(",", ":"))


SALES_DESCRIPTION = "A sale to a client.\n    Credit notes are sales too: totals over sales include them."


@unittest.skipUnless(HAS_ADMIN_API, "needs django-admin-api-mcp")
@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class DynamicReportToolTests(BaseTestData, TestCase):
    call = ReportToolsTests.call

    def grant(self, *codenames):
        self.limited_user.user_permissions.add(*Permission.objects.filter(codename__in=codenames))
        self.limited_user = type(self.limited_user).objects.get(pk=self.limited_user.pk)  # drop the perm cache

    def test_group_by_with_aggregation_and_totals(self):
        out, err = self.call("run_dynamic_report", {"spec": SALES_BY_CLIENT})
        self.assertFalse(err, out)
        self.assertEqual([c["name"] for c in out["columns"]], ["name", "sales"])
        sales = {row[0]: row[1] for row in out["rows"]}
        self.assertEqual(Decimal(sales["Client 1"]), 300)
        self.assertEqual(out["totals"], {"sales": format(sum(Decimal(v) for v in sales.values() if v), "f")})

    def test_unknown_time_series_column_is_invalid(self):
        spec = {**SALES_BY_CLIENT, "date_field": "date", "time_series_pattern": "monthly", "time_series_columns": ["nope"]}
        out, err = self.call("run_dynamic_report", {"spec": spec})
        self.assertTrue(err, out)
        self.assertEqual(out["error"], "invalid_params")

    def test_time_series_and_date_range(self):
        spec = {
            **SALES_BY_CLIENT,
            "columns": ["name"],
            "date_field": "date",
            "start_date": f"{year}-01-01",
            "end_date": f"{year}-02-28",
            "time_series_pattern": "monthly",
            "time_series_columns": [{"method": "Sum", "field": "value", "name": "sales"}],
            "filters": {"client_id__in": [self.client1.pk]},
        }
        out, err = self.call("run_dynamic_report", {"spec": spec})
        self.assertFalse(err, out)
        self.assertEqual(out["row_count"], 1)
        self.assertEqual([Decimal(v) for v in out["rows"][0][1:]], [100, 100])

    def test_list_kind_with_max_rows(self):
        spec = {"report_model": "reporting_tests.SimpleSales", "kind": "list", "columns": ["date", "value"]}
        out, err = self.call("run_dynamic_report", {"spec": spec, "max_rows": 2})
        self.assertFalse(err, out)
        self.assertEqual(len(out["rows"]), 2)
        self.assertTrue(out["truncated"])

    def test_order_by_with_max_rows_gives_a_top_n(self):
        everything, err = self.call("run_dynamic_report", {"spec": SALES_BY_CLIENT})
        rows = sorted(everything["rows"], key=lambda row: Decimal(row[1]))
        for order_by, expected in (("-sales", rows[::-1][:2]), ("sales", rows[:2])):
            with self.subTest(order_by=order_by):
                out, err = self.call("run_dynamic_report", {"spec": SALES_BY_CLIENT, "order_by": order_by, "max_rows": 2})
                self.assertFalse(err, out)
                self.assertEqual(out["rows"], expected)
                self.assertEqual((out["totals"], out["truncated"]), (everything["totals"], True))

    def test_default_max_rows_cuts_an_aggregate(self):
        from erp_framework.api import erp_mcp_site

        with mock.patch.object(type(erp_mcp_site), "report_max_rows", 2):
            out, err = self.call("run_dynamic_report", {"spec": SALES_BY_CLIENT})
        self.assertEqual((len(out["rows"]), out["truncated"]), (2, True))

    def test_period_order_on_a_time_series_keeps_the_rows(self):
        spec = {
            **SALES_BY_CLIENT,
            "date_field": "date",
            "time_series_pattern": "monthly",
            "time_series_columns": [{"method": "Sum", "field": "value", "name": "sales"}],
        }
        plain, err = self.call("run_dynamic_report", {"spec": spec})
        for order_by in ("period", "__period__"):
            with self.subTest(order_by=order_by):
                self.assertEqual(self.call("run_dynamic_report", {"spec": spec, "order_by": order_by}), (plain, False))
        out, err = self.call("run_dynamic_report", {"spec": SALES_BY_CLIENT, "order_by": "period"})
        self.assertEqual((err, out["error"]), (True, "invalid_params"))
        january = [c["name"] for c in plain["columns"]].index(f"sales_{year}_01_01")
        out, err = self.call("run_dynamic_report", {"spec": spec, "order_by": f"-sales_{year}_01_01"})
        self.assertEqual(out["rows"], sorted(plain["rows"], key=lambda row: Decimal(row[january] or 0), reverse=True))

    def test_order_by_puts_empty_cells_last(self):
        from erp_framework.api import erp_mcp_site

        spec = {"report_model": "reporting_tests.SimpleSales", "kind": "list", "columns": ["slug", "value"]}
        hidden = {"name": "pk", "verbose_name": "pk", "type": "number", "visible": False}
        empty_first = {
            "columns": [{"name": "slug", "verbose_name": "slug", "type": "text"}, hidden],
            "data": {"slug": [None, "", "b", "a", "c"], "pk": [1, 2, 3, 4, 5]},
        }
        with mock.patch("erp_framework.reporting.mcp.run_dynamic_report", return_value=empty_first):
            for order_by, expected in (("slug", ["a", "b", "c", None, None]), ("-slug", ["c", "b", "a", None, None])):
                with self.subTest(order_by=order_by):
                    out, err = self.call("run_dynamic_report", {"spec": spec, "order_by": order_by})
                    self.assertEqual([row[0] for row in out["rows"]], expected)
            out, err = self.call("run_dynamic_report", {"spec": spec, "order_by": "pk"})
            self.assertEqual(out["fields"]["order_by"][0]["message"], "Sort by one of: slug; prefix '-' for highest first.")
        out, err = self.call("run_dynamic_report", {"spec": spec, "order_by": "-value"})
        self.assertEqual([Decimal(row[1]) for row in out["rows"]], sorted(SimpleSales.objects.values_list("value", flat=True), reverse=True))
        for order_by in ("-nope", 5):
            with self.subTest(order_by=order_by):
                out, err = self.call("run_dynamic_report", {"spec": spec, "order_by": order_by})
                self.assertEqual(out["fields"]["order_by"][0]["message"], "Sort by one of: slug, value; prefix '-' for highest first.")
        tools = {t.name: t for t in erp_mcp_site.get_tools()}
        order_by = {"type": "string", "description": "A column name of the result, e.g. '-sales' for highest first."}
        self.assertEqual(tools["run_dynamic_report"].input_schema["properties"]["order_by"], order_by)

    def test_unknown_field_error_carries_the_corrected_spec(self):
        series = {**SALES_BY_CLIENT, "date_field": "date", "start_date": f"{year}-01-01", "end_date": f"{year}-02-28", "time_series_pattern": "monthly"}
        sales = SALES_BY_CLIENT["columns"][1]
        value = {"method": "Sum", "field": "value", "name": "value"}
        crosstab = {**SALES_BY_CLIENT, "crosstab_field": "product", "crosstab_ids": [self.product1.pk]}
        for spec, key, given, fixed in (
            (series, "time_series_columns", ["sales", "value", "__total__"], [sales, value, "__total__"]),
            (crosstab, "crosstab_columns", ["value", sales], [value, sales]),
        ):
            with self.subTest(key=key, given=given):
                out, err = self.call("run_dynamic_report", {"spec": {**spec, key: given}})
                self.assertEqual(out["fields"][key][0]["code"], "unknown_field")
                corrected = {**spec, key: fixed}
                self.assertEqual(out["help"], [f"run_dynamic_report(spec={json.dumps(corrected)})"])
                self.assertFalse(self.call("run_dynamic_report", {"spec": corrected})[1])
        out, err = self.call("run_dynamic_report", {"spec": {**SALES_BY_CLIENT, "group_by": "nope", "crosstab_columns": "sales"}})
        self.assertEqual(out["help"], [SALES_FIELDS])
        out, err = self.call("run_dynamic_report", {"spec": {**SALES_BY_CLIENT, "kind": 5}})
        self.assertNotIn("help", out)

    def test_bad_spec_is_invalid_params(self):
        spec = {**SALES_BY_CLIENT, "columns": [{"method": "Sum", "field": "no_such_field"}]}
        out, err = self.call("run_dynamic_report", {"spec": spec})
        self.assertTrue(err)
        self.assertEqual(out["error"], "invalid_params")
        self.assertIn("columns", out["fields"])

    def test_spec_grammar_comes_with_the_models(self):
        from erp_framework.api import erp_mcp_site

        tools = {t.name: t for t in erp_mcp_site.get_tools()}
        self.assertEqual(tools["run_dynamic_report"].input_schema["properties"]["spec"]["type"], "object")
        self.assertNotIn("properties", tools["run_dynamic_report"].input_schema["properties"]["spec"])
        out, err = self.call("list_dynamic_report_models")
        self.assertFalse(err, out)
        self.assertEqual(out["spec_schema"]["required"], ["report_model"])
        self.assertIn("group_by", out["spec_example"])

    def dynamic_description(self, user=None, **site_attrs):
        from erp_framework.api import ERPMcpSite, erp_api_site

        request = RequestFactory().post("/mcp/")
        request.user = user or self.user
        site = type("SmallSite", (ERPMcpSite,), site_attrs)(erp_api_site, name="small_mcp")
        return {tool.name: tool for tool in site.get_tools(request)}["run_dynamic_report"].description

    def test_dynamic_spec_and_catalog_in_the_tool_description(self):
        from erp_framework.reporting.mcp import DYNAMIC_CATALOG_HEADERS, RUN_DYNAMIC_REPORT_DESCRIPTION, SPEC_GUIDE

        description = self.dynamic_description()
        start = f"{RUN_DYNAMIC_REPORT_DESCRIPTION} {listed_example(self)}\n\n{DYNAMIC_CATALOG_HEADERS['fields']}"
        self.assertNotIn("store.salesline", description)
        self.assertTrue(description.startswith(start), description)
        self.assertIn(SPEC_GUIDE, description)
        self.assertIn(
            "Returns the same shape as run_report; with group_by, each row starts with its group's label. order_by "
            "takes a column name, '-name' for highest first. A top N or 'which X' is an aggregate by X with order_by "
            "and max_rows N, not a list. Spec: kind 'aggregate'",
            description,
        )
        self.assertIn(
            "crosstab_field with crosstab_columns (both lists of {method, field, name}), filters "
            "{'<field path>__<lookup>': value}. Example: {",
            description,
        )
        self.assertIn("method one of Avg, Count, Max, Min, Sum", description)
        self.assertIn("(annually, bi-weekly, daily, monthly, quarterly, semiannually, weekly)", description)
        self.assertIn("\nevery kind: id#\n", description)
        self.assertIn(f"\n{SALES_LINE}\n", description + "\n")
        self.assertLessEqual(len(description), 4096)
        with mock.patch.object(SimpleSalesAdmin, "get_exclude", lambda admin, request, obj=None: ("value", "client")):
            hidden = self.dynamic_description()
        self.assertIn("reporting_tests.simplesales (Sale): slug,date@,quantity#,price#,product>", hidden.splitlines())

    def test_dynamic_catalog_carries_each_model_description(self):
        with mock.patch.object(SimpleSalesAdmin, "mcp_description", SALES_DESCRIPTION, create=True):
            description = self.dynamic_description()
            models = {entry["identifier"]: entry for entry in self.call("list_dynamic_report_models")[0]["models"]}
        self.assertIn(
            f"{SALES_LINE}|A sale to a client. Credit notes are sales too: totals over sales include them.",
            description.splitlines(),
        )
        self.assertIn("\nreporting_tests.client: slug,name,notes\n", description)
        self.assertEqual(models["reporting_tests.simplesales"]["description"], SALES_DESCRIPTION)
        self.assertNotIn("description", models["reporting_tests.client"])

    def test_dynamic_catalog_drops_detail_to_fit(self):
        from django.contrib.auth.models import AnonymousUser

        from erp_framework.reporting.mcp import DYNAMIC_CATALOG_HEADERS, RUN_DYNAMIC_REPORT_DESCRIPTION

        sales = " ".join(SALES_DESCRIPTION.split())
        with mock.patch.object(SimpleSalesAdmin, "mcp_description", SALES_DESCRIPTION, create=True):
            full = self.dynamic_description()
            self.assertEqual(self.dynamic_description(report_tool_description_max_chars=len(full)), full)
            reportable = self.dynamic_description(report_tool_description_max_chars=len(full) - 1)
            models = self.dynamic_description(report_tool_description_max_chars=len(reportable) - 1)
            names = self.dynamic_description(report_tool_description_max_chars=len(models) - 1)
            fallback = self.dynamic_description(report_tool_description_max_chars=len(names) - 1)
        lines = reportable.splitlines()
        self.assertIn(
            "Kinds of record you may report on (report_model (name): number, date, relation fields|description; "
            f"{FIELD_MARKS}):",
            lines,
        )
        self.assertIn("every kind: id#", lines)
        self.assertIn("reporting_tests.client", lines)
        self.assertIn("reporting_tests.journal: date@,value#", lines)
        self.assertIn(
            f"reporting_tests.simplesales (Sale): date@,value#,quantity#,price#,client>,product>|{sales}",
            lines,
        )
        # A description too long for the room goes before the fields do.
        with mock.patch.object(SimpleSalesAdmin, "mcp_description", SALES_DESCRIPTION * 9, create=True):
            fields_only = self.dynamic_description(report_tool_description_max_chars=len(full))
        lines = fields_only.splitlines()
        self.assertIn(
            f"Kinds of record you may report on (report_model (name): fields; {FIELD_MARKS}; "
            "list_dynamic_report_models has their descriptions):",
            lines,
        )
        self.assertIn("reporting_tests.client: slug,name,notes", lines)
        self.assertIn(SALES_LINE, lines)
        self.assertNotIn("Credit notes", fields_only)
        lines = models.splitlines()
        self.assertIn(DYNAMIC_CATALOG_HEADERS["models"], lines)
        self.assertIn("reporting_tests.client", lines)
        self.assertIn(f"reporting_tests.simplesales (Sale)|{sales}", lines)
        lines = names.splitlines()
        self.assertIn(DYNAMIC_CATALOG_HEADERS["names"], lines)
        self.assertIn("reporting_tests.simplesales (Sale)", lines)
        self.assertNotIn("Credit notes", names)
        pointer = " list_dynamic_report_models gives the kinds of record."
        self.assertEqual(fallback, f"{RUN_DYNAMIC_REPORT_DESCRIPTION} {listed_example(self)}{pointer}")
        without_models = RUN_DYNAMIC_REPORT_DESCRIPTION + pointer
        self.assertEqual(self.dynamic_description(user=AnonymousUser()), without_models)
        self.assertEqual(self.dynamic_description(user=self.limited_user), without_models)
        from erp_framework.api import erp_mcp_site

        self.assertEqual({t.name: t for t in erp_mcp_site.get_tools()}["run_dynamic_report"].description, without_models)

    def test_sized_dynamic_catalog_lists_every_field(self):
        from erp_framework.reporting.mcp import DYNAMIC_CATALOG_HEADERS

        from . import sized_catalog

        listed = {"models": sized_catalog.kinds()}
        with mock.patch("erp_framework.reporting.mcp.list_dynamic_report_models", return_value=listed):
            description = self.dynamic_description()
        self.assertLessEqual(len(description), 4096)
        lines = description.splitlines()
        self.assertEqual(
            lines[-13:-9],
            [
                DYNAMIC_CATALOG_HEADERS["fields_only"],
                "every kind: id#,slug,notes",
                "cash.expense: name",
                "cash.expensemovement: date@,value#,treasury>,tax_rate#,expense>,liability>",
            ],
        )
        self.assertIn("service.service: name,category>service.servicecategory,billing_unit,price#", lines)

    def test_tool_lookup_skips_the_catalogs(self):
        from erp_framework.api import erp_mcp_site

        request = RequestFactory().post("/mcp/")
        request.user = self.user
        site = type(erp_mcp_site)
        with mock.patch.object(site, "get_report_catalog") as reports, mock.patch.object(site, "get_dynamic_report_description") as dynamic:
            self.assertEqual(erp_mcp_site.get_tool("run_dynamic_report", request).name, "run_dynamic_report")
            self.assertEqual(erp_mcp_site.get_tool("list_models", request).name, "list_models")
            self.assertIsNone(erp_mcp_site.get_tool("no_such_tool", request))
            self.assertFalse(self.call("run_dynamic_report", {"spec": SALES_BY_CLIENT})[1])
        self.assertEqual({c.args[0] for c in [*reports.call_args_list, *dynamic.call_args_list]}, {None})

    def test_model_without_reportable_fields_is_named_alone(self):
        from erp_framework.reporting.mcp import dynamic_catalog_line

        entry = {"identifier": "a.beehive", "verbose_name": "Bee hive", "fields": [{"name": "note", "is_numeric": False, "is_date": False, "is_relation": False}]}
        self.assertEqual(dynamic_catalog_line(entry, "reportable"), "a.beehive")
        self.assertEqual(dynamic_catalog_line(entry, "fields"), "a.beehive: note")
        loose = {"name": "owner", "is_numeric": False, "is_date": False, "is_relation": True}
        self.assertEqual(dynamic_catalog_line({**entry, "fields": [loose]}, "reportable"), "a.beehive: owner>")
        self.assertEqual(dynamic_catalog_line({**entry, "verbose_name": "hive"}, "names"), "a.beehive (hive)")

    def test_dynamic_catalog_names_a_relation_target_and_shared_fields_once(self):
        from erp_framework.reporting.mcp import dynamic_catalog_line, dynamic_catalog_lines

        def field(name, related=None, **marks):
            flags = {"is_numeric": False, "is_date": False, "is_relation": bool(related), **marks}
            return {"name": name, **flags, **({"related_model": related} if related else {})}

        pk, day, note = field("id", is_numeric=True), field("day", is_date=True), field("note")
        sale = {
            "identifier": "shop.sale",
            "verbose_name": "sale",
            "fields": [pk, day, field("client", "crm.client"), field("seller", "crm.agent"), note],
        }
        counted = {**sale, "fields": [field("rep", "crm.agent", is_numeric=True), field("buyer", "crm.myclient")]}
        self.assertEqual(dynamic_catalog_line(counted, "fields"), "shop.sale: rep#,buyer>crm.myclient")
        client = {"identifier": "crm.client", "verbose_name": "client", "fields": [pk, note, day], "description": "Buys."}
        self.assertEqual(dynamic_catalog_line(sale, "fields"), "shop.sale: id#,day@,client>,seller>crm.agent,note")
        self.assertEqual(dynamic_catalog_line(sale, "fields", every=["id#", "note"]), "shop.sale: day@,client>,seller>crm.agent")
        self.assertEqual(
            dynamic_catalog_lines([sale, client], "fields"),
            ["every kind: id#,day@,note", "shop.sale: client>,seller>crm.agent", "crm.client|Buys."],
        )
        self.assertEqual(
            dynamic_catalog_lines([sale, client], "reportable"),
            ["every kind: id#,day@", "shop.sale: client>,seller>crm.agent", "crm.client|Buys."],
        )
        self.assertEqual(dynamic_catalog_lines([sale, client], "models"), ["shop.sale", "crm.client|Buys."])
        self.assertEqual(dynamic_catalog_lines([client], "fields_only"), ["crm.client: id#,note,day@"])
        self.assertEqual(dynamic_catalog_lines([], "fields"), [])

    def test_malformed_spec_types_are_invalid_params(self):
        for spec in (
            {**SALES_BY_CLIENT, "columns": "name"},
            {**SALES_BY_CLIENT, "kind": 5},
            {**SALES_BY_CLIENT, "filters": ["client_id"]},
            {"report_model": 7},
        ):
            out, err = self.call("run_dynamic_report", {"spec": spec})
            self.assertTrue(err, spec)
            self.assertEqual(out["error"], "invalid_params", (spec, out))

    def test_model_outside_the_mcp_site_is_rejected(self):
        spec = {"report_model": "reporting_tests.JournalItem", "kind": "list", "columns": ["data"]}
        out, err = self.call("run_dynamic_report", {"spec": spec})
        self.assertTrue(err)
        self.assertEqual(out["error"], "invalid_params")

    def test_user_without_model_permissions_is_denied(self):
        out, err = self.call("run_dynamic_report", {"spec": SALES_BY_CLIENT}, user=self.limited_user)
        self.assertTrue(err)
        self.assertEqual(out["error"], "permission_denied")

    def test_group_by_model_needs_view_permission(self):
        self.grant("view_simplesales")
        out, err = self.call("run_dynamic_report", {"spec": SALES_BY_CLIENT}, user=self.limited_user)
        self.assertTrue(err)
        self.assertEqual(out["fields"]["group_by"][0]["code"], "model_not_allowed")
        self.grant("view_client")
        out, err = self.call("run_dynamic_report", {"spec": SALES_BY_CLIENT}, user=self.limited_user)
        self.assertFalse(err, out)

    def test_list_dynamic_report_models_follows_permissions(self):
        self.grant("view_simplesales")
        out, err = self.call("list_dynamic_report_models", user=self.limited_user)
        self.assertFalse(err, out)
        models = {m["identifier"]: m for m in out["models"]}
        self.assertEqual(set(models), {"reporting_tests.simplesales"})
        relations = {f["name"] for f in models["reporting_tests.simplesales"]["fields"] if f["is_relation"]}
        self.assertNotIn("client", relations)

    def test_token_scope_narrows_dynamic_report_models(self):
        out, err = self.call("list_dynamic_report_models", token=PRODUCT_TOKEN)
        self.assertFalse(err, out)
        self.assertEqual({m["identifier"] for m in out["models"]}, {"reporting_tests.product"})
        out, err = self.call("run_dynamic_report", {"spec": SALES_BY_CLIENT}, token=PRODUCT_TOKEN)
        self.assertTrue(err)
        self.assertEqual(out["fields"]["report_model"][0]["code"], "model_not_allowed")

    def test_user_model_is_not_readable(self):
        for spec in (
            {"report_model": "auth.User", "kind": "list", "columns": ["username", "password"]},
            {"report_model": "reporting_tests.SimpleSales", "kind": "list", "columns": ["lastmod_user__password"]},
            {
                "report_model": "reporting_tests.SimpleSales",
                "kind": "list",
                "columns": ["slug"],
                "filters": {"lastmod_user__password__startswith": "md5"},
            },
        ):
            out, err = self.call("run_dynamic_report", {"spec": spec})
            self.assertTrue(err, out)
            self.assertEqual(out["error"], "invalid_params")

    def test_excluded_models_are_not_readable(self):
        from erp_framework.api import ERPMcpSite, erp_api_site

        site = ERPMcpSite(
            erp_api_site,
            name="no_product_mcp",
            excluded_models=(*ERPMcpSite.excluded_models, "reporting_tests.product"),
        )
        out, err = self.call("list_dynamic_report_models", site=site)
        self.assertFalse(err, out)
        identifiers = {m["identifier"] for m in out["models"]}
        self.assertIn("reporting_tests.simplesales", identifiers)
        self.assertNotIn("reporting_tests.product", identifiers)

        for key, spec in (
            ("report_model", {"report_model": "reporting_tests.Product", "kind": "list", "columns": ["name"]}),
            ("group_by", {**SALES_BY_CLIENT, "group_by": "product"}),
        ):
            with self.subTest(key=key):
                out, err = self.call("run_dynamic_report", {"spec": spec}, site=site)
                self.assertTrue(err, out)
                self.assertEqual(out["fields"][key][0]["code"], "model_not_allowed")

    def test_rows_follow_the_admin_queryset(self):
        two_clients = SimpleSales.objects.filter(client__in=[self.client1, self.client2])
        with mock.patch.object(SimpleSalesAdmin, "get_queryset", lambda admin, request: two_clients):
            out, err = self.call("run_dynamic_report", {"spec": SALES_BY_CLIENT})
        self.assertFalse(err, out)
        self.assertEqual({row[0]: Decimal(row[1]) for row in out["rows"]}, {"Client 1": 300, "Client 2": 600})
        self.assertEqual(Decimal(out["totals"]["sales"]), 900)

        one_client = Client.objects.filter(pk=self.client1.pk)
        two_ids = {"client_id__in": [self.client1.pk, self.client2.pk]}
        with mock.patch.object(ClientAdmin, "get_queryset", lambda admin, request: one_client):
            for spec in (SALES_BY_CLIENT, {**SALES_BY_CLIENT, "filters": two_ids}):
                with self.subTest(spec=spec):
                    out, err = self.call("run_dynamic_report", {"spec": spec})
                    self.assertFalse(err, out)
                    self.assertEqual([[name, Decimal(sales)] for name, sales in out["rows"]], [["Client 1", 300]])

    def test_fields_hidden_by_the_admin_are_rejected(self):
        hidden = ("type", "client", "value")
        with mock.patch.object(SimpleSalesAdmin, "get_exclude", lambda admin, request, obj=None: hidden):
            for key, spec in (
                ("group_by", SALES_BY_CLIENT),
                ("columns", {"report_model": "reporting_tests.SimpleSales", "kind": "list", "columns": ["value"]}),
                ("columns", {"report_model": "reporting_tests.SimpleSales", "columns": ["__total__"]}),
                (
                    "filters",
                    {
                        "report_model": "reporting_tests.SimpleSales",
                        "kind": "list",
                        "columns": ["date"],
                        "filters": {"client_id__in": [self.client1.pk]},
                    },
                ),
            ):
                with self.subTest(key=key, spec=spec):
                    out, err = self.call("run_dynamic_report", {"spec": spec})
                    self.assertTrue(err, out)
                    self.assertEqual(out["error"], "invalid_params")
                    self.assertEqual(out["fields"][key][0]["code"], "hidden_field")
            out, err = self.call("list_dynamic_report_models")
        self.assertFalse(err, out)
        models = {m["identifier"]: m for m in out["models"]}
        names = {f["name"] for f in models["reporting_tests.simplesales"]["fields"]}
        self.assertIn("date", names)
        self.assertFalse(names & set(hidden), names)

    def hidden_field_keys(self, spec, admin=SimpleSalesAdmin, hidden=("value",)):
        with mock.patch.object(admin, "get_exclude", lambda admin, request, obj=None: hidden):
            out, err = self.call("run_dynamic_report", {"spec": spec})
        self.assertTrue(err, out)
        self.assertEqual(out["detail"], "Invalid report spec.")
        return {key: [e["code"] for e in errors] for key, errors in out["fields"].items()}

    def test_every_spec_key_is_checked_against_hidden_fields(self):
        sales = {"report_model": "reporting_tests.SimpleSales", "group_by": "client", "columns": ["name"]}
        aggregate = {"method": "Sum", "field": "value", "name": "sales"}
        cases = [
            ("columns", {**sales, "columns": ["name", aggregate]}, ("value",)),
            ("date_field", {**sales, "date_field": "date", "start_date": f"{year}-01-01"}, ("date",)),
            ("time_series_columns", {**sales, "date_field": "date", "time_series_pattern": "monthly", "time_series_columns": [aggregate]}, ("value",)),
            ("crosstab_field", {**sales, "crosstab_field": "product", "crosstab_columns": ["__total__"]}, ("product",)),
            ("crosstab_columns", {**sales, "crosstab_field": "product", "crosstab_columns": [aggregate]}, ("value",)),
            ("filters", {**sales, "filters": {"product": self.product1.pk}}, ("product",)),
            ("filters", {**sales, "filters": {"product__in": [self.product1.pk]}}, ("product",)),
        ]
        for key, spec, hidden in cases:
            with self.subTest(key=key):
                self.assertEqual(self.hidden_field_keys(spec, hidden=hidden), {key: ["hidden_field"]})

    def test_related_model_fields_follow_the_related_admin(self):
        message = "Field 'Name' of Clients is not available."
        list_spec = {"report_model": "reporting_tests.SimpleSales", "kind": "list", "columns": ["client__name"]}
        group_spec = {"report_model": "reporting_tests.SimpleSales", "group_by": "client", "columns": ["name"]}
        for spec in (list_spec, group_spec):
            with self.subTest(spec=spec), mock.patch.object(ClientAdmin, "get_exclude", lambda admin, request, obj=None: ("name",)):
                out, err = self.call("run_dynamic_report", {"spec": spec})
                self.assertTrue(err, out)
                self.assertEqual(out["fields"], {"columns": [{"message": message, "code": "hidden_field"}]})

    def test_count_on_the_parent_pk_of_a_multi_table_child(self):
        RushOrder.objects.create(date_placed=f"{year}-01-02", client=self.client1, fee=5)
        RushOrder.objects.create(date_placed=f"{year}-01-03", client=self.client1, fee=7)
        spec = {
            "report_model": "reporting_tests.RushOrder",
            "group_by": "client",
            "columns": ["name", {"method": "Count", "field": "id", "name": "orders"}],
        }
        out, err = self.call("run_dynamic_report", {"spec": spec})
        self.assertFalse(err, out)
        self.assertEqual(out["rows"], [["Client 1", "2"]])
        out, err = self.call("list_dynamic_report_models")
        fields = {m["identifier"]: m["fields"] for m in out["models"]}["reporting_tests.rushorder"]
        self.assertIn("id", [f["name"] for f in fields])

    def test_non_string_field_path_is_invalid_not_a_crash(self):
        spec = {"report_model": "reporting_tests.SimpleSales", "group_by": 5, "columns": ["value"]}
        out, err = self.call("run_dynamic_report", {"spec": spec})
        self.assertTrue(err, out)
        self.assertEqual(out["error"], "invalid_params")
        self.assertIn("group_by", out["fields"])

    def test_dynamic_report_error_details(self):
        out, err = self.call("run_dynamic_report", {"spec": 5})
        self.assertEqual((out["error"], out["detail"]), ("invalid_params", "'spec' must be an object."))
        out, err = self.call("run_dynamic_report", {"spec": SALES_BY_CLIENT}, user=self.limited_user)
        self.assertEqual(out["detail"], "You may not view any kind of record a dynamic report could read.")
        out, err = self.call("run_dynamic_report", {"spec": {**SALES_BY_CLIENT, "group_by": "nope"}})
        self.assertEqual(out["detail"], "Invalid report spec.")
        denied = PermissionDenied("No view permission on reporting_tests.Client.")
        with mock.patch("erp_framework.reporting.mcp.run_dynamic_report", side_effect=denied):
            out, err = self.call("run_dynamic_report", {"spec": SALES_BY_CLIENT})
        self.assertEqual((out["error"], out["detail"]), ("permission_denied", "You may not view one of the kinds of record in this report."))

    def test_user_model_is_not_listed_even_when_exposed(self):
        from django.contrib.auth import get_user_model

        from erp_framework.api import erp_api_site, erp_mcp_site

        user_model = get_user_model()
        exposed = [*erp_api_site.exposed_admins(), (user_model, erp_api_site.admin_site._registry[user_model])]
        request = RequestFactory().get("/")
        request.user = self.user
        with mock.patch.object(type(erp_api_site), "exposed_admins", lambda site: exposed), mock.patch.object(
            type(erp_mcp_site), "is_exposed", lambda site, model_admin: True
        ):
            self.assertNotIn(user_model, erp_mcp_site.get_dynamic_report_models(request))

    def test_list_display_fields_count_as_visible(self):
        spec = {"report_model": "reporting_tests.SimpleSales", "kind": "list", "columns": ["value"]}
        with mock.patch.object(SimpleSalesAdmin, "fields", [("slug", "date"), "client"]):
            out, err = self.call("run_dynamic_report", {"spec": spec})
        self.assertFalse(err, out)

    def test_list_kind_checks_columns_on_the_report_model(self):
        spec = {"report_model": "reporting_tests.SimpleSales", "kind": "list", "group_by": "client", "columns": ["slug"]}
        with mock.patch.object(ClientAdmin, "get_exclude", lambda admin, request, obj=None: ("slug",)):
            out, err = self.call("run_dynamic_report", {"spec": spec})
        self.assertNotIn("hidden_field", str(out.get("fields")))

    def test_computation_fields_check_their_queryset_model_and_requirements(self):
        from django.db.models import Sum
        from slick_reporting.fields import ComputationField
        from slick_reporting.registry import field_registry

        client_names = type(
            "ClientNames", (ComputationField,), {"name": "__client_names__", "calculation_field": "name", "queryset": Client.objects.all()}
        )
        value_total = type("ValueTotal", (ComputationField,), {"name": "__value_total__", "calculation_field": "value", "calculation_method": Sum})
        needs_value = type(
            "NeedsValue", (ComputationField,), {"name": "__needs_value__", "calculation_field": "quantity", "requires": [value_total]}
        )
        with mock.patch.dict(field_registry._registry, {f.name: f for f in (client_names, value_total, needs_value)}):
            for column, admin, hidden in (("__client_names__", ClientAdmin, ("name",)), ("__needs_value__", SimpleSalesAdmin, ("value",))):
                with self.subTest(column=column):
                    spec = {"report_model": "reporting_tests.SimpleSales", "group_by": "client", "columns": [column]}
                    self.assertEqual(self.hidden_field_keys(spec, admin=admin, hidden=hidden), {"columns": ["hidden_field"]})


@unittest.skipUnless(HAS_ADMIN_API, "needs django-admin-api-mcp")
@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class EntityListRowsTests(BaseTestData, TestCase):
    call = ReportToolsTests.call

    def test_api_list_rows_carry_the_name(self):
        out, err = self.call("list_objects", {"model": "reporting_tests.client"})
        self.assertFalse(err, out)
        self.assertEqual(out["columns"], ["id", "name", "slug", "notes"])
        self.assertIn("Client 1", {row[1] for row in out["rows"]})

    def test_api_list_rows_keep_the_title_without_a_name_field(self):
        from erp_framework.admin.admin import EntityAdmin
        from erp_framework.sites import erp_admin_site

        from .models import Order

        request = RequestFactory().get("/")
        request.user, request.is_api = self.user, True
        list_display = EntityAdmin(Order, erp_admin_site).get_list_display(request)
        self.assertIn("get_enhanced_obj_title", list_display)
        self.assertNotIn("name", list_display)

    def test_html_changelist_keeps_the_title_column(self):
        from erp_framework.sites import erp_admin_site

        request = RequestFactory().get("/")
        request.user = self.user
        list_display = erp_admin_site._registry[Client].get_list_display(request)
        self.assertIn("get_enhanced_obj_title", list_display)
        self.assertNotIn("name", list_display)

    def test_spec_grammar_and_example(self):
        from erp_framework.api import erp_mcp_site
        from erp_framework.reporting.mcp import SPEC_GUIDE, spec_example

        out, err = self.call("list_dynamic_report_models")
        self.assertEqual(out["spec_guide"], SPEC_GUIDE)
        self.assertIn(out["spec_example"]["report_model"], [entry["identifier"] for entry in out["models"]])
        self.assertFalse(self.call("run_dynamic_report", {"spec": out["spec_example"]})[1])
        example = spec_example([entry for entry in out["models"] if entry["identifier"].startswith("reporting_tests.")])
        self.assertEqual("Example: " + json.dumps(example), SPEC_EXAMPLE)
        self.assertIsInstance(SPEC_GUIDE, str)
        spec = {**example, "start_date": f"{year}-01-01", "end_date": f"{year}-12-31"}
        out, err = self.call("run_dynamic_report", {"spec": spec})
        self.assertFalse(err, out)
        names = [c["name"] for c in out["columns"]]
        self.assertEqual((names[1:3], len(names)), (["total", f"total_{year}_01_01"], 14))
        self.assertEqual([Decimal(row[1]) for row in out["rows"]], [sum(map(Decimal, row[2:])) for row in out["rows"]])
        self.assertFalse(self.call("run_dynamic_report", {"spec": example})[1])
        # A kind of record needs a number, a date and a relation to a readable kind to carry the example.
        models = {entry["identifier"]: entry for entry in self.call("list_dynamic_report_models")[0]["models"]}
        self.assertIsNone(spec_example([models["reporting_tests.product"], models["reporting_tests.invoice"]]))
        self.assertIsNone(spec_example([models["reporting_tests.client"], models["reporting_tests.journal"]]))
        with mock.patch("erp_framework.reporting.mcp.spec_example", return_value=None):
            self.assertNotIn("spec_example", self.call("list_dynamic_report_models")[0])
        schema = {t.name: t.input_schema for t in erp_mcp_site.get_tools()}["run_dynamic_report"]
        self.assertIn("description", schema["properties"]["spec"])


@unittest.skipUnless(HAS_ADMIN_API, "needs django-admin-api-mcp")
@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class WithoutSlickRunnerTests(BaseTestData, TestCase):
    def test_api_imports_and_serves_admin_tools(self):
        import erp_framework.api

        spec = importlib.util.spec_from_file_location("erp_api_without_runner", erp_framework.api.__file__)
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {"slick_reporting.dynamic_report": None}):
            spec.loader.exec_module(module)
        self.assertFalse(module.HAS_REPORT_TOOLS)
        tool_names = {tool.name for tool in module.erp_mcp_site.get_tools()}
        self.assertIn("list_objects", tool_names)
        self.assertNotIn("run_report", tool_names)

        request = RequestFactory().post("/mcp/")
        request.user = self.user
        result = module.erp_mcp_site.call_tool(request, "list_objects", {"model": "reporting_tests.client"})
        self.assertFalse(result.is_error, result.data)
        self.assertEqual(result.data["count"], Client.objects.count())
        self.assertTrue(module.erp_api_site.urls)

    def test_runner_without_max_rows_serves_admin_tools(self):
        import erp_framework.api
        from slick_reporting.views import ReportViewBase

        spec = importlib.util.spec_from_file_location("erp_api_without_max_rows", erp_framework.api.__file__)
        module = importlib.util.module_from_spec(spec)
        del ReportViewBase.run_max_rows
        try:
            spec.loader.exec_module(module)
        finally:
            ReportViewBase.run_max_rows = None
        self.assertFalse(module.HAS_REPORT_TOOLS)


@unittest.skipUnless(HAS_ADMIN_API, "needs django-admin-api-mcp")
@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class ReportWordingTests(BaseTestData, TestCase):
    call = ReportToolsTests.call
    grant = DynamicReportToolTests.grant

    def assert_plain(self, out, *technical):
        text = str(out.get("detail", "")) + str(out.get("fields", ""))
        for word in technical:
            self.assertNotIn(word, text)

    def test_instructions_ask_for_labels_and_titles(self):
        from erp_framework.api import erp_mcp_site

        instructions = erp_mcp_site.instructions
        self.assertIn("Name reports by title, columns by label.", instructions)

    def test_hidden_field_message_uses_verbose_names(self):
        hidden = ("type", "client", "value")
        spec = {"report_model": "reporting_tests.SimpleSales", "kind": "list", "columns": ["value"]}
        with mock.patch.object(SimpleSalesAdmin, "get_exclude", lambda admin, request, obj=None: hidden):
            out, err = self.call("run_dynamic_report", {"spec": spec})
        self.assertTrue(err, out)
        message = out["fields"]["columns"][0]["message"]
        self.assertEqual(message, f"Field 'Value' of {SimpleSales._meta.verbose_name_plural} is not available.")
        self.assert_plain(out, "reporting_tests", "SimpleSales")

    def test_permission_refusals_carry_a_plain_detail(self):
        out, err = self.call("run_dynamic_report", {"spec": SALES_BY_CLIENT}, user=self.limited_user)
        self.assertTrue(err)
        self.assertEqual(out["error"], "permission_denied")
        self.assertEqual(out["detail"], "You may not view any kind of record a dynamic report could read.")

        self.grant("view_client")
        denied = PermissionDenied("No view on reporting_tests.client")
        with mock.patch.object(ClientTotalBalance, "run", side_effect=denied):
            out, err = self.call("run_report", {"report": "client.balances"}, user=self.limited_user)
        self.assertTrue(err, out)
        self.assertEqual(out["detail"], "You may not view this report.")
        self.assert_plain(out, "reporting_tests")

    def test_slick_permission_message_is_not_passed_through(self):
        denied = PermissionDenied("No view permission on reporting_tests.SimpleSales.")
        with mock.patch("erp_framework.reporting.mcp.run_dynamic_report", side_effect=denied):
            out, err = self.call("run_dynamic_report", {"spec": SALES_BY_CLIENT})
        self.assertTrue(err, out)
        self.assertEqual(out["detail"], "You may not view one of the kinds of record in this report.")
        self.assert_plain(out, "reporting_tests", "SimpleSales")


@unittest.skipUnless(HAS_ADMIN_API, "needs django-admin-api-mcp")
@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class ReportAnswerTests(BaseTestData, TestCase):
    """What a run tells the model beside its rows: notes, filters, currency, and refusals with the next call."""

    call = ReportToolsTests.call
    run_report = ReportToolsTests.run_report
    column_names = ReportToolsTests.column_names
    WINDOW = {"start_date": f"{year}-02-01", "end_date": f"{year}-03-31"}

    def site(self, **attrs):
        from erp_framework.api import ERPMcpSite, erp_api_site

        return type("OtherSite", (ERPMcpSite,), attrs)(erp_api_site, name="other_mcp")

    def refused(self, report, params):
        out, err = self.call("run_report", {"report": report, "params": params})
        self.assertTrue(err, out)
        return out

    def test_to_date_column_in_a_date_window_carries_a_note(self):
        out = self.run_report("client.clientsalesmonthlyseries", {"client_id": [self.client1.pk], **self.WINDOW})
        self.assertEqual(
            out["notes"],
            [f"Balance to date, not only the date window: Closing Total (includes everything before {year}-02-01)."],
        )
        row = dict(zip(self.column_names(out), out["rows"][0]))
        in_window = Decimal(row[f"__total__{year}_02_01"]) + Decimal(row[f"__total__{year}_03_01"])
        self.assertEqual((in_window, Decimal(row[f"__balance__{year}_03_01"])), (200, 300))
        default_window = self.run_report("client.clientsalesmonthlyseries")
        self.assertIn(f"before {year}-01-01", default_window["notes"][0])
        self.assertNotIn("notes", self.run_report("client.balances"))
        self.assertNotIn("notes", self.run_report("client.clientdatedstatement", self.WINDOW))

    def test_result_names_the_records_it_was_filtered_on(self):
        out = self.run_report("client.balances", {"client_id": [self.client1.pk, self.client2.pk]})
        self.assertEqual(out["filters"], {"client_id": [str(self.client1), str(self.client2)]})
        out = self.run_report("client.balances", {"client_id": [self.client1.pk], "product_id": self.product2.pk})
        self.assertEqual(out["filters"], {"client_id": [str(self.client1)], "product_id": [str(self.product2)]})
        self.assertNotIn("filters", self.run_report("client.balances"))
        self.assertNotIn("filters", self.run_report("client.balances", {"client_id": []}))
        own = mock.patch.object(
            ClientAdmin, "get_queryset", lambda admin, request: Client.objects.filter(lastmod_user=request.user)
        )
        with own:
            out = self.run_report("client.balances", {"client_id": [self.client1.pk]})
        self.assertEqual(out["filters"], {"client_id": [str(self.client1)]})

    def test_single_choice_param_is_echoed_and_an_unexposed_kind_is_not(self):
        from django import forms

        from erp_framework.api import erp_api_site, erp_mcp_site
        from erp_framework.reporting.mcp import check_related_params

        request = RequestFactory().post("/mcp/")
        request.user = self.user
        form = type("OneClient", (forms.Form,), {"client_id": forms.ModelChoiceField(Client.objects.all(), required=False)})
        with mock.patch.object(ClientTotalBalance, "get_form_class", lambda view: form):
            picked = check_related_params(erp_mcp_site, request, ClientTotalBalance, {"client_id": self.client3.pk})
            self.assertEqual(picked, {"client_id": [str(self.client3)]})
            self.assertEqual(check_related_params(erp_mcp_site, request, ClientTotalBalance, {"client_id": ""}), {})
            with mock.patch.object(erp_api_site, "get_model_admin", return_value=None):
                params = {"client_id": self.client3.pk}
                self.assertEqual(check_related_params(erp_mcp_site, request, ClientTotalBalance, params), {})

    def test_results_name_the_site_currency(self):
        euro = self.site(report_currency="EUR")
        self.assertEqual(self.run_report("client.balances", site=euro)["currency"], "EUR")
        out, err = self.call("run_dynamic_report", {"spec": SALES_BY_CLIENT}, site=euro)
        self.assertEqual((err, out["currency"]), (False, "EUR"))
        self.assertNotIn("currency", self.run_report("client.balances"))
        self.assertNotIn("currency", self.call("run_dynamic_report", {"spec": SALES_BY_CLIENT})[0])

    def test_unknown_param_help_names_only_the_params_the_user_sees(self):
        with mock.patch.object(ProductAdmin, "mcp_enabled", False, create=True):
            out = self.refused("client.balances", {"product": [self.product1.pk]})
        self.assertEqual(out["help"], ["Parameters of this report: client_id."])

    def test_unknown_param_help_carries_ids_to_the_same_kind_of_record_only(self):
        placeholder = "run_report(report='client.balances', params={'client_id': ['<id from resolve_entities>']})"
        for params, line in (
            ({"client": "acme"}, placeholder),
            ({"client": ["acme", 3]}, placeholder),
            ({"client": True}, placeholder),
            ({"client": []}, placeholder),
            ({"clients": ["3", 4]}, "run_report(report='client.balances', params={'client_id': ['3', 4]})"),
            ({"clients_id": [3]}, "run_report(report='client.balances', params={'client_id': [3]})"),
            ({"Client_IDs": 3}, "run_report(report='client.balances', params={'client_id': 3})"),
            ({"clientgroup_id": [2]}, "Parameters of this report: client_id, product_id."),
        ):
            with self.subTest(params=params):
                self.assertEqual(self.refused("client.balances", params)["help"], [line])
        out = self.refused("client.clientdatedstatement", {"start_dat": "acme"})
        self.assertEqual(out["help"], ["run_report(report='client.clientdatedstatement', params={'start_date': 'acme'})"])

    def test_bad_date_names_the_format(self):
        import datetime

        today = datetime.date.today().isoformat()
        out = self.refused("client.clientdatedstatement", {"start_date": "October 2026"})
        self.assertEqual(out["help"], [f"start_date takes a date as YYYY-MM-DD, e.g. '{today}'."])
        out = self.refused("client.clientsalesmonthlyseries", {"end_date": "next week"})
        self.assertEqual(out["help"], [f"end_date takes a date as YYYY-MM-DD, e.g. '{today}'."])

    def test_start_date_after_end_date_is_refused_with_the_swapped_call(self):
        inverted = {"client_id": [self.client1.pk], "start_date": f"{year}-03-31", "end_date": f"{year}-02-01"}
        out = self.refused("client.clientdatedstatement", inverted)
        self.assertEqual(out["detail"], "Invalid report parameters.")
        self.assertEqual(
            out["fields"],
            {"start_date": [{"message": f"start_date ({year}-03-31) is after end_date ({year}-02-01).", "code": "invalid"}]},
        )
        swapped = {"client_id": [self.client1.pk], "start_date": f"{year}-02-01", "end_date": f"{year}-03-31"}
        self.assertEqual(out["help"], [f"run_report(report='client.clientdatedstatement', params={swapped!r})"])
        self.assertEqual(self.run_report("client.clientdatedstatement", swapped)["row_count"], 2)
        same_day = {"start_date": f"{year}-02-02", "end_date": f"{year}-02-02"}
        self.assertNotIn("error", self.run_report("client.clientdatedstatement", same_day))
        # An end_date alone before the default start still gives a balance as of that date.
        as_of = self.run_report("client.clientsalesmonthlyseries", {"end_date": f"{year - 1}-06-30"})
        self.assertNotIn("error", as_of)

    def test_too_many_columns_are_refused_before_the_rows_are_built(self):
        from slick_reporting.generator import ReportGenerator

        year_window = {"start_date": f"{year}-01-01", "end_date": f"{year}-12-31"}
        label = f"From {year}-01-01 to {year}-12-31"
        periods_help = f"Narrow start_date and end_date in params to at most %s periods (now: 12, {label})."
        clients = {"client_id": [self.client1.pk, self.client2.pk]}
        ids_help = "Pass params {'client_id': [<ids>]} with at most 1 IDs from resolve_entities."
        for report, params, cap, limit, columns, help_lines in (
            ("client.clientsalesmonthlyseries", year_window, "MAX_TIME_SERIES_PERIODS", 11, 48, [periods_help % 11]),
            ("client.clientsalesmonthlyseries", year_window, "MAX_COMPUTED_COLUMNS", 47, 48, [periods_help % 120]),
            ("product.productclientsalesmatrix", clients, "MAX_CROSSTAB_IDS", 1, 3, [ids_help]),
        ):
            with self.subTest(cap=cap), mock.patch(f"erp_framework.reporting.mcp.{cap}", limit), \
                    mock.patch.object(ReportGenerator, "get_report_data") as rows:
                out = self.refused(report, params)
                rows.assert_not_called()
                self.assertEqual(out["error"], "too_large")
                self.assertEqual(out["detail"], f"The report would return {columns} computed columns; narrow it.")
                self.assertEqual(out["help"], help_lines)
            with self.subTest(cap=cap, at="the cap"), mock.patch(f"erp_framework.reporting.mcp.{cap}", limit + 1):
                self.assertEqual(len(self.run_report(report, params)["columns"]), columns + 2)
        with mock.patch("erp_framework.reporting.mcp.MAX_COMPUTED_COLUMNS", 0), \
                mock.patch("erp_framework.reporting.mcp.record_params", return_value={}):
            out = self.refused("product.productclientsalesmatrix", {})
        self.assertEqual(out["help"], ["describe_report gives the parameters that narrow this report."])
        # Two periods can be narrowed to one; one period cannot.
        for end, periods_line in ((f"{year}-02-28", True), (f"{year}-01-31", False)):
            window = {"start_date": f"{year}-01-01", "end_date": end}
            with self.subTest(end=end), mock.patch("erp_framework.reporting.mcp.MAX_COMPUTED_COLUMNS", 3):
                out = self.refused("client.clientsalesmonthlyseries", window)
                self.assertEqual(out["help"][0].startswith("Narrow start_date and end_date"), periods_line)

    def test_every_bad_record_param_is_reported(self):
        out = self.refused("client.balances", {"client_id": ["x"], "product_id": ["y"]})
        self.assertEqual(set(out["fields"]), {"client_id", "product_id"})

    def test_balance_note_names_each_balance_column_once(self):
        from erp_framework.reporting.mcp import balance_notes

        from .reports import ProductSalesMonthlySeries

        self.assertEqual(
            balance_notes(ProductSalesMonthlySeries, "2026-01-01"),
            ["Balance to date, not only the date window: Closing QTY, Closing Total "
             "(includes everything before 2026-01-01)."],
        )
        self.assertEqual(balance_notes(ProductSalesMonthlySeries, None), [])

    def test_description_is_built_in_the_users_language(self):
        from erp_framework.api import erp_mcp_site

        request = RequestFactory().post("/mcp/")
        request.user = self.user
        with mock.patch.object(
            type(erp_mcp_site), "translation_override", autospec=True,
            side_effect=type(erp_mcp_site).translation_override,
        ) as override:
            erp_mcp_site.get_dynamic_report_description(request)
        override.assert_called_once_with(erp_mcp_site, request)

    def test_catalog_is_built_in_the_users_language(self):
        """``get_report_catalog`` reads the reports under the language override of the request."""
        from erp_framework.api import erp_mcp_site

        request = RequestFactory().post("/mcp/")
        request.user = self.user
        with mock.patch.object(
            type(erp_mcp_site), "translation_override", autospec=True,
            side_effect=type(erp_mcp_site).translation_override,
        ) as override:
            erp_mcp_site.get_report_catalog(request, 4096)
        override.assert_called_once_with(erp_mcp_site, request)

    def test_catalog_header_names_no_window_when_reports_take_no_dates(self):
        """With reports that cover all dates the catalog header ends at its legend, without a default window."""
        from erp_framework.api import erp_mcp_site

        request = RequestFactory().post("/mcp/")
        request.user = self.user
        with mock.patch("erp_framework.reporting.mcp.default_dates", return_value="all"):
            header = erp_mcp_site.get_report_catalog(request, 4096).splitlines()[0]
        self.assertTrue(header.endswith("balance = includes all before start_date)."), header)

    def test_database_totals_survive_the_run_checks(self):
        from slick_reporting.generator import ListViewReportGenerator

        with mock.patch.object(
            ListViewReportGenerator, "get_database_totals", autospec=True,
            side_effect=ListViewReportGenerator.get_database_totals,
        ) as totals:
            self.run_report("client.clientdetailedstatement", max_rows=2)
        totals.assert_called_once()

    def test_unknown_field_error_lists_the_fields(self):
        from erp_framework.api import erp_mcp_site
        from erp_framework.reporting.mcp import corrected_spec_help

        client_fields = f"Fields ({FIELD_MARKS}) of reporting_tests.client: id#,slug,name,notes"
        out, err = self.call("run_dynamic_report", {"spec": {**SALES_BY_CLIENT, "columns": ["nam"]}})
        self.assertEqual((err, out["help"]), (True, [SALES_FIELDS, client_fields]))
        out, err = self.call("run_dynamic_report", {"spec": {**SALES_BY_CLIENT, "kind": "list", "group_by": None, "columns": ["valu"]}})
        self.assertEqual((err, out["help"]), (True, [SALES_FIELDS]))
        request = RequestFactory().post("/mcp/")
        request.user = self.user
        self.assertEqual(
            corrected_spec_help(erp_mcp_site, request, {"report_model": "nope.thing"}, ["columns"]),
            ["list_dynamic_report_models gives the fields of each kind of record."],
        )


@unittest.skipUnless(HAS_ADMIN_API, "needs django-admin-api-mcp")
@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class ReportToolsEdgeTests(BaseTestData, TestCase):
    """Edges of the report tools: fixed wording, fallbacks and the arguments handed on."""

    call = ReportToolsTests.call

    def request(self):
        """A request of the test user."""
        request = RequestFactory().post("/mcp/")
        request.user = self.user
        return request

    def test_tool_and_argument_descriptions_read_as_written(self):
        """The inline descriptions of the report tools and their arguments, word for word."""
        from erp_framework.api import erp_mcp_site

        tools = {tool.name: tool for tool in erp_mcp_site.get_report_tools()}
        run_args = tools["run_report"].input_schema["properties"]
        self.assertEqual(
            tools["list_reports"].description,
            "The reports you may run, when run_report's description lists none: code ('report'), 'question', "
            "'params' (each parameter that picks records, with the kind of record its IDs come from) and "
            "'order_by' (the keys run_report sorts by, with labels). 'fields' adds more; 'balance' means balance "
            "columns include everything before start_date.",
        )
        self.assertEqual(
            tools["describe_report"].description,
            "A report's columns and its parameters as JSON Schema ('params_schema'), plus the group by, time "
            "series pattern and crosstab field its run_report line shows as shape.",
        )
        self.assertEqual(
            tools["list_dynamic_report_models"].description,
            "The kinds of record a run_dynamic_report spec may read, with their fields: name, verbose_name, "
            "type, whether it is numeric, a date or a relation, and the related kind of record; plus the spec "
            "grammar ('spec_schema', 'spec_guide', 'spec_example'). Name each kind of record and field by its "
            "verbose_name.",
        )
        self.assertEqual(
            run_args["params"]["description"],
            "Report parameters, e.g. {'client_id': [5], 'start_date': '2026-01-01'}.",
        )
        self.assertEqual(
            run_args["order_by"]["description"],
            "A key of the report's order_by (list_reports, or '^' in its catalog line); prefix '-' for highest first.",
        )
        self.assertEqual(
            tools["run_dynamic_report"].input_schema["properties"]["spec"]["description"],
            "The report spec ('spec_schema').",
        )

    def test_admin_tools_and_descriptions_are_built_for_the_request(self):
        """``get_tools``, ``get_tool`` and the dynamic models list hand the request on to the admin site."""
        from admin_api_mcp.mcp.sites import AdminMcpSite

        from erp_framework.api import erp_mcp_site

        request = self.request()
        with mock.patch.object(AdminMcpSite, "get_tools", autospec=True, return_value=[]) as admin_tools:
            erp_mcp_site.get_tools(request)
            erp_mcp_site.get_tool("list_models", request)
        self.assertEqual(admin_tools.call_args_list, [mock.call(erp_mcp_site, request)] * 2)
        with mock.patch.object(
            AdminMcpSite, "get_model_description", autospec=True, return_value=None
        ) as described:
            self.call("list_dynamic_report_models")
        self.assertTrue(described.call_args_list)
        self.assertEqual({call.args[2].user for call in described.call_args_list}, {self.user})

    def test_a_required_class_is_named_once(self):
        """A computation class two others require comes once from ``computation_classes``."""
        from slick_reporting.fields import ComputationField

        from erp_framework.reporting.mcp import computation_classes

        shared = type("Shared", (ComputationField,), {"name": "__shared__"})
        left = type("Left", (ComputationField,), {"name": "__left__", "requires": [shared]})
        right = type("Right", (ComputationField,), {"name": "__right__", "requires": [shared]})
        top = type("Top", (ComputationField,), {"name": "__top__", "requires": [left, right]})
        self.assertEqual(sorted(c.__name__ for c in computation_classes(top)), ["Left", "Right", "Shared", "Top"])

    def test_default_dates_without_both_bounds_or_a_form_field(self):
        """One date bound alone covers all dates; a bound the form lacks is 'any', one it has takes the field's initial."""
        import datetime

        from django import forms

        from erp_framework.reporting import mcp

        from .reports import ClientSalesMonthlySeries

        one_bound = type("OneBound", (), {"date_field": "", "start_date_field_name": "date", "end_date_field_name": ""})
        self.assertEqual(mcp.default_dates(None, one_bound), "all")
        form = type("Form", (forms.Form,), {"start_date": forms.DateField(initial=datetime.date(2025, 3, 1))})
        view = mock.Mock(get_initial=lambda: {}, get_form_class=lambda: form)
        with mock.patch.object(mcp, "report_view", return_value=view):
            self.assertEqual(mcp.default_dates(None, ClientSalesMonthlySeries), "2025-03-01 to any")

    def test_labels_and_order_keys_of_reports_that_do_not_parse(self):
        """Columns slick cannot parse are labelled by name, and a list report is asked for no order keys."""
        from erp_framework.reporting import mcp

        self.assertEqual(mcp.column_labels(ClientTotalBalance, ["no_such_column"]), ["no_such_column"])
        with mock.patch.object(mcp, "parse_columns") as parse:
            self.assertEqual(mcp.order_columns(ClientDetailedStatement), {})
        parse.assert_not_called()

    def test_labels_of_a_report_on_custom_group_querysets(self):
        """A report grouped by custom querysets that lists ``__index__`` gets its labels from slick's parse."""
        from slick_reporting.registry import field_registry

        from erp_framework.reporting.mcp import column_labels
        from erp_framework.reporting.views import ReportView

        attrs = {
            "report_model": SimpleSales,
            "base_model": Client,
            "date_field": "date",
            "group_by_custom_querysets": [SimpleSales.objects.all()],
            "columns": ["__index__", "__total__"],
        }
        report = type("SalesByQueryset", (ReportView,), attrs)
        self.assertEqual(column_labels(report), [str(field_registry.get_field_by_name("__total__").verbose_name)])

    def test_catalog_line_defaults_to_the_questions_level(self):
        """``catalog_line`` without a level gives the line of the 'questions' level."""
        from erp_framework.api import erp_mcp_site
        from erp_framework.reporting.mcp import CATALOG_ENTRY_FIELDS, catalog_line, report_entry

        entry = report_entry(erp_mcp_site, self.request(), ClientTotalBalance, CATALOG_ENTRY_FIELDS)
        self.assertEqual(catalog_line(entry), catalog_line(entry, "questions"))
        self.assertNotEqual(catalog_line(entry), catalog_line(entry, "codes"))

    def test_list_reports_names_a_fields_value_that_is_no_list(self):
        """``fields`` given as one name is refused with that name."""
        from admin_api_mcp.custom_views import InvalidParams

        from erp_framework.api import erp_mcp_site
        from erp_framework.reporting.mcp import list_reports

        with self.assertRaisesMessage(InvalidParams, "Unknown fields ['balance']."):
            list_reports(erp_mcp_site, self.request(), {"fields": "balance"})

    def test_cut_rows_help_names_the_first_record_param_or_none(self):
        """Help for cut rows names the report's first record param when none is of its base model, and none without params."""
        from erp_framework.api import erp_mcp_site
        from erp_framework.reporting import mcp

        result = {"row_count": 9, "truncated": True, "rows": [{}], "totals": {}}

        def help_lines(record):
            with mock.patch.object(mcp, "record_params", return_value=record), mock.patch.object(mcp, "report_view"):
                return mcp.run_report_help(
                    erp_mcp_site, self.request(), ClientTotalBalance, result, params={}, args={"order_by": "-__balance__"}
                )

        one_record = "For one record pass params {'store_id': [<id>]} with an ID from resolve_entities."
        self.assertIn(one_record, help_lines({"store_id": "reporting_tests.store"}))
        self.assertFalse([line for line in help_lines({}) if line.startswith("For one record")])

    def test_order_by_edges(self):
        """Only 'period' between underscores is the period order; the closest key is found without the '-' prefix."""
        from admin_api_mcp.custom_views import InvalidParams

        from erp_framework.reporting.mcp import check_order_by, drop_period_order

        self.assertEqual(drop_period_order({"order_by": "Xperiod"}, True), {"order_by": "Xperiod"})
        with self.assertRaises(InvalidParams) as refused:
            check_order_by("-ab", ["-ac", "abzzzz", "Nonez"], lambda key: key)
        self.assertEqual(refused.exception.extra["help"], ["-abzzzz"])

    def test_an_unsortable_report_gets_a_retry_without_order_by(self):
        """The retry call of a report with no order keys carries no order_by."""
        out, err = self.call("run_report", {"report": "client.clientdetailedstatement", "order_by": "value"})
        self.assertEqual((err, out["help"]), (True, ["run_report(report='client.clientdetailedstatement')"]))

    def test_a_spec_refused_without_field_errors_keeps_its_message(self):
        """A dynamic report refused with a message of no field answers invalid_params with that message."""
        from erp_framework.reporting import mcp

        spec = {"report_model": "reporting_tests.SimpleSales", "kind": "list", "columns": ["slug", "value"]}
        with mock.patch.object(mcp, "run_dynamic_report", side_effect=ValidationError("Not this one.")):
            out, err = self.call("run_dynamic_report", {"spec": spec})
        self.assertEqual((err, out["error"], out["non_field_errors"]), (True, "invalid_params", ["Not this one."]))
