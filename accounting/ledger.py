"""
Double-entry posting engine.

Every financial event goes through `post()`. It:
  * rounds amounts to 2 decimals with Decimal (never float),
  * refuses unbalanced journals and posting to group accounts,
  * is idempotent: the same idempotency_key never posts twice,
  * runs inside a database transaction (all-or-nothing).
Corrections use `reverse()`, which posts an equal and opposite journal.
"""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from core import audit
from core.models import DocumentSequence
from .models import Account, JournalEntry, JournalLine, ZERO

CENT = Decimal("0.01")


class LedgerError(Exception):
    pass


def money(value) -> Decimal:
    if value is None or value == "":
        return ZERO
    if isinstance(value, float):
        raise LedgerError("Floating point amounts are not allowed.")
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass
class Line:
    account: Account
    debit: Decimal = ZERO
    credit: Decimal = ZERO
    party: Optional[object] = None
    description: str = ""


def post(*, date, description, lines, user=None, source_type="manual", source_id="",
         reference="", idempotency_key=None) -> JournalEntry:
    if idempotency_key:
        existing = JournalEntry.objects.filter(idempotency_key=idempotency_key).first()
        if existing:
            return existing

    clean = []
    for ln in lines:
        d, c = money(ln.debit), money(ln.credit)
        if d < 0 or c < 0:
            raise LedgerError(_("Amounts cannot be negative."))
        if d and c:
            raise LedgerError(_("A line cannot have both debit and credit."))
        if not d and not c:
            continue
        acct = ln.account
        if not acct.is_active:
            raise LedgerError(_("Account %(a)s is inactive.") % {"a": acct})
        if acct.children.exists():
            raise LedgerError(_("Cannot post to group account %(a)s. Choose a sub-account.") % {"a": acct})
        clean.append(Line(acct, d, c, ln.party, ln.description))

    if len(clean) < 2:
        raise LedgerError(_("A journal needs at least two lines."))
    total_d = sum((ln.debit for ln in clean), ZERO)
    total_c = sum((ln.credit for ln in clean), ZERO)
    if total_d != total_c:
        raise LedgerError(_("Journal is not balanced: debits %(d)s, credits %(c)s.") % {"d": total_d, "c": total_c})

    try:
        with transaction.atomic():
            entry = JournalEntry.objects.create(
                number=DocumentSequence.next("journal", "JV-", "Journal entries"),
                date=date, description=description[:255], reference=reference,
                source_type=source_type, source_id=str(source_id or ""),
                idempotency_key=idempotency_key, total=total_d, created_by=user,
            )
            JournalLine.objects.bulk_create([
                JournalLine(entry=entry, account=ln.account, party=ln.party, description=ln.description[:255],
                            debit=ln.debit, credit=ln.credit)
                for ln in clean
            ])
            audit.log("post", entry, changes={
                "lines": [{"account": str(ln.account), "party": str(ln.party or ""),
                           "debit": str(ln.debit), "credit": str(ln.credit)} for ln in clean]
            }, user=user)
    except IntegrityError:
        if idempotency_key:
            existing = JournalEntry.objects.filter(idempotency_key=idempotency_key).first()
            if existing:
                return existing
        raise
    return entry


def reverse(entry: JournalEntry, *, reason, user=None, date=None) -> JournalEntry:
    if not reason or not reason.strip():
        raise LedgerError(_("A reason is required to reverse a journal."))
    with transaction.atomic():
        entry = JournalEntry.objects.select_for_update().get(pk=entry.pk)
        if not entry.can_reverse:
            raise LedgerError(_("This journal is already reversed or is itself a reversal."))
        lines = [Line(l.account, l.credit, l.debit, l.party, f"Reversal: {l.description}") for l in entry.lines.all()]
        rev = post(
            date=date or timezone.localdate(),
            description=f"Reversal of {entry.number}: {reason}"[:255],
            lines=lines, user=user, source_type=entry.source_type, source_id=entry.source_id,
            reference=entry.number,
        )
        rev.reversal_of = entry
        rev.reversal_reason = reason
        JournalEntry.objects.filter(pk=rev.pk).update(reversal_of=entry, reversal_reason=reason)
        JournalEntry.objects.filter(pk=entry.pk).update(status=JournalEntry.REVERSED, reversal_reason=reason)
        entry.refresh_from_db()
        audit.log("reverse", entry, changes={"reason": reason, "reversal": rev.number}, user=user)
        return rev


