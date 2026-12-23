from django.conf import settings
from django.urls import get_callable
from django.utils.translation import gettext_lazy

ERP_FRAMEWORK_SETTINGS = {
    "site_name": "ERP Framework System",
    "site_header": "ERP Framework System",
    "index_title": "Dashboard Home",
    "index_template": "admin/index.html",
    "login_template": "admin/login.html",
    "logout_template": "admin/logout.html",
    "app_index_template": "admin/app_index.html",
    # a function to control be dbfield on all instances, Saves you time to subclass if
    # only you need to add a help text or something
    "admin_default_formfield_for_dbfield": (
        "erp_framework.base.helpers.default_formfield_for_dbfield"
    ),
    "admin_site_class": "erp_framework.admin.admin.ERPFrameworkAdminSite",
    "admin_site_namespace": "erp_framework",
    "enable_delete_all": False,
    "admin_site_access_permission": "erp_framework.base.helpers.admin_site_access_permission",
    "report_access_function": "erp_framework.base.helpers.report_access_function",
    "admin_base_site_template": "admin/base.html",
    "report_base_template": "erp_framework/base_site.html",
    "reports_list_view_class": "",  # todo
    "reports_root_view_class": "",  # todo
    "sites": {},
    # __str__ format strings. Use {field_name} placeholders.
    # EntityModel subclasses expose: name, slug, verbose_name, pk
    # TransactionModel subclasses expose: verbose_name, slug, date, type, value, pk
    "ENTITY_STR_FORMAT": "{name}",
    "TRANSACTION_STR_FORMAT": "{verbose_name}-{slug}",
    # Per-model overrides keyed by "app_label.model_name" (lowercase), e.g. "store.client"
    "STR_FORMATS": {},
}

USER_FRAMEWORK_SETTINGS = getattr(settings, "ERP_FRAMEWORK_SETTINGS", {})

ERP_FRAMEWORK_SETTINGS.update(USER_FRAMEWORK_SETTINGS)

"""
UnDocumented
"""

RA_REPORT_LIST_MAP = getattr(settings, "RA_REPORT_LIST_MAP", {})

ERP_FRAMEWORK_THEME = getattr(settings, "ERP_FRAMEWORK_THEME", "admin")

# correct
ERP_ADMIN_SITE_TITLE = ERP_FRAMEWORK_SETTINGS.get("site_name", "ERP Framework System")

ERP_ADMIN_SITE_HEADER = ERP_FRAMEWORK_SETTINGS.get("site_name", "ERP Framework Header")

ERP_ADMIN_INDEX_TITLE = ERP_FRAMEWORK_SETTINGS.get("index_title", "")

ERP_ADMIN_INDEX_TEMPLATE = ERP_FRAMEWORK_SETTINGS.get("index_template", "")

ERP_ADMIN_DEFAULT_FORMFIELD_FOR_DBFIELD_FUNC = ERP_FRAMEWORK_SETTINGS.get(
    "admin_default_formfield_for_dbfield", ""
)

ERP_ADMIN_DEFAULT_FORMFIELD_FOR_DBFIELD_FUNC = get_callable(
    ERP_ADMIN_DEFAULT_FORMFIELD_FOR_DBFIELD_FUNC
)

ERP_FRAMEWORK_ADMIN_SITE_CLASS = ERP_FRAMEWORK_SETTINGS.get(
    "admin_site_class", "erp_framework.admin.admin.ERPFrameworkAdminSite"
)

ERP_FRAMEWORK_SITE_NAME = ERP_FRAMEWORK_SETTINGS.get(
    "admin_site_namespace", "erp_framework"
)

ERP_FRAMEWORK_LOGIN_TEMPLATE = ERP_FRAMEWORK_SETTINGS.get(
    "login_template", "admin/login.html"
)

ERP_FRAMEWORK_APP_INDEX_TEMPLATE = ERP_FRAMEWORK_SETTINGS.get(
    "app_index_template", "admin/app_index.html"
)

ERP_FRAMEWORK_LOGGED_OUT_TEMPLATE = ERP_FRAMEWORK_SETTINGS.get(
    "logout_template", "admin/logout.html"
)

