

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

        from erp_framework.doc_types import MINUS, PLUS


        class Movement(TransactionModel):
            customer = models.ForeignKey(Customer, null=True, on_delete=models.PROTECT)
            doc_type_effects = {"customer": None}


        class Sale(Movement):
            doc_type_effects = {"customer": PLUS}


        class SaleReturn(Movement):
            doc_type_effects = {"customer": MINUS}


        class ServiceInvoice(Sale):  # inherits {"customer": PLUS}
            pass


        class CashIn(TreasuryMovement):
            doc_type_effects = {"treasury": PLUS}


        class CustomerPayment(CashIn):  # {"treasury": PLUS, "customer": MINUS}
            customer = models.ForeignKey(Customer, on_delete=models.PROTECT)
            doc_type_effects = {"customer": MINUS}

``for_entity(entity, field_name=None)`` returns ``DocTypes(plus, minus)``: the ``get_doc_type()``
values of every installed transaction class that moves ``entity`` through ``field_name`` (default:
the entity's model name). Call it after the models are loaded, for example in a reports module
imported from ``AppConfig.ready()``.

.. code-block:: python

        from erp_framework.doc_types import for_entity

        plus, minus = for_entity(Customer)
        # plus == ["sale", "serviceinvoice"], minus == ["customerpayment", "salereturn"]

``get_effects(model)`` returns the merged declaration of one class.

System checks:

- ``erp_framework.W001``: a transaction class has a foreign key to an entity and no
  ``doc_type_effects`` entry for it. Declare ``PLUS``, ``MINUS`` or ``None``.
- ``erp_framework.E004``: ``doc_type_effects`` is not a dict, or names a field that is not a foreign key.
- ``erp_framework.E005``: an effect is not ``PLUS``, ``MINUS`` or ``None``.
- ``erp_framework.E006``: one document type is ``PLUS`` for an entity in one class and ``MINUS`` in another.
- ``erp_framework.E007``: an ``extra_columns`` name is not numeric on a source that has it, or is a
  field of no source.


Movements views
---------------

A report reads one ``report_model``, and doc type lists filter that one table: a customer payment
stored in the treasury tables is out of their reach. A movements view is a database view that unions every
transaction table with a foreign key to the entity, plus an unmanaged model to query it.

.. code-block:: python

        # models.py of the app that owns the movements model
        from erp_framework.movements import entity_movements

        CustomerMovements = entity_movements(Customer)  # rows grouped by the "customer" foreign key

Run ``makemigrations``: it records an unmanaged ``CreateModel`` and no SQL. The view is named
``erp_movements_<app>_<entity>`` and has the columns ``id`` (text, ``<app>.<model>-<pk>``), ``date``,
``slug``, ``type``, ``value``, ``<field>_id``, ``content_type_id`` and ``object_id`` of the source row.

Other numeric columns are declared with ``extra_columns``:

.. code-block:: python

        CustomerMovements = entity_movements(Customer, extra_columns=["discount", "quantity"])

Each name becomes a ``DecimalField(max_digits=19, decimal_places=2)`` of the model, as ``value``. A
source supplies the column from its own field (MTI parents joined), cast to that type, or a typed
``0`` when it has no such field. Reports aggregate it like ``value``, for example
``ComputationField.create(Sum, "discount")``.

A report targets the movements model like any model, with the doc types of the entity:

.. code-block:: python

        class CustomerBalance(ReportView):
            base_model = Customer
            report_model = CustomerMovements
            group_by = "customer"
            date_field = "date"
            doc_type_field_name = "type"
            doc_type_plus_list, doc_type_minus_list = for_entity(Customer)
            columns = ["name", "__debit__", "__credit__"]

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

Note: declare the effect on the new transaction class and not in the report lists, because
``for_entity()`` derives every report's lists from that one declaration.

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
  named by ``extra_columns`` come from the view too.
- The parameters are written into the view as literals: a setting read in ``movement_view_sql``
  keeps its value until the next ``migrate``.
- A view that reads a table not migrated yet is left out and reported like a missing table.
- ``makemigrations`` records an unmanaged ``CreateModel``, and the view is never stored: it reads
  its table live.

Note: run ``migrate`` after changing a setting that ``movement_view_sql`` reads, not only a restart,
because the view holds the value written at the last ``migrate``.

Movements views support PostgreSQL and SQLite.

