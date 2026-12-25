"""The report page: document type labels, required filters, date-only end dates, the print page and its Arabic strings."""

import datetime
import json
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from django import forms
from django.contrib.auth import get_user_model
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext
from pyquery import PyQuery as pq

from slick_reporting.views import ReportViewBase, SlickReportingListViewMixin

from erp_framework.doc_types import doc_type_labels
from erp_framework.reporting.printing import ReportPrint, format_cell, get_number_format, get_totals
from erp_framework.sites import erp_admin_site

from .models import Client, Product, SimpleSales
from .reports import ClientDatedStatement, ClientDetailedStatement, ClientTotalBalance
from .tests import get_rows

STATEMENT = ("client", "clientdatedstatement")
DECEMBER = {"start_date": "2026-12-01 00:00:00", "end_date": "2026-12-19 23:59:59"}


@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class ReportPageTest(TestCase):
    """Report responses, the filter form and the print page of the test statements."""

    @classmethod
    def setUpTestData(cls):
        """Two clients with December sales, the last one in the afternoon of the 19th."""
        cls.user = get_user_model().objects.create_superuser("super", None, "secret")
        cls.north = Client.objects.create(name="North Store", lastmod_user=cls.user)
        cls.south = Client.objects.create(name="South Store", lastmod_user=cls.user)
        product = Product.objects.create(name="Rice", lastmod_user=cls.user)
        for slug, day, client, quantity, price in (
            ("1", datetime.datetime(2026, 12, 1, 10), cls.north, 10, Decimal("1234.50")),
            ("2", datetime.datetime(2026, 12, 19, 15), cls.north, 2, Decimal("100")),
            ("3", datetime.datetime(2026, 12, 5, 9), cls.south, 1, Decimal("7")),
        ):
            SimpleSales.objects.create(
                slug=slug, date=day, client=client, product=product, quantity=quantity, price=price,
                lastmod_user=cls.user,
            )

    def setUp(self):
        """Log in as the superuser."""
        self.client.force_login(self.user)

    def get_report(self, report=STATEMENT, **params):
        """Return the report's ajax response for ``params``."""
        return self.client.get(
            reverse("erp_framework:report", args=report), data=params, HTTP_X_REQUESTED_WITH="XMLHttpRequest"
        )

    def test_type_column_shows_the_label(self):
        """A list report shows the ``type`` column by its transaction model's verbose name."""
        data = self.get_report(("client", "clientdetailedstatement")).json()
        self.assertEqual(data["data"]["type"], ["Sale", "Sale", "Sale"])

    def test_doc_type_field_column_shows_the_label(self):
        """The ``doc_type_field_name`` column shows labels; unknown codes and None pass through."""
        view = ClientDetailedStatement()
        view.doc_type_field_name = "movement_type"
        view.report_generator = mock.Mock(**{"get_list_display_columns.return_value": []})
        response = {"data": {"movement_type": ["sales", "made_up", None], "slug": ["sales"]}}
        self.assertEqual(
            view.label_values(response)["data"],
            {"movement_type": ["Sale", "made_up", None], "slug": ["sales"]},
        )

    def test_doc_type_labels(self):
        """Labels come from the models, then the ``doc_type_labels`` setting, in the active language."""
        self.assertEqual(doc_type_labels()["sales"], "Sale")
        self.assertEqual(doc_type_labels()["opening_balance"], "Opening balance")
        with translation.override("ar"):
            self.assertEqual(doc_type_labels()["opening_balance"], "رصيد افتتاحي")
        with override_settings(ERP_FRAMEWORK_SETTINGS={"doc_type_labels": {"sales": "Cash sale", "fee": "Fee"}}):
            labels = doc_type_labels()
        self.assertEqual(
            (labels["sales"], labels["fee"], labels["opening_balance"]), ("Cash sale", "Fee", "Opening balance")
        )

    def test_date_only_end_date_covers_that_day(self):
        """An end date without a time reads as the end of that day."""
        rows = get_rows(self.get_report(start_date="2026-12-01", end_date="2026-12-19").json())
        self.assertEqual(sorted(row["slug"] for row in rows), ["1", "2", "3"])
        rows = get_rows(self.get_report(start_date="2026-12-01", end_date="2026-12-19 12:00:00").json())
        self.assertEqual(sorted(row["slug"] for row in rows), ["1", "3"])

    def test_required_filter_waits_for_a_value(self):
        """A report with ``required_filters`` answers 400 until the filter holds a value, then runs."""
        with mock.patch.object(ClientDatedStatement, "required_filters", ("client_id",)):
            refused = self.get_report(**DECEMBER)
            answered = self.get_report(client_id=self.north.pk, **DECEMBER)
        self.assertEqual(refused.status_code, 400)
        self.assertEqual(list(refused.json()), ["client_id"])
        self.assertEqual(sorted(row["slug"] for row in get_rows(answered.json())), ["1", "2"])

    def test_required_filter_page_does_not_auto_load(self):
        """The page of a report with ``required_filters`` waits for Filter and marks the field required."""
        url = reverse("erp_framework:report", args=STATEMENT)
        page = pq(self.client.get(url).content)
        self.assertIsNone(page("[data-report-widget]").attr("data-no-auto-load"))
        self.assertIsNone(page("[name=client_id]").attr("required"))
        with mock.patch.object(ClientDatedStatement, "required_filters", ("client_id",)):
            page = pq(self.client.get(url).content)
        self.assertEqual(page("[data-report-widget]").attr("data-no-auto-load"), "")
        self.assertEqual(page("[name=client_id]").attr("required"), "")
        self.assertEqual(page("[data-report-widget]").attr("data-fail-callback"), "erpReportFormWidgets.showErrors")

    def test_print_header_rows_and_totals(self):
        """The print page carries the company, title, period, chosen filters, the rows and the totals."""
        with mock.patch.object(ClientDatedStatement, "total_columns", ["quantity", "value"]):
            response = self.get_report(client_id=self.north.pk, _export="print", **DECEMBER)
        self.assertTemplateUsed(response, "erp_framework/print_report.html")
        context = response.context
        self.assertEqual(context["company"], erp_admin_site.site_header)
        self.assertEqual(context["request"].user, self.user)
        self.assertEqual(context["report_title"], "Client dated statement")
        self.assertEqual(context["period"], "From 2026-12-01 to 2026-12-19")
        self.assertEqual(context["filters"], [("Client", "North Store")])
        self.assertEqual(
            [header for header, _number, _number_format in context["headers"]],
            ["Slug", "Date", "Name", "Quantity", "Price", "Value"],
        )
        first = [cell for cell, _number in context["rows"][0]]
        self.assertEqual(first, ["1", "2026-12-01 10:00", "North Store", "10", "1234.5", "12345"])
        self.assertEqual([total for total, _number_format in context["totals"]], ["", "", "", "12.00", "", "12545.00"])
        page = pq(response.content)
        self.assertEqual(page("tfoot td").eq(0).text(), "Total")
        self.assertEqual(page("tbody td.num").eq(0).text(), "10")

    def test_print_in_arabic(self):
        """The print page's direction, period and totals label are Arabic; no filter chosen lists none."""
        with translation.override("ar"), mock.patch.object(ClientDatedStatement, "total_columns", ["value"]):
            page = pq(self.get_report(_export="print", **DECEMBER).content)
        self.assertEqual(page("html").attr("dir"), "rtl")
        self.assertEqual(page(".period").text(), "من 2026-12-01 إلى 2026-12-19")
        self.assertEqual(page(".filters").length, 0)
        self.assertEqual([page("tfoot td").eq(0).text(), page("tfoot td").eq(5).text()], ["الإجمالي", "12552.00"])

    def test_csv_keeps_the_stored_numbers(self):
        """The CSV export writes each number as stored, unrounded and without separators."""
        response = self.get_report(client_id=self.north.pk, _export="csv", **DECEMBER)
        rows = {line.split(",")[0]: line.split(",") for line in b"".join(response.streaming_content).decode().splitlines()}
        self.assertEqual(rows["1"][-3:], ["10.00", "1234.50", "12345.00"])

    def test_print_without_totals(self):
        """A report with no summable column prints no totals row."""
        page = pq(self.get_report(_export="print", **DECEMBER).content)
        self.assertEqual(page("tfoot").length, 0)
        self.assertEqual(page("tbody tr").length, 3)

    def test_print_button_keeps_its_label(self):
        """The overridden print export keeps slick's button title and new window flag."""
        view = ClientDatedStatement()
        actions = {action["name"]: action for action in view.get_export_actions()}
        self.assertEqual(str(actions["export_print"]["title"]), "Print")
        self.assertTrue(actions["export_print"]["new_window"])


    def test_results_pass_for_print(self):
        """Both report kinds pass ``for_print`` to slick's results, False by default."""
        for view, base in ((ClientDatedStatement(), SlickReportingListViewMixin), (ClientTotalBalance(), ReportViewBase)):
            view.report_generator = mock.Mock(**{"get_list_display_columns.return_value": []})
            with mock.patch.object(base, "get_report_results", return_value={"data": {}}) as results:
                view.get_report_results()
                view.get_report_results(for_print=True)
            self.assertEqual(results.call_args_list, [mock.call(False), mock.call(True)])


