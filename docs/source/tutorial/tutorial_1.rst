.. _`tutorial_1`:

Sample ERP models and admin
===========================

Start from a Django project set up as in :doc:`/getting_started/index`. We build an app that manages a business:
it records its product sales and its expenses, and reports on its profitability.

First we need to create an app

.. code-block:: console

    $ django-admin startapp sample_erp

then add `sample_erp` to your ``INSTALLED_APPS``.

Models
------

To manage a business we would need to track the sales , the clients and the expenses. Here is a sample implementation

.. literalinclude:: ../../../tests/tutorial_tests/models.py
    :caption: sample_erp/models.py
    :language: python
    :lines: 2-

The Base Classes we inherit from are fairly straight forward, basically they encapsulate some typical needed fields and offer related method that serves the system integrity.

Example:

* On ``EntityModel`` those extra fields are `name`, `slug`, `notes`, creator user and creation date, and last modified user and last modified date.
* On ``TransactionModel`` and ``TransactionItemModel`` extra fields are `date`, `type` and `value` + the above
* On ``QuantitativeTransactionItemModel`` extra fields are `quantity`, `price` and `discount` + all the above. Saving it sets `value` to quantity times price, less the discount.

``doc_type_effects`` states how each transaction moves the entities it points to: a sale is a plus for the client.
Reports read these declarations; see :doc:`/topics/doc_types`.

You can read more in :ref:`base_classes`, but for now, that pretty much what we need to know.

Run ``python manage.py makemigrations sample_erp``, ``python manage.py migrate`` to update the database with your models

The Admin
----------

Django ERP framework makes use of the django admin to leverage the process of authentication, authorization and CRUD operation(s).
This is done by

1. Using a different admin site.
2. Using subclasses of ModelAdmin which offer more enhancements.

With this information in mind, let's add the below piece of code into `admin.py`

.. literalinclude:: ../../../tests/tutorial_tests/admin.py
    :caption: sample_erp/admin.py
    :language: python
    :lines: 2-

Like with models, here we inherit our admin models from ``EntityAdmin``, ``TransactionAdmin``and ``TransactionItemAdmin``
Also we register our model with their AdminModel with ``erp_admin_site`` which is an independent admin site than the default django one.

.. note::

    :ref:`entity_admin` and ``TransactionAdmin`` are just subclasses of `admin.ModelAdmin`. `TransactionItemAdmin` is a subclass of `admin.TabularInline`.
    You can customize it as you'd do normally with any ModelAdmin.
    You can add list_filter(s), select_related, adjust fields and fieldsets on the change_form, etc..

Read more about Admin options: :ref:`erp_admin`

Let's run and access our Dashboard, enter your username and password created with `createsuperuser`.
In the left hand menu you'd find a menu, which will contains links to Clients, Products, Expenses & Sales admin pages as you'd expect.


Go to the sales order page and add a couple of sale transaction entries. The client chosen on the sale is
copied to each of its lines, and each line's value is computed when it is saved.

Next Section we will create interesting reports about product sales, which product being bought by which clients and client total sales.
