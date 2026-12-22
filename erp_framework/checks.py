from django.apps import apps
from django.conf import settings
from django.core.checks import Error, Warning, register


@register()
def check_crequest(app_configs=None, **kwargs):
    errors = []
    if "crequest" not in settings.INSTALLED_APPS:
        errors.append(
            Error(
                "crequest app is missing",
                hint="Add `crequest` to INSTALLED_APPS",
                obj="settings",
                id="erp_framework.E003",
            )
        )
    if "crequest.middleware.CrequestMiddleware" not in settings.MIDDLEWARE:
        errors.append(
            Error(
                "crequest middleware is missing",
                hint='Add "crequest.middleware.CrequestMiddleware" to MIDDLEWARE',
                obj="settings",
                id="erp_framework.E003",
            )
        )
    return errors


@register()
def doc_type_effects_check(app_configs=None, **kwargs):
    from .doc_types import check_doc_type_effects, transaction_models

    models = transaction_models()
    if app_configs is not None:
        labels = {config.label for config in app_configs}
        models = [model for model in models if model._meta.app_label in labels]
    return check_doc_type_effects(models)


@register()
def movements_check(app_configs=None, **kwargs):
    from .movements import check_movements, movements_models

    models = movements_models()
    if app_configs is not None:
        labels = {config.label for config in app_configs}
        models = [model for model in models if model._meta.app_label in labels]
    return check_movements(models)


THEME_INTEGRATIONS = {
    "erp_framework.admin.jazzy_tabler_integration": ("jazzy_tabler", "jazzy-tabler"),
    "erp_framework.admin.jazzmin_integration": ("jazzmin", "jazzmin"),
}


@register()
def theme_integration_check(app_configs=None, **kwargs):
    """``erp_framework.E011``: a theme integration app is installed without its theme app."""
    return [
        Error(
            f"{integration} is installed without the {theme_app!r} app.",
            hint=f"pip install 'django-erp-framework[{extra}]' and add {theme_app!r} to INSTALLED_APPS.",
            obj=integration,
            id="erp_framework.E011",
        )
        for integration, (theme_app, extra) in THEME_INTEGRATIONS.items()
        if apps.is_installed(integration) and not apps.is_installed(theme_app)
    ]


@register()
def report_settings_check(app_configs=None, **kwargs):
    """``erp_framework.W002`` (``hidden_reports``) and ``W003`` (``report_menu_groups``): a code of no registered report."""
    from .base import app_settings
    from .reporting.registry import report_registry

    registered = report_registry.get_all_reports(all_sites=True, include_hidden=True)
    known = {report.get_report_code().lower() for report in registered}
    named = [("hidden_reports", "erp_framework.W002", app_settings.get_setting("hidden_reports"))] + [
        ("report_menu_groups", "erp_framework.W003", group["reports"])
        for group in app_settings.get_setting("report_menu_groups")
    ]
    return [
        Warning(
            f"ERP_FRAMEWORK_SETTINGS[{setting!r}] names {code!r}, which matches no registered report.",
            hint="A report code reads '<base model name>.<report slug>', the two parts of the report URL.",
            obj="settings",
            id=check_id,
        )
        for setting, check_id, codes in named
        for code in codes
        if code.lower() not in known
    ]
