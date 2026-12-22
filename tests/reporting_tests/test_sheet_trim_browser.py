"""Browser tests of ``trim_trailing_zeros`` and of numbers in a right-to-left sheet. Run with ``--selenium=chrome``."""

import datetime
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.test.selenium import SeleniumTestCase
from django.urls import reverse
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.wait import WebDriverWait

from .admin import JournalItemInline
from .models import Client, Journal, JournalItem
from .test_grid_save_browser import SLOW_AUTOSAVE

User = get_user_model()

# True when the minus of the first totals value is drawn left of its digits.
MINUS_IN_FRONT = """
var text = document.querySelector('.erp-grid-total-value').firstChild;
function x(i) { var r = document.createRange(); r.setStart(text, i); r.setEnd(text, i + 1); return r.getBoundingClientRect().left; }
return text.data.charAt(0) === '-' && x(0) < x(text.data.length - 1);
"""


class SheetBrowserTestCase(SeleniumTestCase, StaticLiveServerTestCase):
    """Journal sheet with ``value`` as a number cell; subclasses set ``trim`` and ``computed``."""

    headless = True
    available_apps = None
    trim = True
    computed = {}

    def setUp(self):
        for patcher in (
            patch.object(JournalItemInline, "computed_fields", self.computed),
            patch.object(JournalItemInline, "total_fields", ("value",)),
            patch.object(JournalItemInline, "trim_trailing_zeros", self.trim),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.user = User.objects.create_superuser("super", None, "secret")
        for name in ("Client 1", "Client 2"):
            Client.objects.create(name=name, lastmod_user=self.user)
        date = datetime.datetime(2026, 12, 22, 10, 0)
        self.journal = Journal.objects.create(data="journal 1", lastmod_user=self.user, date=date, slug="j1")
        JournalItem.objects.create(
            journal=self.journal, client=Client.objects.get(name="Client 1"), value=Decimal("165.00"),
            lastmod_user=self.user, date=date, slug="j1",
        )
        self.client.force_login(self.user)
        self.selenium.set_window_size(1400, 1000)
        # A page that sets the CSRF cookie: its favicon request then carries it and mints no other.
        self.selenium.get(self.live_server_url + reverse("erp_framework:login"))
        self.selenium.add_cookie({"name": "sessionid", "value": self.client.cookies["sessionid"].value})

    def wait_until(self, condition):
        """Wait up to 10 s until ``condition(driver)`` is true."""
        WebDriverWait(self.selenium, 10, poll_frequency=0.05).until(condition)

    def open_sheet(self):
        """Load the journal's change page on its sheet tab."""
        url = reverse("erp_framework:reporting_tests_journal_change", args=(self.journal.pk,))
        self.selenium.get(self.live_server_url + url)
        self.selenium.find_element(By.XPATH, "//button[@role='tab'][normalize-space()='Journal items']").click()

    def cell(self, client_name, field="value"):
        """A sheet row's input, found by the row's client."""
        client = Client.objects.get(name=client_name)
        entity = self.selenium.find_element(By.CSS_SELECTOR, f"input[name$='-client'][value='{client.pk}']")
        return entity.find_element(By.XPATH, f"./ancestor::tr//input[substring(@name, string-length(@name) - {len(field)})='-{field}']")

    def total(self):
        """The text of the sheet's ``value`` total."""
        return self.selenium.find_element(By.CSS_SELECTOR, "[data-total=value]").text

    def type_into(self, cell, text, leave=True):
        """Type ``text`` over ``cell``, then leave it (fires change and autosave)."""
        cell.click()
        cell.send_keys(Keys.CONTROL, "a")
        cell.send_keys(text, *([Keys.TAB] if leave else []))

    def wait_saved(self):
        """Wait until the sheet reports every row saved."""
        self.wait_until(lambda d: d.find_element(By.CSS_SELECTOR, ".erp-grid-status").text == "All changes saved")

    def saved_value(self, client_name):
        """The saved ``value`` of a client's row."""
        return JournalItem.objects.get(client__name=client_name).value


@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class TrimZerosOnBrowserTest(SheetBrowserTestCase):
    """Option on: loaded cells and totals read trimmed, typed values read trimmed once saved."""

    def test_loaded_values_and_totals(self):
        self.open_sheet()
        self.assertEqual(self.cell("Client 1").get_attribute("value"), "165")
        self.assertEqual(self.cell("Client 2").get_attribute("value"), "0")
        self.assertEqual(self.total(), "165")

    def test_typed_values_read_trimmed_after_the_save(self):
        self.open_sheet()
        for typed, shown, saved in (
            ("1.54", "1.54", "1.54"),
            ("1.5", "1.5", "1.50"),
            (".5", "0.5", "0.50"),
            ("1.50", "1.5", "1.50"),
            ("١.٥", "1.5", "1.50"),
            ("-4.30", "-4.3", "-4.30"),
        ):
            with self.subTest(typed=typed):
                cell = self.cell("Client 2")
                self.type_into(cell, typed, leave=False)
                self.assertEqual(cell.get_attribute("value"), typed)  # still in the box
                cell.send_keys(Keys.TAB)
                self.wait_until(lambda d: cell.get_attribute("value") == shown)
                self.wait_saved()
                self.assertEqual(self.saved_value("Client 2"), Decimal(saved))

    def test_cell_entered_again_reads_trimmed_once_left(self):
        self.open_sheet()
        self.selenium.execute_script(SLOW_AUTOSAVE)
        cell = self.cell("Client 2")
        self.type_into(cell, "2.50")
        cell.click()  # back in the box before the save answers
        self.wait_saved()
        self.assertEqual(cell.get_attribute("value"), "2.50")
        cell.send_keys(Keys.TAB)
        self.assertEqual(cell.get_attribute("value"), "2.5")

    def test_newer_text_survives_a_save_in_flight(self):
        self.open_sheet()
        self.selenium.execute_script(SLOW_AUTOSAVE)
        cell = self.cell("Client 2")
        self.type_into(cell, "1.50")
        self.type_into(cell, "2.25")
        self.wait_saved()
        self.assertEqual(cell.get_attribute("value"), "2.25")
        self.assertEqual(self.saved_value("Client 2"), Decimal("2.25"))

    def test_untouched_cell_takes_a_value_changed_elsewhere_and_save_keeps_it(self):
        self.open_sheet()
        JournalItem.objects.filter(client__name="Client 1").update(value=Decimal("170.50"))
        self.type_into(self.cell("Client 1", "data"), "typed here")
        self.wait_saved()
        self.assertEqual(self.cell("Client 1").get_attribute("value"), "170.5")
        self.selenium.find_element(By.NAME, "_save").click()
        self.wait_until(lambda d: "/change/" not in d.current_url)
        self.assertEqual(self.saved_value("Client 1"), Decimal("170.50"))
        self.assertEqual(JournalItem.objects.get(client__name="Client 1").data, "typed here")


    def test_original_typed_back_takes_a_value_changed_elsewhere(self):
        """165.00 typed over 165 posts the original: the cell shows the value saved elsewhere and Save keeps it."""
        self.open_sheet()
        JournalItem.objects.filter(client__name="Client 1").update(value=Decimal("170.50"))
        self.type_into(self.cell("Client 1"), "165.00")
        self.wait_saved()
        self.assertEqual(self.cell("Client 1").get_attribute("value"), "170.5")
        self.selenium.find_element(By.NAME, "_save").click()
        self.wait_until(lambda d: "/change/" not in d.current_url)
        self.assertEqual(self.saved_value("Client 1"), Decimal("170.50"))

@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class TrimZerosOffBrowserTest(SheetBrowserTestCase):
    """Option off: the sheet reads as before."""

    trim = False

    def test_loaded_typed_and_totals_keep_their_zeros(self):
        self.open_sheet()
        self.assertEqual(self.cell("Client 1").get_attribute("value"), "165.00")
        self.assertEqual(self.total(), "165.00")
        cell = self.cell("Client 2")
        self.type_into(cell, "1.5")
        self.wait_saved()
        self.assertEqual(cell.get_attribute("value"), "1.5")
        self.assertEqual(self.total(), "166.50")


@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class TrimZerosComputedBrowserTest(SheetBrowserTestCase):
    """Option on: computed cells read trimmed."""

    computed = {"value": "0 - 11453.3"}

    def test_computed_cells_and_totals(self):
        self.open_sheet()
        self.assertEqual(self.cell("Client 1").get_attribute("value"), "-11453.3")
        self.assertEqual(self.total(), "-22906.6")


@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False, LANGUAGE_CODE="ar")
class RightToLeftNumbersBrowserTest(SheetBrowserTestCase):
    """In a right-to-left sheet numbers read left to right, the minus in front, with the option on or off."""

    computed = {"value": "0 - 11453.3"}

    def check_minus_in_front(self, total):
        self.open_sheet()
        self.assertEqual(self.selenium.find_element(By.TAG_NAME, "html").get_attribute("dir"), "rtl")
        self.assertEqual(self.total(), total)
        self.assertTrue(self.selenium.execute_script(MINUS_IN_FRONT))
        cell = self.cell("Client 1")
        self.assertEqual(cell.value_of_css_property("direction"), "ltr")
        self.assertEqual(cell.value_of_css_property("text-align"), "left")

    def test_option_on(self):
        self.check_minus_in_front("-22906.6")

    def test_option_off(self):
        with patch.object(JournalItemInline, "trim_trailing_zeros", False):
            self.check_minus_in_front("-22906.60")
