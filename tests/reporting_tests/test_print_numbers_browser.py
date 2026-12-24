"""Browser tests: the print page shows each number as the report screen does. Run with ``--selenium=chrome``."""

import datetime
from decimal import Decimal
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import modify_settings, override_settings
from django.test.selenium import SeleniumTestCase
from django.urls import reverse
from selenium.webdriver.common.by import By
from selenium.webdriver.support.wait import WebDriverWait

from .models import Client, Product, SimpleSales
from .reports import ClientDetailedStatement, ClientTotalBalance

# A table's cell texts by row and its footer texts by column index; the screen's footer cells carry the column name.
READ_TABLE = """
var table = document.querySelector(arguments[0]);
var names = Array.from(table.querySelectorAll('thead th'), function (th) { return th.dataset.id; });
var rows = Array.from(table.querySelectorAll('tbody tr'), function (tr) {
  return Array.from(tr.cells, function (td) { return td.textContent.trim(); });
});
var footer = {};
table.querySelectorAll('tfoot th[data-id], tfoot td').forEach(function (cell, i) {
  footer[cell.dataset.id ? names.indexOf(cell.dataset.id) : i] = cell.textContent.trim();
});
return {names: names, rows: rows, footer: footer};
"""


# A project's print footer holding a table of its own, its third cell under the report's number column.
SIGNATURE_FOOTER = (
    "<table class='signatures'><thead><tr><th>Signed</th><th>By</th><th>Address</th></tr></thead>"
    "<tbody><tr><td>Yes</td><td>Manager</td><td>123 Main St</td></tr></tbody></table>"
)


def footer_templates():
    """Return the TEMPLATES setting with ``slick_reporting/print_report_footer.html`` replaced by ``SIGNATURE_FOOTER``."""
    engine = settings.TEMPLATES[0]
    loaders = [
        ("django.template.loaders.locmem.Loader", {"slick_reporting/print_report_footer.html": SIGNATURE_FOOTER}),
        "django.template.loaders.filesystem.Loader",
        "django.template.loaders.app_directories.Loader",
    ]
    return [{**engine, "APP_DIRS": False, "OPTIONS": {**engine["OPTIONS"], "loaders": loaders}}]


def with_values(report, **values):
    """Patch ``report``'s results: each column in ``values`` gets that list of values."""
    original = report.get_report_results

    def results(view, for_print=False):
        """Return the report's results with ``values`` in place of the computed ones."""
        response = original(view, for_print)
        response["data"].update(values)
        return response

    return mock.patch.object(report, "get_report_results", results)


