

Document types
===============

What are document types ?
-------------------------

To answer this question we would need to go over a little of accounting and explore the idea of double entry bookkeeping.
Double entry bookkeeping is a system of accounting in which every transaction has a corresponding opposite transaction.
For example, if you buy a car for $10,000, you would record a $10,000 debit to the asset account for your car and a $10,000 credit to the cash account.
Document types are the way to define the type of transaction that is being recorded.

This allows the reporting engine to know how to handle transactions / entries and how to compute it.

Example:

        - A sale is a transaction that will increase the revenue account and decrease the inventory account.
        - A purchase is a transaction that will increase the inventory account and decrease the cash account.
        - A payment is a transaction that will decrease the cash account and decrease the accounts payable account.

The reporting engine will use the document type to know how to compute the transaction.
ie: shall it a plus or a minus, or in accounting terms shall it be a debit or a credit.

The ``ReportView`` have attributes that lets you control the document types .

You can see it in action in the demo application.
In order to compute profitability , the system needed to distinguish between the expenses and the sales
Code on github : https://github.com/RamezIssac/my-shop/blob/main/general_reports/reports.py


.. code-block:: python


        class MyReportView(ReportView):

            doc_type_field_name = "doc_type"
            doc_type_plus_list = ['sales', 'other-revenue']
            doc_type_minus_list = ['expense', 'purchase', 'other-expense']


Here the report will look at the report_model and check the doc_type_field_name (doc_type in the example above)
All the transactions that have a doc_type in the doc_type_plus_list will be added to the plus side of the report calculation
All the transactions that have a doc_type in the doc_type_minus_list will be added to the minus side of the report calculation

This way the report will be able to compute the profit and loss of the company (or any other report that you want to create)


Declaring document type effects
-------------------------------

A transaction class declares how it moves each entity it points to, keyed by the name of the
foreign key. Subclasses inherit the declaration: they can add an entry, override one, or set it to
``None`` (no effect).

.. code-block:: python

        # sales/models.py
        from erp_framework.base.models import EntityModel, TransactionItemModel, TransactionModel
        from erp_framework.doc_types import MINUS, PLUS


        class Customer(EntityModel):
            pass


        class Item(EntityModel):
            pass


        class Treasury(EntityModel):
            pass


        class Sale(TransactionModel):
            customer = models.ForeignKey(Customer, on_delete=models.PROTECT)
            total_quantity = models.DecimalField(max_digits=19, decimal_places=2, default=0)
            discount = models.DecimalField(max_digits=19, decimal_places=2, default=0)
            doc_type_effects = {"customer": PLUS}  # a sale raises what the customer owes


        class SaleItem(TransactionItemModel):  # quantity, price, discount and value per item
            sale = models.ForeignKey(Sale, related_name="items", on_delete=models.CASCADE)
            item = models.ForeignKey(Item, on_delete=models.PROTECT)


        class CashSale(Sale):  # inherits {"customer": PLUS}
            pass


        class CustomerPayment(TransactionModel):
            customer = models.ForeignKey(Customer, on_delete=models.PROTECT)
            treasury = models.ForeignKey(Treasury, on_delete=models.PROTECT)
            # the customer owes less, the treasury holds more
            doc_type_effects = {"customer": MINUS, "treasury": PLUS}

``for_entity(entity, field_name=None)`` returns ``DocTypes(plus, minus)``: the ``get_doc_type()``
values of every installed transaction class that moves ``entity`` through ``field_name`` (default:
the entity's model name). A report on a movements model calls it at each request (see
`Movements views`_). A report on one transaction table sets its lists itself, with
``doc_type_field_name = "type"``, from a reports module imported after the models are loaded.

.. code-block:: python

        from erp_framework.doc_types import for_entity

        plus, minus = for_entity(Customer)
        # plus == ["cashsale", "sale"], minus == ["customerpayment"]
        plus, minus = for_entity(Treasury)
        # plus == ["customerpayment"], minus == []

``get_effects(model)`` returns the merged declaration of one class.

System checks:

- ``erp_framework.W001``: a transaction class has a foreign key to an entity and no
  ``doc_type_effects`` entry for it. Declare ``PLUS``, ``MINUS`` or ``None``.
- ``erp_framework.E004``: ``doc_type_effects`` is not a dict, or names a field that is not a foreign key.
- ``erp_framework.E005``: an effect is not ``PLUS``, ``MINUS`` or ``None``.
- ``erp_framework.E006``: one document type is ``PLUS`` for an entity in one class and ``MINUS`` in another.
- ``erp_framework.E007``: a movements column is not numeric on a source that has it, or is a field
  of no source.
- ``erp_framework.E008``: a movements column has different types on two sources (internal type and
  decimal places).
