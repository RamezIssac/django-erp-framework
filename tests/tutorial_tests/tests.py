from django.contrib.auth import get_user_model
from django.core.checks import run_checks
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Client, Product, SalesLineTransaction, SalesTransaction

User = get_user_model()


class TutorialPartOneTest(TestCase):
    """The code tutorial part 1 includes (issue #46) loads and saves a sale with its lines."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_superuser("tutorial", "", "x")
        cls.client_entity = Client.objects.create(
            name="Client 1", lastmod_user=cls.user, owner=cls.user
        )
        cls.product = Product.objects.create(
            name="Product 1", lastmod_user=cls.user, owner=cls.user
        )

    def test_system_checks_are_clean_for_the_tutorial_app(self):
        messages = [
            m
            for m in run_checks()
            if getattr(m.obj, "_meta", None) and m.obj._meta.app_label == "tutorial_tests"
        ]
        self.assertEqual(messages, [])

    @override_settings(ROOT_URLCONF="docs_tests.urls")
    def test_sales_order_saves_its_lines_through_the_admin(self):
        self.client.force_login(self.user)
        prefix = "saleslinetransaction_set"
        response = self.client.post(
            reverse("admin:tutorial_tests_salestransaction_add"),
            {
                "slug": "S-1",
                "date_0": "2026-01-15",
                "date_1": "10:00:00",
                "client": self.client_entity.pk,
                f"{prefix}-TOTAL_FORMS": "1",
                f"{prefix}-INITIAL_FORMS": "0",
                f"{prefix}-0-product": self.product.pk,
                f"{prefix}-0-price": "4",
                f"{prefix}-0-quantity": "3",
            },
        )
        self.assertEqual(response.status_code, 302, response.content.decode()[:2000])
        line = SalesLineTransaction.objects.get()
        self.assertEqual(line.sales_transaction, SalesTransaction.objects.get(slug="S-1"))
        self.assertEqual(line.client, self.client_entity)
        self.assertEqual(line.value, 12)
