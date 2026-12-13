# The admin of tutorial part 1 (docs/source/tutorial/tutorial_1.rst includes this file).
from erp_framework.admin.admin import (
    EntityAdmin,
    TransactionAdmin,
    TransactionItemAdmin,
)
from erp_framework.sites import erp_admin_site

from .models import Client, Expense, Product, SalesLineTransaction, SalesTransaction


class ExpenseAdmin(EntityAdmin):
    pass


class ProductAdmin(EntityAdmin):
    pass


class ClientAdmin(EntityAdmin):
    pass


class SalesLineAdmin(TransactionItemAdmin):
    model = SalesLineTransaction
    fields = ("product", "price", "quantity", "value")
    readonly_fields = ("value",)  # computed on save: quantity * price, less the discount


class SalesOrderAdmin(TransactionAdmin):
    inlines = [SalesLineAdmin]
    fields = ["slug", "date", "client"]


erp_admin_site.register(Client, ClientAdmin)
erp_admin_site.register(Product, ProductAdmin)
erp_admin_site.register(Expense, ExpenseAdmin)
erp_admin_site.register(SalesTransaction, SalesOrderAdmin)
