"""The report groups behind the reports menu, the group pages and the report breadcrumbs."""

from django.template.defaultfilters import capfirst

from erp_framework.base import app_settings
from erp_framework.reporting.registry import report_registry


def permitted_base_models(request, admin_site):
    """Return the ``(base model options, reports)`` pairs of the reports the user may view on ``admin_site``.
    The permissions are read once per request and admin site."""
    try:
        cache = request._erp_permitted_base_models
    except AttributeError:
        cache = request._erp_permitted_base_models = {}
    if admin_site not in cache:
        cache[admin_site] = [
            (meta, allowed)
            for meta, reports in report_registry.get_base_models_with_reports(admin_site=admin_site)
            if (allowed := [r for r in reports if app_settings.report_access_function(request, "view", r)])
        ]
    return cache[admin_site]


def report_groups(request, admin_site):
    """Return the user's report groups as dicts of ``slug``, ``title`` and ``reports``: the groups of
    ``ERP_FRAMEWORK_SETTINGS["report_menu_groups"]``, then one per base model for the reports no group names."""
    base_models = permitted_base_models(request, admin_site)
    by_code = {report.get_report_code().lower(): report for _, reports in base_models for report in reports}
    groups = [
        {
            "slug": group.get("slug") or f"group-{position}",
            "title": group["title"],
            "reports": [by_code[code.lower()] for code in group["reports"] if code.lower() in by_code],
        }
        for position, group in enumerate(app_settings.get_setting("report_menu_groups"), start=1)
    ]
    grouped = {report for group in groups for report in group["reports"]}
    groups += [
        {
            "slug": getattr(meta, "model_name", meta),
            "title": capfirst(getattr(meta, "verbose_name", meta)),
            "reports": [report for report in reports if report not in grouped],
        }
        for meta, reports in base_models
    ]
    return [group for group in groups if group["reports"]]
