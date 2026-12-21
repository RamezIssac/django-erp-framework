"""The report settings ``hidden_reports`` and ``report_menu_groups``, report descriptions and the menu heading."""

import importlib.util
import unittest
from unittest import mock

from django.conf import settings
from django.contrib.admin.sites import NotRegistered
from django.contrib.auth.models import Permission
from django.core.checks import run_checks
from django.http import Http404
from django.template import RequestContext, Template
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext_lazy
from pyquery import PyQuery as pq

from erp_framework.admin.base import ERPFrameworkAdminSiteBase
from erp_framework.reporting.admin import _allowed_report_choices_for_user
from erp_framework.reporting.registry import ReportRegistry, report_registry
from erp_framework.reporting.templatetags.erp_reporting_tags import report_menu_groups

from .models import SimpleSales
from .reports import ClientDetailedStatement, ClientTotalBalance, ProductSalesMonthlySeries, ProductTotalSales
from .tests import BaseTestData

HAS_ADMIN_API = importlib.util.find_spec("admin_api_mcp") is not None
if HAS_ADMIN_API:
    # Imported here: it registers its admin models, which the admin URLs must include when first built.
    from erp_framework.api import erp_mcp_site
HAS_JAZZMIN = importlib.util.find_spec("jazzmin") is not None
JAZZY_INTEGRATION = "erp_framework.admin.jazzy_tabler_integration"
JAZZMIN_APPS = [
    "erp_framework.admin.jazzmin_integration",
    "erp_framework.admin",
    "jazzmin",
    *(app for app in settings.INSTALLED_APPS if app not in ("jazzy_tabler", "erp_framework.admin")),
]
JAZZY_MENU = "jazzy_tabler/report_menu.html"
ACCOUNTS = {"title": "Who owes what", "reports": ["client.clientdetailedstatement", "client.balances"]}
SALES = {"title": "What was sold", "reports": ["product.total_sales"]}


class PortalOnlyBalances(ClientTotalBalance):
    """A report the tests register on the ``portal`` admin site alone."""

    report_slug = "portal-only"


class NoBaseModelReport(ClientTotalBalance):
    """A report with no base model: its namespace is its module name."""

    base_model = None
    report_model = SimpleSales
    report_slug = "no-base-model"


def erp_settings(**values):
    """Override ``ERP_FRAMEWORK_SETTINGS`` with ``values``."""
    return override_settings(ERP_FRAMEWORK_SETTINGS=values)


def report_url(code):
    """Return the URL of the report with ``code``."""
    return reverse("erp_framework:report", args=code.split("."))


def codes(reports):
    """Return the codes of ``reports``."""
    return [report.get_report_code() for report in reports]


@override_settings(
    ROOT_URLCONF="docs_tests.urls", USE_TZ=False, INSTALLED_APPS=[JAZZY_INTEGRATION, *settings.INSTALLED_APPS]
)
class ReportMenuTestCase(BaseTestData, TestCase):
    """Renders the reports menu and the admin pages with the jazzy-tabler integration installed."""

    def request(self, user=None):
        """Return a request of ``user`` (default: the superuser) on the ERP admin site."""
        request = RequestFactory().get("/")
        request.user = user or self.user
        request.current_app = "erp_framework"
        return request

    def render(self, source, user=None, **context):
        """Render the template ``source``, with the report tags loaded, for ``user``."""
        template = Template("{% load erp_reporting_tags %}" + source)
        return template.render(RequestContext(self.request(user), context))

    def menu(self, template_name=JAZZY_MENU, user=None, **context):
        """Return the reports menu rendered with ``template_name`` as a PyQuery document."""
        html = self.render("{% render_reports_menu template_name=name %}", user, name=template_name, **context)
        return pq(f"<ul>{html}</ul>")

    def menu_links(self, **kwargs):
        """Return the report URLs the menu links to, in order."""
        return [link.get("href") for link in self.menu(**kwargs)("a[href^='/']")]

    def grant_view(self, model_name):
        """Give the limited user the view permission of the test model ``model_name``."""
        permission = Permission.objects.get(codename=f"view_{model_name}", content_type__app_label="reporting_tests")
        self.limited_user.user_permissions.add(permission)