# ---------------------------------------------------------------------------
# Default chart of accounts
# ---------------------------------------------------------------------------
DEFAULT_CHART = [
    # code, name, kannada, type, system_key, parent_code
    ("1000", "Assets", "ಆಸ್ತಿಗಳು", "ASSET", "assets", None),
    ("1100", "Cash in hand", "ಕೈಯಲ್ಲಿರುವ ನಗದು", "ASSET", "cash", "1000"),
    ("1200", "Bank accounts", "ಬ್ಯಾಂಕ್ ಖಾತೆಗಳು", "ASSET", "bank", "1000"),
    ("1300", "Accounts receivable", "ಗ್ರಾಹಕರಿಂದ ಬರಬೇಕಾದ ಬಾಕಿ", "ASSET", "ar", "1000"),
    ("1400", "Inventory", "ದಾಸ್ತಾನು", "ASSET", "inventory", "1000"),
    ("2000", "Liabilities", "ಹೊಣೆಗಾರಿಕೆಗಳು", "LIABILITY", "liabilities", None),
    ("2100", "Accounts payable", "ಪೂರೈಕೆದಾರರಿಗೆ ಕೊಡಬೇಕಾದ ಬಾಕಿ", "LIABILITY", "ap", "2000"),
    ("2200", "Loan principal payable", "ಸಾಲದ ಅಸಲು ಬಾಕಿ", "LIABILITY", "loan_principal", "2000"),
    ("2300", "Interest payable", "ಕೊಡಬೇಕಾದ ಬಡ್ಡಿ", "LIABILITY", "interest_payable", "2000"),
    ("3000", "Equity", "ಬಂಡವಾಳ", "EQUITY", "equity", None),
    ("3100", "Owner capital", "ಮಾಲೀಕರ ಬಂಡವಾಳ", "EQUITY", "owner_capital", "3000"),
    ("3200", "Drawings", "ಮಾಲೀಕರ ಹಿಂಪಡೆತ", "EQUITY", "drawings", "3000"),
    ("3300", "Retained earnings", "ಉಳಿಸಿಕೊಂಡ ಲಾಭ", "EQUITY", "retained_earnings", "3000"),
    ("3900", "Opening balance equity", "ಆರಂಭಿಕ ಶಿಲ್ಕು ಬಂಡವಾಳ", "EQUITY", "opening_balance", "3000"),
    ("4000", "Income", "ಆದಾಯ", "INCOME", "income", None),
    ("4100", "Sales", "ಮಾರಾಟ", "INCOME", "sales", "4000"),
    ("4200", "Other income", "ಇತರ ಆದಾಯ", "INCOME", "other_income", "4000"),
    ("5000", "Expenses", "ವೆಚ್ಚಗಳು", "EXPENSE", "expenses", None),
    ("5100", "Cost of goods sold", "ಮಾರಾಟವಾದ ಸರಕಿನ ವೆಚ್ಚ", "EXPENSE", "cogs", "5000"),
    ("5200", "Operating expenses", "ಕಾರ್ಯಾಚರಣೆ ವೆಚ್ಚಗಳು", "EXPENSE", "operating_expenses", "5000"),
    ("5210", "Rent", "ಬಾಡಿಗೆ", "EXPENSE", "exp_rent", "5200"),
    ("5220", "Salaries", "ಸಂಬಳ", "EXPENSE", "exp_salaries", "5200"),
    ("5230", "Electricity", "ವಿದ್ಯುತ್", "EXPENSE", "exp_electricity", "5200"),
    ("5240", "Transport", "ಸಾರಿಗೆ", "EXPENSE", "exp_transport", "5200"),
    ("5250", "Repairs", "ದುರಸ್ತಿ", "EXPENSE", "exp_repairs", "5200"),
    ("5260", "Office expenses", "ಕಚೇರಿ ವೆಚ್ಚಗಳು", "EXPENSE", "exp_office", "5200"),
    ("5270", "Bank charges", "ಬ್ಯಾಂಕ್ ಶುಲ್ಕಗಳು", "EXPENSE", "exp_bank_charges", "5200"),
    ("5300", "Interest expense", "ಬಡ್ಡಿ ವೆಚ್ಚ", "EXPENSE", "interest_expense", "5000"),
]


def ensure_chart():
    by_code = {a.code: a for a in Account.objects.all()}
    for code, name, kn, typ, key, parent in DEFAULT_CHART:
        if code in by_code:
            continue
        by_code[code] = Account.objects.create(
            code=code, name=name, name_kn=kn, account_type=typ, system_key=key,
            parent=by_code.get(parent), is_system=True,
        )


def next_child_code(parent: Account) -> str:
    """e.g. parent 1200 -> 1201, 1202 ..."""
    base = int(parent.code)
    used = set(Account.objects.filter(parent=parent).values_list("code", flat=True))
    for i in range(1, 100):
        code = str(base + i)
        if code not in used and not Account.objects.filter(code=code).exists():
            return code
    # overflow: use suffix form
    i = 1
    while Account.objects.filter(code=f"{parent.code}-{i}").exists():
        i += 1
    return f"{parent.code}-{i}"
