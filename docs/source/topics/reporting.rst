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




.. _report_form_widgets:

Filter form widgets
-------------------

Every report page turns the foreign key filters into select2 boxes (the select2 Django admin ships) and puts one
date range picker (daterangepicker) on the "From date" input. Picking a range or a preset (today, yesterday,
this week, last week, last 7 days, this month, last month, this year) fills both "From date" and "To date". A range
of whole days (00:00:00 to 23:59:59) shows as dates only, and a date-only "To date" reads as the end of that day.
The weeks start on the calendar's first day (``locale.firstDay``, from Django's ``FIRST_DAY_OF_WEEK``).
Labels, month and day names follow the active language, and both widgets mirror under a right-to-left language
such as Arabic.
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
                "presets": ["today", "yesterday", "this_week", "last_week", "last_7_days",
                            "this_month", "last_month", "this_year"],
                "format": "YYYY-MM-DD HH:mm:ss",  # moment format written to both inputs; whole days drop the time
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
    widgets.presets.last_30_days = function (firstDay) {  // firstDay: the calendar's first day of the week
        return [moment().subtract(29, "days").startOf("day"), moment().endOf("day")];
    };
    var initSelect2 = widgets.initSelect2;
    widgets.initSelect2 = function ($selects, config) {
        initSelect2($selects.not('[name="product_id"]'), config);
    };
    document.addEventListener("erp:report-form-ready", function (event) {
        console.log("filters ready", event.target, event.detail.config);
    });

The functions are ``init(form, config)``, ``initSelect2($selects, config)``,
``initDateRange($start, $end, config)``, ``writeRange($start, $end, start, end, format)``, ``showErrors(response, $elem)``
(the report's fail callback) and ``config()``.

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


.. _report_required_filters:

Required filters
----------------

A report that only makes sense for one record, such as an account statement, lists the form fields it needs in
``required_filters``. The page then waits for the Filter button, marks the fields required, and a run without them
answers 400 with the form errors, shown under each field.

.. code-block:: python

    @register_report_view
    class ClientAccountStatement(ListReportView):
        required_filters = ("client_id",)

Document type labels
--------------------

Report results show the ``type`` column, and the report's ``doc_type_field_name`` column, by label: the verbose name
of the transaction model whose ``get_doc_type()`` returns the code. Codes with no model take their label from
``ERP_FRAMEWORK_SETTINGS["doc_type_labels"]``, which also overrides a model's label; ``opening_balance`` reads
"Opening balance" by default. Unknown codes show as they are. The labels apply after ``filter_results``, which
still sees the codes.

.. code-block:: python

    ERP_FRAMEWORK_SETTINGS = {"doc_type_labels": {"opening_balance": _("Balance brought forward")}}

Print
-----

The Print button opens ``erp_framework/print_report.html`` (``ReportView.print_export_class``,
``erp_framework.reporting.printing.ReportPrint``): the company (the admin site's ``site_header``), the report title,
the period, the chosen filters, then the rows with a totals row. Empty cells print blank, numbers follow the column's
``number_format`` (decimal places and thousands separator), dates print in local time without seconds, and the totals
row sums the columns the screen totals (``total_columns`` and summable computation fields).
Override ``{% block print_header %}`` to change the header.