class HiddenReportsTest(ReportMenuTestCase):
    """E18: ``hidden_reports`` takes a report out of the URL, the menu, MCP, the permission admin and the widgets."""

    def setUp(self):
        """Log in the superuser, who passes every report permission."""
        self.client.force_login(self.user)

    def test_hidden_report_url_answers_404(self):
        """A hidden report answers 404 to a superuser; its sibling still answers 200."""
        self.assertEqual(self.client.get(report_url("client.balances")).status_code, 200)
        with erp_settings(hidden_reports=["client.balances"]):
            self.assertEqual(self.client.get(report_url("client.balances")).status_code, 404)
            self.assertEqual(self.client.get(report_url("product.total_sales")).status_code, 200)

    def test_hidden_code_matches_in_any_case(self):
        """The code in the setting matches the report whatever its letter case."""
        with erp_settings(hidden_reports=["Client.Balances"]):
            self.assertEqual(self.client.get(report_url("client.balances")).status_code, 404)

    def test_unknown_report_url_answers_404(self):
        """A URL of no registered report answers 404."""
        self.assertEqual(self.client.get(report_url("client.no-such-report")).status_code, 404)
        self.assertEqual(self.client.get(report_url("no-such-model.balances")).status_code, 404)

    def test_not_found_names_the_report(self):
        """The 404 of an unknown report carries its base model and slug."""
        from erp_framework.sites import erp_admin_site

        with self.assertRaisesMessage(Http404, "No report client/no-such-report."):
            erp_admin_site.get_report_view(self.request(), "client", "no-such-report")

    def test_report_view_reads_the_reports_of_its_own_site(self):
        """An admin site runs a report registered on it alone; the default site answers 404 for it."""
        report_registry.register(PortalOnlyBalances, ["portal"])
        self.addCleanup(report_registry.unregister, PortalOnlyBalances)
        portal = ERPFrameworkAdminSiteBase(name="portal")
        with mock.patch.object(PortalOnlyBalances, "as_view", return_value=lambda request: "ran"):
            self.assertEqual(portal.get_report_view(self.request(), "client", "portal-only"), "ran")
        self.assertEqual(self.client.get(report_url("client.portal-only")).status_code, 404)

    def test_hidden_report_is_left_out_of_the_menu(self):
        """The grouped and the flat menu drop the hidden report and keep the others."""
        hidden, shown = report_url("client.balances"), report_url("product.total_sales")
        for context in ({}, {"template_name": "reporting/flat_menu.html"}):
            with self.subTest(context):
                self.assertIn(hidden, self.menu_links(**context))
                with erp_settings(hidden_reports=["client.balances"]):
                    links = self.menu_links(**context)
                self.assertNotIn(hidden, links)
                self.assertIn(shown, links)

    def test_hidden_report_is_left_out_of_the_flat_list(self):
        """``flat=True`` lists every report but the hidden one."""
        with erp_settings(hidden_reports=["client.balances"]):
            html = self.render("{% render_reports_menu template_name=name flat=True %}", name=JAZZY_MENU)
        links = [link.get("href") for link in pq(f"<ul>{html}</ul>")("a[href^='/']")]
        self.assertNotIn(report_url("client.balances"), links)
        self.assertIn(report_url("product.total_sales"), links)

    def test_registry_reads_drop_the_hidden_report(self):
        """``get_all_reports`` drops it unless ``include_hidden``; ``get`` raises ``NotRegistered``."""
        with erp_settings(hidden_reports=["client.balances"]):
            self.assertNotIn(ClientTotalBalance, report_registry.get_all_reports(admin_site="erp_framework"))
            self.assertNotIn(ClientTotalBalance, report_registry.get_all_reports(all_sites=True))
            self.assertIn(ClientTotalBalance, report_registry.get_all_reports(all_sites=True, include_hidden=True))
            with self.assertRaisesMessage(NotRegistered, "client.balances is hidden"):
                report_registry.get("client", "balances")
        self.assertIs(report_registry.get("client", "balances"), ClientTotalBalance)

    def test_hidden_report_is_left_out_of_the_permission_choices(self):
        """The report permission inline offers the user's reports but the hidden one."""
        self.grant_view("client")
        self.assertIn("client.balances", dict(_allowed_report_choices_for_user(self.limited_user)))
        with erp_settings(hidden_reports=["client.balances"]):
            choices = dict(_allowed_report_choices_for_user(self.limited_user))
        self.assertNotIn("client.balances", choices)
        self.assertIn("client.clientdetailedstatement", choices)

    @unittest.skipUnless(HAS_ADMIN_API, "needs django-admin-api-mcp")
    def test_hidden_report_is_left_out_of_the_mcp_catalog(self):
        """``list_reports`` drops the hidden report and ``run_report`` answers that it is unknown."""
        request = RequestFactory().post("/mcp/")
        request.user = self.user
        with erp_settings(hidden_reports=["client.balances"]):
            listed = erp_mcp_site.call_tool(request, "list_reports", {})
            run = erp_mcp_site.call_tool(request, "run_report", {"report": "client.balances", "params": {}})
        listed_codes = [report["report"] for report in listed.data["reports"]]
        self.assertNotIn("client.balances", listed_codes)
        self.assertIn("product.total_sales", listed_codes)
        self.assertTrue(run.is_error)
        self.assertIn("Unknown report 'client.balances'", run.data["detail"])

    def test_widget_tags_render_nothing_for_a_hidden_report(self):
        """``get_report`` returns None for a hidden report; ``get_widget`` and ``get_html_panel`` render nothing."""
        source = (
            "{% get_report base_model='client' report_slug='balances' as report %}"
            "[{% get_widget report %}|{% get_html_panel report %}]"
        )
        widget, panel = self.render(source).strip("[]").split("|")
        self.assertIn('data-report-url="/admin/reports/client/balances/"', widget)
        self.assertIn('data-report-url="/admin/reports/client/balances/"', panel)
        with erp_settings(hidden_reports=["client.balances"]):
            self.assertEqual(self.render(source), "[|]")

    def test_widget_tags_raise_for_an_unknown_report(self):
        """``get_report`` raises for a report that is not registered, and ``get_widget`` for an empty value."""
        with self.assertRaises(NotRegistered):
            self.render("{% get_report base_model='client' report_slug='no-such-report' as report %}")
        with self.assertRaisesMessage(ValueError, "report argument is empty"):
            self.render("{% get_widget missing %}")
        with self.assertRaisesMessage(ValueError, "report argument is empty"):
            self.render("{% get_html_panel missing %}")


