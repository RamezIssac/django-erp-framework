"""Browser tests of the search field on the reports page. Run with ``--selenium=chrome``."""

from unittest import mock
from urllib.parse import urlparse

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import modify_settings, override_settings
from django.test.selenium import SeleniumTestCase
from django.urls import reverse
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.wait import WebDriverWait

from .reports import ClientDatedStatement, ProductTotalSales

GROUPS = [
    {"title": "حسابات العملاء", "reports": ["client.clientdetailedstatement", "client.balances"]},
    {"title": "Sales", "reports": ["product.total_sales"]},
]


@modify_settings(INSTALLED_APPS={"prepend": "erp_framework.admin.jazzy_tabler_integration"})
@override_settings(ROOT_URLCONF="docs_tests.urls", ERP_FRAMEWORK_SETTINGS={"report_menu_groups": GROUPS})
class ReportSearchBrowserTest(SeleniumTestCase, StaticLiveServerTestCase):
    """Typing in the search field folds Arabic spelling variants, needs every word, and drives Enter and Escape."""

    headless = True
    available_apps = None

    def setUp(self):
        """Log the browser in as a superuser and give two reports Arabic descriptions."""
        for report, text in (
            (ClientDatedStatement, "رصيدُ كلِّ عميلٍ في نهاية المدة على الحساب"),
            (ProductTotalSales, "إجمالي مبيعات الأصناف بالكميــة"),
        ):
            patcher = mock.patch.object(report, "report_description", text)
            patcher.start()
            self.addCleanup(patcher.stop)
        user = get_user_model().objects.create_superuser("super", None, "secret")
        self.client.force_login(user)
        self.selenium.set_window_size(1400, 1000)
        self.selenium.get(self.live_server_url + "/static/erp_framework/js/report_search.js")
        self.selenium.add_cookie({"name": "sessionid", "value": self.client.cookies["sessionid"].value})

    def open_reports(self):
        """Open the reports page and return its search field once the script shows it."""
        self.selenium.get(self.live_server_url + reverse("erp_framework:reports"))
        field = self.selenium.find_element(By.CSS_SELECTOR, ".report-search input")
        WebDriverWait(self.selenium, 10).until(lambda driver: field.is_displayed())
        return field

    def search(self, field, text):
        """Type ``text`` into an emptied field; return the shown report titles, the shown group count and the status."""
        field.send_keys(Keys.CONTROL, "a", Keys.DELETE)
        field.send_keys(text)
        return self.selenium.execute_script(
            "var shown = function (s) { return Array.from(document.querySelectorAll(s)).filter(function (e) { return !e.closest('[hidden]'); }); };"
            "return [shown('.report-group a.list-group-item strong').map(function (e) { return e.textContent; }),"
            " shown('.report-group').length, document.querySelector('.report-search [role=status]').textContent];"
        )

    def test_arabic_spelling_variants_tatweel_and_diacritics_match(self):
        """ة and ه, أ إ آ and ا, ى and ي match both ways; tatweel and diacritics are ignored in the text and the query."""
        field = self.open_reports()
        for query in ("المده", "رصيد كل عميل", "رَصــيد", "علي الحساب", "الاصناف", "اجمالى", "آلأصناف", "بالكمية"):
            with self.subTest(query=query):
                titles = self.search(field, query)[0]
                self.assertEqual(len(titles), 1, titles)
                self.assertIn(titles[0], ("Client dated statement", "Product Sales"))
        self.assertEqual(self.search(field, "المده")[0], ["Client dated statement"])
        self.assertEqual(self.search(field, "اجمالى")[0], ["Product Sales"])

    def test_every_word_in_any_order_and_a_group_title_keeps_its_group(self):
        """All words must be found across the group title, title and description; a group title hit keeps the group."""
        field = self.open_reports()
        self.assertEqual(self.search(field, "STATEMENT العملاء"), [["Client statement"], 1, "Reports found: 1"])
        self.assertEqual(self.search(field, "عملاء"), [["Client statement", "Clients Balances"], 1, "Reports found: 2"])

    def test_no_hit_says_so_and_escape_brings_everything_back(self):
        """A query without a hit hides every group and says so; Escape clears the field and the status."""
        field = self.open_reports()
        everything = self.search(field, "")
        self.assertEqual(self.search(field, "zzz"), [[], 0, "No report matches your search."])
        field.send_keys(Keys.ESCAPE)
        self.assertEqual(field.get_attribute("value"), "")
        self.assertEqual(self.search(field, ""), everything)
        self.assertEqual(everything[2], "")

    def test_enter_opens_the_report_when_one_is_left(self):
        """Enter does nothing with two hits and opens the lone hit."""
        field = self.open_reports()
        self.search(field, "العملاء")
        field.send_keys(Keys.ENTER)
        self.assertTrue(self.selenium.current_url.endswith(reverse("erp_framework:reports")))
        self.search(field, "المده")
        field.send_keys(Keys.ENTER)
        report = reverse("erp_framework:report", args=("client", "clientdatedstatement"))
        WebDriverWait(self.selenium, 10).until(lambda driver: urlparse(driver.current_url).path == report)

    def test_field_has_the_focus_on_a_desktop_and_none_under_touch(self):
        """The field takes the focus with a fine pointer and stays unfocused when the pointer is coarse."""
        field = self.open_reports()
        self.assertEqual(self.selenium.switch_to.active_element, field)
        self.selenium.execute_cdp_cmd("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 1})
        self.selenium.execute_cdp_cmd("Emulation.setEmitTouchEventsForMouse", {"enabled": True, "configuration": "mobile"})
        field = self.open_reports()
        self.assertTrue(self.selenium.execute_script("return matchMedia('(pointer: coarse)').matches"))
        self.assertNotEqual(self.selenium.switch_to.active_element, field)
