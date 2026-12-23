"""The error pages, the link preview and the tab icon address of the ERP admin site."""
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.template.loader import get_template
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import translation
from pyquery import PyQuery as pq

from erp_framework.base import app_settings
from erp_framework.sites import erp_admin_site

SITE_NAME = "Cedar Trading"
# The language of a request comes from its django_language cookie.
MIDDLEWARE = [*settings.MIDDLEWARE[:1], "django.middleware.locale.LocaleMiddleware", *settings.MIDDLEWARE[1:]]
ERROR_PAGES = {
    "en": {
        403: ("Access denied", "You do not have permission to open this page."),
        "csrf": ("Page expired", "The form expired: open the page again and send it once more."),
        404: ("Page not found", "This page does not exist: check the link."),
        500: ("Server error", "Something went wrong on the server: try again in a little while."),
        "home": "Go to the home page",
    },
    "ar": {
        403: ("غير مسموح", "ليس لديك صلاحية لفتح هذه الصفحة."),
        "csrf": ("انتهت صلاحية الصفحة", "انتهت صلاحية النموذج: افتح الصفحة من جديد وأرسله مرة أخرى."),
        404: ("الصفحة غير موجودة", "هذه الصفحة غير موجودة: راجع الرابط."),
        500: ("خطأ في الخادم", "حدث خطأ في الخادم: حاول مرة أخرى بعد قليل."),
        "home": "الذهاب إلى الصفحة الرئيسية",
    },
}


def theme_apps(theme=None):
    """INSTALLED_APPS in the documented order: ``theme``'s integration app first, the theme before Django's admin."""
    apps = [app for app in settings.INSTALLED_APPS if app != "jazzy_tabler"]
    if not theme:
        return apps
    admin = apps.index("django.contrib.admin")
    return [f"erp_framework.admin.{theme}_integration", *apps[:admin], theme, *apps[admin:]]


THEME_APPS = {theme or "no theme": theme_apps(theme) for theme in (None, "jazzy_tabler", "jazzmin")}


class ErrorPageAssertions:
    """Checks shared by the error page tests; the ERP admin site is named ``SITE_NAME``."""

    def setUp(self):
        """Name the ERP admin site."""
        patcher = mock.patch.multiple(erp_admin_site, site_title=SITE_NAME, site_header=SITE_NAME)
        patcher.start()
        self.addCleanup(patcher.stop)

    def assertErrorPage(self, content, language, code, kind=None, home="/"):
        """``content`` is the ``code`` page in ``language``: direction, tab title, site name, heading, sentence, home link."""
        heading, message = ERROR_PAGES[language][kind or code]
        page = pq(content)
        self.assertEqual((page("html").attr("lang"), page("html").attr("dir")), (language, "rtl" if language == "ar" else "ltr"))
        self.assertEqual(page("title").text(), f"{heading} | {SITE_NAME}")
        self.assertEqual(
            [page(selector).text() for selector in (".site", ".code", "h1", ".message", "a.home")],
            [SITE_NAME, str(code), heading, message, ERROR_PAGES[language]["home"]],
        )
        self.assertEqual(page("a.home").attr("href"), home)