class ReportSettingsCheckTest(TestCase):
    """``erp_framework.W002`` and ``W003``: a setting names a code of no registered report."""

    def warnings(self):
        """Return ``(id, message)`` of the report settings warnings of a full system check run."""
        return [(m.id, m.msg) for m in run_checks() if m.id in ("erp_framework.W002", "erp_framework.W003")]

    def test_registered_codes_pass(self):
        """Codes of registered reports raise no warning, in any letter case, hidden or not."""
        groups = [{"title": "Accounts", "reports": ["client.balances", "Product.Total_Sales"]}]
        with erp_settings(hidden_reports=["client.balances", "Product.Total_Sales"], report_menu_groups=groups):
            self.assertEqual(self.warnings(), [])

    def test_no_settings_pass(self):
        """A project that sets neither setting gets no warning."""
        self.assertEqual(self.warnings(), [])

    def test_unknown_hidden_report_warns(self):
        """``hidden_reports`` with a code of no report gives one W002 naming the code."""
        with erp_settings(hidden_reports=["client.balances", "client.typo"]):
            self.assertEqual(
                self.warnings(),
                [
                    (
                        "erp_framework.W002",
                        "ERP_FRAMEWORK_SETTINGS['hidden_reports'] names 'client.typo', "
                        "which matches no registered report.",
                    )
                ],
            )

    def test_unknown_menu_group_report_warns(self):
        """``report_menu_groups`` with a code of no report gives one W003 naming the code."""
        groups = [ACCOUNTS, {"title": "Sales", "reports": ["product.total_sales", "product.typo"]}]
        with erp_settings(report_menu_groups=groups):
            self.assertEqual(
                self.warnings(),
                [
                    (
                        "erp_framework.W003",
                        "ERP_FRAMEWORK_SETTINGS['report_menu_groups'] names 'product.typo', "
                        "which matches no registered report.",
                    )
                ],
            )