class PrintCellsTest(SimpleTestCase):
    """The print page's cells, number formats, totals and filter list."""

    def test_hidden_columns_stay_off_the_print(self):
        """A column with ``visible`` False is neither a header nor a cell."""
        report_data = {
            "columns": [
                {"name": "slug", "verbose_name": "Slug", "type": "text"},
                {"name": "secret", "verbose_name": "Secret", "type": "text", "visible": False},
            ],
            "data": {"slug": ["a"], "secret": ["x"]},
            "metadata": {"date_window": {"label": "All time"}},
        }
        response = ReportPrint(RequestFactory().get("/"), report_data, "Title").get_response()
        page = pq(response.content)
        self.assertEqual([th.text for th in page("thead th")], ["Slug"])
        self.assertEqual([td.text for td in page("tbody td")], ["a"])

    @override_settings(SLICK_REPORTING_SETTINGS={"NUMBER_FORMAT": {"decimal_places": 1, "thousands_separator": "'"}})
    def test_project_number_format(self):
        """A column without ``number_format`` uses the project's ``NUMBER_FORMAT``; one with it, its own."""
        self.assertEqual(
            json.loads(get_number_format({"type": "number"})),
            {"decimal_places": 1, "use_locale": True, "thousands_separator": "'"},
        )
        self.assertEqual(json.loads(get_number_format({"number_format": {"decimal_places": 3}})), {"decimal_places": 3})

    def test_format_cell(self):
        """None prints blank, numbers as the screen receives them, dates without seconds, text as is."""
        number = {"type": "number"}
        self.assertEqual(format_cell(None, number), "")
        self.assertEqual(format_cell(Decimal("164.285"), number), "164.285")
        self.assertEqual(format_cell(Decimal("10.00"), {"type": "DecimalField"}), "10")
        self.assertEqual(format_cell(1500, {"type": "IntegerField"}), "1500")
        self.assertEqual(format_cell(0.5, number), "0.5")
        self.assertEqual(format_cell(True, number), True)
        self.assertEqual(format_cell("0001", number), "0001")
        self.assertEqual(format_cell(1500, {"type": "text"}), 1500)
        self.assertEqual(format_cell(datetime.date(2026, 12, 1), {"type": "date"}), "2026-12-01")

    @override_settings(USE_TZ=True, TIME_ZONE="Africa/Cairo")
    def test_format_cell_local_time(self):
        """An aware datetime prints in the local time zone."""
        utc = datetime.datetime(2026, 11, 30, 22, 0, tzinfo=ZoneInfo("UTC"))
        self.assertEqual(format_cell(utc, {"type": "datetime"}), "2026-12-01 00:00")

    def test_totals(self):
        """Only summable number columns total; a report with none has no totals row."""
        columns = [
            {"name": "name", "type": "text", "is_summable": True},
            {"name": "debit", "type": "number", "is_summable": True},
            {"name": "balance", "type": "number", "is_summable": ""},
        ]
        rows = [{"name": "a", "debit": Decimal("1000"), "balance": 1}, {"name": "b", "debit": None, "balance": 2}]
        self.assertEqual(get_totals(columns, rows), [("", ""), ("1000", get_number_format(columns[1])), ("", "")])
        self.assertIsNone(get_totals(columns[2:], rows))

    def test_print_page_formats_with_the_screen_formatter(self):
        """Number headers and totals carry the screen's format, cells the raw number; slick's formatter runs on them."""
        report_data = {
            "columns": [
                {"name": "name", "verbose_name": "Name", "type": "text"},
                {"name": "quantity", "verbose_name": "Quantity", "type": "DecimalField", "is_summable": True},
                {"name": "value", "verbose_name": "Value", "type": "number", "is_summable": True,
                 "number_format": {"decimal_places": 2, "use_locale": True, "thousands_separator": ","}},
            ],
            "data": {"name": ["North"], "quantity": [Decimal("2.125")], "value": [Decimal("164.285")]},
            "metadata": {"date_window": {"label": "All time"}},
        }
        page = pq(ReportPrint(RequestFactory().get("/"), report_data, "Title").get_response().content)
        self.assertEqual([td.text for td in page("tbody td")], ["North", "2.125", "164.285"])
        number_format = {"decimal_places": 2, "use_locale": True, "thousands_separator": ","}
        self.assertEqual([page(th).attr("data-number-format") for th in page("thead th")], [None, None, json.dumps(number_format)])
        self.assertEqual(json.loads(page("tfoot td").eq(2).attr("data-number-format")), number_format)
        self.assertEqual(page("tfoot td").eq(2).text(), "164.285")
        self.assertIn("/static/slick_reporting/slick_reporting.js", [page(script).attr("src") for script in page("script")])

    def test_filters(self):
        """Filters list chosen values by label: choices by their label, lists joined; blanks, flags and dates skipped."""

        class Form(forms.Form):
            """A filter form with one field of each kind."""

            start_date = forms.DateField(required=False)
            pattern = forms.ChoiceField(choices=[("monthly", "Monthly")], required=False)
            names = forms.MultipleChoiceField(choices=[("a", "A"), ("b", "B")], required=False)
            remainder = forms.BooleanField(required=False)
            note = forms.CharField(required=False)
            empty = forms.MultipleChoiceField(choices=[("a", "A")], required=False)

        form = Form({"start_date": "2026-12-01", "pattern": "monthly", "names": ["a", "b"], "remainder": "on"})
        self.assertTrue(form.is_valid())
        printer = ReportPrint(None, {}, "", view=mock.Mock(form=form))
        self.assertEqual(printer.get_filters(), [("Pattern", "Monthly"), ("Names", "a, b")])
        self.assertEqual(ReportPrint(None, {}, "").get_filters(), [])


class ArabicCatalogueTest(SimpleTestCase):
    """The report page strings have Arabic translations."""

    def test_report_page_strings(self):
        """Each report page string reads in Arabic."""
        expected = {
            "Share": "مشاركة",
            "Copied!": "تم النسخ!",
            "All time": "كل الفترات",
            "Debit Value": "مدين",
            "Credit Value": "دائن",
            "Balance Value": "الرصيد",
            "Debit Qty": "كمية واردة",
            "Credit Qty": "كمية منصرفة",
            "Balance Qty": "رصيد الكمية",
            "product": "الصنف",
            "store": "المخزن",
            "Total": "الإجمالي",
            "Opening balance": "رصيد افتتاحي",
            "Yesterday": "أمس",
            "Last week": "الأسبوع الماضي",
            "Last 7 days": "آخر 7 أيام",
        }
        with translation.override("ar"):
            self.assertEqual({msgid: gettext(msgid) for msgid in expected}, expected)
            self.assertEqual(
                [
                    gettext("From %(start)s to %(end)s") % {"start": 1, "end": 2},
                    gettext("From %(start)s") % {"start": 1},
                    gettext("As of %(end)s") % {"end": 2},
                ],
                ["من 1 إلى 2", "من 1", "حتى 2"],
            )
