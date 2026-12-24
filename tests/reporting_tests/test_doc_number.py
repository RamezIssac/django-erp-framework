"""A document number the user left as suggested never repeats; a typed one is kept as typed."""

import unittest
from unittest import mock

from concurrency import run_at_once, slow_commits
from django.contrib.auth.models import User
from django.contrib.messages import WARNING, get_messages
from django.contrib.messages.storage.cookie import CookieStorage
from django.db import connection
from django.test import Client as HttpClient
from django.test import RequestFactory, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils.timezone import now
from pyquery import PyQuery

from erp_framework.base.helpers import get_next_serial
from erp_framework.sites import erp_admin_site

from .admin import SimpleSalesAdmin
from .models import Client, Invoice, Journal, JournalWithCriteria, KeyClient, Order, OrderLine, Product, RushInvoice, SimpleSales

ADD = "erp_framework:reporting_tests_simplesales_add"
KEY_CLIENT_ADD = "erp_framework:reporting_tests_keyclient_add"


class DocNumberMixin:
    """Data and helpers shared by the sequential and the concurrent tests."""

    def make_data(self):
        """A user, a client and a product, and one saved sale numbered 1."""
        self.user = User.objects.create_superuser("super", None, "secret")
        self.customer = Client.objects.create(name="Client 1", lastmod_user=self.user)
        self.product = Product.objects.create(name="Product 1", lastmod_user=self.user)
        self.make_sale("1")

    def make_sale(self, slug=""):
        """Save a sale without the admin; a blank ``slug`` lets the model number it."""
        return SimpleSales.objects.create(
            slug=slug, date=now(), client=self.customer, product=self.product, lastmod_user=self.user
        )

    def number_inputs(self, client, url=None):
        """The number inputs a browser posts back from the page at ``url`` (default: the sale add page)."""
        page = PyQuery(client.get(url or reverse(ADD)).content)
        return {name: page(f'input[name="{name}"]').val() for name in ("slug", "initial-slug") if page(f'input[name="{name}"]')}

    def sale_post(self, numbers):
        """The add form's POST data with the given number inputs."""
        return {
            **numbers,
            "date_0": "2026-12-22",
            "date_1": "10:00:00",
            "client": self.customer.pk,
            "product": self.product.pk,
            "quantity": "1",
            "price": "1",
            "value": "0",
        }

    def logged_in(self):
        """A test client logged in as the superuser."""
        client = HttpClient()
        client.login(username="super", password="secret")
        return client