class RegistryTest(TestCase):
    """``ReportRegistry.unregister`` and ``get_base_models`` on a registry of its own."""

    def setUp(self):
        """A registry of its own with two client reports and one product report on two sites."""
        self.registry = ReportRegistry()
        for report in (ClientTotalBalance, ClientDetailedStatement, ProductTotalSales):
            self.registry.register(report, ["erp_framework", "portal"])

    def test_unregister_removes_the_report_from_every_site(self):
        """The report leaves both sites; its sibling and its base model stay."""
        self.registry.unregister(ClientTotalBalance)
        for site in ("erp_framework", "portal"):
            self.assertEqual(
                self.registry.get_all_reports(admin_site=site), [ClientDetailedStatement, ProductTotalSales]
            )
            with self.assertRaises(NotRegistered):
                self.registry.get("client", "balances", admin_site=site)
        self.assertEqual(
            self.registry.get_base_models(), [ClientTotalBalance.base_model, ProductTotalSales.base_model]
        )

    def test_unregister_from_one_site(self):
        """``erp_admin_sites_names`` limits the removal to those sites."""
        self.registry.unregister(ClientTotalBalance, ["portal"])
        self.assertIs(self.registry.get("client", "balances", admin_site="erp_framework"), ClientTotalBalance)
        self.assertNotIn(ClientTotalBalance, self.registry.get_all_reports(admin_site="portal"))

    def test_last_report_of_a_base_model_takes_its_group_with_it(self):
        """The base model leaves ``get_base_models`` and the per-model groups with its last report."""
        self.registry.unregister(ProductTotalSales)
        self.assertEqual(self.registry.get_base_models(), [ClientTotalBalance.base_model])
        groups = self.registry.get_base_models_with_reports("erp_framework")
        self.assertEqual([meta.model_name for meta, _ in groups], ["client"])

    def test_base_models_leave_out_a_model_with_hidden_reports_only(self):
        """``get_base_models`` lists each base model once and drops one whose reports are all hidden."""
        self.assertEqual(
            self.registry.get_base_models(), [ClientTotalBalance.base_model, ProductTotalSales.base_model]
        )
        with erp_settings(hidden_reports=["product.total_sales"]):
            self.assertEqual(self.registry.get_base_models(), [ClientTotalBalance.base_model])

    def test_report_without_a_base_model_groups_under_its_namespace(self):
        """A report with no base model is grouped under its module name."""
        self.registry.register(NoBaseModelReport, ["erp_framework"])
        groups = self.registry.get_base_models_with_reports("erp_framework")
        self.assertEqual(groups[-1], ("test_report_menu", [NoBaseModelReport]))

    def test_unregister_twice_raises(self):
        """A report that is not registered raises ``NotRegistered`` naming its code."""
        self.registry.unregister(ClientTotalBalance)
        with self.assertRaisesMessage(NotRegistered, "Report client.balances is not registered"):
            self.registry.unregister(ClientTotalBalance)
        with self.assertRaises(NotRegistered):
            self.registry.unregister(ProductTotalSales, ["no-such-site"])


