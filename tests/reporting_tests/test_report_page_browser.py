"""Browser tests of the report filter form: date presets, whole days as dates, required filter errors. Run with ``--selenium=chrome``."""

import datetime
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import modify_settings, override_settings
from django.test.selenium import SeleniumTestCase
from django.urls import reverse
from selenium.webdriver.common.by import By
from selenium.webdriver.support.wait import WebDriverWait

from .models import Client
from .reports import ClientDatedStatement

# The preset ranges for a week starting on Saturday (6), as YYYY-MM-DD pairs.
PRESET_RANGES = """
var presets = window.erpReportFormWidgets.presets, out = {};
Object.keys(presets).forEach(function (key) {
  out[key] = presets[key](6).map(function (day) { return day.format("YYYY-MM-DD HH:mm:ss"); });
});
return out;
"""


# The theme integration's base template loads slick's report scripts; its navbar links to the docs.
@modify_settings(INSTALLED_APPS={"prepend": "erp_framework.admin.jazzy_tabler_integration"})
@override_settings(ROOT_URLCONF="docs_tests.urls", USE_TZ=False)
class ReportFormBrowserTest(SeleniumTestCase, StaticLiveServerTestCase):
    """The date picker's presets and date-only values, and the required filter message, in a browser."""

    headless = True
    available_apps = None

    def setUp(self):
        """Log the browser in as a superuser."""
        user = get_user_model().objects.create_superuser("super", None, "secret")
        self.north = Client.objects.create(name="North Store", lastmod_user=user)
        self.client.force_login(user)
        self.selenium.set_window_size(1400, 1000)
        self.selenium.get(self.live_server_url + "/static/erp_framework/js/report_form_widgets.js")
        self.selenium.add_cookie({"name": "sessionid", "value": self.client.cookies["sessionid"].value})

    def open_statement(self):
        """Open the dated statement and wait for the date picker."""
        self.selenium.get(self.live_server_url + reverse("erp_framework:report", args=("client", "clientdatedstatement")))
        WebDriverWait(self.selenium, 10).until(
            lambda driver: driver.execute_script("return !!jQuery('[name=start_date]').data('daterangepicker')")
        )

    def value(self, name):
        """Return the value of the form input ``name``."""
        return self.selenium.find_element(By.NAME, name).get_attribute("value")

    def test_presets_follow_the_first_day_of_the_week(self):
        """Yesterday, last week and last 7 days are whole days; the weeks start on the given first day."""
        self.open_statement()
        ranges = self.selenium.execute_script(PRESET_RANGES)
        today = datetime.date.today()
        week_start = today - datetime.timedelta(days=(today.weekday() + 1 - 6) % 7)
        yesterday = today - datetime.timedelta(days=1)
        last_week = week_start - datetime.timedelta(days=7)

        def whole(start, end):
            return [f"{start} 00:00:00", f"{end} 23:59:59"]

        self.assertEqual(ranges["yesterday"], whole(yesterday, yesterday))
        self.assertEqual(ranges["this_week"], whole(week_start, week_start + datetime.timedelta(days=6)))
        self.assertEqual(ranges["last_week"], whole(last_week, last_week + datetime.timedelta(days=6)))
        self.assertEqual(ranges["last_7_days"], whole(today - datetime.timedelta(days=6), today))

    def test_whole_days_show_as_dates(self):
        """The default whole-day period and an applied preset show dates without a time; a partial day keeps it."""
        self.open_statement()
        self.assertRegex(self.value("start_date"), r"^\d{4}-\d{2}-\d{2}$")
        self.selenium.find_element(By.NAME, "start_date").click()
        self.selenium.find_element(By.CSS_SELECTOR, ".daterangepicker .ranges li[data-range-key='Yesterday']").click()
        yesterday = str(datetime.date.today() - datetime.timedelta(days=1))
        self.assertEqual((self.value("start_date"), self.value("end_date")), (yesterday, yesterday))
        self.selenium.execute_script(
            "var widgets = window.erpReportFormWidgets, $ = jQuery;"
            "widgets.writeRange($('[name=start_date]'), $('[name=end_date]'),"
            " moment('2026-12-01 06:00:00'), moment('2026-12-01 18:00:00'), 'YYYY-MM-DD HH:mm:ss');"
        )
        self.assertEqual((self.value("start_date"), self.value("end_date")), ("2026-12-01 06:00:00", "2026-12-01 18:00:00"))

    def test_required_filter_message(self):
        """Filter with no client shows the required message under the client field, and the next Filter clears it."""
        with mock.patch.object(ClientDatedStatement, "required_filters", ("client_id",)):
            self.open_statement()
            self.selenium.find_element(By.CSS_SELECTOR, "[data-get-results-button]").click()
            WebDriverWait(self.selenium, 10).until(
                lambda driver: driver.find_elements(By.CSS_SELECTOR, "[data-erp-form-error]")
            )
            error = self.selenium.find_element(By.CSS_SELECTOR, "[data-erp-form-error]")
            self.assertEqual(error.text, "This field is required.")
            self.assertEqual(
                error.find_element(By.XPATH, "..").find_element(By.NAME, "client_id").get_attribute("name"), "client_id"
            )
            self.selenium.execute_script(f"jQuery('[name=client_id]').val(['{self.north.pk}'])")
            self.selenium.find_element(By.CSS_SELECTOR, "[data-get-results-button]").click()
            WebDriverWait(self.selenium, 10).until(lambda driver: driver.find_elements(By.CSS_SELECTOR, "[data-report-table] table"))
            self.assertEqual(self.selenium.find_elements(By.CSS_SELECTOR, "[data-erp-form-error]"), [])
