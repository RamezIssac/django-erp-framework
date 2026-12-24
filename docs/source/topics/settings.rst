.. _settings:

========
Settings
========

ERP framework settings
======================

.. code-block:: python


        ERP_FRAMEWORK_SETTINGS = {
            "site_name": "ERP Framework System",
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
        }


``site_name``
-------------

Default ``'ERP Framework System'``

The ERP admin site's ``site_title``, and its ``site_header`` when ``site_header`` is not set. It shows in the browser
tab of the framework pages (``<page title> | <site_name>``), print pages included.

The theme has its own ``site_title``, ``site_header`` and ``site_brand`` settings.
Left empty, they take the values of an admin site: django-jazzy-tabler reads the site that serves the page, else the
site named ``admin``; django-jazzmin always reads the site named ``admin`` (Django's ``admin.site``).

Note: set the theme's ``site_title`` to the same text as ``site_name`` when the project also uses jazzmin, not
``site_name`` alone, because jazzmin's own templates (the change form, for one) name the ``admin`` site in the tab.


``site_header``
---------------

Default: the value of ``site_name``

The ERP admin site's ``site_header``. It shows in the page header and in the company line of a printed report.
With ``"site_name": "Acme Trading"`` and ``"site_header": "Acme Trading Ltd."`` the tab reads
``Sales | Acme Trading`` and the header ``Acme Trading Ltd.``; without ``site_header`` both read ``Acme Trading``.


``admin_site_class``
-----------------------

Defaults ``'erp_framework.admin.admin.ERPFrameworkAdminSite'``

A dotted path to the main Django ERP framework Admin Site class.
Make sure to inherit from ``ERPFrameworkAdminSiteBase`` in your custom admin site.


``enable_delete_all``
----------------------

Default ``False``

Control the availability of the admin action "Delete All" on all ERP framework model admin classes.

``admin_default_formfield_for_dbfield``
---------------------------------------

Default to ``'erp_framework.base.helpers.default_formfield_for_dbfield'``

A dotted path a universal hook that gets called on all 'formfield_for_db_field` on the framework.
You can use this hook to universally control the widgets being displayed without needing to manually set it on each RaModelAdmin

The function should have this signature.

.. code-block:: python

    def default_formfield_for_dbfield(model_admin, db_field, form_field, request, **kwargs):
        # do something
        return form_field





``report_form_widgets``
-----------------------

Turns off, replaces the assets of, or passes options to the report filter form's select2 boxes and date range
picker. See :ref:`report_form_widgets`.

.. code-block:: python

    ERP_FRAMEWORK_SETTINGS = {
        "report_form_widgets": {
            "select2": {"options": {"minimumInputLength": 2}},
            "date_range": {"presets": ["this_month", "last_month"]},
        },
    }


``doc_type_labels``
-------------------

Labels of document type codes in report results, over the transaction models' verbose names. See
:ref:`reporting`.

.. code-block:: python

    ERP_FRAMEWORK_SETTINGS = {"doc_type_labels": {"opening_balance": _("Balance brought forward")}}


``hidden_reports``
------------------

Default ``[]``

Report codes (``"<base model name>.<report slug>"``) to hide for every user: no menu entry, a 404 at the report URL,
absent from the MCP report tools and the widgets. See :ref:`hidden_reports`.

.. code-block:: python

    ERP_FRAMEWORK_SETTINGS = {
        "hidden_reports": ["product.profitability"],
    }


``report_menu_groups``
----------------------

Default ``[]``

Named groups of the reports menu, each a dict of ``title`` and ``reports`` (report codes, in menu order).
A report no group names stays in its base model group. See :ref:`report_menu_groups`.
The optional ``slug`` names the group's page (``reports/<slug>/``, default ``group-<position>``), see
:ref:`report_group_pages`.

.. code-block:: python

    ERP_FRAMEWORK_SETTINGS = {
        "report_menu_groups": [
            {"title": _("Who owes what"), "reports": ["client.balances", "supplier.balances"]},
        ],
    }


Admin theme settings
====================

The admin theme's own settings (``JAZZY_SETTINGS``, ``JAZZMIN_SETTINGS``) are covered in :ref:`theming`.
