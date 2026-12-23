import shutil
import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext_lazy

from erp_framework.docs import pages as docs_pages

User = get_user_model()

PERM = "docs_tests.view_secretdocument"

PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
)


def write_page(directory, name, meta=None, body=""):
    """Write a Markdown page with optional YAML front-matter."""
    lines = []
    if meta:
        lines.append("---")
        for key, value in meta.items():
            if isinstance(value, (list, tuple)):
                rendered = "[" + ", ".join(f'"{item}"' for item in value) + "]"
            else:
                rendered = str(value)
            lines.append(f"{key}: {rendered}")
        lines.append("---")
    lines.append(body)
    path = Path(directory) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def build_sources(tmp):
    """
    Two sources, in settings order: a module's docs (lowest priority) and a
    client project override (listed last, wins on duplicate slugs).
    """
    module = Path(tmp) / "module_docs"
    client = Path(tmp) / "client_docs"

    write_page(
        module,
        "index.md",
        meta={"title": "Guide home", "order": 1},
        body="# Welcome\n\nWelcome to the user guide.",
    )
    write_page(
        module,
        "inventory.md",
        meta={"title": "Inventory guide", "order": 10},
        body="# Inventory\n\nMODULE VERSION",
    )
    write_page(
        module,
        "secret.md",
        meta={"title": "Secret page", "order": 20, "perms": [PERM]},
        body="# Secret\n\nRestricted content.",
    )
    write_page(
        module,
        "reports/sales.md",
        meta={"title": "Sales report", "order": 30, "perms": [PERM]},
        body="# Sales\n\n![Chart](chart.png)",
    )
    write_page(module, "raw.md", body='# Raw\n\n<script>alert("x")</script>')
    write_page(module, "untitled-page.md", body="Just some text, no heading."),
    write_page(
        module,
        "guide.md",
        meta={"title": "Using the app", "order": 15},
        body=(
            "# Usage\n\n"
            "| Item | Quantity |\n"
            "|---|---|\n"
            "| Flour | 10 |\n\n"
            "![Stock levels](images/stock.png)\n\n"
            "See the [sales report](reports/sales.md).\n\n"
            ":::warning\n"
            "Watch out\n"
            ":::\n"
        ),
    )
    write_page(
        module,
        "ar/guide.md",
        meta={"title": "دليل الاستخدام"},
        body="# الاستخدام",
    )

    images = module / "images"
    images.mkdir(parents=True, exist_ok=True)
    (images / "stock.png").write_bytes(PNG_BYTES)
    (module / "reports").mkdir(exist_ok=True)
    (module / "reports" / "chart.png").write_bytes(PNG_BYTES)

    # The client project shadows the module's inventory page.
    write_page(
        client,
        "inventory.md",
        meta={"title": "Inventory (customized)", "order": 10},
        body="# Inventory\n\nCLIENT OVERRIDE",
    )

    return module, client


