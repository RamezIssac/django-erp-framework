.. _version_footer:

Version footer
--------------

With ``erp_framework.admin.jazzy_tabler_integration`` installed, the admin
footer shows the project version, the version of every registered component
and a "What's new" link, next to the jazzy_tabler copyright line::

    Version 2.1.0 · ERP Framework 1.9.0 · Inventory 3.1.0 · What's new

The footer fills django-jazzy-tabler's ``footer`` block from
``erp_framework/base_site.html``. Admin pages reach it when the integration
app comes before ``erp_framework.admin`` and both come before
``jazzy_tabler``, as in :doc:`the install instructions </getting_started/index>`.
Override ``erp_framework/includes/version_footer.html`` to change its markup.

Project version
===============

The first value found wins:

1. the ``ERP_PROJECT_VERSION`` setting;
2. the content of a ``VERSION`` file in ``BASE_DIR``;
3. ``git describe --tags --always`` run in ``BASE_DIR``.

The file and git lookups run once per process. With none of them, the footer
leaves the project version out.

Component versions
==================

A package (an ERP implementation, a module) registers its version from its
``AppConfig.ready()``::

    from django.apps import AppConfig


    class InventoryConfig(AppConfig):
        name = "inventory"

        def ready(self):
            from erp_framework import versions

            from . import __version__

            versions.register("Inventory", __version__)

Components show in registration order. erp_framework registers itself as
"ERP Framework". Registering a name again replaces its version.

What's new link
===============

With ``erp_framework.docs`` installed, the footer links to the guide's What's
new page (new tab) when a docs source has a ``whats-new/`` directory and the
user passes ``ERP_DOCS_ACCESS_FUNCTION``. Release notes are Markdown pages,
one per version (see :doc:`in_app_docs`).
