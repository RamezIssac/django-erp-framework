"""The report settings ``hidden_reports`` and ``report_menu_groups``, the group pages, breadcrumbs, descriptions and the menu heading."""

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
from erp_framework.base import app_settings
from erp_framework.reporting.menu import report_groups
from erp_framework.reporting.registry import ReportRegistry, report_registry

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

    def test_report_groups_carry_slug_title_and_reports(self):
        """``report_groups`` gives a named group its ``slug`` or ``group-<position>``, a fallback group its model name."""
        named = [{**ACCOUNTS, "slug": "accounts"}, SALES]
        with erp_settings(report_menu_groups=named):
            groups = report_groups(self.request(), "erp_framework")
        self.assertEqual(
            groups[:2],
            [
                {"slug": "accounts", "title": "Who owes what", "reports": [ClientDetailedStatement, ClientTotalBalance]},
                {"slug": "group-2", "title": "What was sold", "reports": [ProductTotalSales]},
            ],
        )
        self.assertEqual([(group["slug"], group["title"]) for group in groups[2:4]], [("client", "Client"), ("product", "Product")])

    def test_report_without_a_base_model_gets_its_namespace_as_group(self):
        """A group of reports with no base model takes the namespace as slug and, capitalised, as title."""
        with mock.patch.object(report_registry, "get_base_models_with_reports", return_value=[("misc", [ClientTotalBalance])]):
            self.assertEqual(
                report_groups(self.request(), "erp_framework"),
                [{"slug": "misc", "title": "Misc", "reports": [ClientTotalBalance]}],
            )


    def test_permissions_are_read_once_per_request(self):
        """The menu, the breadcrumb and a group page share one pass over the ``view`` permission per request and site."""
        request = self.request(self.limited_user)
        with mock.patch.object(app_settings, "report_access_function", return_value=True) as access:
            first = report_groups(request, "erp_framework")
            calls = access.call_count
            self.assertEqual(report_groups(request, "erp_framework"), first)
            self.assertEqual(access.call_count, calls)
            report_groups(self.request(self.limited_user), "erp_framework")
            self.assertEqual(access.call_count, 2 * calls)
        self.assertEqual(calls, len(report_registry.get_all_reports("erp_framework")))
        access.assert_any_call(request, "view", ClientTotalBalance)


