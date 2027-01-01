import datetime
from unittest import skip
from urllib.parse import urljoin, urlparse

from django.contrib.admin.sites import NotRegistered
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ImproperlyConfigured
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.timezone import now
from pyquery import PyQuery as pq
from slick_reporting.generator import ReportGenerator

from erp_framework.activity.admin import ActionFilter, RAContentTypeFilter
from erp_framework.activity.models import MyActivity

from .models import Client, Product, SimpleSales, InvoiceLine, Journal

User = get_user_model()
SUPER_LOGIN = dict(username="superlogin", password="password")
today = datetime.date.today()
year = today.year
# The window of the sales in BaseTestData; the default window ends today and misses them early in the year.
SALES_WINDOW = {"start_date": f"{year}-01-01", "end_date": f"{year}-03-31"}


def get_rows(data):
    """
    Reassemble a report JSON response into a list of row dicts.

    django-slick-reporting >= 1.5.0 returns ``data`` columnar (a dict mapping
    column name -> list of values, one per row); the assertions here are
    written against the row-oriented list, rebuilt via the shipped helper.
    """
    columns = [column["name"] for column in data["columns"]]
    return ReportGenerator.columns_to_rows(data["data"], columns)


class BaseTestData:
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()

        User.objects.create_superuser("super", None, "secret")

        user = User.objects.create(is_superuser=True, is_staff=True, **SUPER_LOGIN)
        limited_user = User.objects.create_user(
            is_superuser=False, is_staff=True, username="limited", password="password"
        )
        cls.user = user
        cls.limited_user = limited_user
        cls.client1 = Client.objects.create(name="Client 1", lastmod_user=user)
        cls.client2 = Client.objects.create(name="Client 2", lastmod_user=user)
        cls.client3 = Client.objects.create(name="Client 3", lastmod_user=user)
        cls.clientIdle = Client.objects.create(name="Client Idle", lastmod_user=user)

        cls.product1 = Product.objects.create(name="Product 1", lastmod_user=user)
        cls.product2 = Product.objects.create(name="Product 2", lastmod_user=user)
        cls.product3 = Product.objects.create(name="Product 3", lastmod_user=user)

        SimpleSales.objects.create(
            slug=1,
            date=datetime.datetime(year, 1, 2),
            client=cls.client1,
            product=cls.product1,
            quantity=10,
            price=10,
            lastmod_user=user,
        )
        SimpleSales.objects.create(
            slug=1,
            date=datetime.datetime(year, 2, 2),
            client=cls.client1,
            product=cls.product1,
            quantity=10,
            price=10,
            lastmod_user=user,
        )

        SimpleSales.objects.create(
            slug=1,
            date=datetime.datetime(year, 3, 2),
            client=cls.client1,
            product=cls.product1,
            quantity=10,
            price=10,
            lastmod_user=user,
        )

        # client 2
        SimpleSales.objects.create(
            slug=1,
            date=datetime.datetime(year, 1, 2),
            client=cls.client2,
            product=cls.product1,
            quantity=20,
            price=10,
            lastmod_user=user,
        )
        SimpleSales.objects.create(
            slug=1,
            date=datetime.datetime(year, 2, 2),
            client=cls.client2,
            product=cls.product1,
            quantity=20,
            price=10,
            lastmod_user=user,
        )

        SimpleSales.objects.create(
            slug=1,
            date=datetime.datetime(year, 3, 2),
            client=cls.client2,
            product=cls.product1,
            quantity=20,
            price=10,
            lastmod_user=user,
        )

        # client 3
        SimpleSales.objects.create(
            slug=1,
            date=datetime.datetime(year, 1, 2),
            client=cls.client3,
            product=cls.product1,
            quantity=30,
            price=10,
            lastmod_user=user,
        )
        SimpleSales.objects.create(
            slug=1,
            date=datetime.datetime(year, 2, 2),
            client=cls.client3,
            product=cls.product1,
            quantity=30,
            price=10,
            lastmod_user=user,
        )

        SimpleSales.objects.create(
            slug=1,
            date=datetime.datetime(year, 3, 2),
            client=cls.client3,
            product=cls.product1,
            quantity=30,
            price=10,
            lastmod_user=user,
        )


