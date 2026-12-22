"""Browser tests of sheet autosave retries and the save shortcuts. Run with ``--selenium=chrome``."""

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.test.selenium import SeleniumTestCase
from django.urls import reverse
from django.utils.timezone import now
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.wait import WebDriverWait

from .models import Client, Journal, JournalItem, Order, OrderLine, Product
from .test_admin import documented_app_order

User = get_user_model()

# Counts sends and fails each one with a network error while window.__failNetwork is set.
FAIL_NETWORK = """
window.__sends = 0;
window.__failNetwork = true;
var send = XMLHttpRequest.prototype.send;
XMLHttpRequest.prototype.send = function (body) {
  window.__sends++;
  window.__timeout = this.timeout;
  if (!window.__failNetwork) return send.call(this, body);
  var xhr = this;
  setTimeout(function () { xhr.dispatchEvent(new ProgressEvent("error")); });
};
"""

# Counts autosave sends.
COUNT_SENDS = """
window.__sends = 0;
var grid = window.erpPrepopulatedGrid.Grid.prototype;
var post = grid.post;
grid.post = function (values) {
  window.__sends++;
  return post.call(this, values);
};
"""

# Every autosave send answers 500.
FAIL_SERVER = """
window.__sends = 0;
window.erpPrepopulatedGrid.Grid.prototype.post = function () {
  window.__sends++;
  return Promise.resolve({ status: 500, data: null });
};
"""

# navigator.onLine follows window.__offline.
OFFLINE = """
window.__offline = true;
Object.defineProperty(navigator, "onLine", { configurable: true, get: function () { return !window.__offline; } });
"""

BACK_ONLINE = "window.__offline = false; window.__failNetwork = false; window.dispatchEvent(new Event('online'));"