@override_settings(ROOT_URLCONF="site_pages_tests.urls", MIDDLEWARE=MIDDLEWARE)
class ErrorPagesTest(ErrorPageAssertions, TestCase):
    """The 403, 404, 500 and expired form pages, in Arabic and English."""

    @classmethod
    def setUpTestData(cls):
        cls.staff = get_user_model().objects.create_user("error-pages", password="x", is_staff=True)

    def fetch(self, url, language="en", method="get", **client_kwargs):
        """The staff user's response to ``url`` in ``language``; a fault answers 500."""
        client = Client(raise_request_exception=False, **client_kwargs)
        client.cookies[settings.LANGUAGE_COOKIE_NAME] = language
        client.force_login(self.staff)
        return getattr(client, method)(url)

    def test_403_404_500(self):
        """A refusal, an unknown address and a fault each show their page, with the home link to the site's index."""
        for language in ERROR_PAGES:
            for code, url in ((403, "/denied/"), (404, "/no-such-page/"), (500, "/fault/")):
                with self.subTest(language=language, code=code):
                    response = self.fetch(url, language)
                    self.assertEqual(response.status_code, code)
                    self.assertErrorPage(response.content, language, code)

    def test_expired_form(self):
        """A form sent without its CSRF token shows the expired page."""
        for language in ERROR_PAGES:
            with self.subTest(language=language):
                response = self.fetch(reverse("admin:login"), language, method="post", enforce_csrf_checks=True)
                self.assertEqual(response.status_code, 403)
                self.assertErrorPage(response.content, language, 403, "csrf")

    @override_settings(ROOT_URLCONF="site_pages_tests.urls_prefixed")
    def test_home_link_below_a_prefix(self):
        """With the site mounted at ``erp/``, the 404 and 500 pages link to ``/erp/``."""
        for code, url in ((404, "/erp/no-such-page/"), (500, "/fault/")):
            with self.subTest(code=code):
                self.assertErrorPage(self.fetch(url).content, "en", code, home="/erp/")

    @override_settings(ROOT_URLCONF="urls")
    def test_home_link_without_the_site_in_the_urls(self):
        """A project that does not mount the ERP admin site gets the page with a link to ``/``."""
        self.assertErrorPage(self.fetch("/no-such-page/").content, "en", 404)

    def test_project_template_wins(self):
        """A ``404.html`` in a project template folder replaces the framework's page."""
        with tempfile.TemporaryDirectory() as templates:
            Path(templates, "404.html").write_text("PROJECT-404")
            engine = {**settings.TEMPLATES[0], "DIRS": [templates]}
            with self.settings(TEMPLATES=[engine]):
                response = self.fetch("/no-such-page/")
        self.assertEqual((response.status_code, response.content), (404, b"PROJECT-404"))


@override_settings(ROOT_URLCONF="site_pages_tests.urls")
class ServerErrorPageTest(ErrorPageAssertions, SimpleTestCase):
    """The 500 page renders bare, as Django's ``server_error`` renders it; a SimpleTestCase fails on any query."""

    def test_renders_without_request_context_or_database(self):
        """No request, no context and no query, in both languages."""
        for language in ERROR_PAGES:
            with self.subTest(language=language), translation.override(language):
                self.assertErrorPage(get_template("500.html").render(), language, 500)


