import copy
import tempfile
from pathlib import Path
from unittest import mock

from django import test
from django.conf import settings
from django.contrib.admin.models import LogEntry
from django.contrib.admin.widgets import AdminTextareaWidget
from django.db import models
from django.test import RequestFactory
from django.contrib.auth import get_user_model
from django.urls import reverse
from pyquery import PyQuery as pq
from erp_framework.activity.admin import LogEntryAdmin
from erp_framework.admin.admin import (
    EntityAdmin,
    RaMovementPrepopulatedAdmin,
    RaPrePopulatedAdmin,
    TransactionAdmin,
)
from erp_framework.base import app_settings
from erp_framework.sites import erp_admin_site
from .models import Client, Product, Invoice, InvoiceLine, SimpleSales

User = get_user_model()


@test.override_settings(ROOT_URLCONF="reporting_tests.urls")
class TestAdminFunctionality(test.TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.admin = User.objects.create_superuser(
            username="admin", password="admin", email=""
        )
        cls.client1 = Client.objects.create(name="Client 1", owner_id=cls.admin.pk)

    def test_admin_client_view(self):
        self.client.login(username="admin", password="admin")
        response = self.client.get(
            reverse("erp_framework:reporting_tests_client_view", args=[self.client1.pk])
        )
        self.assertEqual(response.status_code, 200)

    def test_client_changelist(self):
        self.client.login(username="admin", password="admin")
        response = self.client.get(
            reverse("erp_framework:reporting_tests_client_changelist")
        )
        self.assertEqual(response.status_code, 200)

    def test_reversion_pages_show_title(self):
        self.client.login(username="admin", password="admin")
        pages = {
            "erp_framework:reporting_tests_client_recoverlist": ([], "Recover deleted Clients"),
            "erp_framework:reporting_tests_client_history": (
                [self.client1.pk],
                "Change history: Client 1",
            ),
        }
        for url_name, (args, title) in pages.items():
            with self.subTest(url_name):
                response = self.client.get(reverse(url_name, args=args))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(pq(response.content)("h2.page-title").text(), title)

    def test_delete_selected_needs_the_delete_all_setting(self):
        self.client.login(username="admin", password="admin")
        url = reverse("erp_framework:reporting_tests_client_changelist")
        self.assertNotContains(self.client.get(url), 'value="delete_selected"')
        with mock.patch.object(app_settings, "ERP_FRAMEWORK_ENABLE_ADMIN_DELETE_ALL", True):
            response = self.client.get(url)
            actions = erp_admin_site._registry[Client].get_actions(response.wsgi_request)
        self.assertContains(response, 'value="delete_selected"')
        self.assertIn("delete_selected", actions)


class TestTransactionNotes(test.TestCase):
    """The Notes text box of a document form."""

    def notes_rows(self, admin_class):
        """The ``rows`` of the Notes box on ``admin_class``'s form."""
        form = admin_class(Invoice, erp_admin_site).get_form(RequestFactory().get("/"), fields=["notes"])
        return form.base_fields["notes"].widget.attrs["rows"]

    def test_two_rows_as_on_an_entity(self):
        self.assertEqual(self.notes_rows(TransactionAdmin), 2)

    def test_a_subclass_override_wins(self):
        class TallNotesAdmin(TransactionAdmin):
            formfield_overrides = {models.TextField: {"widget": AdminTextareaWidget(attrs={"rows": 7})}}

        self.assertEqual(self.notes_rows(TallNotesAdmin), 7)


@test.override_settings(ROOT_URLCONF="reporting_tests.urls")
class TestAdminDescription(test.TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.admin_user = User.objects.create_superuser(
            username="admin", password="admin", email=""
        )

    def get_context(self, admin_class, model):
        request = RequestFactory().get("/")
        request.user = self.admin_user
        model_admin = admin_class(model, erp_admin_site)
        return model_admin.changelist_view(request).context_data

    def test_description_in_changelist_context(self):
        bases = [
            (EntityAdmin, Client),
            (TransactionAdmin, SimpleSales),
            (RaPrePopulatedAdmin, Client),
            (RaMovementPrepopulatedAdmin, Client),
            (LogEntryAdmin, LogEntry),
        ]
        for base, model in bases:
            with self.subTest(base=base.__name__):
                admin_class = type("Described", (base,), {"description": "About it"})
                self.assertEqual(self.get_context(admin_class, model)["description"], "About it")

    def test_description_defaults_to_none(self):
        for base, model in [(EntityAdmin, Client), (TransactionAdmin, SimpleSales), (LogEntryAdmin, LogEntry)]:
            with self.subTest(base=base.__name__):
                self.assertIsNone(self.get_context(base, model)["description"])


def documented_app_order():
    """INSTALLED_APPS as the install docs list them: theme integration first, ``erp_framework.admin`` before the theme."""
    apps = [app for app in settings.INSTALLED_APPS if app != "erp_framework.admin"]
    apps.insert(apps.index("jazzy_tabler"), "erp_framework.admin")
    return ["erp_framework.admin.jazzy_tabler_integration", *apps]


NO_THEME_APPS = documented_app_order()[1:]


@test.override_settings(ROOT_URLCONF="docs_tests.urls", INSTALLED_APPS=documented_app_order())
class TestSaveShortcuts(test.TestCase):
    """Every admin form loads the Alt+E / Alt+C / Alt+N save shortcuts once, also under a project's own base_site."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        User.objects.create_superuser(username="admin", password="admin", email="")

    def project_base_site(self):
        """Add a project-level admin/base_site.html that only extends erp_framework/base_site.html."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        Path(tmp.name, "admin").mkdir()
        Path(tmp.name, "admin", "base_site.html").write_text('{% extends "erp_framework/base_site.html" %}')
        templates = copy.deepcopy(settings.TEMPLATES)
        templates[0]["DIRS"] = [tmp.name]
        override = test.override_settings(TEMPLATES=templates)
        override.enable()
        self.addCleanup(override.disable)

    def assert_shortcuts_load_once(self):
        """GET an entity add page and a sheet add page; each holds the script tag once."""
        self.client.login(username="admin", password="admin")
        for url_name in ("reporting_tests_client_add", "reporting_tests_journal_add"):
            with self.subTest(url_name):
                response = self.client.get(reverse(f"erp_framework:{url_name}"))
                self.assertContains(response, "erp_framework/js/save_shortcuts.js", count=1)

    def test_entity_and_sheet_forms_load_the_shortcuts(self):
        self.assert_shortcuts_load_once()

    def test_a_project_base_site_keeps_the_shortcuts(self):
        self.project_base_site()
        self.assert_shortcuts_load_once()

    def test_without_a_theme_integration(self):
        with self.settings(INSTALLED_APPS=NO_THEME_APPS):
            self.assert_shortcuts_load_once()
