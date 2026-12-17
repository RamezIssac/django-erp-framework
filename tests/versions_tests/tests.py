import shutil
import subprocess
import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from pyquery import PyQuery as pq

import erp_framework
from erp_framework import versions

User = get_user_model()

JAZZY_INTEGRATION_APP = "erp_framework.admin.jazzy_tabler_integration"


def installed_apps_in_documented_order(without=()):
    """Test INSTALLED_APPS in the documented order: the jazzy integration before erp_framework.admin, the theme last."""
    apps = [app for app in settings.INSTALLED_APPS if app not in ("jazzy_tabler", *without)]
    apps.insert(apps.index("erp_framework.admin"), JAZZY_INTEGRATION_APP)
    apps.insert(apps.index("django.contrib.admin"), "jazzy_tabler")
    return apps


def make_temp_dir(test):
    """A temporary directory removed when ``test`` ends."""
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    return Path(tmp.name)


class RegistryTest(SimpleTestCase):
    """Packages register their version for the footer."""

    def test_framework_registers_its_own_version(self):
        self.assertIn(("ERP Framework", erp_framework.__version__), versions.get_components())

    def test_registering_a_name_again_replaces_its_version(self):
        self.addCleanup(versions._components.pop, "Inventory", None)
        versions.register("Inventory", "3.0.0")
        versions.register("Inventory", "3.1.0")
        inventory = [item for item in versions.get_components() if item[0] == "Inventory"]
        self.assertEqual(inventory, [("Inventory", "3.1.0")])


class ProjectVersionTest(SimpleTestCase):
    """The project version: the setting, else BASE_DIR/VERSION, else git describe."""

    def setUp(self):
        versions._read_project_version.cache_clear()
        self.addCleanup(versions._read_project_version.cache_clear)
        self.base_dir = make_temp_dir(self)

    def test_setting_wins_over_the_version_file(self):
        (self.base_dir / "VERSION").write_text("1.0.0\n")
        with self.settings(ERP_PROJECT_VERSION="2.3.1", BASE_DIR=self.base_dir):
            self.assertEqual(versions.get_project_version(), "2.3.1")

    def test_version_file_in_base_dir(self):
        (self.base_dir / "VERSION").write_text("  1.4.2\n")
        with self.settings(BASE_DIR=self.base_dir):
            self.assertEqual(versions.get_project_version(), "1.4.2")

    def test_git_describe_when_there_is_no_version_file(self):
        if shutil.which("git") is None:
            self.skipTest("git is not installed")
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run(git + ["init", "-q"], cwd=self.base_dir, check=True)
        subprocess.run(git + ["commit", "-q", "--allow-empty", "-m", "c"], cwd=self.base_dir, check=True)
        subprocess.run(git + ["tag", "v5.0.0"], cwd=self.base_dir, check=True)
        with self.settings(BASE_DIR=self.base_dir):
            self.assertEqual(versions.get_project_version(), "v5.0.0")

    def test_empty_without_version_file_or_git_repository(self):
        with self.settings(BASE_DIR=self.base_dir):
            self.assertEqual(versions.get_project_version(), "")

    def test_empty_when_git_cannot_run_in_base_dir(self):
        with self.settings(BASE_DIR=self.base_dir / "missing"):
            self.assertEqual(versions.get_project_version(), "")

    def test_empty_without_base_dir(self):
        with self.settings(BASE_DIR=None):
            self.assertEqual(versions.get_project_version(), "")

    def test_result_is_cached_per_process(self):
        version_file = self.base_dir / "VERSION"
        version_file.write_text("1.0.0")
        with self.settings(BASE_DIR=self.base_dir):
            versions.get_project_version()
            version_file.write_text("9.9.9")
            self.assertEqual(versions.get_project_version(), "1.0.0")


@override_settings(
    ROOT_URLCONF="docs_tests.urls",
    INSTALLED_APPS=installed_apps_in_documented_order(),
    BASE_DIR=None,
)
class VersionFooterTest(TestCase):
    """The admin footer (jazzy_tabler ``footer`` block) shows the versions and a What's new link."""

    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_superuser(username="staff-footer", password="x")

    def setUp(self):
        self.client.force_login(self.staff)
        self.docs_dir = make_temp_dir(self)
        override = override_settings(ERP_DOCS_SOURCE_DIRS=[str(self.docs_dir)])
        override.enable()
        self.addCleanup(override.disable)

    def footer(self, url=None):
        """The rendered admin footer of ``url`` (default: the admin index)."""
        response = self.client.get(url or reverse("admin:index"))
        self.assertEqual(response.status_code, 200)
        return pq(response.content)("footer.erp-version-footer")

    def add_release_note(self):
        """Give the docs source a release-notes page."""
        (self.docs_dir / "whats-new").mkdir()
        (self.docs_dir / "whats-new" / "1.0.0.md").write_text("# 1.0.0\n")

    def test_footer_lists_the_framework_version_and_keeps_the_copyright(self):
        footer = self.footer()
        self.assertEqual(len(footer), 1)
        self.assertEqual(
            [pq(item).text() for item in footer(".erp-component-version")],
            [f"{name} {version}" for name, version in versions.get_components()],
        )
        self.assertIn(f"ERP Framework {erp_framework.__version__}", footer.text())
        self.assertIn("All rights reserved.", footer.text())
        self.assertEqual(len(footer(".erp-project-version")), 0)

    @override_settings(ERP_PROJECT_VERSION="2.3.1")
    def test_project_version_comes_first(self):
        footer = self.footer()
        self.assertEqual(footer("li").eq(0).text(), "Version 2.3.1")

    def test_registered_component_is_listed(self):
        self.addCleanup(versions._components.pop, "Inventory", None)
        versions.register("Inventory", "3.1.0")
        self.assertIn("Inventory 3.1.0", [pq(item).text() for item in self.footer()(".erp-component-version")])

    def test_whats_new_link_when_a_source_has_release_notes(self):
        self.add_release_note()
        link = self.footer()(".erp-docs-whats-new-link a")
        self.assertEqual(link.attr("href"), reverse("erp_docs:whats_new"))
        self.assertEqual(link.attr("target"), "_blank")
        self.assertEqual(link.text(), "What's new")

    def test_no_whats_new_link_without_release_notes(self):
        self.assertEqual(len(self.footer()(".erp-docs-whats-new-link")), 0)

    @override_settings(ERP_DOCS_ACCESS_FUNCTION="docs_tests.helpers.deny_all")
    def test_no_whats_new_link_without_guide_access(self):
        self.add_release_note()
        footer = self.footer()
        self.assertEqual(len(footer(".erp-docs-whats-new-link")), 0)
        self.assertIn(f"ERP Framework {erp_framework.__version__}", footer.text())

    @override_settings(INSTALLED_APPS=installed_apps_in_documented_order(without=["erp_framework.docs"]))
    def test_footer_renders_without_erp_docs(self):
        self.add_release_note()
        footer = self.footer()
        self.assertIn(f"ERP Framework {erp_framework.__version__}", footer.text())
        self.assertEqual(len(footer(".erp-docs-whats-new-link")), 0)

    def test_changelist_shows_the_footer(self):
        self.assertEqual(len(self.footer(reverse("admin:auth_user_changelist"))), 1)

    def test_popups_have_no_footer(self):
        response = self.client.get(reverse("admin:auth_user_changelist") + "?_popup=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(pq(response.content)("footer.erp-version-footer")), 0)