ERP_FRAMEWORK_ENABLE_ADMIN_DELETE_ALL = ERP_FRAMEWORK_SETTINGS.get(
    "enable_delete_all", False
)


admin_site_access_permission = get_callable(
    ERP_FRAMEWORK_SETTINGS.get(
        "admin_site_access_permission",
        "erp_framework.base.helpers.admin_site_access_permission",
    )
)

report_access_function = get_callable(
    ERP_FRAMEWORK_SETTINGS.get(
        "report_access_function", "erp_framework.base.helpers.report_access_function"
    )
)

report_base_template = ERP_FRAMEWORK_SETTINGS.get(
    "report_base_template", "erp_framework/base_site.html"
)

admin_base_site_template = ERP_FRAMEWORK_SETTINGS.get(
    "admin_base_site_template", "erp_framework/base_site.html"
)


def get_admin_base_template(site=None):
    admin_base_site_template = ERP_FRAMEWORK_SETTINGS.get(
        "admin_base_site_template", "erp_framework/base_site.html"
    )

    if site:
        admin_base_site_template = (
            ERP_FRAMEWORK_SETTINGS["sites"]
            .get(site, {})
            .get("admin_base_site_template", admin_base_site_template)
        )
    return admin_base_site_template


def get_template(name, site=None):
    template = ERP_FRAMEWORK_SETTINGS.get(name, "")
    if site:
        template = ERP_FRAMEWORK_SETTINGS["sites"].get(site, {}).get(name, template)
    return template


# Report filter form widgets, overridden per widget by ERP_FRAMEWORK_SETTINGS["report_form_widgets"].
REPORT_FORM_WIDGETS = {
    "select2": {
        "enabled": True,
        "js": ("erp_framework/js/select2_compat.js", "admin/js/vendor/select2/select2.full.min.js"),
        "css": ("admin/css/vendor/select2/select2.min.css",),
        "options": {},
    },
    "date_range": {
        "enabled": True,
        "js": (
            "https://cdn.jsdelivr.net/npm/moment@2.30.1/moment.min.js",
            "https://cdn.jsdelivr.net/npm/daterangepicker@3.1.0/daterangepicker.min.js",
        ),
        "css": (
            "https://cdn.jsdelivr.net/npm/daterangepicker@3.1.0/daterangepicker.css",
            "erp_framework/css/daterangepicker.css",
        ),
        "presets": [
            "today",
            "yesterday",
            "this_week",
            "last_week",
            "last_7_days",
            "this_month",
            "last_month",
            "this_year",
        ],
        "format": "YYYY-MM-DD HH:mm:ss",
        "options": {},
    },
}


def get_setting(name, default=()):
    """Return ``ERP_FRAMEWORK_SETTINGS[name]`` as the project sets it now, else ``default``; read on each call."""
    return getattr(settings, "ERP_FRAMEWORK_SETTINGS", {}).get(name, default)


def get_theme_image(*names):
    """Return the first of the theme settings ``names`` the project set (``JAZZY_SETTINGS``, else ``JAZZMIN_SETTINGS``), else ``""``."""
    theme = getattr(settings, "JAZZY_SETTINGS", getattr(settings, "JAZZMIN_SETTINGS", {}))
    return next(filter(None, map(theme.get, names)), "")


def get_report_form_widgets():
    """Return the report form widget settings: each widget's project keys over its defaults, read on each call."""
    user = get_setting("report_form_widgets", {})
    return {name: {**defaults, **user.get(name, {})} for name, defaults in REPORT_FORM_WIDGETS.items()}


def get_doc_type_labels():
    """Return the document type labels of codes with no transaction model, the project's ``doc_type_labels`` over the defaults."""
    user = getattr(settings, "ERP_FRAMEWORK_SETTINGS", {}).get("doc_type_labels", {})
    return {"opening_balance": gettext_lazy("Opening balance"), **user}


ENTITY_STR_FORMAT = ERP_FRAMEWORK_SETTINGS.get("ENTITY_STR_FORMAT", "{name}")
TRANSACTION_STR_FORMAT = ERP_FRAMEWORK_SETTINGS.get("TRANSACTION_STR_FORMAT", "{verbose_name}-{slug}")
STR_FORMATS = ERP_FRAMEWORK_SETTINGS.get("STR_FORMATS", {})
