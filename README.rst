.. image:: https://img.shields.io/pypi/v/django-erp-framework.svg
    :target: https://pypi.org/project/django-erp-framework

.. image:: https://img.shields.io/pypi/pyversions/django-erp-framework.svg
    :target: https://pypi.org/project/django-erp-framework

.. image:: https://img.shields.io/readthedocs/django-erp-framework
    :target: https://django-erp-framework.readthedocs.io/

.. image:: https://img.shields.io/codecov/c/github/RamezIssac/django-erp-framework
    :target: https://codecov.io/gh/RamezIssac/django-erp-framework





Django ERP Framework
====================

A light-weight, effective, Django based framework to create various business applications, resource planing and management systems.

Offers a ready made platform where you can start to create data entry pages and attach various reports to them.

Features
--------

* A Reporting Engine that can generate grouped reports and/or time series and/or crosstab from any model in your apps.
* Charting capabilities to represent the data in the reports.
* Widget system to create dashboards and display bits of the reports results and/or its charts on any page you want.
* Customizable and easily extensible.
* Theme-agnostic: integrations for the django-jazzy-tabler and django-jazzmin admin themes, installed as extras.
* Python 3.10+, Django 5.2 / 6.1



Installation
------------

.. code-block:: console

    $ pip install 'django-erp-framework[jazzy-tabler]'
        OR
    $ pip install -e git+https://github.com/RamezIssac/django-erp-framework.git#egg=django-erp-framework@develop


Check out the `getting started <https://django-erp-framework.readthedocs.io/en/latest/getting_started/index.html>`_  on Read The Docs.


Demo
----

You can checkout a demo application `here <https://demo.django-erp.com>`_.

Code is available on `Github <https://github.com/RamezIssac/my-shop>`_.

.. image:: https://github.com/RamezIssac/django-erp-framework/blob/develop/docs/source/_static/widgets.png?raw=true
    :alt: Homepage
    :align: center


Documentation
-------------

Available on `Read The Docs <https://django-erp-framework.readthedocs.io/en/latest/>`_

Please Proceed to the tutorial `Create a sales application Part 1 <https://django-erp-framework.readthedocs.io/en/latest/getting_started/index.html>`_


Reporting Engine
----------------

The reporting engine of this framework is released as a separate package `django-slick-reporting <https://pypi.org/project/django-slick-reporting/>`_.


Testing and contribution
------------------------

To run the test suite, first, create and activate a virtual environment. Then
clone the repo, install the test requirements and run the tests::

    # 1. Clone and install requirements
    $ git clone git+git@github.com:RamezIssac/django-erp-framework.git
    $ cd tests
    $ pip install -e ..
    $ pip install -r requirements.txt

    # 2. Optional: run on PostgreSQL (default: SQLite), connection from libpq's PG* variables
    $ export DB_BACKEND=postgresql
    $ export PGHOST=localhost PGUSER=<database user> PGPASSWORD=<database password>

    # 3. Run the tests
    $ ./runtests.py
    # And for Coverage report
    $ coverage run --include=../* runtests.py [-k]
    $ coverage html


Open a pull request as a draft and mark it ready for review when it is finished: the checks start then.


Mutation testing
~~~~~~~~~~~~~~~~

Each ready pull request runs mutation testing on the Python lines it changes and measures their coverage
(``scripts/mutate_changed.py``, ``Mutation`` workflow). It posts the mutant counts, the changed-lines
coverage, up to 40 surviving mutants and the changed lines no test runs to the job summary and a PR
comment. It is a report: survivors and uncovered lines do not fail the PR. To run the same check
locally from the repo root::

    $ pip install "mutmut[patch]==2.5.1"
    $ python scripts/mutate_changed.py origin/develop   # BASE: the branch the PR targets
    $ mutmut results      # ids of the surviving mutants
    $ mutmut show <id>    # the diff of one mutant

The report prints at the end and stays in ``comment.md``.

Kill a survivor with a test that asserts the mutated value. When the mutant cannot change behaviour
(an equivalent mutant), mark the line with ``# pragma: no mutate`` and a short reason::

    closest = get_close_matches(word, choices, n=1)  # pragma: no mutate: only closest[0] is read

For more information on contributing, we honor `Django's guidelines <https://docs.djangoproject.com/en/dev/internals/contributing/writing-code/unit-tests/>`_.

License
-------

django-erp-framework is licensed under the GNU Affero General Public License, version 3 or later
(AGPL-3.0-or-later). The full text is in `LICENSE <LICENSE>`_.

Its reporting core, `django-slick-reporting <https://github.com/RamezIssac/django-slick-reporting>`_,
is licensed under the BSD 3-Clause License.