class ReportMenuGroupsTest(ReportMenuTestCase):
    """D5: ``report_menu_groups`` groups the menu by question; the other reports keep their base model group."""

    def groups(self, user=None, current_report=None):
        """Return the menu groups of ``user`` as ``[(title, codes, is_active)]``."""
        menu = self.menu(user=user, CURRENT_REPORT=current_report)
        return [
            (
                pq(item)(".nav-link-title").text(),
                [link.get("href") for link in pq(item)(".dropdown-menu a")],
                "active" in item.get("class").split(),
            )
            for item in menu("li.dropdown")
        ]

    def test_without_the_setting_the_menu_groups_by_base_model(self):
        """One group per base model, titled by its verbose name, in registration order."""
        titles = [title for title, _, _ in self.groups()]
        self.assertEqual(titles[:2], ["Client", "Product"])
        client_links = self.groups()[0][1]
        self.assertEqual(client_links[0], report_url("client.balances"))
        self.assertIn(report_url("client.clientdetailedstatement"), client_links)

    def test_named_groups_come_first_in_the_setting_order(self):
        """The named groups lead, each with its reports in the order the setting lists them."""
        with erp_settings(report_menu_groups=[SALES, ACCOUNTS]):
            groups = self.groups()
        self.assertEqual(groups[0], ("What was sold", [report_url("product.total_sales")], False))
        self.assertEqual(
            groups[1],
            (
                "Who owes what",
                [report_url("client.clientdetailedstatement"), report_url("client.balances")],
                False,
            ),
        )

    def test_reports_no_group_names_keep_their_base_model_group(self):
        """A report outside every named group shows once, under its base model, after the named groups."""
        with erp_settings(report_menu_groups=[ACCOUNTS, SALES]):
            groups = self.groups()
        titles = [title for title, _, _ in groups]
        self.assertEqual(titles[:4], ["Who owes what", "What was sold", "Client", "Product"])
        client_links, product_links = groups[2][1], groups[3][1]
        self.assertNotIn(report_url("client.balances"), client_links)
        self.assertNotIn(report_url("client.clientdetailedstatement"), client_links)
        self.assertIn(report_url("client.clientsalesmonthlyseries"), client_links)
        self.assertNotIn(report_url("product.total_sales"), product_links)
        self.assertIn(report_url("product.productsalesmonthlyseries"), product_links)

    def test_a_base_model_group_with_every_report_named_is_dropped(self):
        """A base model whose reports all sit in named groups gets no group of its own."""
        product_codes = [code for code in codes(report_registry.get_all_reports("erp_framework")) if "product." in code]
        with erp_settings(report_menu_groups=[{"title": "Items", "reports": product_codes}]):
            titles = [title for title, _, _ in self.groups()]
        self.assertIn("Items", titles)
        self.assertNotIn("Product", titles)

    def test_group_codes_match_in_any_case(self):
        """A code in a group matches the report whatever its letter case."""
        with erp_settings(report_menu_groups=[{"title": "Sales", "reports": ["Product.Total_Sales"]}]):
            self.assertEqual(self.groups()[0][:2], ("Sales", [report_url("product.total_sales")]))

    def test_user_sees_only_permitted_reports_and_non_empty_groups(self):
        """A user with the product permission alone gets the sales group, and no accounts or client group."""
        self.grant_view("product")
        with erp_settings(report_menu_groups=[ACCOUNTS, SALES]):
            groups = self.groups(user=self.limited_user)
        self.assertEqual([title for title, _, _ in groups], ["What was sold", "Product"])
        self.assertEqual(groups[0][1], [report_url("product.total_sales")])

    def test_hidden_and_unknown_codes_are_left_out_of_a_group(self):
        """A group shows neither a hidden report nor a code of no report."""
        group = {"title": "Mixed", "reports": ["client.balances", "client.typo", "product.total_sales"]}
        with erp_settings(report_menu_groups=[group], hidden_reports=["client.balances"]):
            self.assertEqual(self.groups()[0][:2], ("Mixed", [report_url("product.total_sales")]))

    def test_group_of_the_current_report_is_active(self):
        """The group holding the report on screen is active, named or per base model, and no other."""
        with erp_settings(report_menu_groups=[ACCOUNTS, SALES]):
            named = self.groups(current_report=ClientTotalBalance)
            fallback = self.groups(current_report=ProductSalesMonthlySeries)
        self.assertEqual([title for title, _, active in named if active], ["Who owes what"])
        self.assertEqual([title for title, _, active in fallback if active], ["Product"])
        self.assertEqual([title for title, _, active in self.groups() if active], [])

    def test_translatable_group_title_follows_the_language(self):
        """A lazy title renders in the active language."""
        group = {"title": gettext_lazy("This month"), "reports": ["client.balances"]}
        with erp_settings(report_menu_groups=[group]), translation.override("ar"):
            self.assertEqual(self.groups()[0][0], "هذا الشهر")

    def test_flat_menu_template_renders_the_groups(self):
        """``reporting/flat_menu.html`` renders the same groups as a tree, the current one open."""
        with erp_settings(report_menu_groups=[ACCOUNTS, SALES]):
            menu = self.menu(template_name="reporting/flat_menu.html", CURRENT_REPORT=ProductTotalSales)
        items = menu("li.has-treeview")
        self.assertEqual(pq(items[0]).children("a").text(), "Who owes what")
        self.assertEqual(pq(items[1]).children("a").text(), "What was sold")
        self.assertEqual(
            [link.get("href") for link in pq(items[0])(".nav-treeview a")],
            [report_url("client.clientdetailedstatement"), report_url("client.balances")],
        )
        self.assertEqual([pq(item).has_class("menu-open") for item in items[:2]], [False, True])

    def test_base_models_reports_tuple_keeps_every_permitted_report(self):
        """The earlier context variable still carries the per base model groups, named groups or not."""
        source = (
            "{% for meta, reports in base_models_reports_tuple %}"
            "{{ meta.model_name }}:{{ reports|length }};{% endfor %}"
        )
        with mock.patch(
            "erp_framework.reporting.templatetags.erp_reporting_tags.render_to_string",
            side_effect=lambda name, context, request: Template(source).render(RequestContext(request, context)),
        ):
            plain = self.render("{% render_reports_menu %}")
            with erp_settings(report_menu_groups=[ACCOUNTS, SALES]):
                self.assertEqual(self.render("{% render_reports_menu %}"), plain)
        self.assertIn("client:9;product:3;", plain)

    def test_report_menu_groups_function(self):
        """``report_menu_groups`` returns dicts of title, reports and is_active, empty groups left out."""
        base_models = [("misc", [ClientTotalBalance]), ("empty", [])]
        self.assertEqual(
            report_menu_groups(base_models, ClientTotalBalance),
            [{"title": "Misc", "reports": [ClientTotalBalance], "is_active": True}],
        )


