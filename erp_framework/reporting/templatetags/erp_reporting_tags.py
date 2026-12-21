from __future__ import unicode_literals

from django import template
from django.contrib.admin.widgets import get_select2_language
from django.forms import Media
from django.template.defaultfilters import capfirst
from django.template.loader import get_template, render_to_string
from django.utils.module_loading import import_string
from django.utils.dates import MONTHS, WEEKDAYS_ABBR
from django.utils.formats import get_format
from django.utils.safestring import mark_safe
from django.utils.translation import get_language_bidi, gettext, gettext_lazy

from erp_framework.base import app_settings

register = template.Library()


@register.simple_tag(takes_context=True)
def get_report_url(context, report):
    request = context.get("request", None)
    return report.get_url(request=request)


def report_menu_groups(base_models, current_report=None):
    """Return the menu groups as dicts of ``title``, ``reports`` and ``is_active``: the groups of
    ``ERP_FRAMEWORK_SETTINGS["report_menu_groups"]``, then one per base model for the reports no group names."""
    by_code = {report.get_report_code().lower(): report for _, reports in base_models for report in reports}
    groups = [
        (group["title"], [by_code[code.lower()] for code in group["reports"] if code.lower() in by_code])
        for group in app_settings.get_setting("report_menu_groups")
    ]
    grouped = {report for _, reports in groups for report in reports}
    groups += [
        (capfirst(getattr(meta, "verbose_name", meta)), [report for report in reports if report not in grouped])
        for meta, reports in base_models
    ]
    return [
        {"title": title, "reports": reports, "is_active": current_report in reports}
        for title, reports in groups
        if reports
    ]


@register.simple_tag(takes_context=True)
def render_reports_menu(context, template_name="reporting/flat_menu.html", flat=False):
    """Render ``template_name`` with the reports the user may view: ``reports`` when ``flat``, else ``report_groups``."""
    request = context["request"]
    base_models = []
    reports = []


    from erp_framework.reporting.registry import report_registry
    # todo enhance me: i should load all users reports first,
    #  then use the list to allow

    try:
        current_app = request.current_app
    except:
        current_app = None

    if flat:
        reports = [
            r for r in report_registry.get_all_reports(admin_site=current_app)
            if app_settings.report_access_function(request, "view", r)
        ]
    else:
        base_models = [
            (meta, allowed)
            for meta, rpts in report_registry.get_base_models_with_reports(admin_site=current_app)
            if (allowed := [r for r in rpts if app_settings.report_access_function(request, "view", r)])
        ]
    current_report = context.get("CURRENT_REPORT", None)
    output = render_to_string(
        template_name,
        {
            "reports": reports,
            "is_flat": flat,
            "base_models_reports_tuple": base_models,
            "report_groups": report_menu_groups(base_models, current_report),
            "is_report": context.get("is_report", False),
            "base_model": context.get("base_model", False),
            "report_slug": context.get("report_slug", False),
            "CURRENT_REPORT": current_report,
        },
        request,
    )
    return mark_safe(output)


@register.simple_tag(takes_context=True)
def is_active_report(
    context,
    report,
):
    current_report = context.get("CURRENT_REPORT", None)

    return current_report == report.__class__


@register.simple_tag(takes_context=True)
def get_report(context, base_model, report_slug):
    """Return the registered report, or None when ``ERP_FRAMEWORK_SETTINGS["hidden_reports"]`` hides it."""
    from erp_framework.reporting.registry import ReportHidden, report_registry

    request = context["request"]
    try:
        current_app = request.current_app
    except AttributeError:
        current_app = app_settings.ERP_FRAMEWORK_SITE_NAME

    try:
        return report_registry.get(namespace=base_model, report_slug=report_slug, admin_site=current_app)
    except ReportHidden:
        return None