@override_settings(ROOT_URLCONF="docs_tests.urls")
class DocsViewTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(
            username="staff", password="x", is_staff=True
        )
        cls.privileged = User.objects.create_user(
            username="privileged", password="x", is_staff=True
        )
        cls.privileged.user_permissions.add(
            Permission.objects.get(
                codename="view_secretdocument", content_type__app_label="docs_tests"
            )
        )
        cls.superuser = User.objects.create_superuser(
            username="boss", email="b@test.com", password="x"
        )
        cls.plain = User.objects.create_user(username="plain", password="x")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.module_dir, self.client_dir = build_sources(tmp.name)
        override = override_settings(
            ERP_DOCS_SOURCE_DIRS=[str(self.module_dir), str(self.client_dir)]
        )
        override.enable()
        self.addCleanup(override.disable)

    def test_anonymous_is_redirected_to_login(self):
        response = self.client.get(reverse("erp_docs:index"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response["Location"])

    def test_non_staff_is_redirected(self):
        self.client.force_login(self.plain)
        response = self.client.get(reverse("erp_docs:index"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response["Location"])

    def test_index_renders_index_page(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("erp_docs:index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Welcome to the user guide.")

    def test_pages_use_the_standalone_layout(self):
        self.client.force_login(self.staff)
        for url in (
            reverse("erp_docs:index"),
            reverse("erp_docs:page", kwargs={"page_path": "guide"}),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                content = response.content.decode()
                # Standalone docs chrome, not the admin menu/navbar/breadcrumbs.
                self.assertIn('id="erp-docs-sidebar"', content)
                self.assertIn('id="erp-docs-topbar"', content)
                self.assertNotIn('id="jazzy-sidebar"', content)
                self.assertNotIn('id="jazzy-navigation"', content)
                self.assertNotIn("breadcrumb", content)
                # The sidebar holds the docs page list...
                self.assertIn("Inventory (customized)", content)
                # ... and the top bar links back to the application.
                self.assertIn('href="/admin/"', content)
                self.assertIn("Back to the application", content)

    def test_current_page_is_highlighted_in_the_docs_nav(self):
        self.client.force_login(self.staff)
        response = self.client.get(
            reverse("erp_docs:page", kwargs={"page_path": "guide"})
        )
        content = response.content.decode()
        self.assertIn('class="nav-link active"', content)
        # exactly one highlighted entry, the current page
        self.assertEqual(content.count('class="nav-link active"'), 1)

    def test_rtl_direction_with_bidi_language(self):
        self.client.force_login(self.staff)
        with translation.override("ar"):
            response = self.client.get(
                reverse("erp_docs:page", kwargs={"page_path": "guide"})
            )
        content = response.content.decode()
        self.assertIn('lang="ar"', content)
        self.assertIn('dir="rtl"', content)
        self.assertIn("tabler.rtl.min.css", content)

    def test_index_lists_only_visible_pages(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("erp_docs:index"))
        content = response.content.decode()
        self.assertIn("Inventory (customized)", content)
        self.assertIn("Guide home", content)
        self.assertNotIn("Secret page", content)
        self.assertNotIn("Sales report", content)

    def test_privileged_user_sees_restricted_pages_in_list(self):
        self.client.force_login(self.privileged)
        response = self.client.get(reverse("erp_docs:index"))
        content = response.content.decode()
        self.assertIn("Secret page", content)
        self.assertIn("Sales report", content)

    def test_page_list_is_ordered_by_front_matter(self):
        self.client.force_login(self.privileged)
        response = self.client.get(reverse("erp_docs:index"))
        content = response.content.decode()
        positions = [
            content.index(title)
            for title in (
                "Guide home",
                "Inventory (customized)",
                "Secret page",
                "Sales report",
                "Untitled Page",
            )
        ]
        self.assertEqual(positions, sorted(positions))

    def test_page_rendering(self):
        self.client.force_login(self.staff)
        response = self.client.get(
            reverse("erp_docs:page", kwargs={"page_path": "guide"})
        )
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        # Markdown features
        self.assertIn("<table>", content)
        self.assertIn('class="alert alert-warning"', content)
        # Raw assets and links are rewritten to the gated views
        self.assertIn('src="/docs/assets/images/stock.png"', content)
        self.assertIn('href="/docs/reports/sales/"', content)

    def test_shadowing_last_source_wins(self):
        self.client.force_login(self.staff)
        response = self.client.get(
            reverse("erp_docs:page", kwargs={"page_path": "inventory"})
        )
        content = response.content.decode()
        self.assertIn("CLIENT OVERRIDE", content)
        self.assertNotIn("MODULE VERSION", content)
        # ... and the page list shows the shadowing page only once
        self.assertEqual(content.count('href="/docs/inventory/"'), 1)

    def test_default_title_from_slug(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("erp_docs:index"))
        self.assertContains(response, "Untitled Page")

    def test_direct_url_denied_returns_404(self):
        self.client.force_login(self.staff)
        for slug in ("secret", "reports/sales"):
            with self.subTest(slug=slug):
                response = self.client.get(
                    reverse("erp_docs:page", kwargs={"page_path": slug})
                )
                self.assertEqual(response.status_code, 404)

    def test_privileged_user_can_open_restricted_page(self):
        self.client.force_login(self.privileged)
        response = self.client.get(
            reverse("erp_docs:page", kwargs={"page_path": "secret"})
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Restricted content.")

    def test_superuser_passes_page_perms(self):
        self.client.force_login(self.superuser)
        response = self.client.get(
            reverse("erp_docs:page", kwargs={"page_path": "secret"})
        )
        self.assertEqual(response.status_code, 200)

    def test_unknown_page_is_404(self):
        self.client.force_login(self.staff)
        response = self.client.get("/docs/no-such-page/")
        self.assertEqual(response.status_code, 404)

    def test_raw_html_is_escaped(self):
        self.client.force_login(self.staff)
        response = self.client.get(
            reverse("erp_docs:page", kwargs={"page_path": "raw"})
        )
        self.assertContains(response, "&lt;script&gt;")
        self.assertNotContains(response, "<script>alert")

    def test_image_is_served_with_content_type(self):
        self.client.force_login(self.staff)
        response = self.client.get(
            reverse("erp_docs:asset", kwargs={"asset_path": "images/stock.png"})
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(b"".join(response.streaming_content), PNG_BYTES)

    def test_image_inherits_page_permissions(self):
        for user, expected in ((self.staff, 404), (self.privileged, 200)):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                response = self.client.get(
                    reverse(
                        "erp_docs:asset", kwargs={"asset_path": "reports/chart.png"}
                    )
                )
                self.assertEqual(response.status_code, expected)
                if expected == 200:
                    self.assertEqual(b"".join(response.streaming_content), PNG_BYTES)

    def test_asset_view_never_serves_markdown_sources(self):
        self.client.force_login(self.superuser)
        for asset_path in ("secret.md", "reports/sales.md"):
            with self.subTest(asset_path=asset_path):
                response = self.client.get(
                    reverse("erp_docs:asset", kwargs={"asset_path": asset_path})
                )
                self.assertEqual(response.status_code, 404)

    def test_missing_asset_is_404(self):
        self.client.force_login(self.staff)
        response = self.client.get(
            reverse("erp_docs:asset", kwargs={"asset_path": "images/missing.png"})
        )
        self.assertEqual(response.status_code, 404)

    def test_traversal_is_blocked(self):
        self.client.force_login(self.superuser)
        for path in ("/docs/assets/../../tests/runtests.py", "/docs/assets/../secret.md"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)

    def test_private_paths_are_not_served(self):
        self.client.force_login(self.superuser)
        response = self.client.get(
            reverse("erp_docs:asset", kwargs={"asset_path": ".git/config"})
        )
        self.assertEqual(response.status_code, 404)

    @override_settings(ERP_DOCS_ACCESS_FUNCTION="docs_tests.helpers.deny_all")
    def test_access_function_locks_the_whole_guide(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("erp_docs:index")).status_code, 404)
        self.assertEqual(
            self.client.get(
                reverse("erp_docs:page", kwargs={"page_path": "inventory"})
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse("erp_docs:asset", kwargs={"asset_path": "images/stock.png"})
            ).status_code,
            404,
        )


JAZZY_INTEGRATION_APP = "erp_framework.admin.jazzy_tabler_integration"


def installed_apps_with_jazzy_integration():
    """Test INSTALLED_APPS plus the jazzy_tabler integration app (before the theme)."""
    apps = list(settings.INSTALLED_APPS)
    if JAZZY_INTEGRATION_APP not in apps:
        apps.insert(apps.index("jazzy_tabler"), JAZZY_INTEGRATION_APP)
    return apps


def theme_has_navbar_hook():
    """True when the installed jazzy_tabler ships the ``navbar_extra`` hook (post 0.2.0)."""
    from django.template.loader import get_template

    return "navbar_extra" in get_template("admin/base.html").template.source


@override_settings(
    ROOT_URLCONF="docs_tests.urls",
    INSTALLED_APPS=installed_apps_with_jazzy_integration(),
)
class AdminGuideLinkTest(TestCase):
    """The built-in "User guide" link in the admin chrome (jazzy_tabler)."""

    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(
            username="staff-link", password="x", is_staff=True
        )

    def test_admin_shows_the_guide_link_in_the_top_navbar(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertNotIn("erp-docs-admin-sidebar-link", content)
        if not theme_has_navbar_hook():
            self.assertNotIn("erp-docs-admin-navbar-link", content)
            return
        from pyquery import PyQuery as pq

        dom = pq(response.content)
        links = dom(".erp-docs-admin-navbar-link a")
        # Desktop top navbar plus the mobile navbar (inside the sidebar header).
        self.assertEqual(len(links), 2)
        self.assertEqual(len(dom("header.navbar .erp-docs-admin-navbar-link")), 1)
        for link in links:
            self.assertEqual(link.get("href"), "/docs/")
            self.assertEqual(link.get("target"), "_blank")
            self.assertIn("fa-book", pq(link)("i").attr("class"))
            self.assertEqual(pq(link).text(), "User guide")

    @override_settings(ERP_DOCS_TITLE="Handbook")
    def test_navbar_link_uses_the_configured_title(self):
        if not theme_has_navbar_hook():
            self.skipTest("django-jazzy-tabler without the navbar_extra hook")
        self.client.force_login(self.staff)
        content = self.client.get(reverse("admin:index")).content.decode()
        from pyquery import PyQuery as pq

        self.assertEqual(pq(content)(".erp-docs-admin-navbar-link a").eq(0).text(), "Handbook")

    @override_settings(ERP_DOCS_SHOW_ADMIN_LINK=False)
    def test_admin_link_hidden_when_disabled(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertNotIn("erp-docs-admin-navbar-link", content)
        self.assertNotIn('href="/docs/"', content)

    @override_settings(ERP_DOCS_ACCESS_FUNCTION="docs_tests.helpers.deny_all")
    def test_admin_link_hidden_without_guide_access(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("erp-docs-admin-navbar-link", response.content.decode())

    def test_sidebar_has_no_guide_item(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(response.status_code, 200)
        from pyquery import PyQuery as pq

        self.assertEqual(len(pq(response.content)("#jazzy-navigation .erp-docs-admin-navbar-link")), 0)

    def test_admin_uses_the_theme_base_template(self):
        """Regression: no stale copy of the theme's admin/base.html may shadow it."""
        self.client.force_login(self.staff)
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(response.status_code, 200)
        # Marker shipped by django-jazzy-tabler's own base.html (0.2.0+);
        # the framework's deleted 0.1.1-era copy did not render it.
        self.assertIn('data-bs-navbar-position="vertical"', response.content.decode())


@override_settings(ROOT_URLCONF="docs_tests.urls_both_sites")
class BackLinkBothSitesTest(TestCase):
    """A project that mounts both admin sites: the back link targets the ERP site."""

    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(
            username="staff-both", password="x", is_staff=True
        )

    def test_back_link_returns_to_the_erp_admin_site(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("erp_docs:index"))
        self.assertEqual(response.status_code, 200)
        from pyquery import PyQuery as pq

        self.assertEqual(pq(response.content)("#erp-docs-topbar a.btn").attr("href"), "/")


@override_settings(
    ROOT_URLCONF="docs_tests.urls",
    ERP_DOCS_SOURCE_DIRS=[],
    ERP_DOCS_AUTODISCOVER=False,
)
class GuideChromeTranslationTest(TestCase):
    """The guide chrome and its title follow the active language."""

    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(
            username="staff-i18n", password="x", is_staff=True
        )

    def get_index(self, language):
        """Render the guide index with ``language`` active."""
        self.client.force_login(self.staff)
        with translation.override(language):
            return self.client.get(reverse("erp_docs:index")).content.decode()

    def test_chrome_strings_in_arabic(self):
        content = self.get_index("ar")
        for text in (
            "دليل المستخدم",
            "العودة إلى التطبيق",
            "تغيير التصفّح",
            "لا توجد صفحات متاحة.",
            "لا توجد صفحات توثيق متاحة بعد.",
        ):
            with self.subTest(text=text):
                self.assertIn(text, content)
        self.assertNotIn("Back to the application", content)

    @override_settings(ERP_DOCS_TITLE=gettext_lazy("User guide"))
    def test_lazy_title_follows_the_language(self):
        from pyquery import PyQuery as pq

        for language, title in (("en", "User guide"), ("ar", "دليل المستخدم")):
            with self.subTest(language=language):
                dom = pq(self.get_index(language))
                self.assertEqual(dom("#erp-docs-topbar .navbar-text").text(), title)


class LanguageSubdirTest(TestCase):
    """Resolution honors a per-language subdirectory of a source."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.module_dir, self.client_dir = build_sources(tmp.name)
        override = override_settings(
            ERP_DOCS_SOURCE_DIRS=[str(self.module_dir), str(self.client_dir)]
        )
        override.enable()
        self.addCleanup(override.disable)

    def test_language_subdir_shadows_source_root(self):
        with translation.override("ar"):
            page = docs_pages.get_page("guide")
            self.assertEqual(page.title, "دليل الاستخدام")

    def test_language_subdir_falls_back_to_source_root(self):
        with translation.override("en"):
            page = docs_pages.get_page("guide")
            self.assertEqual(page.title, "Using the app")

    def test_english_subdir_serves_english_and_falls_back_to_root(self):
        write_page(self.module_dir, "en/guide.md", meta={"title": "English guide"})
        with translation.override("en"):
            self.assertEqual(docs_pages.get_page("guide").title, "English guide")
            self.assertEqual(docs_pages.get_page("inventory").title, "Inventory (customized)")

    def test_shadowing_spans_languages(self):
        # The client project's page shadows the module page in every
        # language; the client project provides its own translations.
        with translation.override("ar"):
            page = docs_pages.get_page("inventory")
            self.assertEqual(page.title, "Inventory (customized)")

    def test_language_dirs_are_not_pages(self):
        slugs = docs_pages.get_pages()
        self.assertNotIn("ar/guide", slugs)


@override_settings(ROOT_URLCONF="docs_tests.urls")
class WhatsNewTest(TestCase):
    """Release notes under ``whats-new/`` render together on the What's new page."""

    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(username="staff-notes", password="x", is_staff=True)
        cls.privileged = User.objects.create_user(
            username="privileged-notes", password="x", is_staff=True
        )
        cls.privileged.user_permissions.add(
            Permission.objects.get(
                codename="view_secretdocument", content_type__app_label="docs_tests"
            )
        )

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name)
        write_page(self.source, "guide.md", body="# Guide")
        for version, marker in (("1.9.0", "NINE"), ("1.10.0", "TEN"), ("0.9", "OLD")):
            write_page(self.source, f"whats-new/{version}.md", body=f"# {version}\n\n{marker}")
        write_page(self.source, "whats-new/inventory/3.1.0.md", body="# Inventory 3.1.0\n\nINVENTORY")
        write_page(self.source, "whats-new/2.0.0.md", meta={"perms": [PERM]}, body="# 2.0.0\n\nSECRET")
        write_page(self.source, "ar/whats-new/1.10.0.md", body="# 1.10.0\n\nعشرة")
        override = override_settings(ERP_DOCS_SOURCE_DIRS=[str(self.source)])
        override.enable()
        self.addCleanup(override.disable)

    def get_whats_new(self, user):
        """The What's new page as ``user``."""
        self.client.force_login(user)
        response = self.client.get(reverse("erp_docs:whats_new"))
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def assert_in_order(self, content, markers):
        """Every marker is in ``content``, in the given order."""
        positions = [content.index(marker) for marker in markers]
        self.assertEqual(positions, sorted(positions))

    def test_url_and_title(self):
        from pyquery import PyQuery as pq

        self.assertEqual(reverse("erp_docs:whats_new"), "/docs/whats-new/")
        self.assertEqual(pq(self.get_whats_new(self.staff))("title").text(), "What's new | User guide | ERP Framework System")

    def test_newest_version_first_then_subdirectories(self):
        content = self.get_whats_new(self.staff)
        self.assert_in_order(content, ["TEN", "NINE", "OLD", "INVENTORY"])
        self.assertNotIn("SECRET", content)

    def test_page_perms_apply_to_release_notes(self):
        content = self.get_whats_new(self.privileged)
        self.assert_in_order(content, ["SECRET", "TEN", "NINE", "OLD", "INVENTORY"])

    def test_language_subdir_shadows_a_release_note(self):
        with translation.override("ar"):
            content = self.get_whats_new(self.staff)
        self.assertIn("عشرة", content)
        self.assertNotIn("TEN", content)
        self.assertIn("NINE", content)
        self.assertIn("ما الجديد", content)

    def test_release_notes_have_one_entry_in_the_page_list(self):
        from pyquery import PyQuery as pq

        self.client.force_login(self.staff)
        response = self.client.get(reverse("erp_docs:page", kwargs={"page_path": "guide"}))
        nav = pq(response.content)("#erp-docs-navigation .nav-link")
        self.assertEqual([pq(link).text() for link in nav], ["Guide", "What's new"])
        self.assertEqual(nav.eq(1).attr("href"), reverse("erp_docs:whats_new"))

    def test_whats_new_entry_is_active_on_its_page(self):
        from pyquery import PyQuery as pq

        active = pq(self.get_whats_new(self.staff))("#erp-docs-navigation .nav-link.active")
        self.assertEqual(active.text(), "What's new")

    def test_a_release_note_is_still_a_page(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse("erp_docs:page", kwargs={"page_path": "whats-new/1.9.0"}))
        self.assertContains(response, "NINE")

    def test_empty_state_without_release_notes(self):
        shutil.rmtree(self.source / "whats-new")
        shutil.rmtree(self.source / "ar")
        content = self.get_whats_new(self.staff)
        self.assertIn("No release notes are available yet.", content)
        self.assertNotIn("erp-docs-whats-new", content)

    @override_settings(ERP_DOCS_ACCESS_FUNCTION="docs_tests.helpers.deny_all")
    def test_denied_guide_access_answers_404(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("erp_docs:whats_new")).status_code, 404)
