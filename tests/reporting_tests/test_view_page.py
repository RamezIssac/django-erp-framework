"""The statistics page shows each field as the change form shows a read-only field."""

from datetime import datetime
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from pyquery import PyQuery

from .admin import SlugFreeOrderAdmin
from .models import Client, Order


def client_label(admin, obj):
    """An admin method named in ``fields``."""
    return f"<b>{obj.client.name}</b>"


client_label.short_description = "Client label"


def has_client(obj):
    """A callable in ``view_fields`` with a yes/no answer."""
    return obj.client_id is not None


has_client.short_description = "Has a client"
has_client.boolean = True


@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class ViewPageFieldsTests(TestCase):
    """``AdminViewMixin.view_view`` on an order: a foreign key, admin methods, callables and fieldsets."""

    @classmethod
    def setUpTestData(cls):
        """A superuser and an order of a client whose name holds HTML."""
        cls.user = User.objects.create_superuser("super", None, "secret")
        cls.customer = Client.objects.create(name="Client <1>", lastmod_user=cls.user)
        cls.order = Order.objects.create(date_placed=datetime(2026, 12, 22, 10, 0), client=cls.customer)

    def setUp(self):
        self.client.login(username="super", password="secret")

    def rows(self, order, **admin_attributes):
        """The statistics page's cells of ``order`` by label, with the order admin's attributes patched."""
        with mock.patch.multiple(SlugFreeOrderAdmin, create=True, enable_view_view=True, **admin_attributes):
            response = self.client.get(reverse("erp_framework:reporting_tests_order_view", args=[order.pk]))
        self.assertEqual(response.status_code, 200)
        page = PyQuery(response.content)
        return {page(row).find("th").text(): page(row).find("td") for row in page("table.table tr")}

    def test_foreign_key_shows_the_record(self):
        cell = self.rows(self.order)["Client"]
        self.assertEqual(cell.text(), "Client <1>")
        self.assertEqual(cell.find("a").attr("href"), reverse("erp_framework:reporting_tests_client_change", args=[self.customer.pk]))

    def test_empty_foreign_key_shows_a_dash(self):
        order = Order.objects.create(date_placed=datetime(2026, 12, 22, 10, 0))
        self.assertEqual(self.rows(order)["Client"].text(), "-")

    def test_admin_method_in_fields(self):
        fields = ("date_placed", "client", "client_label")
        rows = self.rows(self.order, fields=fields, readonly_fields=("client_label",), client_label=client_label)
        self.assertEqual(list(rows), ["Date placed", "Client", "Client label"])
        self.assertEqual(rows["Client label"].text(), "<b>Client <1></b>")

    def test_callable_in_view_fields(self):
        cell = self.rows(self.order, view_fields=("client", has_client))["Has a client"]
        self.assertEqual(cell.find("img").attr("alt"), "True")

    def test_fieldsets_without_fields(self):
        rows = self.rows(self.order, fields=None, fieldsets=[(None, {"fields": [("date_placed", "client")]})])
        self.assertEqual(list(rows), ["Date placed", "Client"])

    def test_fieldsets_of_the_user_and_the_record(self):
        def get_fieldsets(admin, request, obj=None):
            """The client for a superuser looking at a saved order, else the date only."""
            shows_client = request.user.is_superuser and obj is not None
            return [(None, {"fields": ["client"] if shows_client else ["date_placed"]})]

        self.assertEqual(list(self.rows(self.order, get_fieldsets=get_fieldsets)), ["Client"])
