"""The ``<title>`` of print pages and of an entity's add, change and view-only pages, per theme and language."""
import importlib.util
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import translation
from pyquery import PyQuery as pq

from erp_framework.reporting.printing import HTMLPrintingClass
from erp_framework.sites import erp_admin_site

from .models import Client

User = get_user_model()
HAS_JAZZMIN = importlib.util.find_spec("jazzmin") is not None

THEMES = {
    "jazzy_tabler": ["erp_framework.admin.jazzy_tabler_integration"],
    "jazzmin": ["erp_framework.admin.jazzmin_integration", "jazzmin"],
}
# Arabic for Django's "Add %s", "Change %s" and "View %s".
VERBS = {"en": ("Add", "Change", "View"), "ar": ("إضافة", "تعديل", "عرض")}


def theme_apps(theme):
    """The suite's INSTALLED_APPS with ``theme``'s integration first; jazzmin replaces jazzy_tabler."""
    remove = {"jazzy_tabler"} if theme == "jazzmin" else set()
    return [*THEMES[theme], *(app for app in settings.INSTALLED_APPS if app not in remove)]


def page_title(response):
    """The rendered ``<title>`` text."""
    return pq(response.content)("title").text()


@override_settings(ROOT_URLCONF="docs_tests.urls")
class PageTitleTest(TestCase):
    """Each page names itself and the site in the browser tab."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("titles", "", "x")
        cls.viewer = User.objects.create_user("titles-viewer", password="x", is_staff=True)
        view_client = Permission.objects.get(codename="view_client", content_type__app_label="reporting_tests")
        cls.viewer.user_permissions.add(view_client)
        cls.client1 = Client.objects.create(name="Client 1", owner=cls.admin)

    def for_each_theme_and_language(self, check):
        """Call ``check(theme, language)`` with the theme installed and the language active."""
        for theme in THEMES:
            for language in VERBS:
                with self.subTest(theme=theme, language=language):
                    if theme == "jazzmin" and not HAS_JAZZMIN:
                        self.skipTest("needs django-jazzmin")
                    with self.settings(INSTALLED_APPS=theme_apps(theme)), translation.override(language):
                        check(theme, language)

    def render_print(self, response, report_view=None, extra_context=None):
        """Render a print page through ``erp_framework/base_site.html``."""
        request = RequestFactory().get("/print/")
        request.user = self.admin
        printing = HTMLPrintingClass(request, form_settings={}, response=response, report_view=report_view)
        return printing.get_response(template_name="erp_framework/base_site.html", extra_context=extra_context)

    def test_print_page_title(self):
        """A print page's tab reads ``<report_title> | <site title>`` on both themes and in both languages."""

        def check(theme, language):
            """Render the print page and read its title."""
            response = self.render_print({"report_title": "Sales journal"})
            self.assertEqual(page_title(response), "Sales journal | ERP Framework System")

        self.for_each_theme_and_language(check)

    def test_print_page_falls_back_to_the_report_title(self):
        """A response without ``report_title`` takes the report view's title."""
        report_view = mock.Mock(**{"get_report_title.return_value": "Client statement"})
        response = self.render_print({"data": []}, report_view=report_view)
        self.assertEqual(page_title(response), "Client statement | ERP Framework System")

    def test_print_extra_context_keeps_the_last_word(self):
        """A caller's ``extra_context`` overrides ``title`` and ``site_title``."""
        extra_context = {"title": "Delivery note", "site_title": "Branch office"}
        response = self.render_print({"report_title": "Sales journal"}, extra_context=extra_context)
        self.assertEqual(page_title(response), "Delivery note | Branch office")

    def test_print_context_keeps_the_response_and_is_print(self):
        """The print context still carries ``response`` and ``is_print``."""
        response = {"report_title": "Sales journal"}
        with mock.patch("erp_framework.reporting.printing.render") as render:
            self.render_print(response)
        context = render.call_args.args[2]
        self.assertEqual((context["response"], context["is_print"]), (response, True))

    def test_entity_add_change_and_view_only_page_titles(self):
        """An entity's add, change and view-only pages carry Django's change form title, in ``title`` and ``name``.

        The tab holds the title and, on jazzy-tabler, ends with the site title; the subtitle's place is the theme's."""
        change_url = reverse("admin:reporting_tests_client_change", args=[self.client1.pk])

        def check(theme, language):
            """Read the three pages as the admin, then the change page as a user with the view permission only."""
            add, change, view = (f"{verb} {Client._meta.verbose_name}" for verb in VERBS[language])
            self.client.force_login(self.admin)
            responses = [self.client.get(reverse("admin:reporting_tests_client_add")), self.client.get(change_url)]
            self.client.force_login(self.viewer)
            responses.append(self.client.get(change_url))
            self.assertEqual([response.context["name"] for response in responses], [add, change, view])
            for title, response in zip((add, change, view), responses):
                tab = page_title(response).split(" | ")
                self.assertIn(title, tab)
                if theme == "jazzy_tabler":  # jazzmin's base names the site from its own settings
                    self.assertEqual(tab[-1], "ERP Framework System")

        self.for_each_theme_and_language(check)

    def test_entity_change_and_view_only_pages_name_the_object(self):
        """Change, view-only and popup change pages carry the object as ``subtitle``, printed once; add pages none."""
        change_url = reverse("admin:reporting_tests_client_change", args=[self.client1.pk])

        def check(theme, language):
            """Read the add, change and popup change pages as the admin, the change page with the view permission."""
            self.client.force_login(self.admin)
            responses = [
                self.client.get(reverse("admin:reporting_tests_client_add")),
                self.client.get(change_url),
                self.client.get(change_url, {"_popup": "1"}),
            ]
            self.client.force_login(self.viewer)
            responses.append(self.client.get(change_url))
            self.assertEqual([r.context["subtitle"] for r in responses], [None, "Client 1", "Client 1", "Client 1"])
            change = f"{VERBS[language][1]} {Client._meta.verbose_name}"
            self.assertIn(change, page_title(responses[2]).split(" | "))  # the popup's tab
            if theme == "jazzy_tabler":
                header = pq(responses[1].content)(".page-header")
                self.assertEqual(header.text().count("Client 1"), 1)

        self.for_each_theme_and_language(check)

    def test_extra_context_subtitle_stays(self):
        """A ``subtitle`` passed in ``extra_context`` is the one the page gets."""
        model_admin = erp_admin_site._registry[Client]
        request = RequestFactory().get("/")
        request.user = self.admin
        response = model_admin.change_view(request, str(self.client1.pk), extra_context={"subtitle": "Head office"})
        self.assertEqual(response.context_data["subtitle"], "Head office")