class ReportGroupPagesTest(ReportMenuTestCase):
    """The reports page, the group pages, the report breadcrumbs and the sidebar links to them."""

    groups_setting = [{**ACCOUNTS, "slug": "accounts"}, SALES]

    def setUp(self):
        """Log in the superuser and give one report a description."""
        self.client.force_login(self.user)
        patcher = mock.patch.object(ClientTotalBalance, "report_description", "What each client owes.")
        patcher.start()
        self.addCleanup(patcher.stop)

    def page(self, url, status=200):
        """Return the page at ``url`` as a PyQuery document after checking its status."""
        response = self.client.get(url)
        self.assertEqual(response.status_code, status)
        return pq(response.content)

    def cards(self, page):
        """Return the group cards of a reports page as ``[(title link href, title, [(report href, title, description)])]``."""
        return [
            (
                pq(card)(".card-title a").attr("href"),
                pq(card)(".card-title").text(),
                [
                    (link.get("href"), pq(link)("strong").text(), pq(link)(".report-description").text())
                    for link in pq(card)("a.list-group-item")
                ],
            )
            for card in page(".report-group")
        ]

    def breadcrumbs(self, page):
        """Return the breadcrumb of a page as ``[(text, href)]``."""
        return [(pq(item).text(), item.get("href")) for item in page(".breadcrumb .breadcrumb-item")]

    def test_reports_page_lists_every_group(self):
        """``reports/`` lists the named groups first, each title linking to its page, then the base model groups."""
        with erp_settings(report_menu_groups=self.groups_setting):
            page = self.page(reverse("erp_framework:reports"))
        cards = self.cards(page)
        self.assertEqual(page(".page-title").text(), "Reports")
        self.assertEqual(
            cards[0],
            (
                "/admin/reports/accounts/",
                "Who owes what",
                [
                    (report_url("client.clientdetailedstatement"), "Client statement", ""),
                    (report_url("client.balances"), "Clients Balances", "What each client owes."),
                ],
            ),
        )
        self.assertEqual(cards[1][:2], ("/admin/reports/group-2/", "What was sold"))
        self.assertEqual([card[:2] for card in cards[2:4]], [("/admin/reports/client/", "Client"), ("/admin/reports/product/", "Product")])
        self.assertEqual(self.breadcrumbs(page), [("Home", "/admin/"), ("Reports", None)])

    def test_group_page_lists_its_reports_alone(self):
        """A group page is titled by the group and lists its reports with their descriptions, no other group."""
        with erp_settings(report_menu_groups=self.groups_setting):
            page = self.page(reverse("erp_framework:report_group", args=("accounts",)))
        self.assertEqual(page(".page-title").text(), "Who owes what")
        self.assertEqual(
            self.cards(page),
            [
                (
                    None,
                    "",
                    [
                        (report_url("client.clientdetailedstatement"), "Client statement", ""),
                        (report_url("client.balances"), "Clients Balances", "What each client owes."),
                    ],
                )
            ],
        )
        self.assertEqual(
            self.breadcrumbs(page), [("Home", "/admin/"), ("Reports", "/admin/reports/"), ("Who owes what", None)]
        )

    def test_base_model_group_page(self):
        """Without the setting each base model has its page, at its model name."""
        page = self.page(reverse("erp_framework:report_group", args=("product",)))
        self.assertEqual(page(".page-title").text(), "Product")
        self.assertEqual(
            [href for href, _, _ in self.cards(page)[0][2]],
            [report_url(code) for code in ("product.total_sales", "product.productsalesmonthlyseries", "product.productclientsalesmatrix")],
        )

    def test_group_pages_follow_the_report_permissions(self):
        """A user with the product permission alone gets the product groups; the accounts page answers 404."""
        self.grant_view("product")
        self.client.force_login(self.limited_user)
        with erp_settings(report_menu_groups=self.groups_setting):
            cards = self.cards(self.page(reverse("erp_framework:reports")))
            self.page(reverse("erp_framework:report_group", args=("accounts",)), status=404)
            self.page(reverse("erp_framework:report_group", args=("group-2",)))
        self.assertEqual([title for _, title, _ in cards], ["What was sold", "Product"])

    def test_group_pages_leave_out_hidden_reports(self):
        """A hidden report is on neither page; a group left with no report answers 404."""
        with erp_settings(report_menu_groups=self.groups_setting, hidden_reports=["client.balances", "product.total_sales"]):
            reports = self.cards(self.page(reverse("erp_framework:report_group", args=("accounts",))))[0][2]
            self.page(reverse("erp_framework:report_group", args=("group-2",)), status=404)
        self.assertEqual([href for href, _, _ in reports], [report_url("client.clientdetailedstatement")])

    def test_unknown_group_answers_404(self):
        """A slug of no group answers 404, and the message names the slug."""
        self.page(reverse("erp_framework:report_group", args=("no-such-group",)), status=404)
        with self.assertRaisesMessage(Http404, "No report group no-such-group."):
            ERPFrameworkAdminSiteBase(name="erp_framework").report_groups_view(self.request(), "no-such-group")

    def test_user_without_reports_gets_an_empty_reports_page(self):
        """A staff user with no report gets the page with one line and no group, in the active language."""
        self.client.force_login(self.limited_user)
        page = self.page(reverse("erp_framework:reports"))
        self.assertEqual(self.cards(page), [])
        self.assertIn("No reports available.", page("#content, .page-body, body").text())
        with translation.override("ar"):
            self.assertIn("لا توجد تقارير متاحة.", self.page(reverse("erp_framework:reports")).text())

    def test_reports_page_carries_a_hidden_search_field(self):
        """The search field comes hidden for the script to show, with its texts and the group titles; none without reports."""
        with erp_settings(report_menu_groups=self.groups_setting):
            page = self.page(reverse("erp_framework:reports"))
            with translation.override("ar"):
                arabic = self.page(reverse("erp_framework:reports"))
        box = page(".report-search")
        self.assertIsNotNone(box.attr("hidden"))
        self.assertEqual(box("input").attr("placeholder"), "Search reports")
        self.assertEqual(box("[role=status]").attr("data-count"), "Reports found: {number}")
        self.assertEqual(box("[role=status]").attr("data-none"), "No report matches your search.")
        self.assertIn("/static/erp_framework/js/report_search.js", [s.get("src") for s in page("script")])
        self.assertEqual([card.get("data-group-title") for card in page(".report-group")][:2], ["Who owes what", "What was sold"])
        self.assertEqual(
            (arabic(".report-search input").attr("placeholder"), arabic(".report-search [role=status]").attr("data-count")),
            ("ابحث في التقارير", "عدد التقارير: {number}"),
        )
        self.assertEqual(arabic(".report-search [role=status]").attr("data-none"), "لا توجد تقارير تطابق البحث.")
        self.assertTrue(self.page(reverse("erp_framework:report_group", args=("client",)))(".report-search"))
        self.client.force_login(self.limited_user)
        self.assertFalse(self.page(reverse("erp_framework:reports"))(".report-search"))

    def test_anonymous_user_is_sent_to_the_login(self):
        """The reports page and the group pages go through ``admin_view``."""
        self.client.logout()
        for url in (reverse("erp_framework:reports"), reverse("erp_framework:report_group", args=("client",))):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn(reverse("erp_framework:login"), response["Location"])

    def test_report_breadcrumb_links_to_reports_and_its_named_group(self):
        """Home > Reports > the named group > the report, the first three as links."""
        with erp_settings(report_menu_groups=self.groups_setting):
            page = self.page(report_url("client.balances"))
        self.assertEqual(
            self.breadcrumbs(page),
            [
                ("Home", "/admin/"),
                ("Reports", "/admin/reports/"),
                ("Who owes what", "/admin/reports/accounts/"),
                ("Clients Balances", None),
            ],
        )

    def test_report_breadcrumb_falls_back_to_the_base_model_group(self):
        """A report no group names links to its base model group."""
        with erp_settings(report_menu_groups=self.groups_setting):
            page = self.page(report_url("product.productsalesmonthlyseries"))
        self.assertEqual(self.breadcrumbs(page)[2], ("Product", "/admin/reports/product/"))
        self.assertEqual(self.breadcrumbs(self.page(report_url("client.balances")))[2], ("Client", "/admin/reports/client/"))

    def portal_report_context(self, current_app=None):
        """Return the context of ``PortalOnlyBalances``, registered on the ``portal`` site alone, for a request
        on ``current_app`` (default: a request without the attribute)."""
        report_registry.register(PortalOnlyBalances, ["portal"])
        self.addCleanup(report_registry.unregister, PortalOnlyBalances)
        request = self.request()
        if current_app:
            request.current_app = current_app
        else:
            del request.current_app
        return PortalOnlyBalances.as_view()(request).context_data

    def test_report_group_comes_from_the_admin_site_of_the_request(self):
        """The report view reads the groups of ``request.current_app``."""
        group = self.portal_report_context(current_app="portal")["report_group"]
        self.assertEqual(group, {"slug": "client", "title": "Client", "reports": [PortalOnlyBalances]})

    def test_report_group_falls_back_to_the_admin_site_of_the_view(self):
        """A request with no ``current_app`` reads the groups of the view's ``admin_site_name``."""
        with mock.patch.object(PortalOnlyBalances, "admin_site_name", "portal"):
            group = self.portal_report_context()["report_group"]
        self.assertEqual(group["reports"], [PortalOnlyBalances])

    def test_report_outside_the_groups_of_the_site_has_no_group(self):
        """A report the site's groups leave out gets ``report_group`` ``None``."""
        self.assertIsNone(self.portal_report_context(current_app="erp_framework")["report_group"])

    def test_report_in_two_groups_takes_the_first(self):
        """A report two groups name gets the first of them in its breadcrumb."""
        both = [{"title": "Second look", "reports": ["client.balances"]}, *self.groups_setting]
        with erp_settings(report_menu_groups=both):
            page = self.page(report_url("client.balances"))
        self.assertEqual(self.breadcrumbs(page)[2], ("Second look", "/admin/reports/group-1/"))

    def test_sidebar_links_to_the_reports_and_group_pages(self):
        """The heading links to the reports page and each group toggle to its group page."""
        with erp_settings(report_menu_groups=self.groups_setting):
            menu = self.menu()
            flat_menu = self.menu(template_name="reporting/flat_menu.html")
        self.assertEqual(menu(".fa-chart-area").closest("a").attr("href"), "/admin/reports/")
        self.assertEqual(
            [toggle.get("href") for toggle in menu("a.dropdown-toggle")][:3],
            ["/admin/reports/accounts/", "/admin/reports/group-2/", "/admin/reports/client/"],
        )
        self.assertEqual(
            [pq(item).children("a").attr("href") for item in flat_menu("li.has-treeview")][:2],
            ["/admin/reports/accounts/", "/admin/reports/group-2/"],
        )

    def test_group_page_opens_its_group_in_the_sidebar(self):
        """On a group page the sidebar shows that group active and expanded, and no other."""
        with erp_settings(report_menu_groups=self.groups_setting):
            page = self.page(reverse("erp_framework:report_group", args=("group-2",)))
        active = [pq(item) for item in page("#jazzy-navigation li.dropdown.active")]
        self.assertEqual([item(".nav-link-title").text() for item in active], ["What was sold"])
        self.assertTrue(active[0](".dropdown-menu").has_class("show"))
        self.assertEqual(len(page("#jazzy-navigation .dropdown-menu.show")), 1)


