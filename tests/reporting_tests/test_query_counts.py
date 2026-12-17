from django.test import TestCase, override_settings
from django.urls import reverse

from .tests import BaseTestData

AJAX = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}
# The default period ends today and the time series runs 5 queries per month: pin a 12-month period.
YEAR_2020 = {"start_date": "2020-01-01", "end_date": "2020-12-31"}


@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class QueryCountTest(BaseTestData, TestCase):
    """Pins the queries each report type and the entity changelist run per request."""

    def assertGetNumQueries(self, num, url, data=None, **extra):
        """Assert the second GET of `url` runs `num` queries and returns 200."""
        self.client.get(url, data, **extra)  # warm the ContentType and Site caches
        with self.assertNumQueries(num):
            response = self.client.get(url, data, **extra)
        self.assertEqual(response.status_code, 200)

    def setUp(self):
        """Log in the test user."""
        self.client.force_login(self.user)

    def test_reports(self):
        """Each report type, as ajax results and as the report page."""
        for base_model, slug, num, data, extra in (
            ("client", "balances", 9, None, AJAX),  # group by
            ("client", "clientsalesmonthlyseries", 64, YEAR_2020, AJAX),  # time series
            ("product", "productclientsalesmatrix", 7, None, AJAX),  # crosstab
            ("client", "clientdetailedstatement", 3, None, AJAX),  # list
            ("client", "balances", 6, None, {}),  # report page
        ):
            with self.subTest(slug, ajax=bool(extra)):
                url = reverse("erp_framework:report", args=(base_model, slug))
                self.assertGetNumQueries(num, url, data, **extra)

    def test_entity_changelist(self):
        """The entity changelist."""
        url = reverse("erp_framework:reporting_tests_client_changelist")
        self.assertGetNumQueries(11, url)
