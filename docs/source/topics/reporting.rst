.. _reporting:

==========
Reporting
==========

Reporting is a very important part of any ERP system. It allows you to get a quick overview of your business and to make decisions based on that.
The Reporting engine of the framework was released as a separate package "Django-slick-reporting"

Why? Because it's a very powerful tool that can be used in any Django project, not only in an ERP systems or in a business application.

You can check its docs here : https://django-slick-reporting.readthedocs.io/en/latest/

Here is some quick links:
* How to create time series reports : https://django-slick-reporting.readthedocs.io/en/latest/time_series_options.html
* How to create Cross tab reports : https://django-slick-reporting.readthedocs.io/en/latest/crosstab_options.html


The model in which this report must be imported during django load. Preferably on AppConfig.ready()

By registering this report, the dashboard have now a new menu item "reports", with a Product sub menu in which you'll find this report FilterForm and results.




.. _report_menu:

The reports menu
----------------

The sidebar lists the reports the user may view, under a "Reports" heading. A user with no report sees no heading.
A report's code reads ``<base model name>.<report slug>``, the two parts of its URL
(``/reports/client/balances/`` is ``client.balances``). The two settings below name reports by code, in any letter case.

Report description
~~~~~~~~~~~~~~~~~~

Set ``report_description`` on the report class. The report page shows it under the title, the menu shows it when the
pointer rests on the report's link, and the MCP report tools return it. Mark it with ``gettext_lazy`` and it follows
the active language.

.. code-block:: python

    from django.utils.translation import gettext_lazy as _


    @register_report_view
    class ClientBalances(ReportView):
        report_title = _("Client balances")
        report_description = _("What each client owes up to the end date.")

``erp_framework/report.html`` renders it inside ``{% block report_description %}``.

.. _report_menu_groups:

Menu groups
~~~~~~~~~~~

By default the menu holds one group per base model, titled by the model's verbose name.
``ERP_FRAMEWORK_SETTINGS["report_menu_groups"]`` puts named groups first, each with its reports in the order listed:

.. code-block:: python

    from django.utils.translation import gettext_lazy as _

    ERP_FRAMEWORK_SETTINGS = {
        "report_menu_groups": [
            {"title": _("Who owes what"), "reports": ["client.balances", "client.statement", "supplier.balances"]},
            {"title": _("What was sold"), "reports": ["product.total-sales", "client.sales-by-product"]},
        ],
    }

A report no group names stays in its base model group, after the named groups. A group shows the reports the user
may view and is left out when none remains.

The menu templates (``jazzy_tabler/report_menu.html``, ``reporting/flat_menu.html``) loop over ``report_groups``:
one dict per group with ``slug``, ``title``, ``reports`` and ``is_active`` (the group holds the report or is the
group page on screen).
``base_models_reports_tuple`` still carries the ``(base model options, reports)`` pairs for templates written before
this setting.

.. _report_group_pages:

Group pages and breadcrumbs
~~~~~~~~~~~~~~~~~~~~~~~~~~~

Each admin site serves two pages built from the same groups, for the reports the user may view:

- ``reports/`` (URL name ``reports``) lists every group with its reports and their descriptions.
- ``reports/<group slug>/`` (URL name ``report_group``) lists one group. It answers 404 for a slug of no group and
  for a group the user has no report in.

In the sidebar the "Reports" heading links to the first page. A click on a group title opens the group page; the
rest of the group row expands the group in place.

A report page's breadcrumb reads Home > Reports > group > report, with "Reports" and the group as links. The group is
the first group of the menu that holds the report: a named group, else its base model group. The report view passes
it to the template as ``report_group``.

A base model group's slug is the model name (``client``). A named group's slug is ``group-<position>``, counted from
1 in the setting, unless the group sets its own:

.. code-block:: python

    {"slug": "receivables", "title": _("Who owes what"), "reports": ["client.balances", "client.statement"]}

Note: give each group its own ``slug``, different from every base model name, because a group page serves the first
group with the slug in its URL.

``erp_framework.reporting.menu.report_groups(request, admin_site)`` returns the groups for other views.

.. _hidden_reports:

Hiding reports
~~~~~~~~~~~~~~

``ERP_FRAMEWORK_SETTINGS["hidden_reports"]`` hides reports another package registers, for every user, superusers included:

.. code-block:: python

    ERP_FRAMEWORK_SETTINGS = {
        "hidden_reports": ["product.profitability", "product.monthly-profitability"],
    }

The report registry applies the list on each read. A hidden report is left out of the menu, the MCP report tools
and the report permission choices; its URL answers 404; ``{% get_report %}`` returns ``None`` for it, and
``{% get_widget %}`` and ``{% get_html_panel %}`` then render nothing.
``report_registry.get()`` raises ``ReportHidden``, a subclass of ``NotRegistered``, and
``report_registry.get_all_reports(include_hidden=True)`` returns the full list.