@override_settings(ROOT_URLCONF="docs_tests.urls", USE_TZ=False, INSTALLED_APPS=documented_app_order())
class GridAutosaveBrowserTest(SeleniumTestCase, StaticLiveServerTestCase):
    """The sheet retries network failures, holds Save offline, and the Alt shortcuts press the buttons."""

    headless = True
    available_apps = None

    def setUp(self):
        user = User.objects.create_superuser("super", None, "secret")
        for name in ("Client 1", "Client 2"):
            Client.objects.create(name=name, lastmod_user=user)
        self.journal = Journal.objects.create(data="journal 1", lastmod_user=user, date=now(), slug="j1")
        self.client.force_login(user)
        self.selenium.set_window_size(1400, 1000)
        self.selenium.get(self.live_server_url + "/static/erp_framework/js/save_shortcuts.js")
        self.selenium.add_cookie({"name": "sessionid", "value": self.client.cookies["sessionid"].value})

    def wait_until(self, condition):
        """Wait up to 10 s until ``condition(driver)`` is true."""
        WebDriverWait(self.selenium, 10, poll_frequency=0.05).until(condition)

    def open(self, url_name, *args):
        """Load an admin page."""
        self.selenium.get(self.live_server_url + reverse(f"erp_framework:{url_name}", args=args))

    def open_journal(self, retry_delays):
        """Open the journal sheet's tab with short retry delays (ms)."""
        self.open("reporting_tests_journal_change", self.journal.pk)
        self.selenium.find_element(By.XPATH, "//button[@role='tab'][normalize-space()='Journal items']").click()
        self.selenium.execute_script(f"window.erpPrepopulatedGrid.network.retryDelays = {retry_delays};")

    def cell(self, index):
        """A row's data cell."""
        return self.selenium.find_element(By.NAME, f"journalitem_set-{index}-data")

    def commit(self, index, value):
        """Replace a row's data cell value and leave the cell (fires change)."""
        self.type_over(index, value)
        self.cell(index).send_keys(Keys.TAB)

    def type_over(self, index, value):
        """Select a row's data cell content and type ``value`` over it."""
        self.cell(index).send_keys(Keys.CONTROL, "a")
        self.cell(index).send_keys(value)

    def wait_for_status(self, text):
        """Wait until the sheet status line contains ``text``."""
        self.wait_until(lambda d: text in self.status(d))

    def status(self, driver):
        """The sheet status line text (also when its tab is hidden)."""
        return driver.find_element(By.CSS_SELECTOR, ".erp-grid-status").get_attribute("textContent")

    def row_classes(self, index):
        """The class list of a sheet row."""
        return self.cell(index).find_element(By.XPATH, "./ancestor::tr").get_attribute("class")

    def press_alt(self, key):
        """Press Alt+key."""
        ActionChains(self.selenium).key_down(Keys.ALT).send_keys(key).key_up(Keys.ALT).perform()

    def pause(self):
        """Let the page run for half a second (time to navigate, retry or submit)."""
        self.selenium.execute_script("return new Promise(function (r) { setTimeout(r, 500); });")

    def item(self, client_name):
        """The saved journal line of a client."""
        return JournalItem.objects.get(journal=self.journal, client__name=client_name)

    def test_network_failure_waits_then_saves_when_online(self):
        self.open_journal([60000])
        self.selenium.execute_script(FAIL_NETWORK)
        self.commit(0, "typed offline")
        self.wait_for_status("Connection lost, retrying…")
        self.assertIn("erp-row-offline", self.row_classes(0))
        self.assertNotIn("erp-row-error", self.row_classes(0))

        self.selenium.execute_script(BACK_ONLINE)
        self.wait_for_status("All changes saved")
        self.assertEqual(self.item("Client 1").data, "typed offline")
        self.assertEqual(self.selenium.execute_script("return window.__sends"), 2)
        self.assertEqual(self.selenium.execute_script("return window.__timeout"), 20000)
        self.assertNotIn("erp-row-offline", self.row_classes(0))

    def test_rows_keep_their_order_behind_a_waiting_row(self):
        self.open_journal([60000])
        self.selenium.execute_script(FAIL_NETWORK)
        self.commit(0, "first")
        self.wait_for_status("Connection lost, retrying…")
        self.commit(1, "second")
        self.assertIn("erp-row-dirty", self.row_classes(1))

        self.selenium.execute_script(BACK_ONLINE)
        self.wait_for_status("All changes saved")
        first, second = self.item("Client 1"), self.item("Client 2")
        self.assertEqual((first.data, second.data), ("first", "second"))
        self.assertLess(first.pk, second.pk)

    def test_validation_error_is_not_retried(self):
        self.open_journal([100])
        self.selenium.execute_script(COUNT_SENDS)
        # Over data's max_length of 100; the browser's maxlength would cut typed text.
        self.selenium.execute_script(
            "var cell = arguments[0]; cell.value = 'x'.repeat(101);"
            "cell.dispatchEvent(new Event('change', { bubbles: true }));",
            self.cell(0),
        )
        self.wait_for_status("1 rows not saved")
        self.assertIn("erp-row-error", self.row_classes(0))
        self.assertNotIn("Connection lost", self.status(self.selenium))
        self.pause()
        self.assertEqual(self.selenium.execute_script("return window.__sends"), 1)

    def test_a_rejected_row_waiting_on_the_network_is_not_counted_as_rejected(self):
        self.open_journal([60000])
        self.selenium.execute_script(
            "var cell = arguments[0]; cell.value = 'x'.repeat(101);"
            "cell.dispatchEvent(new Event('change', { bubbles: true }));",
            self.cell(0),
        )
        self.wait_for_status("1 rows not saved")
        self.selenium.execute_script(FAIL_NETWORK)
        self.commit(0, "fixed")
        self.wait_for_status("Connection lost, retrying…")
        self.assertNotIn("rows not saved", self.status(self.selenium))

    def test_server_error_is_retried_then_shown_as_an_error(self):
        self.open_journal([50, 50])
        self.selenium.execute_script(FAIL_SERVER)
        self.commit(0, "server down")
        self.wait_for_status("1 rows not saved")
        self.assertEqual(self.selenium.execute_script("return window.__sends"), 3)
        self.assertIn("erp-row-error", self.row_classes(0))

    def test_save_waits_while_offline(self):
        self.open("reporting_tests_journal_change", self.journal.pk)
        self.selenium.execute_script(OFFLINE)
        slug = self.selenium.find_element(By.NAME, "slug")
        slug.clear()
        slug.send_keys("saved-after-reconnect")
        change_url = self.selenium.current_url
        self.selenium.find_element(By.NAME, "_save").click()
        self.wait_for_status("Connection lost, retrying…")
        self.assertEqual(self.selenium.current_url, change_url)

        self.selenium.execute_script(BACK_ONLINE)
        self.wait_until(lambda d: d.current_url.endswith(reverse("erp_framework:reporting_tests_journal_changelist")))
        self.journal.refresh_from_db()
        self.assertEqual(self.journal.slug, "saved-after-reconnect")

    def test_save_waits_for_a_row_waiting_on_the_network(self):
        self.open_journal([60000])
        self.selenium.execute_script(FAIL_NETWORK)
        self.commit(0, "sent before the page")
        self.wait_for_status("Connection lost, retrying…")
        change_url = self.selenium.current_url
        self.selenium.find_element(By.NAME, "_save").click()
        self.pause()
        self.assertEqual(self.selenium.current_url, change_url)

        self.selenium.execute_script(BACK_ONLINE)
        self.wait_until(lambda d: d.current_url.endswith(reverse("erp_framework:reporting_tests_journal_changelist")))
        self.assertEqual(self.item("Client 1").data, "sent before the page")

    def test_alt_e_saves_the_edited_cell_and_the_page(self):
        self.open_journal([60000])
        self.type_over(0, "via alt+e")  # still in the cell, not committed
        self.press_alt("e")
        self.wait_until(lambda d: d.current_url.endswith(reverse("erp_framework:reporting_tests_journal_changelist")))
        self.assertEqual(self.item("Client 1").data, "via alt+e")

    def test_alt_e_commits_the_cell_before_saving(self):
        self.open_journal([60000])
        self.selenium.execute_script(FAIL_NETWORK)
        self.type_over(0, "queued by alt+e")
        change_url = self.selenium.current_url
        self.press_alt("e")
        self.wait_for_status("Connection lost, retrying…")
        self.assertEqual(self.selenium.current_url, change_url)

    def test_a_document_without_a_number_keeps_its_rows_through_a_lost_connection(self):
        product = Product.objects.create(name="Product 1", lastmod_user=User.objects.get())
        order = Order.objects.create(date_placed=now(), client=Client.objects.get(name="Client 1"))
        self.open("reporting_tests_order_change", order.pk)
        for tab in self.selenium.find_elements(By.XPATH, "//button[@role='tab'][normalize-space()!='General']"):
            tab.click()
        self.selenium.execute_script("window.erpPrepopulatedGrid.network.retryDelays = [60000];")
        self.selenium.execute_script(FAIL_NETWORK + OFFLINE)
        quantity = self.selenium.find_element(By.NAME, "orderline_set-0-quantity")
        quantity.send_keys(Keys.CONTROL, "a")
        quantity.send_keys("3", Keys.TAB)
        self.wait_for_status("Connection lost, retrying…")
        change_url = self.selenium.current_url
        self.press_alt("e")
        self.pause()
        self.assertEqual(self.selenium.current_url, change_url)
        self.assertFalse(OrderLine.objects.exists())

        self.selenium.execute_script(BACK_ONLINE)
        self.wait_until(lambda d: d.current_url.endswith(reverse("erp_framework:reporting_tests_order_changelist")))
        line = OrderLine.objects.get(order=order)
        self.assertEqual((line.product, line.quantity), (product, 3))

    def test_alt_c_and_alt_n_on_an_entity_form(self):

        client = Client.objects.get(name="Client 1")
        change_path = reverse("erp_framework:reporting_tests_client_change", args=(client.pk,))
        self.open("reporting_tests_client_change", client.pk)
        self.assertEqual(self.selenium.find_element(By.NAME, "_continue").get_attribute("aria-keyshortcuts"), "Alt+C")
        self.selenium.find_element(By.NAME, "name").send_keys(" renamed")
        self.press_alt("c")
        self.wait_until(lambda d: Client.objects.filter(name="Client 1 renamed").exists())
        self.wait_until(lambda d: d.current_url.endswith(change_path))

        self.open("reporting_tests_client_add")
        self.selenium.find_element(By.NAME, "name").send_keys("Client 3")
        self.press_alt("n")
        self.wait_until(lambda d: Client.objects.filter(name="Client 3").exists())
        add_path = reverse("erp_framework:reporting_tests_client_add")
        self.wait_until(lambda d: d.current_url.endswith(add_path))
