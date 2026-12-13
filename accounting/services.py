from django.db import transaction

from core import audit
from . import ledger
from .ledger import Line, money
from .models import Account, FinancialAccount


def _parent_for(fa_type):
    return Account.by_key("cash" if fa_type == "CASH" else "bank")


def _post_opening(fa: FinancialAccount, user):
    amount = money(fa.opening_balance)
    if amount == 0:
        return None
    obe = Account.by_key("opening_balance")
    if amount > 0:
        lines = [Line(fa.ledger_account, debit=amount), Line(obe, credit=amount)]
    else:  # overdraft opening balance
        lines = [Line(obe, debit=-amount), Line(fa.ledger_account, credit=-amount)]
    return ledger.post(
        date=fa.opening_date, description=f"Opening balance: {fa.name}", lines=lines, user=user,
        source_type="fa_opening", source_id=fa.pk,
    )


@transaction.atomic
def create_financial_account(fa: FinancialAccount, user) -> FinancialAccount:
    parent = _parent_for(fa.account_type)
    fa.ledger_account = Account.objects.create(
        code=ledger.next_child_code(parent), name=fa.name, account_type=Account.ASSET,
        parent=parent, is_system=True,
    )
    fa.save()
    fa.opening_entry = _post_opening(fa, user)
    fa.save(update_fields=["opening_entry"])
    audit.log("create", fa, changes=audit.snapshot(fa), user=user)
    return fa


@transaction.atomic
def update_financial_account(fa: FinancialAccount, before: dict, user) -> FinancialAccount:
    """Save edits. If the opening balance/date changed, reverse the old opening journal and post a new one."""
    la = fa.ledger_account
    if la.name != fa.name:
        Account.objects.filter(pk=la.pk).update(name=fa.name)
    fa.save()
    opening_changed = (str(money(before.get("opening_balance"))) != str(money(fa.opening_balance))
                       or str(before.get("opening_date")) != fa.opening_date.isoformat())
    if opening_changed:
        if fa.opening_entry and fa.opening_entry.can_reverse:
            ledger.reverse(fa.opening_entry, reason="Opening balance changed", user=user, date=fa.opening_date)
        fa.opening_entry = _post_opening(fa, user)
        fa.save(update_fields=["opening_entry"])
    after = audit.snapshot(fa)
    changes = audit.diff(before, after)
    if changes:
        audit.log("update", fa, changes=changes, user=user)
    return fa