- ``erp_framework.E009``: a ``columns`` mapping names a model that is not a source.
- ``erp_framework.E010``: a declared source has no foreign key to the entity, or two declared
  sources share rows (one inherits from the other).


Movements views
---------------

A report reads one ``report_model``, and doc type lists filter that one table: the customer
payments stored next to the sales are out of their reach. A movements view is a database view that
unions every transaction table with a foreign key to the entity, plus an unmanaged model to query
it.

.. code-block:: python

        entity_movements(Entity, name=None, include_numeric=False, columns=None, exclude=None, sources=None)

- ``name``: the model name, ``<Entity>Movements`` by default. The view belongs to the app that calls
  ``entity_movements()`` and is named ``erp_movements_<app>_<name>``. With the default name the model reads
  "<entity> movements" in the active language (``entity_movements(Customer)``: "Customer movements").
- ``sources``: the transaction models to read, one SELECT per model's table. The default is every
  transaction table holding the entity foreign key. A source reaches fields of its MTI parents; list
  a child model to reach the child's own fields.
- ``columns``: fields added by name, as a list (``["discount"]``) or as a dict mapping a column to
  per-source field names. A source is named by its class name or label; a source missing from a
  mapping supplies the field of the column's own name.
- ``include_numeric=True``: every integer, decimal and float field of the sources (primary keys and
  base columns aside), minus the names in ``exclude``.

Every view has the columns ``id`` (text, ``<app>.<model>-<pk>``), ``date``, ``slug``, ``type``,
``value``, ``<entity>_id``, ``content_type_id`` and ``object_id`` of the source row, then the
declared columns. A column takes the type of its first numeric source field and is nullable; a
source without the field gives a typed ``NULL``.

.. code-block:: python

        # sales/models.py, after the transaction classes
        from erp_framework.movements import entity_movements

        # erp_movements_sales_customermovements: Sale (and CashSale) rows plus CustomerPayment rows
        CustomerMovements = entity_movements(Customer, columns=["discount"])  # NULL on payments

        # erp_movements_sales_treasurymovements: the CustomerPayment rows
        TreasuryMovements = entity_movements(Treasury)

Run ``makemigrations``: it records an unmanaged ``CreateModel`` in the app and no SQL.

A project whose movements models date from before the views were named per app (views
``erp_movements_<entity app>_<entity>``, arguments ``field_name`` and ``extra_columns``) runs
``makemigrations`` once. It writes one ``AlterModelTable`` per movements model, which changes no
table, and ``migrate`` rebuilds the views under the new names. ``extra_columns=["discount"]`` becomes
``columns=["discount"]``; a source without the field then gives ``NULL`` where it gave ``0``.

A project app defines its own movements model next to the library ones. Here a ``custom`` app adds
subscription invoices and a view over sales, subscriptions and payments:

.. code-block:: python

        # custom/models.py
        from erp_framework.base.models import TransactionModel
        from erp_framework.doc_types import PLUS
        from erp_framework.movements import entity_movements
        from sales.models import Customer, CustomerPayment, Sale


        class SubscriptionInvoice(TransactionModel):
            customer = models.ForeignKey(Customer, on_delete=models.PROTECT)
            quantity = models.DecimalField(max_digits=19, decimal_places=2, default=1)  # months billed
            discount = models.DecimalField(max_digits=19, decimal_places=2, default=0)
            doc_type_effects = {"customer": PLUS}


        CustomCustomerMovements = entity_movements(
            Customer,
            name="CustomCustomerMovements",  # view erp_movements_custom_customcustomermovements
            sources=[Sale, SubscriptionInvoice, CustomerPayment],  # these three tables only
            # one "quantity" column from differently named fields, of the same type on each source
            columns={"quantity": {"Sale": "total_quantity", "SubscriptionInvoice": "quantity"}},
            include_numeric=True,  # adds "discount" from Sale and SubscriptionInvoice
            exclude=["total_quantity"],  # already mapped into "quantity"
        )

``CustomCustomerMovements`` has the columns ``quantity`` and ``discount``; the payment rows have
``NULL`` in both.

A report targets a movements model like any model. A report on any movements model of ``Customer``
gets ``base_model = Customer``, unless it sets another entity, and shows in the Customer reports
next to the others:

.. code-block:: python

        # sales/reports.py
        from erp_framework.reporting.registry import register_report_view
        from erp_framework.reporting.views import ReportView


        @register_report_view
        class CustomerBalance(ReportView):
            report_title = "Customer balance"
            report_model = CustomerMovements  # sales and payments in one queryset
            group_by = "customer"
            date_field = "date"
            columns = ["name", "__debit__", "__credit__"]  # sales plus, payments minus


        # custom/reports.py
        from django.db.models import Sum
        from slick_reporting.fields import ComputationField


        @register_report_view
        class CustomerVolume(ReportView):
            report_title = "Customer volume"
            report_model = CustomCustomerMovements  # listed under Customer, next to CustomerBalance
            group_by = "customer"
            date_field = "date"
            with_type = False  # plain sums, not signed by the document types
            columns = [
                "name",
                ComputationField.create(Sum, "quantity", name="quantity_sum"),  # items sold + months billed
                ComputationField.create(Sum, "discount", name="discount_sum"),
            ]

