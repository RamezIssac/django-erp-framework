"""The admin site's title and header settings: ``site_name`` and ``site_header`` of ``ERP_FRAMEWORK_SETTINGS``."""

import importlib.util

from django.test import SimpleTestCase, override_settings

from erp_framework.base import app_settings


def load_app_settings():
    """Return a fresh copy of ``erp_framework.base.app_settings`` read from the current settings."""
    spec = importlib.util.spec_from_file_location("fresh_app_settings", app_settings.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SiteHeaderSettingTest(SimpleTestCase):
    """``site_header`` names the header; unset, the header is ``site_name`` as before."""

    @override_settings(ERP_FRAMEWORK_SETTINGS={"site_name": "Acme Trading", "site_header": "Acme Trading Ltd."})
    def test_site_header(self):
        """``site_header`` sets the header, ``site_name`` the title."""
        settings = load_app_settings()
        self.assertEqual((settings.ERP_ADMIN_SITE_TITLE, settings.ERP_ADMIN_SITE_HEADER), ("Acme Trading", "Acme Trading Ltd."))

    @override_settings(ERP_FRAMEWORK_SETTINGS={"site_name": "Acme Trading"})
    def test_header_falls_back_to_site_name(self):
        """Without ``site_header`` the header is ``site_name``."""
        self.assertEqual(load_app_settings().ERP_ADMIN_SITE_HEADER, "Acme Trading")

    @override_settings(ERP_FRAMEWORK_SETTINGS={})
    def test_defaults(self):
        """With neither set, title and header are the default site name."""
        settings = load_app_settings()
        self.assertEqual((settings.ERP_ADMIN_SITE_TITLE, settings.ERP_ADMIN_SITE_HEADER), ("ERP Framework System",) * 2)
