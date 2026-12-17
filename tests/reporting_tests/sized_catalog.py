"""A catalog sized like a services ERP's: 35 reports whose codes repeat their namespace, 11 kinds of record."""

# code|question|shape|params|order_by keys|balance|own default dates
REPORTS = """
client.client-net-sales|Net sales per client, inside the date window?|by client|client_id|net_sales balance|balance|
client.client-detailed-statement|Which sales documents went out to a client?|list|client_id|||
client.client-product-movement|How do a client's sales split by type?|by type|client_id|total_value balance|balance|
client.client-overview|Each client's monthly sales, of goods and of services?|by client monthly|client_id|||
client.client-service-sales|Which services did a client buy from us?|by service|service_id client_id|net_sales_value||
client.client-service-sales-monthly|Which services did a client buy each month?|by service monthly|service_id client_id|net_sales_value||
client.client-total-balance|Which clients owe us the most, after payments?|by client|client_id|opening invoiced credited paid balance_due|balance|1900-01-01 to today
client.client-account-statement|What makes up one client's balance?|list|client_id|||
client.client-payments-by-client|Which clients paid us most in a period?|by client|client_id treasury_id|paid||
client.client-payments-by-treasury|Which treasuries took in the client payments?|by treasury|client_id treasury_id|paid||
client.client-payments-monthly|How much did clients pay us each month?|monthly|client_id treasury_id|paid||
treasury.treasury-total-balance|How much money does each treasury hold?|by treasury|treasury_id|balance|balance|
treasury.treasury-detailed-statement|Which money movements passed through a treasury?|list|treasury_id|||
treasury.treasury-overview|How much money moved each month, by kind?|by type monthly|treasury_id|||
treasury.treasury-balance-series|How did each treasury's cash flow move monthly?|by treasury monthly|treasury_id|||
treasury.treasury-balance-daily|What was each treasury's balance each day?|by treasury daily|treasury_id||balance|2026-12-01 to today
expense.expense-total|What was spent, in total and per expense?|by expense|treasury_id expense_id liability_id|total_value||
expense.expense-treasury|How much did each treasury spend per expense?|by expense x treasury|treasury_id expense_id liability_id|total_value||
expense.expense-detailed-statement|Which expenses were paid, out of which treasury?|list|treasury_id expense_id liability_id|||
expense.expense-monthly-comparison|How much did each treasury spend monthly?|by treasury monthly|treasury_id expense_id liability_id|||
expense.expense-daily|How did spending move day by day?|by expense daily|treasury_id expense_id liability_id|||2026-12-01 to today
expense.expense-monthly|How much went on each expense per month?|by expense monthly|treasury_id expense_id liability_id|||
expense.income-expenses-profit-monthly|What were income, expenses and profit each month?|monthly||net_sales other_income expenses profit||
liability.liability-total|How much cash is each custodian holding?|by liability|treasury_id liability_id|balance total_value|balance|
liability.liability-detailed-statement|Which cash handovers to custodians took place?|list|treasury_id liability_id|||
liability.liability-expense-matrix|What did each custodian spend per expense?|by liability x expense|treasury_id expense_id liability_id|total_value||
service.service-sales-summary|Which services sell most in a period?|by service|service_id|net_sales_value||
service.service-sales-by-client|Who are the period's top clients by sales?|by client|service_id|net_sales_value||
service.service-sales-monthly|How did each service sell each month?|by service monthly|service_id|||
service.service-detailed-statement|Which service invoice lines were issued?|list|service_id|||
servicecategory.servicecategory-sales-summary|Which service categories sell most in a period?|by category|service_id servicecategory_id|net_sales_value||
servicecategory.servicecategory-service-sales|Inside a category, which services lead period sales?|by service|service_id servicecategory_id|net_sales_value||
servicecategory.servicecategory-sales-monthly|What did a category's services sell each month?|by service monthly|service_id servicecategory_id|||
servicecategory.servicecategory-detailed-statement|Which service lines belong to a category?|list|service_id servicecategory_id|||
servicecategory.servicecategory-sales-trend|How did each service category sell each month?|by category monthly|service_id servicecategory_id|net_sales_value||
"""

