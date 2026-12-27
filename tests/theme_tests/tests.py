import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.checks import Error, run_checks
from django.test import TestCase, override_settings
from django.urls import reverse

User = get_user_model()

JAZZY_INTEGRATION = "erp_framework.admin.jazzy_tabler_integration"
JAZZMIN_INTEGRATION = "erp_framework.admin.jazzmin_integration"


def installed_apps(add=(), remove=()):
    """The suite's INSTALLED_APPS with ``add`` placed first and ``remove`` left out."""
    return [*add, *(app for app in settings.INSTALLED_APPS if app not in remove)]


def theme_errors():
    """The ``erp_framework.E011`` messages of a full system check run."""
    return [m for m in run_checks() if m.id == "erp_framework.E011"]


class GuidePageMixin:
    """A staff user and a one-page user guide in a temporary source directory."""

    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(username="theme-staff", password="x", is_staff=True)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        Path(tmp.name, "index.md").write_text("# Welcome\n\nGuide home.", encoding="utf-8")
        Path(tmp.name, "whats-new").mkdir()
        Path(tmp.name, "whats-new", "1.0.0.md").write_text(
            "# 1.0.0\n\nFirst release.", encoding="utf-8"
        )
        override = override_settings(ERP_DOCS_SOURCE_DIRS=[tmp.name], ERP_DOCS_AUTODISCOVER=False)
        override.enable()
        self.addCleanup(override.disable)
        self.client.force_login(self.staff)


@override_settings(
    ROOT_URLCONF="docs_tests.urls", INSTALLED_APPS=installed_apps(remove=["jazzy_tabler"])
)
class WithoutJazzyTablerTest(GuidePageMixin, TestCase):
    """The framework runs with django-jazzy-tabler not installed."""

    def test_system_checks_report_no_errors(self):
        self.assertEqual([m for m in run_checks() if m.level >= Error.level], [])

    def test_admin_index_renders(self):
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)

    def test_reports_page_renders_with_its_search_script(self):
        """The reports page renders without the theme and loads its search script."""
        self.assertContains(self.client.get(reverse("admin:reports")), "erp_framework/js/report_search.js")

    def test_user_guide_renders_without_theme_assets(self):
        response = self.client.get(reverse("erp_docs:index"))
        self.assertContains(response, "Guide home.")
        self.assertContains(response, 'id="erp-docs-navigation"')
        self.assertNotContains(response, "jazzy_tabler/")

    def test_whats_new_renders_without_theme_assets(self):
        response = self.client.get(reverse("erp_docs:whats_new"))
        self.assertContains(response, "First release.")
        self.assertNotContains(response, "jazzy_tabler/")


@override_settings(ROOT_URLCONF="docs_tests.urls")
class WithJazzyTablerTest(GuidePageMixin, TestCase):
    """With django-jazzy-tabler installed the guide keeps the Tabler look."""

    def test_user_guide_uses_the_tabler_assets(self):
        response = self.client.get(reverse("erp_docs:index"))
        self.assertContains(response, "jazzy_tabler/css/main.css")
        self.assertContains(response, "vendor/tabler/js/tabler.min.js")
        self.assertContains(response, "jazzy-theme-mode")

    def test_whats_new_uses_the_tabler_assets(self):
        response = self.client.get(reverse("erp_docs:whats_new"))
        self.assertContains(response, "First release.")
        self.assertContains(response, "jazzy_tabler/css/main.css")

    def test_project_branding_override_wins_over_the_theme(self):
        """A project's ``erp_docs/base.html`` that overrides ``branding`` keeps its branding."""
        with tempfile.TemporaryDirectory() as templates:
            override = Path(templates, "erp_docs", "base.html")
            override.parent.mkdir()
            override.write_text(
                '{% extends "erp_docs/base.html" %}'
                "{% block branding %}<span>PROJECT-BRAND</span>{% endblock %}"
            )
            engine = {**settings.TEMPLATES[0], "DIRS": [templates, *settings.TEMPLATES[0]["DIRS"]]}
            with self.settings(TEMPLATES=[engine]):
                response = self.client.get(reverse("erp_docs:index"))
        self.assertContains(response, "PROJECT-BRAND")
        self.assertContains(response, "jazzy_tabler/css/main.css")


class ThemeIntegrationCheckTest(TestCase):
    """``erp_framework.E011``: a theme integration app is installed without its theme."""

    def test_no_error_when_the_theme_is_installed(self):
        with self.settings(INSTALLED_APPS=installed_apps(add=[JAZZY_INTEGRATION])):
            self.assertEqual(theme_errors(), [])

    def test_jazzy_tabler_integration_without_jazzy_tabler(self):
        with self.settings(
            INSTALLED_APPS=installed_apps(add=[JAZZY_INTEGRATION], remove=["jazzy_tabler"])
        ):
            [error] = theme_errors()
        self.assertEqual(error.obj, JAZZY_INTEGRATION)
        self.assertEqual(
            error.msg, f"{JAZZY_INTEGRATION} is installed without the 'jazzy_tabler' app."
        )
        self.assertEqual(
            error.hint,
            "pip install 'django-erp-framework[jazzy-tabler]' and add 'jazzy_tabler' to INSTALLED_APPS.",
        )

    def test_jazzmin_integration_without_jazzmin(self):
        with self.settings(INSTALLED_APPS=installed_apps(add=[JAZZMIN_INTEGRATION])):
            [error] = theme_errors()
        self.assertEqual(error.obj, JAZZMIN_INTEGRATION)
        self.assertEqual(
            error.msg, f"{JAZZMIN_INTEGRATION} is installed without the 'jazzmin' app."
        )
        self.assertEqual(
            error.hint,
            "pip install 'django-erp-framework[jazzmin]' and add 'jazzmin' to INSTALLED_APPS.",
        )
