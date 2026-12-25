"""Saving a change form needs change permission; viewing it needs view or change permission."""
import datetime
from unittest import mock

from django import forms, test
from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.urls import reverse

from erp_framework.admin.admin import changeform_saved
from erp_framework.sites import erp_admin_site
from .models import Client, Invoice, InvoiceLine, Product

User = get_user_model()


def staff_with(username, *codenames):
    """A staff user holding the given ``reporting_tests`` permissions."""
    user = User.objects.create_user(username, "", username, is_staff=True)
    user.user_permissions.add(
        *Permission.objects.filter(codename__in=codenames, content_type__app_label="reporting_tests")
    )
    return user


class OwnClientForm(forms.ModelForm):
    """A form that keeps its fields whatever the user's permissions."""

    class Meta:
        model = Client
        fields = ["name", "slug", "notes"]


@test.override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class ChangePermissionOnSaveTest(test.TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser("admin", "", "admin")
        cls.viewer = staff_with("viewer", "view_client", "view_invoice")
        cls.editor = staff_with("editor", "view_client", "change_client")
        stamp = {"owner": cls.admin, "lastmod_user": cls.admin}
        cls.c1 = Client.objects.create(name="Client 1", slug="c1", **stamp)
        cls.p1 = Product.objects.create(name="P1", slug="p1", **stamp)
        cls.invoice = Invoice.objects.create(slug="1", date=datetime.datetime(2026, 1, 1), client=cls.c1, **stamp)
        cls.line = InvoiceLine.objects.create(
            invoice=cls.invoice, product=cls.p1, client=cls.c1, quantity=5, price=2, value=10,
            date=cls.invoice.date, slug="1", **stamp
        )

    def setUp(self):
        self.saved = []
        changeform_saved.connect(self.on_saved)
        self.addCleanup(changeform_saved.disconnect, self.on_saved)

    def on_saved(self, sender, **kwargs):
        """Record each ``changeform_saved`` signal."""
        self.saved.append(sender)

    def client_url(self):
        """The change form of the client."""
        return reverse("erp_framework:reporting_tests_client_change", args=[self.c1.pk])

    def assert_nothing_saved(self, response):
        """The POST was refused before any save, hook, signal or log entry."""
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.saved, [])
        self.assertFalse(LogEntry.objects.exists())
        self.c1.refresh_from_db()
        self.assertEqual((self.c1.name, self.c1.notes, self.c1.lastmod_user), ("Client 1", None, self.admin))

    def test_view_only_user_sees_the_form(self):
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(self.client_url()).status_code, 200)

    def test_view_only_user_cannot_save_an_entity(self):
        self.client.force_login(self.viewer)
        client_admin = erp_admin_site._registry[Client]
        with mock.patch.object(client_admin, "post_save") as post_save:
            response = self.client.post(self.client_url(), {"name": "Changed", "slug": "c1", "notes": "x"})
        self.assert_nothing_saved(response)
        post_save.assert_not_called()

    def test_view_only_user_cannot_save_through_an_own_get_form(self):
        self.client.force_login(self.viewer)
        client_admin = erp_admin_site._registry[Client]
        with mock.patch.object(client_admin, "get_form", return_value=OwnClientForm):
            response = self.client.post(self.client_url(), {"name": "Changed", "slug": "c1", "notes": "x"})
        self.assert_nothing_saved(response)

    def test_view_only_user_cannot_save_a_transaction_with_lines(self):
        self.client.force_login(self.viewer)
        url = reverse("erp_framework:reporting_tests_invoice_change", args=[self.invoice.pk])
        response = self.client.post(url, {
            "slug": "1", "date_0": "2026-01-01", "date_1": "00:00:00", "client": self.c1.pk,
            "invoiceline_set-TOTAL_FORMS": "1", "invoiceline_set-INITIAL_FORMS": "1",
            "invoiceline_set-MIN_NUM_FORMS": "0", "invoiceline_set-MAX_NUM_FORMS": "1000",
            "invoiceline_set-0-id": self.line.pk, "invoiceline_set-0-invoice": self.invoice.pk,
            "invoiceline_set-0-product": self.p1.pk, "invoiceline_set-0-quantity": "999",
            "invoiceline_set-0-value": "9999",
        })
        self.assert_nothing_saved(response)
        self.invoice.refresh_from_db()
        self.line.refresh_from_db()
        self.assertEqual((self.invoice.lastmod_user, self.line.quantity), (self.admin, 5))

    def test_change_permission_is_checked_on_the_object(self):
        self.client.force_login(self.editor)
        client_admin = erp_admin_site._registry[Client]
        with mock.patch.object(client_admin, "has_change_permission", side_effect=lambda request, obj=None: obj is None):
            response = self.client.post(self.client_url(), {"name": "Changed", "slug": "c1", "notes": "x"})
        self.assert_nothing_saved(response)

    def test_view_only_user_cannot_add(self):
        self.client.force_login(self.viewer)
        url = reverse("erp_framework:reporting_tests_client_add")
        response = self.client.post(url, {"name": "New", "slug": "c9", "notes": ""})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Client.objects.filter(slug="c9").exists())

    def test_save_as_new_needs_add_permission(self):
        self.client.force_login(self.editor)
        data = {"name": "Copy", "slug": "c2", "notes": "", "_saveasnew": "1"}
        self.assertEqual(self.client.post(self.client_url(), data).status_code, 403)
        self.editor.user_permissions.add(*Permission.objects.filter(codename="add_client", content_type__app_label="reporting_tests"))
        self.assertEqual(self.client.post(self.client_url(), data).status_code, 302)
        self.assertEqual(Client.objects.get(slug="c2").name, "Copy")

    def test_change_permission_saves(self):
        self.client.force_login(self.editor)
        response = self.client.post(self.client_url(), {"name": "Changed", "slug": "c1", "notes": ""})
        self.assertEqual(response.status_code, 302)
        self.c1.refresh_from_db()
        self.assertEqual((self.c1.name, self.c1.lastmod_user), ("Changed", self.editor))
        self.assertEqual(self.saved, [Client])
