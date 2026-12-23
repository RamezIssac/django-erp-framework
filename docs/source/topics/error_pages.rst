.. _error_pages:

Error pages, link preview and tab icon
======================================

``erp_framework.admin`` ships the error pages, the link preview tags and the address ``favicon.ico`` of the ERP
admin site. The three take the site's name from the ERP admin site (``ERP_FRAMEWORK_SETTINGS["site_name"]``,
see :ref:`settings`) and their pictures from the admin theme's settings.

Error pages
-----------

.. list-table::
   :header-rows: 1

   * - Template
     - Shown when
     - Heading
   * - ``403.html``
     - a view raises ``PermissionDenied``
     - Access denied
   * - ``403_csrf.html``
     - a form arrives without a valid CSRF token
     - Page expired
   * - ``404.html``
     - no page answers the address
     - Page not found
   * - ``500.html``
     - a view fails with an unhandled error
     - Server error

Each page shows the site's name, the code, the heading, one sentence and a link to the home page, in English
and Arabic (right to left in Arabic). The home page is the index of the ERP admin site
(``<admin_site_namespace>:index``), at whatever prefix the site is mounted; a project that does not mount the
site gets a link to ``/``.

The four templates include ``erp_framework/error_page.html`` with ``code``, ``heading`` and ``message``. It uses
no theme, no static file and no query, and reads the site through ``{% get_erp_admin_site %}`` of the
``erp_site`` tag library: Django renders ``500.html`` with no request and no context.

With ``DEBUG = True`` Django shows its own technical 404 and 500 pages; the two 403 pages show as in production.

Which page a project gets
~~~~~~~~~~~~~~~~~~~~~~~~~

Django takes the first template of that name: the folders of ``TEMPLATES["DIRS"]``, then the ``templates``
folder of each app in the order of ``INSTALLED_APPS``.

.. list-table::
   :header-rows: 1

   * - The project has
     - Page shown
   * - ``404.html`` in a folder of ``TEMPLATES["DIRS"]``
     - the project's
   * - ``404.html`` in an app listed before ``erp_framework.admin``
     - the project's
   * - ``404.html`` in an app listed after ``erp_framework.admin``
     - the framework's
   * - ``handler404`` in the root URLconf (``handler403``, ``handler500``, ``CSRF_FAILURE_VIEW`` for the others)
     - what that view renders
   * - none of these
     - the framework's (Django's plain page before this release)

The same holds for ``403.html``, ``403_csrf.html`` and ``500.html``.

.. note::

    Note: keep a project's error templates in a folder of ``TEMPLATES["DIRS"]`` or in an app listed before
    ``erp_framework.admin``, not in an app listed after it, because Django stops at the first ``404.html`` it finds.

Overriding
~~~~~~~~~~

* One page: add a template of its name (``404.html``) to the project, as in the table above.
* The look of the four pages: override ``erp_framework/error_page.html``.
* The texts: translate the headings and sentences in the project's own locale (``LOCALE_PATHS``).

Link preview
------------

A link shared in a chat application shows a preview built from the page's ``og:`` tags. The crawler has no
session and lands on the login page. The login page carries the tags, as does every page on
``erp_framework/base_site.html``:

.. list-table::
   :header-rows: 1

   * - Tag
     - Value
   * - ``og:type``
     - ``website``
   * - ``og:title``
     - the ERP admin site's ``site_title`` (``site_name``)
   * - ``og:url``
     - the absolute address of the ERP admin site's index
   * - ``og:image``
     - the absolute address of the project's logo; left out without one

The logo is the first of the theme settings ``login_logo``, ``site_logo`` and ``site_icon`` the project sets in
``JAZZY_SETTINGS`` (``JAZZMIN_SETTINGS`` when the project has no ``JAZZY_SETTINGS``), a path under the static files.
A theme's built-in default logo is not used.

To override, replace ``erp_framework/includes/link_preview.html`` in the project's templates. The login page
carries the tags through ``admin/login.html`` of the theme integration apps (see :ref:`theming`); without a
theme, Django's login page gets them from ``erp_framework/base_site.html``.

Tab icon
--------

The ERP admin site answers ``favicon.ico`` (URL name ``favicon``) with a redirect to the project's tab icon,
for anonymous visitors too. Browsers ask for it on pages that carry no icon link, such as the error pages and
the report print page.

The icon is the theme's ``site_icon``, else its ``site_logo``, read as for the link preview. With neither set,
the address answers as any unknown path of the admin site: the login page for a visitor, 404 for a signed-in user.

The address is ``/favicon.ico``, the one browsers ask for, only when the ERP admin site is mounted at the root.

.. note::

    Note: for a site mounted below a prefix, add ``path("favicon.ico", erp_admin_site.favicon_view)`` to the
    root URLconf, not only the site's own URLs, because browsers ask for ``/favicon.ico`` at the root.

To override, subclass the admin site (``admin_site_class``) and replace ``favicon_view``.
