"""Select2 and the date range picker on the report filter form, and their ``report_form_widgets`` settings."""

import json

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import translation
from pyquery import PyQuery as pq

REPORT_URL = ("client", "clientsalesmonthlyseries")


def widget_settings(**report_form_widgets):
    """Override ``ERP_FRAMEWORK_SETTINGS["report_form_widgets"]`` with the given widgets."""
    return override_settings(ERP_FRAMEWORK_SETTINGS={"report_form_widgets": report_form_widgets})


@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class ReportFormWidgetsTest(TestCase):
    """The report page loads the widget assets, the init script and the config; the settings turn off, replace and tune each widget."""

    @classmethod
    def setUpTestData(cls):
        """A superuser to open the report page."""
        cls.user = get_user_model().objects.create_superuser("super", None, "secret")

    def get_page(self):
        """Return the report page as ``(deferred scripts, stylesheets, config)``."""
        self.client.force_login(self.user)
        response = self.client.get(reverse("erp_framework:report", args=REPORT_URL))
        self.assertEqual(response.status_code, 200)
        page = pq(response.content)
        scripts = [script.get("src") for script in page("script[defer]")]
        stylesheets = [link.get("href") for link in page("link[rel=stylesheet]")]
        return scripts, stylesheets, json.loads(page("#erp-report-form-widgets").text())

    def test_page_loads_both_widgets(self):
        """The page loads both widgets' assets, the init script last, and the default options."""
        scripts, stylesheets, config = self.get_page()
        for src in (
            "/static/erp_framework/js/select2_compat.js",
            "/static/admin/js/vendor/select2/select2.full.min.js",
            "https://cdn.jsdelivr.net/npm/daterangepicker@3.1.0/daterangepicker.min.js",
            "/static/erp_framework/js/report_form_widgets.js",
        ):
            self.assertIn(src, scripts)
        self.assertEqual(scripts[-1], "/static/erp_framework/js/report_form_widgets.js")
        self.assertIn("/static/admin/css/vendor/select2/select2.min.css", stylesheets)
        self.assertIn("/static/erp_framework/css/daterangepicker.css", stylesheets)
        self.assertEqual(config["select2"]["options"], {"width": "100%", "dir": "ltr", "language": "en"})
        self.assertEqual(config["date_range"]["presets"][0], ["today", "Today"])
        self.assertEqual(
            config["date_range"]["options"],
            {
                "autoUpdateInput": False,
                "showDropdowns": True,
                "opens": "right",
                "locale": {
                    "format": "YYYY-MM-DD HH:mm:ss",
                    "applyLabel": "Apply",
                    "cancelLabel": "Cancel",
                    "customRangeLabel": "Custom range",
                    "daysOfWeek": ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
                    "monthNames": [
                        "January", "February", "March", "April", "May", "June",
                        "July", "August", "September", "October", "November", "December",
                    ],
                    "firstDay": 0,
                    "direction": "ltr",
                },
            },
        )

    def test_language_without_select2_translation(self):
        """A language select2 does not translate gets no ``language`` option and no i18n file."""
        with translation.override("tlh"):
            scripts, _, config = self.get_page()
        self.assertEqual(config["select2"]["options"], {"width": "100%", "dir": "ltr"})
        self.assertFalse([src for src in scripts if "/i18n/" in src])

    def test_arabic_is_right_to_left(self):
        """Arabic loads select2's Arabic file and gives both widgets a right-to-left, translated config."""
        with translation.override("ar"):
            scripts, _, config = self.get_page()
        self.assertIn("/static/admin/js/vendor/select2/i18n/ar.js", scripts)
        self.assertEqual(config["select2"]["options"]["dir"], "rtl")
        locale = config["date_range"]["options"]["locale"]
        self.assertEqual((locale["direction"], locale["applyLabel"], locale["monthNames"][0]), ("rtl", "تطبيق", "يناير"))
        self.assertEqual(
            config["date_range"]["presets"],
            [
                ["today", "اليوم"],
                ["yesterday", "أمس"],
                ["this_week", "هذا الأسبوع"],
                ["last_week", "الأسبوع الماضي"],
                ["last_7_days", "آخر 7 أيام"],
                ["this_month", "هذا الشهر"],
                ["last_month", "الشهر الماضي"],
                ["this_year", "هذا العام"],
            ],
        )
        self.assertEqual(config["date_range"]["options"]["opens"], "left")

    @widget_settings(select2={"enabled": False})
    def test_select2_off(self):
        """``select2.enabled = False`` drops select2's assets and keeps the picker."""
        scripts, stylesheets, config = self.get_page()
        self.assertNotIn("/static/admin/js/vendor/select2/select2.full.min.js", scripts)
        self.assertNotIn("/static/admin/css/vendor/select2/select2.min.css", stylesheets)
        self.assertEqual(config["select2"], {"enabled": False})
        self.assertTrue(config["date_range"]["enabled"])

    @widget_settings(date_range={"enabled": False})
    def test_date_range_off(self):
        """``date_range.enabled = False`` drops the picker's assets and keeps select2."""
        scripts, stylesheets, config = self.get_page()
        self.assertFalse([src for src in scripts if "daterangepicker" in src])
        self.assertFalse([href for href in stylesheets if "daterangepicker" in href])
        self.assertEqual(config["date_range"], {"enabled": False})
        self.assertIn("/static/admin/js/vendor/select2/select2.full.min.js", scripts)

    @widget_settings(
        select2={"js": ("project/select2.js",), "css": ("project/select2.css",), "options": {"minimumInputLength": 2}},
        date_range={
            "js": ("https://cdn.example.com/picker.js",),
            "css": (),
            "presets": ["today", ["last_7_days", "Last 7 days"], "next_week"],
            "format": "DD/MM/YYYY",
            "options": {"opens": "center", "locale": {"applyLabel": "OK"}},
        },
    )
    def test_assets_and_options_overridden(self):
        """Replaced assets render in order; options, presets, format and locale merge over the defaults."""
        scripts, stylesheets, config = self.get_page()
        self.assertEqual(
            scripts,
            [
                "/static/project/select2.js",
                "/static/admin/js/vendor/select2/i18n/en.js",
                "https://cdn.example.com/picker.js",
                "/static/erp_framework/js/report_form_widgets.js",
            ],
        )
        self.assertEqual([href for href in stylesheets if "select2" in href or "picker" in href], ["/static/project/select2.css"])
        self.assertEqual(config["select2"]["options"]["minimumInputLength"], 2)
        self.assertEqual(
            config["date_range"]["presets"], [["today", "Today"], ["last_7_days", "Last 7 days"], ["next_week", "next_week"]]
        )
        options = config["date_range"]["options"]
        self.assertEqual((options["opens"], options["locale"]["applyLabel"]), ("center", "OK"))
        self.assertEqual((options["locale"]["format"], options["locale"]["cancelLabel"]), ("DD/MM/YYYY", "Cancel"))