@register.simple_tag
def get_widget(report, template_name="", **kwargs):
    """Render the report as a card with a title, a chart and a table; a hidden report (None) renders nothing."""
    if report is None:
        return ""
    kwargs["report"] = report
    if not report:
        raise ValueError(
            "report argument is empty. Are you sure you're using the correct report name"
        )
    # if not report.chart_settings:
    kwargs.setdefault("display_chart", bool(report.chart_settings))
    kwargs.setdefault("display_table", True)

    kwargs.setdefault("display_chart_selector", kwargs["display_chart"])
    kwargs.setdefault("display_title", True)

    passed_title = kwargs.get("title", None)
    kwargs["title"] = passed_title or report.get_report_title()

    kwargs.setdefault("extra_params", "")

    template = get_template(template_name or "erp_framework/widget_template.html")

    return template.render(context=kwargs)


@register.simple_tag
def get_html_panel(report, template_name="", **kwargs):
    """Render the report as a panel card; a hidden report (None) renders nothing."""
    if report is None:
        return ""
    kwargs["report"] = report
    if not report:
        raise ValueError(
            "report argument is empty. Are you sure you're using the correct report name"
        )

    # No chart argument default to True if no charts in reports
    kwargs.setdefault("no_chart", not bool(report.chart_settings))
    kwargs.setdefault("data_display_chart_selector", kwargs["no_chart"])
    kwargs.setdefault("title", report.get_report_title())

    template = get_template(
        template_name or "erp_framework/report_widget_template.html"
    )
    return template.render(context=kwargs)


@register.simple_tag
def get_erp_settings():
    return app_settings.ERP_FRAMEWORK_SETTINGS


DATE_RANGE_PRESET_LABELS = {
    "today": gettext_lazy("Today"),
    "this_week": gettext_lazy("This week"),
    "this_month": gettext_lazy("This month"),
    "last_month": gettext_lazy("Last month"),
    "this_year": gettext_lazy("This year"),
}


def select2_options(select2):
    """Return the select2 options: width, direction and language, then the project's ``options``."""
    language = get_select2_language()
    return {
        "width": "100%",
        "dir": "rtl" if get_language_bidi() else "ltr",
        **({"language": language} if language else {}),
        **select2["options"],
    }


def date_range_options(date_range):
    """Return the daterangepicker options in the active language, then the project's ``options`` and ``locale``."""
    rtl = get_language_bidi()
    options = date_range["options"]
    locale = {
        "format": date_range["format"],
        "applyLabel": gettext("Apply"),
        "cancelLabel": gettext("Cancel"),
        "customRangeLabel": gettext("Custom range"),
        "daysOfWeek": [str(WEEKDAYS_ABBR[day]) for day in (6, 0, 1, 2, 3, 4, 5)],
        "monthNames": [str(MONTHS[month]) for month in range(1, 13)],
        "firstDay": int(get_format("FIRST_DAY_OF_WEEK")),
        "direction": "rtl" if rtl else "ltr",
    }
    return {
        "autoUpdateInput": False,
        "showDropdowns": True,
        "opens": "left" if rtl else "right",
        **options,
        "locale": {**locale, **options.get("locale", {})},
    }


@register.simple_tag
def get_report_form_widgets():
    """Return the report filter form widgets' asset URLs (``css``, ``js``) and the ``config`` read by report_form_widgets.js."""
    widgets = app_settings.get_report_form_widgets()
    select2, date_range = widgets["select2"], widgets["date_range"]
    css, js = [], []
    config = {"select2": {"enabled": select2["enabled"]}, "date_range": {"enabled": date_range["enabled"]}}
    if select2["enabled"]:
        config["select2"]["options"] = select2_options(select2)
        css += select2["css"]
        js += select2["js"]
        if language := get_select2_language():
            js.append(f"admin/js/vendor/select2/i18n/{language}.js")
    if date_range["enabled"]:
        config["date_range"]["options"] = date_range_options(date_range)
        config["date_range"]["presets"] = [
            [preset, str(DATE_RANGE_PRESET_LABELS.get(preset, preset))] if isinstance(preset, str) else list(preset)
            for preset in date_range["presets"]
        ]
        css += date_range["css"]
        js += date_range["js"]
    js.append("erp_framework/js/report_form_widgets.js")
    media = Media()
    return {
        "css": [media.absolute_path(path) for path in css],
        "js": [media.absolute_path(path) for path in js],
        "config": config,
    }
