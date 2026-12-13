from decimal import Decimal

from django.db import transaction
from django.db.models import Sum, Q
from django.utils import timezone

from accounting import ledger
from accounting.ledger import Line, money
from accounting.models import Account, JournalLine
from core import audit
from core.models import DocumentSequence
from .models import Party

ZERO = Decimal("0.00")


def _post_opening(party: Party, user):
    amount = money(party.opening_balance)
    if party.opening_type == "NONE" or amount == 0:
        return None
    obe = Account.by_key("opening_balance")
    date = party.opening_date or timezone.localdate()
    if party.opening_type == "RECEIVABLE":
        lines = [Line(Account.by_key("ar"), debit=amount, party=party), Line(obe, credit=amount)]
    else:
        lines = [Line(obe, debit=amount), Line(Account.by_key("ap"), credit=amount, party=party)]
    return ledger.post(date=date, description=f"Opening balance: {party.name}", lines=lines, user=user,
                       source_type="party_opening", source_id=party.pk)


@transaction.atomic
def create_party(party: Party, user) -> Party:
    if not party.code:
        party.code = DocumentSequence.next("party", "P-", "Party codes")
    if party.opening_type == "NONE":
        party.opening_balance = ZERO
    party.created_by = user
    party.save()
    party.opening_entry = _post_opening(party, user)
    party.save(update_fields=["opening_entry"])
    audit.log("create", party, changes=audit.snapshot(party), user=user)
    return party


@transaction.atomic
def update_party(party: Party, before: dict, user) -> Party:
    if party.opening_type == "NONE":
        party.opening_balance = ZERO
    party.save()
    changed = (before.get("opening_type") != party.opening_type
               or str(money(before.get("opening_balance"))) != str(money(party.opening_balance))
               or str(before.get("opening_date") or "") != (party.opening_date.isoformat() if party.opening_date else ""))
    if changed:
        if party.opening_entry and party.opening_entry.can_reverse:
            ledger.reverse(party.opening_entry, reason="Opening balance changed", user=user,
                           date=party.opening_entry.date)
        party.opening_entry = _post_opening(party, user)
        party.save(update_fields=["opening_entry"])
    changes = audit.diff(before, audit.snapshot(party))
    changes.pop("updated_at", None)
    if changes:
        audit.log("update", party, changes=changes, user=user)
    return party


def trade_statement(party: Party, start=None, end=None):
    """Receivable + payable lines with opening, running and closing balance.
    Balance > 0 means the party owes us (Dr); < 0 means we owe them (Cr)."""
    ids = Account.by_key("ar").descendant_ids() + Account.by_key("ap").descendant_ids()
    qs = JournalLine.objects.filter(party=party, account_id__in=ids).select_related("entry", "account")
    opening = ZERO
    if start:
        agg = qs.filter(entry__date__lt=start).aggregate(d=Sum("debit"), c=Sum("credit"))
        opening = (agg["d"] or ZERO) - (agg["c"] or ZERO)
        qs = qs.filter(entry__date__gte=start)
    if end:
        qs = qs.filter(entry__date__lte=end)
    rows, running, td, tc = [], opening, ZERO, ZERO
    for ln in qs.order_by("entry__date", "entry__id", "id"):
        running += ln.debit - ln.credit
        td += ln.debit
        tc += ln.credit
        rows.append({"line": ln, "entry": ln.entry, "debit": ln.debit, "credit": ln.credit, "balance": running})
    return {"opening": opening, "rows": rows, "total_debit": td, "total_credit": tc, "closing": running}