# report_model|fields (# number, @ date, name>related kind)|description
KINDS = """
cash.expense|id# slug name notes|What money is spent on: rent, salaries, utilities and the like. Each payment for it is an expense movement. The expense reports add those up per expense, in total and by month.
cash.expensemovement|id# slug date@ notes value# treasury>cash.treasury tax_rate# expense>cash.expense liability>cash.liability|One payment for an expense, taken out of a treasury. A custodian who paid it in cash can be named on it. It carries a tax rate.
cash.liability|id# slug name notes|A custodian: someone trusted with company cash to spend on its behalf, such as a petty cash keeper, a driver or a site agent. It is not a loan. Handing cash over and getting it back are liability movements.
cash.treasury|id# slug name notes bank|Where the company keeps money: a cash box or an account at a bank. Payments, receipts, expenses and income all pass through a treasury. Its balance is what it holds by now. A bank account names its bank.
payment.clientpayment|id# slug date@ notes value# treasury>cash.treasury client>sales.client|A client paying into one of the treasuries. The client balance report subtracts it from what the client owes. Staff enter refunds by hand in the admin.
service.service|id# slug name notes category>service.servicecategory billing_unit price#|Work the company bills for, with no stock behind it. It sits in one service category and carries a list price per billing unit (an hour, a day). Service invoice lines refer to it.
service.servicecategory|id# slug name notes parent>service.servicecategory|A family of services: consulting, hosting, support. Categories can nest under a parent category. The service sales reports add up per category.
service.servicecreditnote|id# slug date@ notes value# client>sales.client ref_number discount# addition# tax_rate# invoice>service.serviceinvoice|Services credited back to a client, with or without a link to the invoice it corrects. No stock moves, and the client owes less. It has service lines, as an invoice has. The value is the line total, minus the discount on the header, plus the addition on the header (delivery, for one), plus tax on the result.
service.serviceinvoice|id# slug date@ notes value# client>sales.client ref_number discount# addition# tax_rate# due_date@ period_start@ period_end@|Services billed to a client. A line holds a service, hours or units, and a price. No stock moves, and the client owes more. The value is the line total, minus the discount on the header, plus the addition on the header (delivery, for one), plus tax on the result.
sales.client|id# slug name notes responsible_person credit_limit#|Whoever buys from the company. Sales, returns, service invoices and payments all name a client. The client balance report shows what is still owed. A credit limit and a contact person are optional. Each client has a code.
sales.salesreturn|id# slug date@ notes value# client>sales.client ref_number discount# addition# tax_rate#|Products that came back from a client, listed line by line as on a sale. Stock goes up, and the client owes less. The value is the line total, minus the discount on the header, plus the addition on the header (delivery, for one), plus tax on the result. A service credit note counts as a return: sums over returns include it.
"""


def reports() -> list:
    """The ``REPORTS`` rows as ``list_reports`` entries with the catalog's fields."""
    entries = []
    for row in REPORTS.strip().splitlines():
        code, question, shape, params, keys, balance, dates = row.split("|")
        entries.append(
            {
                "report": code,
                "description": f"{question} Counts every document dated in the window, net of what was credited back. A row with no movement in the window is left out of the result.",
                "question": question,
                "shape": shape,
                "params": dict.fromkeys(params.split()),
                "order_by": {key: key.replace("_", " ").title() for key in keys.split()},
                "balance": bool(balance),
                "dates": dates or "2026-01-01 to today",
            }
        )
    return entries


def kinds() -> list:
    """The ``KINDS`` rows as ``list_dynamic_report_models`` entries."""
    entries = []
    for row in KINDS.strip().splitlines():
        identifier, fields, description = row.split("|")
        entries.append(
            {
                "identifier": identifier,
                "verbose_name": identifier.rpartition(".")[2],
                "description": description,
                "fields": [
                    {
                        "name": name.rstrip("#@"),
                        "type": "BigAutoField" if name == "id#" else "Field",
                        "is_numeric": name.endswith("#"),
                        "is_date": name.endswith("@"),
                        "is_relation": bool(related),
                        **({"related_model": related} if related else {}),
                    }
                    for name, _, related in (field.partition(">") for field in fields.split())
                ],
            }
        )
    return entries