@override_settings(ROOT_URLCONF="reporting_tests.urls_report_outside_site")
class ReportOutsideTheSiteTest(ReportMenuTestCase):
    """A project that mounts Django's admin next to the ERP site and serves a report at a URL of its own."""

    def test_report_at_a_project_url_links_to_the_erp_admin_site(self):
        """The page answers 200 and its breadcrumb and menu link to the ERP site, not to Django's admin."""
        self.client.force_login(self.user)
        response = self.client.get("/shop/balances/")
        self.assertEqual(response.status_code, 200)
        page = pq(response.content)
        links = [item.get("href") for item in page(".breadcrumb .breadcrumb-item")]
        self.assertEqual(links[:3], ["/", "/reports/", "/reports/client/"])
        self.assertTrue(page("a.nav-link[href='/reports/']"))

    def test_setup_hands_on_the_url_arguments_and_keeps_a_current_app(self):
        """``setup`` passes the URL arguments to Django's view and leaves a ``current_app`` the request has."""
        request = RequestFactory().get("/shop/main/balances/")
        request.current_app = "admin"
        view = ClientTotalBalance()
        view.setup(request, "main", branch="north")
        self.assertEqual((view.args, view.kwargs, request.current_app), (("main",), {"branch": "north"}, "admin"))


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
