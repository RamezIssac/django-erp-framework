# The models of tutorial part 1 (docs/source/tutorial/tutorial_1.rst includes this file).
from django.db import models
from django.utils.translation import gettext_lazy as _

from erp_framework.base.models import (
    EntityModel,
    QuantitativeTransactionItemModel,
    TransactionItemModel,
    TransactionModel,
)
from erp_framework.doc_types import MINUS, PLUS


class Product(EntityModel):
    class Meta:
        verbose_name = _("Product")
        verbose_name_plural = _("Products")


class Client(EntityModel):
    class Meta:
        verbose_name = _("Client")
        verbose_name_plural = _("Clients")


class Expense(EntityModel):
    class Meta:
        verbose_name = _("Expense")
        verbose_name_plural = _("Expenses")


class ExpenseTransaction(TransactionItemModel):
    expense = models.ForeignKey(Expense, on_delete=models.CASCADE)
    doc_type_effects = {"expense": PLUS}  # money spent on this expense

    class Meta:
        verbose_name = _("Expense Transaction")
        verbose_name_plural = _("Expense Transactions")


class SalesTransaction(TransactionModel):
    client = models.ForeignKey(Client, on_delete=models.CASCADE)
    doc_type_effects = {"client": PLUS}  # a sale raises what the client owes

    class Meta:
        verbose_name = _("Sale")
        verbose_name_plural = _("Sales")


class SalesLineTransaction(QuantitativeTransactionItemModel):
    sales_transaction = models.ForeignKey(SalesTransaction, on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    client = models.ForeignKey(Client, on_delete=models.CASCADE)
    doc_type_effects = {"product": MINUS, "client": PLUS}  # goods leave, the client owes

    class Meta:
        verbose_name = _("Sale Transaction Line")
        verbose_name_plural = _("Sale Transaction Lines")
