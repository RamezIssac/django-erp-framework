"""Browser tests of the sheet's page Save: one submit per page, header Enter, rows changed elsewhere. Run with ``--selenium=chrome``."""

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.test.selenium import SeleniumTestCase
from django.urls import reverse
from django.utils.timezone import now
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.wait import WebDriverWait

from .models import Client, Journal, JournalItem

User = get_user_model()

# Counts the page submits that went through, and keeps the page here.
COUNT_SUBMITS = """
window.__submits = 0;
document.addEventListener("submit", function (event) {
  if (!event.defaultPrevented) window.__submits++;
  event.preventDefault();
});
"""

# Each autosave send waits 300 ms before it goes out.
SLOW_AUTOSAVE = """
var grid = window.erpPrepopulatedGrid.Grid.prototype;
var post = grid.post;
grid.post = function (values) {
  var self = this;
  return new Promise(function (r) { setTimeout(r, 300); }).then(function () { return post.call(self, values); });
};
"""


@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class GridSaveBrowserTest(SeleniumTestCase, StaticLiveServerTestCase):
    """The sheet page sends one Save, Enter in a header box moves to the sheet, and Save keeps rows changed elsewhere."""

    headless = True
    available_apps = None

    def setUp(self):
        self.user = User.objects.create_superuser("super", None, "secret")
        for name in ("Client 1", "Client 2"):
            Client.objects.create(name=name, lastmod_user=self.user)
        self.journal = Journal.objects.create(data="journal 1", lastmod_user=self.user, date=now(), slug="j1")
        self.client.force_login(self.user)
        self.selenium.set_window_size(1400, 1000)
        # A page that sets the CSRF cookie: its favicon request then carries it and mints no other.
        self.selenium.get(self.live_server_url + reverse("erp_framework:login"))
        self.selenium.add_cookie({"name": "sessionid", "value": self.client.cookies["sessionid"].value})

    def wait_until(self, condition):
        """Wait up to 10 s until ``condition(driver)`` is true."""
        WebDriverWait(self.selenium, 10, poll_frequency=0.05).until(condition)

    def open_journal(self, tab="General"):
        """Load the journal's change page on one of its tabs."""
        url = reverse("erp_framework:reporting_tests_journal_change", args=(self.journal.pk,))
        self.selenium.get(self.live_server_url + url)
        self.selenium.find_element(By.XPATH, f"//button[@role='tab'][normalize-space()='{tab}']").click()

    def row_input(self, client_name, field):
        """A sheet row's input, found by the row's client."""
        client = Client.objects.get(name=client_name)
        entity = self.selenium.find_element(By.CSS_SELECTOR, f"input[name$='-client'][value='{client.pk}']")
        return entity.find_element(By.XPATH, f"./ancestor::tr//input[substring(@name, string-length(@name) - {len(field)})='-{field}']")

    def commit(self, client_name, value):
        """Type ``value`` over a row's data cell and leave the cell (fires change)."""
        cell = self.row_input(client_name, "data")
        cell.send_keys(Keys.CONTROL, "a")
        cell.send_keys(value, Keys.TAB)

    def status(self):
        """The sheet status line text."""
        return self.selenium.find_element(By.CSS_SELECTOR, ".erp-grid-status").get_attribute("textContent")

    def save_line(self, client_name, data):
        """Save a journal line, as an earlier visit would have."""
        client = Client.objects.get(name=client_name)
        return JournalItem.objects.create(
            journal=self.journal, client=client, data=data, lastmod_user=self.user, date=self.journal.date, slug="j1"
        )

    def test_second_save_is_dropped_while_the_first_is_on_its_way(self):
        self.open_journal()
        self.selenium.execute_script(COUNT_SUBMITS)
        self.selenium.execute_script("var f = document.getElementById('journal_form'); f.requestSubmit(); f.requestSubmit();")
        self.assertEqual(self.selenium.execute_script("return window.__submits;"), 1)
        # Back from the browser cache: Save works again.
        self.selenium.execute_script(
            "window.dispatchEvent(new PageTransitionEvent('pageshow')); document.getElementById('journal_form').requestSubmit();"
        )
        self.assertEqual(self.selenium.execute_script("return window.__submits;"), 2)

    def test_enter_in_a_header_box_moves_to_the_sheet(self):
        self.open_journal()
        # Header and sheet on one screen, as in a page without tabs.
        self.selenium.execute_script("document.querySelectorAll('.tab-pane').forEach(function (p) { p.classList.add('show', 'active'); });")
        self.selenium.execute_script(COUNT_SUBMITS)
        self.selenium.find_element(By.NAME, "slug").send_keys(Keys.ENTER)
        self.assertEqual(self.selenium.switch_to.active_element.get_attribute("name"), "date_0")
        self.selenium.find_element(By.NAME, "data").send_keys(Keys.ENTER)  # the last header input
        self.assertEqual(self.selenium.switch_to.active_element.get_attribute("name"), "journalitem_set-0-data")
        self.assertEqual(self.selenium.execute_script("return window.__submits;"), 0)

    def test_held_save_goes_out_once(self):
        """Save clicked twice while a row is saving: the page sends one Save after the row is saved."""
        self.open_journal("Journal items")
        self.selenium.execute_script(SLOW_AUTOSAVE + COUNT_SUBMITS)
        self.commit("Client 1", "typed here")
        self.selenium.execute_script("var b = document.getElementsByName('_save')[0]; b.click(); b.click();")
        self.wait_until(lambda d: d.execute_script("return window.__submits;") == 1)
        self.wait_until(lambda d: self.status() == "All changes saved")
        self.selenium.execute_script("return new Promise(function (r) { setTimeout(r, 500); });")
        self.assertEqual(self.selenium.execute_script("return window.__submits;"), 1)
        self.assertEqual(JournalItem.objects.get(client__name="Client 1").data, "typed here")

    def test_save_keeps_a_row_changed_elsewhere(self):
        self.save_line("Client 2", "loaded")
        self.open_journal("Journal items")
        self.commit("Client 1", "typed here")
        self.wait_until(lambda d: self.status() == "All changes saved")
        JournalItem.objects.filter(client__name="Client 2").update(data="repriced")

        self.selenium.find_element(By.NAME, "_save").click()
        self.wait_until(lambda d: "/change/" not in d.current_url)
        self.assertEqual(JournalItem.objects.get(client__name="Client 1").data, "typed here")
        self.assertEqual(JournalItem.objects.get(client__name="Client 2").data, "repriced")

    def test_autosave_makes_the_saved_value_the_cell_original(self):
        self.open_journal("Journal items")
        self.commit("Client 1", "typed here")
        self.wait_until(lambda d: self.status() == "All changes saved")
        name = self.row_input("Client 1", "data").get_attribute("name")
        self.assertEqual(self.selenium.find_element(By.NAME, f"initial-{name}").get_attribute("value"), "typed here")

    def test_autosave_refuses_a_row_changed_elsewhere(self):
        self.save_line("Client 2", "loaded")
        self.open_journal("Journal items")
        JournalItem.objects.filter(client__name="Client 2").update(data="repriced")
        self.commit("Client 2", "mine")
        self.wait_until(lambda d: self.status() == "1 rows not saved")
        self.assertIn("Changed by someone else", self.row_input("Client 2", "data").get_attribute("title"))
        self.assertEqual(JournalItem.objects.get(client__name="Client 2").data, "repriced")

    def test_save_after_autosave_keeps_the_number_the_document_got(self):
        """The suggested number is taken before the first autosave: the page Save keeps the next free one."""
        Journal.objects.create(data="journal 7", lastmod_user=self.user, date=now(), slug="7")
        self.selenium.get(self.live_server_url + reverse("erp_framework:reporting_tests_journal_add"))
        self.assertEqual(self.selenium.find_element(By.NAME, "slug").get_attribute("value"), "8")
        Journal.objects.create(data="journal 8", lastmod_user=self.user, date=now(), slug="8")

        self.selenium.find_element(By.XPATH, "//button[@role='tab'][normalize-space()='Journal items']").click()
        self.commit("Client 1", "typed here")
        self.wait_until(lambda d: self.status() == "All changes saved")
        self.assertEqual(self.selenium.find_element(By.NAME, "slug").get_attribute("value"), "9")
        self.selenium.find_element(By.NAME, "_save").click()
        self.wait_until(lambda d: "/add/" not in d.current_url and "/change/" not in d.current_url)
        self.assertEqual(sorted(Journal.objects.values_list("slug", flat=True)), ["7", "8", "9", "j1"])
