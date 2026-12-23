"""The site's name on each kind of page when only ``ERP_FRAMEWORK_SETTINGS["site_name"]`` names it."""
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import Client as TestClient, TestCase, override_settings
from django.urls import reverse
from pyquery import PyQuery as pq

from erp_framework.sites import erp_admin_site

from .models import Client
from .test_page_titles import theme_apps

SITE_NAME = "Cedar Trading"


@override_settings(ROOT_URLCONF="docs_tests.urls_both_sites", ERP_DOCS_AUTODISCOVER=False)
class SiteNameTest(TestCase):
    """jazzy_tabler with empty ``site_title``, ``site_header`` and ``site_brand``, Django's admin site mounted too."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser("names", "", "x")
        cls.client1 = Client.objects.create(name="Client 1", owner=cls.admin)

    def setUp(self):
        """Install the theme, name the ERP site, write a guide of one page and no home page, and log in."""
        guide = tempfile.TemporaryDirectory()
        self.addCleanup(guide.cleanup)
        Path(guide.name, "start.md").write_text("# Welcome", encoding="utf-8")
        for context in (
            self.settings(INSTALLED_APPS=theme_apps("jazzy_tabler"), ERP_DOCS_SOURCE_DIRS=[guide.name]),
            mock.patch.multiple(erp_admin_site, site_title=SITE_NAME, site_header=SITE_NAME),
        ):
            context.__enter__()
            self.addCleanup(context.__exit__, None, None, None)
        self.client.force_login(self.admin)

    def assertNamed(self, response, brand):
        """The tab title ends with the site's name and the ``brand`` element reads it."""
        page = pq(response.content)
        self.assertTrue(page("title").text().endswith(f"| {SITE_NAME}"), page("title").text())
        self.assertEqual(page(brand).eq(0).text(), SITE_NAME)

    def test_pages_with_the_menu(self):
        """Home, app page, list, form, view-only page, history, deleted records, report and report list: tab and menu brand."""
        for url in (
            reverse("erp_framework:index"),
            reverse("erp_framework:app_list", args=["reporting_tests"]),
            reverse("erp_framework:reporting_tests_client_changelist"),
            reverse("erp_framework:reporting_tests_client_add"),
            *(
                reverse(f"erp_framework:reporting_tests_client_{page}", args=[self.client1.pk])
                for page in ("change", "view", "history", "delete")
            ),
            reverse("erp_framework:reporting_tests_client_recoverlist"),
            reverse("erp_framework:password_change"),
            reverse("erp_framework:report", args=("client", "balances")),
            reverse("erp_framework:reports"),
        ):
            with self.subTest(url=url):
                self.assertNamed(self.client.get(url), ".navbar-brand span.d-lg-inline")

    def test_guide(self):
        """The tabs of the guide's page list and of a guide page end with the site's name."""
        for url, title in (
            (reverse("erp_docs:index"), f"User guide | {SITE_NAME}"),
            (reverse("erp_docs:page", args=["start"]), f"Welcome | User guide | {SITE_NAME}"),
        ):
            self.assertEqual(pq(self.client.get(url).content)("title").text(), title)

    def test_print_page(self):
        """A report's print page: tab title and company line."""
        url = reverse("erp_framework:report", args=("client", "balances")) + "?_export=print"
        self.assertNamed(self.client.get(url), ".company")

    def test_login_and_logout(self):
        """The login page (anonymous) and the logged out page: tab title and heading."""
        self.assertNamed(TestClient().get(reverse("erp_framework:login")), "h1")
        self.assertNamed(self.client.post(reverse("erp_framework:logout")), "h1")

    def test_error_page(self):
        """The 404 page: tab title and the name above the code."""
        self.assertNamed(self.client.get("/no-such-page/"), ".site")
