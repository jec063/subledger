"""Execute from the sites directory of a dedicated, empty bench only."""

import os
from datetime import date, timedelta
from pathlib import Path

import frappe
from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry
from erpnext.accounts.doctype.purchase_invoice.purchase_invoice import make_debit_note
from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_invoice
from frappe.core.doctype.user.user import generate_keys
from frappe.desk.page.setup_wizard.setup_wizard import setup_complete
from frappe.permissions import add_permission
from scenario import COMPANY, TYPES, USER, purchases


def create(kind, **kw):
    return frappe.get_doc(dict(doctype=kind, **kw)).insert()


def setup():
    if not frappe.is_setup_complete():
        result = setup_complete(
            {
                "language": "English",
                "country": "Australia",
                "timezone": "Australia/Sydney",
                "company_name": COMPANY,
                "company_abbr": "HA",
                "currency": "AUD",
                "fy_start_date": "2026-07-01",
                "fy_end_date": "2027-06-30",
                "chart_of_accounts": "Standard",
                "domain": "Services",
                "bank_account": "Training Bank",
                "enable_telemetry": 0,
            }
        )
        if result.get("status") != "ok":
            raise RuntimeError(result)
    if frappe.get_all("Company", pluck="name") != [COMPANY] or frappe.db.count(
        "Purchase Invoice"
    ):
        raise RuntimeError("Requires clean lab")
    for typ in ["Supplier Group", "Item Group", "Cost Center", "Account"]:
        print(typ, frappe.get_all(typ, pluck="name")[:12])
    print("defaults", frappe.get_doc("Company", COMPANY).default_bank_account)


def populate():
    company = frappe.get_doc("Company", COMPANY)
    expense = create(
        "Account",
        account_name="Software subscriptions",
        company=COMPANY,
        parent_account=frappe.db.get_value(
            "Account", {"account_name": "Indirect Expenses", "company": COMPANY}
        ),
        root_type="Expense",
    ).name
    tax = create(
        "Account",
        account_name="Input GST",
        company=COMPANY,
        parent_account=frappe.db.get_value(
            "Account", {"account_name": "Current Assets", "company": COMPANY}
        ),
        root_type="Asset",
        account_type="Tax",
    ).name
    for e, amount, case in purchases():
        code, day, supplier = e["code"], e["bill"], e["supplier"]
        center = e["center"] + " - HA"
        if not frappe.db.exists("Cost Center", center):
            create(
                "Cost Center",
                cost_center_name=e["center"],
                company=COMPANY,
                parent_cost_center=company.cost_center
                if frappe.get_doc("Cost Center", company.cost_center).is_group
                else "Harbour Analytics - HA",
            )
        if not frappe.db.exists("Supplier", supplier):
            create(
                "Supplier",
                supplier_name=supplier,
                supplier_group="Services",
                supplier_type="Company",
            )
        if not frappe.db.exists("Item", code):
            create(
                "Item",
                item_code=code,
                item_name=supplier + " software service",
                is_stock_item=0,
                stock_uom="Nos",
                item_group="Services",
            )
        posted = day + timedelta(days=2 if day == date(2027, 1, 4) else 0)
        period = day if day != date(2027, 5, 4) else date(2027, 7, 4)
        bill = f"{code}/{period}/{case}"
        if supplier == "Figma":
            amount += 30
        order = create(
            "Purchase Order",
            company=COMPANY,
            supplier=supplier,
            transaction_date=day,
            schedule_date=day,
            currency="AUD",
            items=[
                {
                    "item_code": code,
                    "qty": 1,
                    "rate": float(amount),
                    "schedule_date": day,
                    "expense_account": expense,
                    "cost_center": center,
                }
            ],
        )
        order.submit()
        inv = make_purchase_invoice(order.name)
        inv.update(
            {
                "set_posting_time": 1,
                "payment_schedule": [],
                "disable_rounded_total": 1,
                "posting_date": posted,
                "bill_date": posted,
                "bill_no": bill,
                "due_date": posted + timedelta(days=14),
            }
        )
        inv.items[0].cost_center = center
        inv.items[0].expense_account = expense
        if supplier == "Notion":
            inv.append(
                "taxes",
                {
                    "charge_type": "On Net Total",
                    "account_head": tax,
                    "description": "GST",
                    "rate": 10,
                    "cost_center": center,
                },
            )
        inv.insert()
        inv.submit()
        print(bill, inv.name, inv.grand_total, flush=True)
        if supplier == "Figma":
            credit = make_debit_note(inv.name)
            credit.update(
                {
                    "set_posting_time": 1,
                    "payment_schedule": [],
                    "disable_rounded_total": 1,
                    "posting_date": posted + timedelta(days=1),
                    "bill_no": bill + "-CR",
                    "bill_date": posted + timedelta(days=1),
                    "update_outstanding_for_self": 0,
                    "due_date": posted + timedelta(days=1),
                }
            )
            credit.items[0].rate = 30
            credit.items[0].price_list_rate = 30
            credit.insert()
            credit.submit()
            continue
        if case != "base" or posted.month == 6 or day == date(2027, 4, 21):
            continue
        payment = get_payment_entry(
            "Purchase Invoice", inv.name, bank_account=company.default_bank_account
        )
        payment.posting_date = posted + timedelta(days=6)
        payment.reference_date = payment.posting_date
        payment.reference_no = inv.name
        if day == date(2027, 5, 21):
            payment.paid_amount = payment.received_amount = payment.references[
                0
            ].allocated_amount = 400
        payment.insert()
        payment.submit()


def grant():
    role = "Harbour finance reader"
    create("Role", role_name=role, desk_access=1)
    for kind in TYPES:
        add_permission(kind, role, ptype="read")
    create(
        "User",
        email=USER,
        first_name="Finance",
        last_name="Reader",
        send_welcome_email=0,
        roles=[{"role": role}],
    )
    frappe.clear_cache()
    for kind in TYPES:
        if not frappe.has_permission(kind, "read", user=USER) or any(
            frappe.has_permission(kind, p, user=USER)
            for p in ("write", "create", "submit", "cancel", "delete")
        ):
            raise PermissionError(kind)
    keys = generate_keys(USER)
    return keys["api_key"] + ":" + keys["api_secret"]


if __name__ == "__main__":
    frappe.init(site="localhost")
    frappe.connect()
    try:
        setup()
        frappe.db.commit()
        populate()
        token = grant()
        path = Path(os.environ["TOKEN_FILE"])
        with path.open("x") as f:
            os.chmod(path, 0o600)
            f.write(token)
        frappe.db.commit()
    finally:
        frappe.destroy()
