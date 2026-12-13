.. _theming:

Admin themes
============

Django ERP framework is theme-agnostic. Django's stock admin look is a poor fit for ERP screens (wide
documents, report menus, dashboards), so a project picks a full admin theme. Two themes ship with an
integration app:

.. list-table::
   :header-rows: 1

   * - Theme
     - Install
     - ``INSTALLED_APPS``
   * - django-jazzy-tabler
     - ``pip install 'django-erp-framework[jazzy-tabler]'``
     - ``"erp_framework.admin.jazzy_tabler_integration"``, ``"jazzy_tabler"``
   * - django-jazzmin
     - ``pip install 'django-erp-framework[jazzmin]'``
     - ``"erp_framework.admin.jazzmin_integration"``, ``"jazzmin"``

List the integration app before ``erp_framework.admin`` and the theme app before ``django.contrib.admin``:

.. code-block:: python

    INSTALLED_APPS = [
        # ...
        "erp_framework",
        "erp_framework.admin.jazzy_tabler_integration",
        "erp_framework.admin",
        "erp_framework.reporting",
        "slick_reporting",
        "jazzy_tabler",
        "django.contrib.admin",
    ]

.. note::

    Note: install the theme through its extra and list both apps, not the integration app alone, because
    the integration templates load the theme's template tags. The system check ``erp_framework.E011``
    reports an integration app installed without its theme.

The in-app user guide (:doc:`in_app_docs`) uses the jazzy_tabler look when ``jazzy_tabler`` is installed,
and a plain theme-neutral layout otherwise.

django-jazzy-tabler as a dependency
-----------------------------------

Up to 1.8, django-jazzy-tabler is a hard dependency. In 1.9 it is still installed with the package and is
deprecated as a dependency; 1.10 drops it from the package requirements. A project on django-jazzy-tabler
installs ``django-erp-framework[jazzy-tabler]`` (or lists ``django-jazzy-tabler`` in its own requirements)
before upgrading to 1.10.

Jazzy Tabler settings
---------------------

`Jazzy Tabler <https://github.com/RamezIssac/django-jazzy-tabler>`_ is a responsive theme for the Django
admin interface, built on Tabler (Bootstrap 5) with light and dark mode. Its settings are documented on
the `django-jazzy-tabler package <https://pypi.org/project/django-jazzy-tabler/>`_ page. A glimpse:

.. code-block:: python

    JAZZY_SETTINGS = {
        "site_title": "ERP Framework",
        "site_header": "ERP Framework",
        "site_brand": "ERP Framework System",
        "welcome_sign": "Welcome",
        "navigation_expanded": False,
        "changeform_format": "single",
    }

    JAZZY_UI_TWEAKS = {
        "default_theme_mode": "light",  # "light", "dark" or "auto"
    }

Migrating from django-jazzmin: when ``JAZZY_SETTINGS`` is not defined, jazzy-tabler reads your existing
``JAZZMIN_SETTINGS`` as a fallback. ``JAZZY_UI_TWEAKS`` has no such fallback; its keys are new (e.g.
``default_theme_mode``, ``navbar_fixed``) and the old ``JAZZMIN_UI_TWEAKS`` keys do not apply.