A report on a movements model that sets neither ``doc_type_plus_list`` nor ``doc_type_minus_list``
takes them from ``for_entity()`` of the view's entity at each request, and filters the view's
``type`` column:

- The lists apply to every computation column, and rows of a type declared ``None`` are left out.
- ``__debit__`` sums the plus types and ``__credit__`` the minus types.
- Other columns (a ``Sum``, a ``Count``, ``__balance__``) compute the plus side minus the minus side
  from the django-slick-reporting release after 1.5.1. On 1.5.1 they give the plus side, or the
  negated minus side when the plus side is 0.
- A side with no type adds 0. A treasury with no minus document has a credit of 0.
- An entity with no declared effect gets no filter: its columns are plain sums.
- Lists set on the report replace the derived ones and filter the same ``type`` column.

Note: set ``with_type = False`` on a report of counts or volumes and leave it on for balances,
because the lists filter every computation column by document type.

The SQL is generated from the models and rebuilt by ``migrate``:

- ``pre_migrate`` drops every ``erp_movements_*`` view, then the views of the view-backed sources.
  Migrations then alter the source tables on Postgres and SQLite with movements views present.
- ``post_migrate`` creates the view-backed sources, then the movements views, from the current
  models. A source whose table, view or column is not migrated yet (a partial ``migrate <app>``) is
  left out and reported; the next full ``migrate`` adds it.
- ``manage.py rebuild_movement_views`` drops and recreates them; ``--sql`` prints the statements.

A new transaction class needs no report change. A subclass of a declared class inherits its
effect. A new table with a foreign key to the entity joins the movements view at the ``migrate`` that
creates it, and joins the report lists with one ``doc_type_effects`` line.

Note: declare the effect on the new transaction class and not in the report lists, because a report
on a movements model derives its lists from that one declaration.

View-backed sources
-------------------

A project whose records live in a table that is not a transaction (journal lines, imported
statements) can still move an entity. It declares an unmanaged ``TransactionModel`` over a view of
its own, with the entity foreign keys and ``doc_type_effects`` of any transaction class, and a
classmethod ``movement_view_sql(connection)`` that returns the view's SELECT as ``(sql, params)``.
The framework creates that view before the movements views at every ``migrate``, and the model is
then a source like any table: ``for_entity()`` lists its type and the movements view of each entity
it points to reads it.

.. code-block:: python

        # cash/models.py
        from django.db.models import CharField, F, Value
        from django.db.models.functions import Cast
        from erp_framework.base.models import TransactionModel
        from erp_framework.doc_types import MINUS


        class TillCount(models.Model):  # a plain table, filled by the till sheet
            treasury = models.ForeignKey(Treasury, on_delete=models.CASCADE)
            date = models.DateTimeField()
            shortfall = models.DecimalField(max_digits=19, decimal_places=2, default=0)


        class TillShortfall(TransactionModel):
            treasury = models.ForeignKey(Treasury, on_delete=models.DO_NOTHING, db_constraint=False)
            doc_type_effects = {"treasury": MINUS}  # a credit in the treasury balance

            class Meta:
                managed = False
                db_table = "cash_tillshortfall"  # the view

            @classmethod
            def movement_view_sql(cls, connection):
                rows = TillCount.objects.filter(shortfall__gt=0).values(
                    "id",
                    "date",
                    "treasury_id",
                    slug=Cast("id", CharField(max_length=50)),
                    type=Value(cls.get_doc_type()),
                    value=F("shortfall"),
                )
                return rows.query.get_compiler(connection=connection).as_sql()

- The view gives the columns the movements views read: the primary key, ``date``, ``slug``,
  ``type``, ``value`` and the entity foreign keys, each typed like the model field. Extra columns
  named by ``columns`` or ``include_numeric`` come from the view too.
- The parameters are written into the view as literals: a setting read in ``movement_view_sql``
  keeps its value until the next ``migrate``.
- A view that reads a table not migrated yet is left out and reported like a missing table.
- ``makemigrations`` records an unmanaged ``CreateModel``, and the view is never stored: it reads
  its table live.

Note: run ``migrate`` after changing a setting that ``movement_view_sql`` reads, not only a restart,
because the view holds the value written at the last ``migrate``.

Movements views support PostgreSQL and SQLite.