@override_settings(ROOT_URLCONF="site_pages_tests.urls_prefixed")
class LinkPreviewTest(TestCase):
    """The link preview of the login page and of the home page, on each theme and without one."""

    @classmethod
    def setUpTestData(cls):
        cls.staff = get_user_model().objects.create_user("preview", password="x", is_staff=True)

    def get_previews(self):
        """The ``og:`` tags of the login page (anonymous) and of the home page (staff), as two dicts."""
        staff = Client()
        staff.force_login(self.staff)
        pages = (Client().get(reverse("admin:login")), staff.get(reverse("admin:index")))
        tags = [pq(page.content)('meta[property^="og:"]') for page in pages]
        self.assertEqual([len(page_tags) for page_tags in tags], [len({tag.get("property") for tag in page_tags}) for page_tags in tags])
        return [{tag.get("property"): tag.get("content") for tag in page_tags} for page_tags in tags]

    def for_each_theme(self, check):
        """Call ``check()`` with each theme installed and with none."""
        for theme, theme_apps in THEME_APPS.items():
            with self.subTest(theme=theme), self.settings(INSTALLED_APPS=theme_apps):
                check()

    def test_without_a_logo(self):
        """The site's name, its index address and the type; no image."""
        expected = {"og:type": "website", "og:title": SITE_NAME, "og:url": "http://testserver/erp/"}

        def check():
            """Both pages carry the three tags, each once."""
            with mock.patch.object(erp_admin_site, "site_title", SITE_NAME):
                self.assertEqual(self.get_previews(), [expected, expected])

        self.for_each_theme(check)

    def test_with_a_logo(self):
        """``og:image`` is the absolute address of the theme's ``login_logo``, else ``site_logo``, else ``site_icon``."""
        images = {"login_logo": "img/login.png", "site_logo": "img/logo.png", "site_icon": "img/icon.png"}

        def check():
            """Drop the preferred image one at a time, on ``JAZZY_SETTINGS`` then on ``JAZZMIN_SETTINGS``."""
            for setting in ("JAZZY_SETTINGS", "JAZZMIN_SETTINGS"):
                for skipped in range(len(images)):
                    theme_settings = dict(list(images.items())[skipped:])
                    image = f"http://testserver/static/{next(iter(theme_settings.values()))}"
                    with self.subTest(setting=setting, image=image), self.settings(**{setting: theme_settings}):
                        self.assertEqual([preview["og:image"] for preview in self.get_previews()], [image, image])

        self.for_each_theme(check)

    @override_settings(STATIC_URL="https://cdn.example.com/static/", JAZZY_SETTINGS={"site_logo": "img/logo.png"})
    def test_logo_on_another_host(self):
        """A static address that names its host is kept as it is."""
        with self.settings(INSTALLED_APPS=THEME_APPS["jazzy_tabler"]):
            self.assertEqual(self.get_previews()[0]["og:image"], "https://cdn.example.com/static/img/logo.png")


@override_settings(ROOT_URLCONF="site_pages_tests.urls")
class TabIconTest(TestCase):
    """``/favicon.ico`` of the ERP admin site, for an anonymous visitor."""

    def test_redirects_to_the_theme_icon(self):
        """The theme's ``site_icon``, else its ``site_logo``, from ``JAZZY_SETTINGS`` or ``JAZZMIN_SETTINGS``."""
        for theme_settings, icon in (
            ({"site_icon": "img/icon.png", "site_logo": "img/logo.png"}, "img/icon.png"),
            ({"site_icon": None, "site_logo": "img/logo.png"}, "img/logo.png"),
        ):
            for setting in ("JAZZY_SETTINGS", "JAZZMIN_SETTINGS"):
                with self.subTest(setting=setting, icon=icon), self.settings(**{setting: theme_settings}):
                    response = self.client.get(reverse("admin:favicon"))
                    self.assertRedirects(response, f"/static/{icon}", fetch_redirect_response=False)

    def test_jazzy_settings_come_first(self):
        """With both theme settings in the project, ``JAZZY_SETTINGS`` names the icon."""
        with self.settings(JAZZY_SETTINGS={"site_icon": "img/jazzy.png"}, JAZZMIN_SETTINGS={"site_icon": "img/jazzmin.png"}):
            self.assertRedirects(self.client.get("/favicon.ico"), "/static/img/jazzy.png", fetch_redirect_response=False)

    def test_no_theme_image_is_an_empty_string(self):
        """``get_theme_image`` returns ``""`` when the project sets none of the names."""
        self.assertEqual(app_settings.get_theme_image("site_icon", "site_logo"), "")

    def test_without_an_icon_answers_as_an_unknown_path(self):
        """No icon: the login redirect of any unknown path for a visitor, 404 for a signed-in user."""
        for theme_settings in ({}, {"site_icon": "", "site_logo": None}):
            with self.subTest(theme_settings=theme_settings), self.settings(JAZZY_SETTINGS=theme_settings):
                self.assertRedirects(self.client.get("/favicon.ico"), "/login/?next=/favicon.ico", fetch_redirect_response=False)
        self.client.force_login(get_user_model().objects.create_user("icon", password="x", is_staff=True))
        self.assertEqual(self.client.get("/favicon.ico").status_code, 404)
