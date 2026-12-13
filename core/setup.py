"""Creates default roles, settings, sequences and chart of accounts. Safe to run many times."""
from .models import Role, BusinessSettings, DocumentSequence, MODULE_KEYS, NONE, VIEW, EDIT, FULL

DEFAULT_ROLES = {
    "Owner / Admin": ("Full access to everything", {m: FULL for m in MODULE_KEYS}),
    "Accountant": ("Accounting, parties, loans and reports", {
        "dashboard": VIEW, "parties": FULL, "inventory": VIEW, "purchases": FULL, "sales": FULL,
        "cashbank": FULL, "income_expense": FULL, "loans": FULL, "accounting": FULL, "reports": VIEW,
        "settings": NONE, "users": NONE}),
    "Inventory Staff": ("Products, stock, purchases and sales", {
        "dashboard": VIEW, "parties": EDIT, "inventory": FULL, "purchases": EDIT, "sales": EDIT,
        "cashbank": NONE, "income_expense": NONE, "loans": NONE, "accounting": NONE, "reports": NONE,
        "settings": NONE, "users": NONE}),
    "Read-only User": ("View only", {m: (NONE if m in ("settings", "users", "loans") else VIEW) for m in MODULE_KEYS}),
}

DEFAULT_SEQUENCES = [
    ("party", "Party codes", "P-", 5),
    ("journal", "Journal entries", "JV-", 6),
    ("sales_invoice", "Sales invoices", "INV-", 5),
    ("purchase_bill", "Purchase bills", "BILL-", 5),
    ("receipt", "Customer receipts", "RCT-", 5),
    ("payment", "Supplier payments", "PAY-", 5),
    ("loan", "Loans", "LN-", 4),
]


def run_setup():
    from accounting.ledger import ensure_chart
    BusinessSettings.get()
    for name, (desc, perms) in DEFAULT_ROLES.items():
        role, created = Role.objects.get_or_create(name=name, defaults={"description": desc, "permissions": perms, "is_system": True})
        if not created:
            # add any newly introduced modules without overwriting admin edits
            missing = {k: v for k, v in perms.items() if k not in role.permissions}
            if missing:
                role.permissions.update(missing)
                role.save(update_fields=["permissions"])
    for key, label, prefix, pad in DEFAULT_SEQUENCES:
        DocumentSequence.objects.get_or_create(key=key, defaults={"label": label, "prefix": prefix, "padding": pad})
    ensure_chart()