@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class ReportTest(BaseTestData, TestCase):
    def test_client_balance(self):
        self.client.login(username="super", password="secret")
        response = self.client.get(
            reverse("erp_framework:report", args=("client", "balances")),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        rows = {row["name"]: row for row in get_rows(response.json())}
        self.assertEqual(rows["Client 1"]["__balance__"], 300, rows)

    def test_report_page_shows_title_once(self):
        self.client.login(username="super", password="secret")
        response = self.client.get(
            reverse("erp_framework:report", args=("client", "balances"))
        )
        self.assertEqual(response.status_code, 200)
        page_titles = pq(response.content)("h2.page-title")
        self.assertEqual(len(page_titles), 1)
        self.assertEqual(page_titles.text(), "Clients Balances")

    def test_report_page_shows_title_once(self):
        self.client.login(username="super", password="secret")
        response = self.client.get(
            reverse("erp_framework:report", args=("client", "balances"))
        )
        self.assertEqual(response.status_code, 200)
        page_titles = pq(response.content)("h2.page-title")
        self.assertEqual(len(page_titles), 1)
        self.assertEqual(page_titles.text(), "Clients Balances")

    def test_product_total_sales(self):
        self.client.login(username="super", password="secret")
        response = self.client.get(
            reverse("erp_framework:report", args=("product", "total_sales")),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        rows = {row["name"]: row for row in get_rows(response.json())}
        self.assertEqual(rows["Product 1"]["__balance__"], -1800)

    def test_client_client_sales_monthly(self):
        self.client.login(username="super", password="secret")
        response = self.client.get(
            reverse(
                "erp_framework:report",
                args=("client", "clientsalesmonthlyseries"),
            ),
            data={"client_id": self.client1.pk, **SALES_WINDOW},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        rows = get_rows(response.json())
        self.assertEqual(rows[0].get("__balance__TS%s0301" % year), 200, rows[0])
        self.assertEqual(rows[0]["__balance__TS%s0201" % year], 100)

        self.assertEqual(rows[0]["__total__TS%s0401" % year], 100)
        self.assertEqual(rows[0]["__total__TS%s0301" % year], 100)
        self.assertEqual(rows[0]["__total__TS%s0201" % year], 100)

        # todo add __fb__ to time series and check the balance

    def test_print(self):
        self.client.login(username="super", password="secret")
        response = self.client.get(
            reverse("erp_framework:report", args=("client", "balances")),
            data={"print": True},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)

    @skip("revise print option with mandatory filters")
    def test_print_header_report(self):
        # todo, printing here is not consistent
        self.client.login(username="super", password="secret")
        response = self.client.get(
            reverse(
                "erp_framework:report",
                args=("client", "client_sales_of_products"),
            ),
            data={"print": True},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)

    def test_client_statement(self):
        self.client.login(username="super", password="secret")
        response = self.client.get(
            reverse(
                "erp_framework:report",
                args=("client", "clientdetailedstatement"),
            ),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)

    def test_client_statement_detail(self):
        """
        Test the detail statement
        This is do pass by making a document slug clickable (<a> elem)
        and it also passes by the slug search of the model admin
        :return:
        """
        self.client.login(username="super", password="secret")
        response = self.client.get(
            reverse(
                "erp_framework:report",
                args=("client", "clientdetailedstatement"),
            ),
            data={"client_id": self.client1.pk},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)

    def test_view_filter(self):
        self.client.login(username="super", password="secret")
        response = self.client.get(
            reverse(
                "erp_framework:report",
                args=("client", "clientdetailedstatement"),
            ),
            data={"client_id": self.client1.pk},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        rows = len(get_rows(response.json()))

        without_filter = self.client.get(
            reverse(
                "erp_framework:report",
                args=("client", "clientdetailedstatement"),
            ),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertNotEqual(rows, len(get_rows(without_filter.json())))

    @skip("Feature Halted: No redirect url now")
    def test_report_movement_redirect(self):
        """
        When showing a report, if it contains transactions the slug of the transaction is transformed into an
        <a> elem, here we test that the <a redirect to an actual change form
        :return:
        """
        self.client.login(username="super", password="secret")
        response = self.client.get(
            reverse(
                "erp_framework:report",
                args=("client", "clientdetailedstatement"),
            ),
            data={"client_id": self.client1.pk},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        rows = get_rows(response.json())
        a_elem = pq(rows[0]["slug"])
        type = rows[0]["type"]
        url = a_elem.attr("href")
        response = self.client.get(url, follow=True)
        self.assertEqual(response.status_code, 200)
        instance = response.context["original"]
        self.assertEqual(instance.slug, a_elem.text())
        self.assertEqual(instance.type, type)

    def test_productclientsalesmatrix(self):
        self.client.login(username="super", password="secret")
        response = self.client.get(
            reverse(
                "erp_framework:report",
                args=("product", "productclientsalesmatrix"),
            ),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200, response.content)

        response = self.client.get(
            reverse(
                "erp_framework:report",
                args=("product", "productclientsalesmatrix"),
            ),
            data={
                # 'matrix_entities': '%s,%s,' % (self.client2.pk, ''),
                "matrix_show_other": True
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)

        # todo know why these values are failing and fix them ;_))
        data = response.json()
        # product1_row = get_obj_from_list(data['data'], 'client_id', str(self.product1.pk))
        # print(product1_row)
        # # self.assertEqual(product1_row['__total_MXclient-%s' % self.client1.pk], 300)
        # self.assertEqual(product1_row['__total_MXclient-%s' % self.client2.pk], 600)
        # self.assertEqual(product1_row['__total_MXclient-----'], 900)

        response = self.client.get(
            reverse(
                "erp_framework:report",
                args=("product", "productclientsalesmatrix"),
            ),
            data={
                "matrix_entities": [self.client1.pk, self.client2.pk],
                "matrix_show_other": False,
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)

    # @skip('export to csv ')
    def test_export_to_csv(self):
        self.client.login(username="super", password="secret")

        response = self.client.get(
            reverse("erp_framework:report", args=("product", "total_sales")),
            data={"csv": True, "matrix_show_other": True},
        )
        # HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.status_code, 200, response)

    def test_default_order_by(self):
        self.client.login(username="super", password="secret")
        response = self.client.get(
            reverse(
                "erp_framework:report",
                args=("client", "clienttotalbalancesordered"),
            ),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        rows = get_rows(response.json())
        previous_balance = 0
        self.assertTrue(len(rows) > 1)
        for i, line in enumerate(rows):
            if i == 0:
                previous_balance = line["__balance__"]
            else:
                self.assertTrue(line["__balance__"] > previous_balance)

    @skip("Re Implement oder")
    def test_default_order_by_reversed(self):
        self.client.login(username="super", password="secret")
        response = self.client.get(
            reverse(
                "erp_framework:report",
                args=("client", "ClientTotalBalancesOrderedDESC"),
            ),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        rows = get_rows(response.json())
        previous_balance = 0
        self.assertTrue(len(rows) > 1)
        for i, line in enumerate(rows):
            if i == 0:
                previous_balance = line["__balance__"]
            else:
                self.assertTrue(line["__balance__"] < previous_balance)


@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class ReportTest2(BaseTestData, TestCase):
    """
    This is in a class on it's own as for some off reason, while executed as part the other class, it's picked up
    as ajax and redirect is not picked up
    """

    # todo
    @skip("Revise why failing")
    def test_redirect_report_list_when_access_a_report(self):
        """
        Test that accessing a report url directly without ajax return to the report list
        :return:
        """
        self.client.login(username="super", password="secret")
        response = self.client.get(
            reverse(
                "erp_framework:report",
                args=("client", "clientdetailedstatement"),
            ),
            data={},
            HTTP_X_REQUESTED_WITH="--",
            follow=False,
        )
        self.assertEqual(response.status_code, 302)


@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class TestAdmin(BaseTestData, TestCase):
    # def test_changelist(self):
    #     self.client.login(username="super", password="secret")
    #     url = Client.get_redirect_url_prefix()
    #     response = self.client.get(url)
    #     self.assertEqual(response.status_code, 200)

    def test_change_form(self):
        self.client.login(username="super", password="secret")
        url = reverse("admin:reporting_tests_client_change", args=(self.client2.pk,))
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_view_view(self):
        self.client.login(username="super", password="secret")
        url = reverse("admin:reporting_tests_client_view", args=(self.client2.pk,))
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_delete_view(self):
        self.client.login(username="super", password="secret")
        url = reverse("admin:reporting_tests_client_delete", args=(self.client2.pk,))
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_delete_post(self):
        self.client.login(username="super", password="secret")
        url = reverse("admin:reporting_tests_client_delete", args=(self.client2.pk,))
        response = self.client.post(url, data={"post": "yes"})
        self.assertEqual(response.status_code, 302)
        # import pdb; pdb.set_trace()
        self.assertFalse(Client.objects.filter(pk=self.client2.pk).exists())

    def test_history_view(self):
        self.client.login(username="super", password="secret")
        url = reverse("admin:reporting_tests_client_history", args=(self.client2.pk,))
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    # def test_revision_view(self):
    #     self.client.login(username='super', password='secret')
    #     url = reverse('admin:reporting_tests_client_revision', args=(self.client2.pk,))
    #     response = self.client.get(url)
    #     self.assertEqual(response.status_code, 200)

    def test_recoverlist_view(self):
        self.test_delete_post()
        self.client.login(username="super", password="secret")

        url = reverse("admin:reporting_tests_client_recoverlist")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        # deleted = response.context.get('deleted', False)
        # self.assertTrue(deleted)
        # return deleted

    # def test_recover_view(self):
    #     self.test_delete_post()
    #     self.client.login(username='super', password='secret')
    #
    #     url = reverse('admin:reporting_tests_client_recover', args=(self.client2.pk,))
    #     response = self.client.get(url)
    #     self.assertEqual(response.status_code, 200)

    def test_service_worker(self):
        # self.client.login(username='super', password='secret')

        url = reverse("admin:service-worker")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_manifest(self):
        # self.client.login(username='super', password='secret')

        url = reverse("admin:manifest")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_reset_password_link(self):
        self.client.login(username="super", password="secret")
        url = reverse("erp_framework:auth_user_change", args=(self.user.pk,))
        response = self.client.get(url)
        doc = pq(response.content)
        reset_password_url = doc("a.reset-password").attr("href")
        abs_url = urljoin(url, reset_password_url)
        response = self.client.get(abs_url)
        self.assertEqual(
            response.status_code, 200, "%s %s" % (response.status_code, abs_url)
        )

    def test_add(self):
        self.client.login(username="super", password="secret")
        response = self.client.post(
            reverse("erp_framework:reporting_tests_client_add"),
            data={"slug": 123, "name": "test client %s" % now()},
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Client.objects.filter(slug=123).exists())

    def test_app_index(self):
        self.client.login(username="super", password="secret")
        response = self.client.get(
            reverse("erp_framework:app_list", args=("reporting_tests",))
        )
        self.assertEqual(response.status_code, 200)

    def test_my_activity(self):
        self.client.login(username="super", password="secret")
        self.client.post(
            reverse("erp_framework:reporting_tests_client_add"),
            data={"slug": 123, "name": "test client %s" % now()},
        )
        inst = Client.objects.get(slug="123")
        response = self.client.post(
            reverse("erp_framework:reporting_tests_client_change", args=(inst.pk,)),
            data={"slug": 1232, "name": "test client %s" % now()},
        )
        url = reverse("admin:reporting_tests_client_delete", args=(inst.pk,))
        self.client.post(url, data={"post": "yes"})

        response = self.client.get(
            reverse("erp_framework:activity_myactivity_changelist")
        )
        self.assertEqual(response.status_code, 200)

    def test_my_activity_for_non_superuser_is_repeatable(self):
        """A non-superuser hides the user filter; make sure doing so does not
        eat into list_filter permanently (used to raise "pop from empty list")."""
        permission = Permission.objects.get(
            content_type=ContentType.objects.get_for_model(
                MyActivity, for_concrete_model=False
            ),
            codename="view_myactivity",
        )
        self.limited_user.user_permissions.add(permission)
        self.client.login(username="limited", password="password")

        url = reverse("erp_framework:activity_myactivity_changelist")
        for _i in range(3):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response.context["cl"].model_admin.get_list_filter(
                    response.wsgi_request
                ),
                [ActionFilter, RAContentTypeFilter],
            )

    @skip
    def test_logentry(self):
        self.client.login(username="super", password="secret")
        response = self.client.get(reverse("erp_framework:admin_logentry_changelist"))
        self.assertEqual(response.status_code, 200)

    def test_login(self):
        response = self.client.get(reverse("erp_framework:login"))
        self.assertEqual(response.status_code, 200)

    @skip
    def test_creation_of_report_permissions(self):
        self.assertTrue(
            self.user.has_perm("reporting_tests.print_productclientsalesmatrix")
        )

        from django.contrib.auth.models import Permission

        self.assertFalse(
            self.limited_user.has_perm("reporting_tests.print_productclientsalesmatrix")
        )
        qs = Permission.objects.filter(codename="print_productclientsalesmatrix")
        self.assertTrue(qs.exists())
        self.limited_user.user_permissions.add(qs[0])

        # reload limited_user so permission can take effect
        limited_user = User.objects.get(username="limited")
        self.assertTrue(
            limited_user.has_perm("reporting_tests.print_productclientsalesmatrix")
        )

    def test_report_access_limited_user_ajax(self):
        self.assertTrue(self.client.login(username="limited", password="password"))
        response = self.client.get(
            reverse(
                "erp_framework:report",
                args=("product", "productclientsalesmatrix"),
            ),
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 403, response)

    def test_report_access_limited_user_direct(self):
        """
        Test the access of a non authorized user
        :return:
        """
        self.assertTrue(self.client.login(username="limited", password="password"))
        response = self.client.get(
            reverse(
                "erp_framework:report",
                args=("product", "productclientsalesmatrix"),
            )
        )
        self.assertEqual(response.status_code, 403, response)

    def test_report_access_anon_user(self):
        response = self.client.get(
            reverse(
                "erp_framework:report",
                args=("product", "productclientsalesmatrix"),
            )
        )
        self.assertEqual(response.status_code, 302, response)
        self.assertEqual(urlparse(response.url).path, reverse("erp_framework:login"))

    def test_save_formset(self):
        self.client.login(username="super", password="secret")
        cash_expense_formsetname = "invoiceline_set"

        on_date = now()

        response = self.client.post(
            reverse("erp_framework:reporting_tests_invoice_add"),
            data={
                "slug": "999",
                "client": self.client1.pk,
                "date": now(),
                "date_1": on_date.strftime("%H:%M"),
                "date_0": on_date.strftime("%Y-%m-%d"),
                "%s-0-product" % cash_expense_formsetname: self.product1.pk,
                "%s-0-quantity" % cash_expense_formsetname: 10,
                "%s-0-price" % cash_expense_formsetname: 10,
                "%s-0-discount" % cash_expense_formsetname: 10,
                "%s-0-value" % cash_expense_formsetname: 10,
                "%s-TOTAL_FORMS" % (cash_expense_formsetname,): 1,
                "%s-INITIAL_FORMS" % (cash_expense_formsetname,): 0,
            },
        )
        # import pdb; pdb.set_trace()
        self.assertEqual(response.status_code, 302)
        self.assertTrue(InvoiceLine.objects.filter(slug=999).exists())

    def test_get_by_slug_view(self):
        self.client.login(username="super", password="secret")
        client = Client.objects.create(name="my name", lastmod_user_id=self.user.pk)
        response = self.client.get(
            reverse("admin:reporting_tests_client_get-by-slug", args=(client.slug,))
        )
        self.assertEqual(response.status_code, 302)
        response = self.client.get(
            reverse("admin:reporting_tests_client_get-by-slug", args=(client.slug,)),
            follow=True,
        )
        # import pdb; pdb.set_trace()
        self.assertEqual(response.context["original"], client)

    # def test_helpcenter_access(self):
    #     self.assertTrue(self.client.login(username='limited', password='password'))
    #     response = self.client.get(reverse('erp_framework:help-center'))
    #     self.assertEqual(response.status_code, 200, response)


@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class TestPrePolutaedAdmin(BaseTestData, TestCase):
    """erp_framework.admin.prepopulated.PrepopulatedInlineMixin / HeaderLookupAdminMixin"""

    PREFIX = "journalitem_set"

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.journal = Journal.objects.create(
            data="journal 1", lastmod_user=cls.user, date=now(), slug="j1"
        )

    def setUp(self):
        self.client.login(username="super", password="secret")

    def _formset(self, response):
        inline_formsets = response.context["inline_admin_formsets"]
        return inline_formsets[0].formset

    def test_prepopulated_formset_initial(self):
        response = self.client.get(reverse("erp_framework:reporting_tests_journal_add"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Client 1")
        self.assertContains(response, "Client 2")
        self.assertContains(response, "Client 3")

        formset = self._formset(response)
        expected = list(Client.objects.order_by("pk").values_list("pk", flat=True))
        self.assertEqual(len(formset.forms), len(expected))
        self.assertEqual([f.initial["client"] for f in formset.forms], expected)
        # extra data hook
        self.assertEqual(formset.forms[0].initial["data"], f"row-{self.client1.pk}")

    def test_rows_are_locked(self):
        response = self.client.get(reverse("erp_framework:reporting_tests_journal_add"))
        formset = self._formset(response)
        n = len(formset.forms)
        self.assertEqual(formset.min_num, n)
        self.assertEqual(formset.max_num, n)
        self.assertFalse(formset.can_delete)
        self.assertContains(response, f'name="{self.PREFIX}-MAX_NUM_FORMS" value="{n}"')

    def test_entity_rendered_readonly(self):
        response = self.client.get(reverse("erp_framework:reporting_tests_journal_add"))
        self.assertContains(
            response,
            f'<input type="hidden" name="{self.PREFIX}-0-client" value="{self.client1.pk}"',
        )
        self.assertNotContains(response, f'<select name="{self.PREFIX}-0-client"')

    def test_grid_config_and_media(self):
        response = self.client.get(reverse("erp_framework:reporting_tests_journal_add"))
        self.assertContains(response, f'id="{self.PREFIX}-erp-grid"')
        self.assertContains(response, "erp_framework/js/prepopulated_inline.js")
        self.assertContains(response, "erp_framework/vendor/htmx/htmx.min.js")
        formset = self._formset(response)
        self.assertTrue(formset.forms[0].fields["value"].disabled)

    def test_new_addition_in_change(self):
        """
        Test if a new entry in client would be visible in
        an already saved prepopulated formset
        """
        from .models import JournalItem

        JournalItem.objects.create(
            journal=self.journal,
            client=self.client1,
            lastmod_user=self.user,
            date=now(),
            slug="j1",
        )
        Client.objects.create(name="New Client Here", lastmod_user=self.user)

        response = self.client.get(
            reverse("erp_framework:reporting_tests_journal_change", args=(self.journal.pk,))
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Client 1")
        self.assertContains(response, "Client 2")
        self.assertContains(response, "Client 3")
        self.assertContains(response, "New Client Here")

        formset = self._formset(response)
        # 1 saved row + one prepopulated row per remaining client
        total = Client.objects.count()
        self.assertEqual(formset.initial_form_count(), 1)
        self.assertEqual(len(formset.forms), total)
        self.assertEqual(formset.max_num, total)
        clients = [f.initial.get("client") or f.instance.client_id for f in formset.forms]
        self.assertEqual(clients.count(self.client1.pk), 1)

    def test_post_saves_all_prepopulated_rows(self):
        from .models import JournalItem

        data = {
            "slug": "j2",
            "date_0": now().strftime("%Y-%m-%d"),
            "date_1": "10:00:00",
            "data": "journal 2",
            f"{self.PREFIX}-TOTAL_FORMS": "3",
            f"{self.PREFIX}-INITIAL_FORMS": "0",
            f"{self.PREFIX}-MIN_NUM_FORMS": "3",
            f"{self.PREFIX}-MAX_NUM_FORMS": "3",
        }
        for i, c in enumerate([self.client1, self.client2, self.client3]):
            data[f"{self.PREFIX}-{i}-client"] = c.pk
            data[f"{self.PREFIX}-{i}-data"] = "x" if i == 0 else ""
            # computed field: posted value must be ignored
            data[f"{self.PREFIX}-{i}-value"] = "999"
        response = self.client.post(reverse("erp_framework:reporting_tests_journal_add"), data)
        self.assertEqual(response.status_code, 302, getattr(response, "context", None) and [
            fs.formset.errors for fs in response.context["inline_admin_formsets"]
        ])
        journal = Journal.objects.get(data="journal 2")
        items = JournalItem.objects.filter(journal=journal)
        self.assertEqual(items.count(), 3)
        self.assertFalse(items.filter(value=999).exists())

    def test_header_lookup_redirects_to_existing(self):
        url = reverse("erp_framework:reporting_tests_journal_header_lookup")
        response = self.client.get(url, {"data": "journal 1", "_object_id": ""})
        self.assertEqual(
            response["HX-Redirect"],
            reverse("erp_framework:reporting_tests_journal_change", args=(self.journal.pk,)),
        )

    def test_header_lookup_reloads_add(self):
        url = reverse("erp_framework:reporting_tests_journal_header_lookup")
        response = self.client.get(url, {"data": "new one", "_object_id": ""})
        self.assertTrue(
            response["HX-Redirect"].startswith(
                reverse("erp_framework:reporting_tests_journal_add") + "?data=new"
            )
        )

    def test_header_lookup_ignores_self_on_change(self):
        url = reverse("erp_framework:reporting_tests_journal_header_lookup")
        response = self.client.get(url, {"data": "journal 1", "_object_id": self.journal.pk})
        self.assertNotIn("HX-Redirect", response)

    def test_header_lookup_attrs_on_form(self):
        response = self.client.get(reverse("erp_framework:reporting_tests_journal_add"))
        self.assertContains(response, 'hx-get="/reporting_tests/journal/header-lookup/"', html=False)


@override_settings(ROOT_URLCONF="reporting_tests.urls", USE_TZ=False)
class TestPrepopulatedSheet(BaseTestData, TestCase):
    """Fast grid rendering + GridAutosaveAdminMixin."""

    PREFIX = "journalitem_set"

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.journal = Journal.objects.create(data="journal 1", lastmod_user=cls.user, date=now(), slug="j1")

    def setUp(self):
        self.client.login(username="super", password="secret")
        self.url = reverse("erp_framework:reporting_tests_journal_grid_autosave")

    def _row(self, index, client, data="", **extra):
        row = f"{self.PREFIX}-{index}"
        post = {
            "_prefix": self.PREFIX,
            "_row": row,
            f"{row}-client": client.pk,
            f"{row}-data": data,
            f"{row}-value": "999",  # computed field: ignored
        }
        post.update(extra)
        return post

    # ── Rendering ───────────────────────────────────────────────────────────

    def test_fast_renderer_matches_django_widgets(self):
        from erp_framework.admin.templatetags.erp_grid import render_bound_field

        response = self.client.get(
            reverse("erp_framework:reporting_tests_journal_change", args=(self.journal.pk,))
        )
        formset = response.context["inline_admin_formsets"][0].formset
        checked = 0
        for form in formset.forms:
            for name in form.fields:
                self.assertHTMLEqual(render_bound_field(form[name]), str(form[name]))
                checked += 1
        self.assertGreater(checked, 0)

    def test_lean_grid_template(self):
        response = self.client.get(reverse("erp_framework:reporting_tests_journal_add"))
        self.assertTemplateUsed(response, "erp_framework/admin/edit_inline/prepopulated_grid.html")
        self.assertContains(response, f'id="{self.PREFIX}-group"')
        self.assertContains(response, f'id="{self.PREFIX}-0"')
        self.assertNotContains(response, f'id="{self.PREFIX}-empty"')  # no template row
        self.assertContains(response, 'data-erp-object-id=""')
        self.assertContains(response, "grid-autosave")

    def test_shortcuts_footer(self):
        from unittest.mock import patch

        from .admin import JournalItemInline

        url = reverse("erp_framework:reporting_tests_journal_add")
        response = self.client.get(url)
        self.assertContains(response, 'class="erp-grid-shortcuts')
        self.assertContains(response, "<kbd>Esc</kbd>")
        self.assertContains(response, "<kbd>Enter</kbd>")  # enter_as_tab is on

        with patch.object(JournalItemInline, "enter_as_tab", False):
            response = self.client.get(url)
            self.assertContains(response, 'class="erp-grid-shortcuts')
            self.assertNotContains(response, "<kbd>Enter</kbd>")

        with patch.object(JournalItemInline, "show_shortcuts_footer", False):
            response = self.client.get(url)
            self.assertNotContains(response, "erp-grid-shortcuts")

    def test_autosave_config_has_the_connection_messages_in_arabic(self):
        from django.utils import translation

        response = self.client.get(reverse("erp_framework:reporting_tests_journal_add"))
        inline = response.context["inline_admin_formsets"][0].opts
        with translation.override("ar"):
            messages = inline.grid_config["autosave"]["messages"]
        self.assertEqual(messages["offline"], "انقطع الاتصال، جارٍ إعادة المحاولة…")
        self.assertEqual(messages["rowOffline"], "لم يُحفظ بعد: في انتظار عودة الاتصال.")
        self.assertEqual(messages["failed"], "%(count)s سطر لم يتم حفظه")

    # ── Autosave ────────────────────────────────────────────────────────────

    def test_autosave_creates_then_updates_same_item(self):
        from .models import JournalItem

        post = self._row(3, self.client2, data="first", _object_id=self.journal.pk)
        response = self.client.post(self.url, post)
        self.assertEqual(response.status_code, 200, response.content)
        payload = response.json()
        self.assertTrue(payload["ok"])
        self.assertFalse(payload["created"])
        self.assertEqual(payload["objectId"], str(self.journal.pk))
        item = JournalItem.objects.get(journal=self.journal, client=self.client2)
        self.assertEqual(payload["pk"], item.pk)
        self.assertEqual(item.data, "first")
        self.assertEqual(item.value, 0)  # posted 999 ignored
        # save_formset hooks ran (TransactionAdmin copies these from the parent)
        self.assertEqual(item.slug, self.journal.slug)
        self.assertEqual(item.lastmod_user.username, "super")

        # Same row again (whatever its index): updated, never duplicated.
        post = self._row(7, self.client2, data="second", _object_id=self.journal.pk)
        response = self.client.post(self.url, post)
        self.assertEqual(response.json()["pk"], item.pk)
        self.assertEqual(JournalItem.objects.filter(journal=self.journal, client=self.client2).count(), 1)
        item.refresh_from_db()
        self.assertEqual(item.data, "second")
        self.assertEqual(response.json()["values"]["data"], "second")

    def test_autosave_on_add_page_creates_parent(self):
        from .models import JournalItem

        post = self._row(0, self.client1, data="x", _object_id="")
        post.update({"slug": "j9", "date_0": now().strftime("%Y-%m-%d"), "date_1": "10:00:00", "data": "journal 9"})
        response = self.client.post(self.url, post)
        self.assertEqual(response.status_code, 200, response.content)
        payload = response.json()
        journal = Journal.objects.get(data="journal 9")
        self.assertTrue(payload["created"])
        self.assertEqual(payload["objectId"], str(journal.pk))
        self.assertEqual(
            payload["changeUrl"], reverse("erp_framework:reporting_tests_journal_change", args=(journal.pk,))
        )
        self.assertTrue(JournalItem.objects.filter(journal=journal, client=self.client1).exists())

    def test_autosave_invalid_parent_returns_errors(self):
        post = self._row(0, self.client1, _object_id="")  # no header fields
        response = self.client.post(self.url, post)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["ok"])
        self.assertFalse(Journal.objects.exclude(pk=self.journal.pk).exists())

    def test_autosave_rejects_bad_requests(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        post = self._row(0, self.client1, _object_id=self.journal.pk)
        post["_row"] = "other-0"
        self.assertEqual(self.client.post(self.url, post).status_code, 400)
        post = self._row(0, self.client1, _object_id=self.journal.pk)
        post[f"{self.PREFIX}-0-client"] = "999999"
        self.assertEqual(self.client.post(self.url, post).status_code, 400)

    def test_save_never_duplicates_saved_rows(self):
        """A full Save posting rows as *new* (stale page / add page) updates saved items."""
        from .models import JournalItem

        self.client.post(self.url, self._row(1, self.client2, data="autosaved", _object_id=self.journal.pk))
        data = {
            "slug": "j1",
            "date_0": now().strftime("%Y-%m-%d"),
            "date_1": "10:00:00",
            "data": "journal 1",
            f"{self.PREFIX}-TOTAL_FORMS": "3",
            f"{self.PREFIX}-INITIAL_FORMS": "0",
            f"{self.PREFIX}-MIN_NUM_FORMS": "3",
            f"{self.PREFIX}-MAX_NUM_FORMS": "4",
        }
        for i, c in enumerate([self.client1, self.client2, self.client3]):
            data[f"{self.PREFIX}-{i}-client"] = c.pk
            data[f"{self.PREFIX}-{i}-data"] = f"saved-{i}"
        url = reverse("erp_framework:reporting_tests_journal_change", args=(self.journal.pk,))
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302)
        items = JournalItem.objects.filter(journal=self.journal)
        self.assertEqual(items.count(), 3)
        self.assertEqual(items.get(client=self.client2).data, "saved-1")

    def test_autosave_requires_change_permission(self):
        self.client.login(username="limited", password="password")
        post = self._row(0, self.client1, _object_id=self.journal.pk)
        self.assertEqual(self.client.post(self.url, post).status_code, 403)

    def test_autosave_parent_race_continues_on_saved_document(self):
        """Two first-row autosaves create the same document: the loser's insert fails and its row joins the winner."""
        from unittest.mock import patch

        from .admin import MovementPrepopulatedAdmin
        from .models import JournalItem

        winner = Journal.objects.create(data="journal 9", lastmod_user=self.user, date=now(), slug="j9")
        post = self._row(0, self.client1, data="x", _object_id="")
        post.update({"slug": "j9", "date_0": now().strftime("%Y-%m-%d"), "date_1": "10:00:00", "data": "journal 9"})

        def insert_twice(request, obj, form, change):
            """The loser's INSERT, failing on the database as a unique header would."""
            obj.pk, obj.lastmod_user = winner.pk, request.user
            obj.save(force_insert=True)

        with patch.object(MovementPrepopulatedAdmin, "save_model", side_effect=insert_twice):
            response = self.client.post(self.url, post)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["objectId"], str(winner.pk))
        self.assertFalse(response.json()["created"])
        self.assertEqual(JournalItem.objects.get(journal=winner, client=self.client1).data, "x")

    def _add_page_post(self, **header):
        """An add-page first-row autosave with the given header fields."""
        post = self._row(0, self.client1, data="x", _object_id="")
        post.update(header)
        return post

    def test_autosave_parent_race_without_header_fields_raises(self):
        """Without header fields to find the other document by, the failed create is raised."""
        from unittest.mock import patch

        from django.db import IntegrityError

        from .admin import MovementPrepopulatedAdmin

        def insert_twice(request, obj, form, change):
            """An INSERT that fails on the primary key."""
            obj.pk, obj.lastmod_user = self.journal.pk, request.user
            obj.save(force_insert=True)

        post = self._add_page_post(slug="j9", date_0=now().strftime("%Y-%m-%d"), date_1="10:00:00", data="journal 9")
        with patch.object(MovementPrepopulatedAdmin, "save_model", side_effect=insert_twice), patch.object(
            MovementPrepopulatedAdmin, "header_lookup_fields", ()
        ), self.assertRaises(IntegrityError):
            self.client.post(self.url, post)

    def test_autosave_invalid_header_continues_on_the_saved_document(self):
        """An add-page autosave whose header names a saved document continues on it, even if the form is invalid."""
        response = self.client.post(self.url, self._add_page_post(data="journal 1"))  # no date
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["objectId"], str(self.journal.pk))

    def test_autosave_does_not_continue_on_a_document_the_user_may_not_change(self):
        """A user who may add but not change documents gets the form errors, not the saved document."""
        for codename in ("add_journal", "add_journalitem"):
            self.limited_user.user_permissions.add(Permission.objects.get(codename=codename))
        self.client.login(username="limited", password="password")
        response = self.client.post(self.url, self._add_page_post(data="journal 1"))
        self.assertEqual(response.status_code, 400)

    # ── Rows changed elsewhere ──────────────────────────────────────────────

    def _page(self):
        """GET the change page; return its URL and the POST its Save button sends (cells and their originals)."""
        url = reverse("erp_framework:reporting_tests_journal_change", args=(self.journal.pk,))
        formset = self.client.get(url).context["inline_admin_formsets"][0].formset
        data = {"slug": "j1", "date_0": now().strftime("%Y-%m-%d"), "date_1": "10:00:00", "data": "journal 1"}
        data.update({formset.management_form.add_prefix(k): v for k, v in formset.management_form.initial.items()})
        for form in formset.forms:
            for name, field in form.fields.items():
                value = form[name].value()
                if field.disabled or value is None:
                    continue
                data[form.add_prefix(name)] = value
                if field.show_hidden_initial:
                    data[form.add_initial_prefix(name)] = value
        return url, data

    def _page_row(self, data, client):
        """Prefix of the page row for ``client``."""
        return next(key[: -len("-client")] for key, value in data.items() if key.endswith("-client") and value == client.pk)

    def _saved_item(self, data="loaded", value=10):
        """A saved line of client 2, as an earlier visit would have left it."""
        from .models import JournalItem

        self.client.post(self.url, self._row(1, self.client2, data=data, _object_id=self.journal.pk))
        JournalItem.objects.filter(journal=self.journal, client=self.client2).update(value=value)
        return JournalItem.objects.get(journal=self.journal, client=self.client2)

    def test_page_carries_each_cell_original(self):
        """Editable cells render their original value; computed cells and the entity do not."""
        response = self.client.get(reverse("erp_framework:reporting_tests_journal_change", args=(self.journal.pk,)))
        self.assertContains(response, f'name="initial-{self.PREFIX}-0-data"')
        self.assertNotContains(response, f'name="initial-{self.PREFIX}-0-value"')
        self.assertNotContains(response, f'name="initial-{self.PREFIX}-0-client"')

    def test_save_keeps_a_row_changed_elsewhere(self):
        """A Save from an older page keeps a row someone else changed meanwhile, when this page did not change it."""
        from .models import JournalItem

        item = self._saved_item()
        url, data = self._page()
        JournalItem.objects.filter(pk=item.pk).update(data="repriced")
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.data, "repriced")

    def test_save_refuses_a_cell_changed_here_and_elsewhere(self):
        """A cell changed on this page and in the database since the page loaded is refused with a message."""
        from .models import JournalItem

        item = self._saved_item()
        url, data = self._page()
        data[f"{self._page_row(data, self.client2)}-data"] = "mine"
        JournalItem.objects.filter(pk=item.pk).update(data="repriced")
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Changed by someone else after this page was loaded")
        item.refresh_from_db()
        self.assertEqual(item.data, "repriced")

    def test_save_writes_a_cell_changed_here_only(self):
        """A cell changed only on this page is saved."""
        item = self._saved_item()
        url, data = self._page()
        data[f"{self._page_row(data, self.client2)}-data"] = "mine"
        self.assertEqual(self.client.post(url, data).status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.data, "mine")

    def test_save_merges_a_server_update_between_load_and_save(self):
        """A re-pricing of one cell after the page loaded survives a Save that changed another cell of the row."""
        from unittest.mock import patch

        from .admin import JournalItemInline
        from .models import JournalItem

        item = self._saved_item(value=10)
        with patch.object(JournalItemInline, "computed_fields", {}):
            url, data = self._page()
            row = self._page_row(data, self.client2)
            JournalItem.objects.filter(pk=item.pk).update(value=24)
            data[f"{row}-data"] = "mine"
            self.assertEqual(self.client.post(url, data).status_code, 302)
        item.refresh_from_db()
        self.assertEqual((item.data, item.value), ("mine", 24))

    def test_save_from_an_older_add_page_keeps_rows_saved_elsewhere(self):
        """Rows drawn as new and saved by another tab meanwhile keep that tab's values when this page left them."""
        from .models import JournalItem

        url, data = self._page()
        item = self._saved_item(data="other tab")
        self.assertEqual(self.client.post(url, data).status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.data, "other tab")
        self.assertEqual(JournalItem.objects.filter(journal=self.journal).count(), 4)

    def test_autosave_merges_a_server_update_between_load_and_save(self):
        """An autosave of one cell keeps another cell the server updated after the page loaded, and returns it."""
        from unittest.mock import patch

        from .admin import JournalItemInline
        from .models import JournalItem

        item = self._saved_item(value=10)
        JournalItem.objects.filter(pk=item.pk).update(value=24)
        row = f"{self.PREFIX}-1"
        drawn = {f"{row}-value": "10.00", f"initial-{row}-value": "10.00", f"initial-{row}-data": "loaded"}
        with patch.object(JournalItemInline, "computed_fields", {}):
            response = self.client.post(self.url, self._row(1, self.client2, data="mine", _object_id=self.journal.pk, **drawn))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["values"]["value"], "24.00")
        item.refresh_from_db()
        self.assertEqual((item.data, item.value), ("mine", 24))

    def test_autosave_refuses_a_cell_changed_elsewhere(self):
        """An autosave of a cell the database changed since the page loaded answers 400 and keeps the saved value."""
        from .models import JournalItem

        item = self._saved_item()
        JournalItem.objects.filter(pk=item.pk).update(data="repriced")
        drawn = {f"initial-{self.PREFIX}-1-data": "loaded"}
        response = self.client.post(self.url, self._row(1, self.client2, data="mine", _object_id=self.journal.pk, **drawn))
        self.assertEqual(response.status_code, 400)
        message = "Changed by someone else after this page was loaded. Open the document again to see the saved value."
        self.assertEqual(response.json()["errors"]["data"], [message])
        item.refresh_from_db()
        self.assertEqual(item.data, "repriced")

    def test_save_reports_an_invalid_cell_left_as_drawn(self):
        """A cell left as drawn whose saved value fails validation is reported, not a server error."""
        from django.db import connection

        from .models import JournalItem

        if connection.vendor != "sqlite":
            self.skipTest("needs a value longer than the column, which only SQLite stores")
        item = self._saved_item()
        JournalItem.objects.filter(pk=item.pk).update(data="x" * 101)
        url, data = self._page()
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ensure this value has at most 100 characters")

    def test_lock_document_locks_saved_documents_only(self):
        """``lock_document`` selects the saved document's row for update, and does nothing for an unsaved one."""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from erp_framework.admin.prepopulated import lock_document

        with CaptureQueriesContext(connection) as saved:
            lock_document(self.journal)
        with CaptureQueriesContext(connection) as unsaved:
            lock_document(Journal())
        self.assertEqual(len(saved), 1)
        self.assertRegex(saved[0]["sql"], rf"= {self.journal.pk}\b")
        self.assertEqual(len(unsaved), 0)

    def test_get_formset_mixes_the_row_rules_into_a_given_form(self):
        """``get_formset(form=..., fields=...)`` keeps the given form and fields, sized for the document."""
        from django import forms
        from django.test import RequestFactory

        from erp_framework.admin.prepopulated import SheetRowFormMixin
        from erp_framework.sites import erp_admin_site

        from .admin import JournalItemInline

        class CustomForm(forms.ModelForm):
            """A project's own row form."""

        self._saved_item()
        request = RequestFactory().get("/")
        request.user = User.objects.get(username="super")
        inline = JournalItemInline(Journal, erp_admin_site)
        FormSet = inline.get_formset(request, self.journal, form=CustomForm, fields=["client", "data"])
        self.assertIs(inline.get_sheet_row_form(FormSet.form), FormSet.form)
        self.assertTrue(issubclass(FormSet.form, CustomForm))
        self.assertTrue(issubclass(FormSet.form, SheetRowFormMixin))
        self.assertNotIn("value", FormSet.form.base_fields)
        self.assertEqual(FormSet.extra, 3)  # clients without a saved row

    def test_autosave_values_use_the_originals_format(self):
        """Autosave answers a cell with an original as a Save posts it back, other cells as their widget shows them."""
        from django import forms

        from erp_framework.admin.prepopulated import GridAutosaveAdminMixin

        class RowForm(forms.Form):
            """A row with a checkbox carrying its original and a select without one."""

            flag = forms.BooleanField(show_hidden_initial=True, initial=True)
            kind = forms.ChoiceField(choices=[("a", "A")], initial="a")

        self.assertEqual(GridAutosaveAdminMixin._autosave_values(RowForm()), {"flag": "True", "kind": ["a"]})

    def test_fast_renderer_renders_posted_originals_fast(self):
        """A posted original re-renders as posted, through the fast path."""
        from unittest.mock import patch

        from django.forms.boundfield import BoundField
        from django.test import RequestFactory

        from erp_framework.admin.templatetags.erp_grid import render_bound_field
        from erp_framework.sites import erp_admin_site

        from .admin import JournalItemInline

        url, data = self._page()
        data[f"initial-{self.PREFIX}-0-data"] = "drawn"
        request = RequestFactory().post(url, data)
        request.user = User.objects.get(username="super")
        FormSet = JournalItemInline(Journal, erp_admin_site).get_formset(request, self.journal)
        bound = FormSet(request.POST, instance=self.journal, prefix=self.PREFIX).forms[0]["data"]
        expected = str(bound)
        self.assertIn('value="drawn"', expected)
        with patch.object(BoundField, "as_widget", side_effect=AssertionError("slow path")):
            self.assertHTMLEqual(render_bound_field(bound), expected)


class ReportRegistryTest(TestCase):
    def test_report_registery(self):
        from .reports import ProductClientSales
        from erp_framework.reporting.registry import report_registry
        from erp_framework.reporting.registry import register_report_view

        class ProductClientSales2(ProductClientSales):
            report_slug = "client_sales_of_products_2"

        register_report_view(ProductClientSales2)
        report = report_registry.get("client", "client_sales_of_products_2")
        self.assertIsNotNone(report)

        def get_from_non_existing_admin_site():
            report = report_registry.get(
                "client", "client_sales_of_products_2", admin_site="admin"
            )
            return report

        self.assertRaises(NotRegistered, get_from_non_existing_admin_site)

        register_report_view(ProductClientSales2, admin_site_names=["admin"])
        report = report_registry.get(
            "client", "client_sales_of_products_2", admin_site="admin"
        )
        self.assertIsNotNone(report)

        @register_report_view(admin_site_names=["admin"])
        class ProductClientSales2(ProductClientSales):
            report_slug = "client_sales_of_products_3"

        report = report_registry.get(
            "client", "client_sales_of_products_3", admin_site="admin"
        )
        self.assertIsNotNone(report)