class ReportDescriptionTest(ReportMenuTestCase):
    """E17: a report's ``report_description`` shows under the page title and on menu hover."""

    def setUp(self):
        """Log in the superuser and give one report a translatable description."""
        self.client.force_login(self.user)
        patcher = mock.patch.object(ClientTotalBalance, "report_description", gettext_lazy("This month"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def description(self, code):
        """Return the description paragraphs of the report page."""
        response = self.client.get(report_url(code))
        self.assertEqual(response.status_code, 200)
        return [p.text_content().strip() for p in pq(response.content)("p.report-description")]

    def test_report_page_shows_the_description(self):
        """The page shows the description once; a report without one shows none."""
        self.assertEqual(self.description("client.balances"), ["This month"])
        self.assertEqual(self.description("product.total_sales"), [])

    def test_description_follows_the_language(self):
        """The description renders in the active language, on the page and in the menu."""
        with translation.override("ar"):
            self.assertEqual(self.description("client.balances"), ["هذا الشهر"])
            link = self.menu()(f"a[href='{report_url('client.balances')}']")
            self.assertEqual(link.attr("title"), "هذا الشهر")

    def test_menu_link_carries_the_description_as_its_title(self):
        """Each menu template puts the description in the link's ``title``; no description, no ``title``."""
        for context in ({}, {"template_name": "reporting/flat_menu.html"}):
            with self.subTest(context):
                menu = self.menu(**context)
                self.assertEqual(menu(f"a[href='{report_url('client.balances')}']").attr("title"), "This month")
                self.assertIsNone(menu(f"a[href='{report_url('product.total_sales')}']").attr("title"))

    def test_flat_list_link_carries_the_description(self):
        """The ``flat=True`` list puts the description in the link's ``title`` too."""
        for name in (JAZZY_MENU, "reporting/flat_menu.html"):
            with self.subTest(name):
                html = self.render("{% render_reports_menu template_name=name flat=True %}", name=name)
                menu = pq(f"<ul>{html}</ul>")
                self.assertEqual(menu(f"a[href='{report_url('client.balances')}']").attr("title"), "This month")
                self.assertIsNone(menu(f"a[href='{report_url('product.total_sales')}']").attr("title"))


class ReportsHeadingTest(ReportMenuTestCase):
    """E13: the sidebar shows the reports heading only to a user with a report."""

    def heading(self, user):
        """Return the sidebar's reports heading elements on the admin home page of ``user``."""
        self.client.force_login(user)
        response = self.client.get(reverse("erp_framework:index"))
        self.assertEqual(response.status_code, 200)
        return pq(response.content)("#jazzy-navigation .fa-chart-area")

    def test_user_with_reports_sees_the_heading(self):
        """The superuser sees the heading, followed by the report groups."""
        heading = self.heading(self.user)
        self.assertEqual(len(heading), 1)
        self.assertEqual(heading.closest("a").text(), "Reports")

    def test_user_without_reports_sees_no_heading(self):
        """A staff user with no report permission sees no heading."""
        self.assertEqual(len(self.heading(self.limited_user)), 0)

    def test_user_with_one_permitted_report_sees_the_heading(self):
        """A view permission on one base model brings the heading back."""
        self.grant_view("product")
        self.assertEqual(len(self.heading(self.limited_user)), 1)

    def test_every_report_hidden_removes_the_heading(self):
        """With each permitted report hidden, the heading goes too."""
        self.grant_view("product")
        product_codes = [code for code in codes(report_registry.get_all_reports("erp_framework")) if "product." in code]
        with erp_settings(hidden_reports=product_codes):
            self.assertEqual(len(self.heading(self.limited_user)), 0)

    def test_flat_list_heading(self):
        """The ``flat=True`` list shows the heading with reports and none without."""
        source = "{% render_reports_menu template_name=name flat=True %}"
        self.assertIn("fa-chart-area", self.render(source, name=JAZZY_MENU))
        self.assertNotIn("fa-chart-area", self.render(source, self.limited_user, name=JAZZY_MENU))


@unittest.skipUnless(HAS_JAZZMIN, "needs django-jazzmin")
@override_settings(ROOT_URLCONF="docs_tests.urls", USE_TZ=False, INSTALLED_APPS=JAZZMIN_APPS)
class JazzminReportsHeadingTest(BaseTestData, TestCase):
    """E13 on the jazzmin integration: its sidebar shows the reports header only to a user with a report."""

    def sidebar(self, user):
        """Return the sidebar of the admin home page of ``user`` as ``(headers, report links)``."""
        self.client.force_login(user)
        response = self.client.get(reverse("erp_framework:index"))
        self.assertEqual(response.status_code, 200)
        sidebar = pq(response.content)("#jazzy-sidebar")
        headers = [header.text_content().strip() for header in sidebar(".nav-header")]
        return headers, [link.get("href") for link in sidebar("a[href*='/reports/']")]

    def test_user_with_reports_sees_the_header_and_the_reports(self):
        """The superuser sees the header last, followed by the report links."""
        headers, links = self.sidebar(self.user)
        self.assertEqual(headers[-1], "Reports")
        self.assertIn(report_url("client.balances"), links)

    def test_user_without_reports_sees_no_header(self):
        """A staff user with no report permission sees neither the header nor a report link."""
        headers, links = self.sidebar(self.limited_user)
        self.assertNotIn("Reports", headers)
        self.assertEqual(links, [])