# The theme integration's base template loads slick's report scripts.
@modify_settings(INSTALLED_APPS={"prepend": "erp_framework.admin.jazzy_tabler_integration"})
@override_settings(ROOT_URLCONF="docs_tests.urls", USE_TZ=False)
class PrintNumbersBrowserTest(SeleniumTestCase, StaticLiveServerTestCase):
    """Cells and totals of a group report and a list report read the same on screen and on paper."""

    headless = True
    available_apps = None

    def setUp(self):
        """Two clients with a sale each; the browser logged in as a superuser, ``window.print`` stubbed."""
        user = get_user_model().objects.create_superuser("super", None, "secret")
        product = Product.objects.create(name="Rice", lastmod_user=user)
        for slug, name in (("1", "North Store"), ("2", "South Store")):
            client = Client.objects.create(name=name, lastmod_user=user)
            SimpleSales.objects.create(
                slug=slug, date=datetime.datetime(2026, 12, 1), client=client, product=product, quantity=1,
                price=Decimal("10"), lastmod_user=user,
            )
        self.client.force_login(user)
        self.selenium.set_window_size(1400, 1000)
        self.selenium.get(self.live_server_url + "/static/erp_framework/js/report_form_widgets.js")
        self.selenium.add_cookie({"name": "sessionid", "value": self.client.cookies["sessionid"].value})
        self.selenium.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": "window.print = function () {};"})

    def read_screen(self, report):
        """Open ``report`` and return its rendered table."""
        self.selenium.get(self.live_server_url + reverse("erp_framework:report", args=report) + "?start_date=2026-01-01")
        WebDriverWait(self.selenium, 10).until(
            lambda driver: driver.find_elements(By.CSS_SELECTOR, "[data-report-table] table tbody tr")
        )
        return self.selenium.execute_script(READ_TABLE, "[data-report-table] table")

    def read_print(self, report):
        """Open ``report``'s print page and return its table."""
        url = reverse("erp_framework:report", args=report) + "?start_date=2026-01-01&_export=print"
        self.selenium.get(self.live_server_url + url)
        return self.selenium.execute_script(READ_TABLE, "table:not(.signatures)")

    def assert_print_matches_screen(self, report, columns):
        """The print's cells and totals of ``columns`` read as the screen's."""
        screen, paper = self.read_screen(report), self.read_print(report)
        for name in columns:
            index = screen["names"].index(name)
            self.assertEqual([row[index] for row in paper["rows"]], [row[index] for row in screen["rows"]], name)
            if str(index) in screen["footer"]:
                self.assertEqual(paper["footer"][str(index)], screen["footer"][str(index)], name)
        return paper

    def test_group_report_rounds_as_the_screen(self):
        """A half cent rounds up on paper as on screen: 164.285 prints 164.29, the total 1,398.85."""
        with with_values(ClientTotalBalance, __balance__=[Decimal("164.285"), Decimal("1234.565")]):
            paper = self.assert_print_matches_screen(("client", "balances"), ["__balance__", "__total__"])
        self.assertEqual(sorted(row[2] for row in paper["rows"]), ["1,234.57", "164.29"])
        self.assertIn("1,398.85", paper["footer"].values())

    def test_list_report_keeps_the_screen_decimals(self):
        """A list report's decimal columns print as the screen shows them; its total keeps the number format."""
        values = {"quantity": [Decimal("2.125"), Decimal("1")], "value": [Decimal("164.285"), Decimal("10")]}
        with with_values(ClientDetailedStatement, **values), mock.patch.object(
            ClientDetailedStatement, "total_columns", ["quantity", "value"]
        ):
            paper = self.assert_print_matches_screen(("client", "clientdetailedstatement"), ["quantity", "price", "value"])
        self.assertIn("2.125", [row[4] for row in paper["rows"]])
        self.assertEqual([paper["footer"]["4"], paper["footer"]["6"]], ["3.13", "174.29"])

    def test_project_tables_keep_their_text(self):
        """A table in the project's print footer is left as written; the report table still formats."""
        with override_settings(TEMPLATES=footer_templates()), with_values(
            ClientTotalBalance, __balance__=[Decimal("164.285"), Decimal("1234.565")]
        ):
            paper = self.read_print(("client", "balances"))
            footer_text = self.selenium.find_element(By.CSS_SELECTOR, "table.signatures tbody").text
        self.assertEqual(footer_text, "Yes Manager 123 Main St")
        self.assertEqual(sorted(row[2] for row in paper["rows"]), ["1,234.57", "164.29"])

    @override_settings(SLICK_REPORTING_SETTINGS={"NUMBER_FORMAT": {"use_locale": False, "thousands_separator": " "}})
    def test_project_number_format(self):
        """Without the browser locale, print and screen both use the project's separator and rounding."""
        with with_values(ClientTotalBalance, __balance__=[Decimal("164.285"), Decimal("1234.565")]):
            self.assert_print_matches_screen(("client", "balances"), ["__balance__", "__total__"])

    def test_arabic_browser(self):
        """In an Arabic browser the print shows the screen's Arabic digits and separators."""
        self.selenium.execute_cdp_cmd("Emulation.setLocaleOverride", {"locale": "ar-EG"})
        self.addCleanup(self.selenium.execute_cdp_cmd, "Emulation.setLocaleOverride", {})
        with with_values(ClientTotalBalance, __balance__=[Decimal("164.285"), Decimal("1234.565")]):
            paper = self.assert_print_matches_screen(("client", "balances"), ["__balance__", "__total__"])
        self.assertIn("١٬٣٩٨٫٨٥", paper["footer"].values())