@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class DocNumberTests(DocNumberMixin, TestCase):
    """The HTML admin paths that create a document."""

    def setUp(self):
        self.make_data()
        self.client = self.logged_in()

    def test_two_add_pages_saved_one_after_the_other(self):
        first, second = self.number_inputs(self.client), self.number_inputs(self.client)
        self.assertEqual(first["slug"], "2")
        self.assertEqual(second["slug"], "2")

        self.assertEqual(self.client.post(reverse(ADD), self.sale_post(first)).status_code, 302)
        response = self.client.post(reverse(ADD), self.sale_post(second))
        self.assertEqual(response.status_code, 302)

        self.assertEqual(sorted(SimpleSales.objects.values_list("slug", flat=True)), ["1", "2", "3"])
        levels = {str(m): m.level for m in get_messages(response.wsgi_request)}
        self.assertEqual(levels["Number 2 was already taken: this Sale got number 3."], WARNING)

    def test_suggested_number_still_free_is_kept(self):
        numbers = self.number_inputs(self.client)
        self.make_sale("50")  # a typed number past the suggestion does not move it
        response = self.client.post(reverse(ADD), self.sale_post(numbers))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(SimpleSales.objects.filter(slug="2").exists())
        self.assertEqual([str(m) for m in get_messages(response.wsgi_request) if "taken" in str(m)], [])

    def test_typed_number_that_exists_is_kept(self):
        numbers = self.number_inputs(self.client)
        response = self.client.post(reverse(ADD), self.sale_post({**numbers, "slug": "1"}))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(SimpleSales.objects.filter(slug="1").count(), 2)

    def test_save_as_new_gets_the_next_number(self):
        original = SimpleSales.objects.get(slug="1")
        url = reverse("erp_framework:reporting_tests_simplesales_change", args=(original.pk,))
        numbers = self.number_inputs(self.client, url)
        response = self.client.post(url, {**self.sale_post(numbers), "_saveasnew": "Save as new"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(sorted(SimpleSales.objects.values_list("slug", flat=True)), ["1", "2"])

    def test_editing_a_document_keeps_its_number(self):
        sale = SimpleSales.objects.get(slug="1")
        self.make_sale("1")  # an old repeat stays as it is
        url = reverse("erp_framework:reporting_tests_simplesales_change", args=(sale.pk,))
        numbers = self.number_inputs(self.client, url)
        self.assertEqual(self.client.post(url, self.sale_post(numbers)).status_code, 302)
        sale.refresh_from_db()
        self.assertEqual(sale.slug, "1")

    def test_saved_document_with_a_blank_number_gets_the_next_one(self):
        sale = SimpleSales.objects.get(slug="1")
        sale.slug = ""
        sale.save()
        sale.refresh_from_db()
        self.assertEqual(sale.slug, "2")

    def test_number_set_by_pre_save_without_the_field_is_kept(self):
        def pre_save(admin, form, formsets, change):
            """Set an existing number, as a project hook might."""
            form.instance.slug = "1"

        fields = [("date",), "client", "product", "quantity", "price", "value"]
        with mock.patch.object(SimpleSalesAdmin, "fields", fields), mock.patch.object(SimpleSalesAdmin, "pre_save", pre_save):
            self.assertEqual(self.client.post(reverse(ADD), self.sale_post({})).status_code, 302)
        self.assertEqual(SimpleSales.objects.filter(slug="1").count(), 2)

    def test_response_add_passes_post_url_continue_on(self):
        sale = SimpleSales.objects.get(slug="1")
        sale._replaced_serial = "0"
        request = RequestFactory().post("/", {"_continue": "1"})
        request.user = self.user
        request._messages = CookieStorage(request)
        response = erp_admin_site._registry[SimpleSales].response_add(request, sale, post_url_continue="/next/")
        self.assertEqual(response.url, "/next/")

    def test_page_without_the_api_middleware_suggests_a_number(self):
        request = RequestFactory().get("/")
        request.user = self.user
        admin = erp_admin_site._registry[SimpleSales]
        field = admin.formfield_for_dbfield(SimpleSales._meta.get_field("slug"), request)
        self.assertEqual(field.initial(), 2)
        self.assertTrue(field.show_hidden_initial)

    def test_add_page_of_a_document_without_a_number(self):
        url = reverse("erp_framework:reporting_tests_order_add")
        self.assertEqual(self.client.get(url).status_code, 200)
        post = {
            "date_placed_0": "2026-12-22",
            "date_placed_1": "10:00:00",
            "client": self.customer.pk,
            "orderline_set-TOTAL_FORMS": "0",
            "orderline_set-INITIAL_FORMS": "0",
            "orderline_set-MIN_NUM_FORMS": "0",
            "orderline_set-MAX_NUM_FORMS": "1000",
        }
        response = self.client.post(url, post)
        self.assertEqual(response.status_code, 302, getattr(response, "context_data", {}).get("errors"))
        self.assertEqual(Order.objects.get().client, self.customer)

    def test_grid_autosave_on_a_document_without_a_number(self):
        prefix = "orderline_set"
        post = {
            "date_placed_0": "2026-12-22",
            "date_placed_1": "10:00:00",
            "client": self.customer.pk,
            "_prefix": prefix,
            "_row": f"{prefix}-0",
            f"{prefix}-0-product": self.product.pk,
            f"{prefix}-0-quantity": "3",
        }
        response = self.client.post(reverse("erp_framework:reporting_tests_order_grid_autosave"), post)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertNotIn("slug", response.json())
        self.assertEqual(OrderLine.objects.get().quantity, 3)

    def test_grid_autosave_numbers_a_new_sheet_like_the_save(self):
        Journal.objects.create(data="first", lastmod_user=self.user, date=now(), slug="7")
        numbers = self.number_inputs(self.client, reverse("erp_framework:reporting_tests_journal_add"))
        self.assertEqual(numbers["slug"], "8")
        Journal.objects.create(data="second", lastmod_user=self.user, date=now(), slug="8")

        prefix = "journalitem_set"
        post = {
            **numbers,
            "date_0": "2026-12-22",
            "date_1": "10:00:00",
            "data": "third",
            "_prefix": prefix,
            "_row": f"{prefix}-0",
            f"{prefix}-0-client": self.customer.pk,
        }
        response = self.client.post(reverse("erp_framework:reporting_tests_journal_grid_autosave"), post)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["slug"], "9")
        self.assertEqual(Journal.objects.get(data="third").slug, "9")


@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class InheritedNumberTests(DocNumberMixin, TestCase):
    """A child model numbers its rows where its ``slug`` is unique (the parent table when the parent declares it)."""

    def setUp(self):
        self.make_data()
        self.client = self.logged_in()

    def make_key_client(self, slug=""):
        """Save a key client without the admin; a blank ``slug`` lets the model number it."""
        return KeyClient.objects.create(name=f"Key {KeyClient.objects.count()}", slug=slug, lastmod_user=self.user)

    def stored_number(self, obj):
        """The ``slug`` of ``obj`` as saved in the database."""
        return type(obj).objects.values_list("slug", flat=True).get(pk=obj.pk)

    def test_child_number_taken_by_the_parent_moves_past_the_parent(self):
        self.assertEqual(self.stored_number(self.make_key_client()), "2")

    def test_child_number_free_on_the_parent_is_kept(self):
        self.make_key_client("2")
        Client.objects.create(name="Client 10", slug="10", lastmod_user=self.user)
        self.assertEqual(self.stored_number(self.make_key_client()), "3")

    def test_parent_counts_the_rows_of_its_children(self):
        self.make_key_client("2")
        self.assertEqual(self.stored_number(Client.objects.create(name="Client 3", lastmod_user=self.user)), "3")

    def test_child_add_page_suggests_a_free_number(self):
        numbers = self.number_inputs(self.client, reverse(KEY_CLIENT_ADD))
        self.assertEqual(numbers["slug"], "2")
        response = self.client.post(reverse(KEY_CLIENT_ADD), {**numbers, "name": "Key 1"})
        self.assertEqual(response.status_code, 302, getattr(response, "context_data", {}).get("errors"))
        self.assertEqual(KeyClient.objects.get().slug, "2")

    def test_child_of_a_document_without_a_unique_number_counts_alone(self):
        Invoice.objects.create(slug="1", date=now(), client=self.customer, lastmod_user=self.user)
        rush = RushInvoice.objects.create(date=now(), client=self.customer, lastmod_user=self.user)
        self.assertEqual(self.stored_number(rush), "1")

    def test_child_counted_on_another_unique_field(self):
        Client.objects.filter(pk=self.customer.pk).update(name="1", slug="a")
        Client.objects.create(name="7", slug="b", lastmod_user=self.user)
        self.assertEqual(get_next_serial(KeyClient, slug_field="name"), 8)

    def test_numbers_without_digits_only_give_a_timestamp(self):
        self.make_key_client("k")
        with mock.patch("time.time", return_value=1798097740.6):
            self.assertEqual(get_next_serial(KeyClient), "1798097740")

    def test_proxy_counts_the_rows_of_its_model(self):
        Journal.objects.create(data="first", lastmod_user=self.user, date=now(), slug="4")
        self.assertEqual(self.stored_number(JournalWithCriteria.objects.create(lastmod_user=self.user, date=now())), "5")


@unittest.skipUnless(connection.vendor == "postgresql", "two saves at the same moment need PostgreSQL")
@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class DocNumberConcurrencyTests(DocNumberMixin, TransactionTestCase):
    """Two saves at the same moment, each in its own transaction."""

    available_apps = None  # the admin site lists the models of every test app

    def setUp(self):
        self.make_data()

    def test_two_add_pages_saved_at_the_same_moment(self):
        clients = [self.logged_in(), self.logged_in()]
        pages = [self.number_inputs(client) for client in clients]
        with slow_commits(SimpleSales):
            jobs = [lambda c=c, p=p: c.post(reverse(ADD), self.sale_post(p)).status_code for c, p in zip(clients, pages)]
            statuses = run_at_once(*jobs)
        self.assertEqual(statuses, [302, 302])
        self.assertEqual(sorted(SimpleSales.objects.values_list("slug", flat=True)), ["1", "2", "3"])

    def test_two_documents_saved_without_a_number_at_the_same_moment(self):
        with slow_commits(SimpleSales):
            run_at_once(self.make_sale, self.make_sale)
        self.assertEqual(sorted(SimpleSales.objects.values_list("slug", flat=True)), ["1", "2", "3"])

    def test_parent_and_child_add_pages_saved_at_the_same_moment(self):
        clients = [self.logged_in(), self.logged_in()]
        urls = [reverse("erp_framework:reporting_tests_client_add"), reverse(KEY_CLIENT_ADD)]
        pages = [self.number_inputs(client, url) for client, url in zip(clients, urls)]
        self.assertEqual([page["slug"] for page in pages], ["2", "2"])
        with slow_commits(Client), slow_commits(KeyClient):
            jobs = [
                lambda c=c, u=u, p=p, n=n: c.post(u, {**p, "name": n}).status_code
                for c, u, p, n in zip(clients, urls, pages, ["Client 2", "Key 1"])
            ]
            statuses = run_at_once(*jobs)
        self.assertEqual(statuses, [302, 302])
        self.assertEqual(sorted(Client.objects.values_list("slug", flat=True)), ["1", "2", "3"])