To hide a report from some users only, use the report permissions (:doc:`permissions`).
To drop a report for good, call ``report_registry.unregister(ReportClass)`` from ``AppConfig.ready()``.

System checks
~~~~~~~~~~~~~

- ``erp_framework.W002``: ``hidden_reports`` names a code that matches no registered report.
- ``erp_framework.W003``: a group of ``report_menu_groups`` names a code that matches no registered report.


.. _report_form_widgets:

Filter form widgets
-------------------

Every report page turns the foreign key filters into select2 boxes (the select2 Django admin ships) and puts one
date range picker (daterangepicker) on the "From date" input. Picking a range or a preset (today, this week,
this month, last month, this year) fills both "From date" and "To date". Labels, month and day names follow the
active language, and both widgets mirror under a right-to-left language such as Arabic.
The assets load on report pages only, from ``erp_framework/report_form_widgets.html``.

Settings
~~~~~~~~

``ERP_FRAMEWORK_SETTINGS["report_form_widgets"]`` holds one dict per widget, ``select2`` and ``date_range``.
Each key you set replaces that key of the default; the keys you leave out keep their default.

.. code-block:: python

    ERP_FRAMEWORK_SETTINGS = {
        "report_form_widgets": {
            "select2": {
                "enabled": True,
                "js": ("erp_framework/js/select2_compat.js", "admin/js/vendor/select2/select2.full.min.js"),
                "css": ("admin/css/vendor/select2/select2.min.css",),
                "options": {"minimumInputLength": 2},  # passed to $.fn.select2
            },
            "date_range": {
                "enabled": True,
                "js": ("https://cdn.jsdelivr.net/npm/moment@2.30.1/moment.min.js",
                       "https://cdn.jsdelivr.net/npm/daterangepicker@3.1.0/daterangepicker.min.js"),
                "css": ("https://cdn.jsdelivr.net/npm/daterangepicker@3.1.0/daterangepicker.css",
                        "erp_framework/css/daterangepicker.css"),
                "presets": ["today", "this_week", "this_month", "last_month", "this_year"],
                "format": "YYYY-MM-DD HH:mm:ss",  # moment format written to both inputs
                "options": {"showWeekNumbers": True},  # passed to $.fn.daterangepicker
            },
        },
    }

* ``enabled``: ``False`` drops the widget and its assets.
* ``js`` and ``css``: static paths or full URLs, loaded in order. Under a select2 language the admin's
  ``admin/js/vendor/select2/i18n/<language>.js`` loads after the select2 ``js``.
* ``options``: merged over the framework's options (select2 ``width``, ``dir``, ``language``; daterangepicker
  ``opens``, ``autoUpdateInput``, ``showDropdowns`` and ``locale``). A ``locale`` dict in the date range options
  is merged key by key, e.g. ``{"locale": {"applyLabel": "OK"}}``.
* ``presets``: the preset keys above, or a ``[key, label]`` pair for a preset you add in JavaScript.

Note: keep ``format`` to a format the report's date fields parse (the default matches Django's
``DATETIME_INPUT_FORMATS``), not a display-only one, because the picker writes that text into the inputs the form submits.

JavaScript
~~~~~~~~~~

``report_form_widgets.js`` exposes ``window.erpReportFormWidgets`` and sets the widgets up on ``DOMContentLoaded``.
Replace any of its functions, or add a preset, from a script that loads after it (with ``defer``); then listen to the
``erp:report-form-ready`` event the form fires once both widgets are up.

.. code-block:: javascript

    var widgets = window.erpReportFormWidgets;
    widgets.presets.last_7_days = function () {
        return [moment().subtract(6, "days").startOf("day"), moment().endOf("day")];
    };
    var initSelect2 = widgets.initSelect2;
    widgets.initSelect2 = function ($selects, config) {
        initSelect2($selects.not('[name="product_id"]'), config);
    };
    document.addEventListener("erp:report-form-ready", function (event) {
        console.log("filters ready", event.target, event.detail.config);
    });

The functions are ``init(form, config)``, ``initSelect2($selects, config)``,
``initDateRange($start, $end, config)`` and ``config()``.

Templates
~~~~~~~~~

``erp_framework/report.html`` includes the assets inside ``{% block report_form_widgets %}``, and
``erp_framework/report_form_widgets.html`` renders them in the blocks ``widgets_css`` and ``widgets_js``.
Override the include to add a project script after the framework's:

.. code-block:: html+django

    {# templates/erp_framework/report_form_widgets.html #}
    {% extends "erp_framework/report_form_widgets.html" %}
    {% load static %}
    {% block widgets_js %}{{ block.super }}
        <script src="{% static 'project/report_filters.js' %}" defer></script>{% endblock %}
