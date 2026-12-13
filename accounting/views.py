import uuid
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.translation import gettext as _

from core import audit
from core.models import VIEW, EDIT, FULL, user_can, CustomField
from core.permissions import require
from . import ledger, services
from .forms import AccountForm, FinancialAccountForm, JournalHeaderForm, JournalLineFormSet, ReverseForm
from .models import Account, FinancialAccount, JournalEntry, JournalLine, ZERO


def _dates(request):
    return parse_date(request.GET.get("from") or "") , parse_date(request.GET.get("to") or "")


# ---------------------------------------------------------------- cash & bank
@require("cashbank", VIEW)
def fa_list(request):
    show = request.GET.get("show", "active")
    qs = FinancialAccount.objects.select_related("ledger_account")
    if show == "active":
        qs = qs.filter(is_active=True)
    elif show == "inactive":
        qs = qs.filter(is_active=False)
    as_of = parse_date(request.GET.get("as_of") or "") or timezone.localdate()
    rows = [{"fa": fa, "balance": fa.balance(as_of)} for fa in qs]
    cash = sum((r["balance"] for r in rows if r["fa"].is_cash), ZERO)
    bank = sum((r["balance"] for r in rows if not r["fa"].is_cash), ZERO)
    return render(request, "accounting/fa_list.html", {
        "rows": rows, "cash_total": cash, "bank_total": bank, "as_of": as_of, "show": show,
        "custom_fields": CustomField.for_entity("financial_account").filter(show_in_list=True),
    })


@require("cashbank", EDIT)
def fa_create(request):
    form = FinancialAccountForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        fa = form.save(commit=False)
        services.create_financial_account(fa, request.user)
        messages.success(request, _("Account created."))
        return redirect("accounting:fa_detail", pk=fa.pk)
    return render(request, "accounting/fa_form.html", {"form": form, "title": _("New cash/bank account")})


@require("cashbank", EDIT)
def fa_edit(request, pk):
    fa = get_object_or_404(FinancialAccount, pk=pk)
    before = audit.snapshot(fa)
    form = FinancialAccountForm(request.POST or None, instance=fa)
    if request.method == "POST" and form.is_valid():
        fa = form.save(commit=False)
        services.update_financial_account(fa, before, request.user)
        messages.success(request, _("Account saved."))
        return redirect("accounting:fa_detail", pk=fa.pk)
    return render(request, "accounting/fa_form.html", {"form": form, "title": _("Edit %(n)s") % {"n": fa.name}, "fa": fa})


@require("cashbank", VIEW)
def fa_detail(request, pk):
    fa = get_object_or_404(FinancialAccount.objects.select_related("ledger_account"), pk=pk)
    start, end = _dates(request)
    qs = JournalLine.objects.filter(account=fa.ledger_account).select_related("entry", "party")
    opening = ZERO
    if start:
        agg = qs.filter(entry__date__lt=start).aggregate(d=Coalesce(Sum("debit"), ZERO), c=Coalesce(Sum("credit"), ZERO))
        opening = agg["d"] - agg["c"]
        qs = qs.filter(entry__date__gte=start)
    if end:
        qs = qs.filter(entry__date__lte=end)
    rows, running, tin, tout = [], opening, ZERO, ZERO
    for ln in qs.order_by("entry__date", "entry__id", "id"):
        running += ln.debit - ln.credit
        tin += ln.debit
        tout += ln.credit
        rows.append({"line": ln, "balance": running})
    return render(request, "accounting/fa_detail.html", {
        "fa": fa, "rows": rows, "opening": opening, "total_in": tin, "total_out": tout, "closing": running,
        "balance": fa.balance(), "start": start, "end": end,
        "custom_fields": CustomField.for_entity("financial_account"),
    })


# ---------------------------------------------------------------- journals
@require("accounting", VIEW)
def journal_list(request):
    qs = JournalEntry.objects.select_related("created_by")
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(description__icontains=q) | Q(reference__icontains=q))
    start, end = _dates(request)
    if start:
        qs = qs.filter(date__gte=start)
    if end:
        qs = qs.filter(date__lte=end)
    status = request.GET.get("status", "")
    if status:
        qs = qs.filter(status=status)
    source = request.GET.get("source", "")
    if source:
        qs = qs.filter(source_type=source)
    account = request.GET.get("account")
    if account:
        acct = Account.objects.filter(pk=account).first()
        if acct:
            qs = qs.filter(lines__account_id__in=acct.descendant_ids()).distinct()
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    return render(request, "accounting/journal_list.html", {"page": page, "q": q, "status": status})


@require("accounting", VIEW)
def journal_detail(request, pk):
    entry = get_object_or_404(JournalEntry.objects.select_related("created_by", "reversal_of"), pk=pk)
    lines = entry.lines.select_related("account", "party")
    reversed_by = JournalEntry.objects.filter(reversal_of=entry).first()
    return render(request, "accounting/journal_detail.html", {
        "entry": entry, "lines": lines, "reversed_by": reversed_by,
        "can_reverse": entry.can_reverse and user_can(request.user, "accounting", FULL),
        "reverse_form": ReverseForm(),
        "total_debit": sum((l.debit for l in lines), ZERO), "total_credit": sum((l.credit for l in lines), ZERO),
    })


@require("accounting", FULL)
def journal_create(request):
    if request.method == "POST":
        header = JournalHeaderForm(request.POST)
        formset = JournalLineFormSet(request.POST, prefix="lines")
        if header.is_valid() and formset.is_valid():
            lines = []
            for f in formset.forms:
                cd = f.cleaned_data
                if cd.get("account") and (cd.get("debit") or cd.get("credit")):
                    lines.append(ledger.Line(cd["account"], cd.get("debit") or ZERO, cd.get("credit") or ZERO,
                                             cd.get("party"), cd.get("description") or ""))
            try:
                entry = ledger.post(
                    date=header.cleaned_data["date"], description=header.cleaned_data["description"],
                    reference=header.cleaned_data["reference"], lines=lines, user=request.user,
                    source_type="manual", idempotency_key=header.cleaned_data.get("idempotency_key") or None,
                )
                messages.success(request, _("Journal %(n)s posted.") % {"n": entry.number})
                return redirect("accounting:journal_detail", pk=entry.pk)
            except ledger.LedgerError as e:
                messages.error(request, str(e))
    else:
        header = JournalHeaderForm(initial={"idempotency_key": uuid.uuid4().hex})
        formset = JournalLineFormSet(prefix="lines", initial=[{}, {}])
    return render(request, "accounting/journal_form.html", {"header": header, "formset": formset})


@require("accounting", FULL)
def journal_reverse(request, pk):
    entry = get_object_or_404(JournalEntry, pk=pk)
    if request.method != "POST":
        return redirect("accounting:journal_detail", pk=pk)
    form = ReverseForm(request.POST)
    if form.is_valid():
        if entry.source_type in ("party_opening", "fa_opening"):
            messages.error(request, _("Opening balances are changed by editing the party or account."))
            return redirect("accounting:journal_detail", pk=pk)
        try:
            rev = ledger.reverse(entry, reason=form.cleaned_data["reason"], user=request.user, date=form.cleaned_data["date"])
            messages.success(request, _("Reversed. Reversal journal: %(n)s") % {"n": rev.number})
            return redirect("accounting:journal_detail", pk=rev.pk)
        except ledger.LedgerError as e:
            messages.error(request, str(e))
    else:
        messages.error(request, _("A reason is required to reverse a journal."))
    return redirect("accounting:journal_detail", pk=pk)


# ---------------------------------------------------------------- chart of accounts
@require("accounting", VIEW)
def account_list(request):
    as_of = parse_date(request.GET.get("as_of") or "") or timezone.localdate()
    accounts = list(Account.objects.all())
    by_parent = {}
    for a in accounts:
        by_parent.setdefault(a.parent_id, []).append(a)
    rows = []

    def walk(parent_id, depth):
        for a in by_parent.get(parent_id, []):
            rows.append({"a": a, "depth": depth, "balance": a.balance(as_of=as_of), "is_group": a.id in by_parent})
            walk(a.id, depth + 1)

    walk(None, 0)
    return render(request, "accounting/account_list.html", {"rows": rows, "as_of": as_of})


@require("accounting", FULL)
def account_edit(request, pk=None):
    acct = get_object_or_404(Account, pk=pk) if pk else Account()
    before = audit.snapshot(acct) if pk else {}
    form = AccountForm(request.POST or None, instance=acct)
    if request.method == "POST" and form.is_valid():
        acct = form.save()
        audit.log("update" if pk else "create", acct, changes=audit.diff(before, audit.snapshot(acct)))
        messages.success(request, _("Account saved."))
        return redirect("accounting:account_list")
    return render(request, "core/form_page.html", {"form": form, "title": _("Edit account") if pk else _("New account"),
                                                   "back": reverse("accounting:account_list")})


# ---------------------------------------------------------------- reports
@require("reports", VIEW)
def trial_balance(request):
    as_of = parse_date(request.GET.get("as_of") or "") or timezone.localdate()
    data = (JournalLine.objects.filter(entry__date__lte=as_of)
            .values("account_id").annotate(d=Coalesce(Sum("debit"), ZERO), c=Coalesce(Sum("credit"), ZERO)))
    sums = {r["account_id"]: (r["d"], r["c"]) for r in data}
    rows, td, tc = [], ZERO, ZERO
    for a in Account.objects.filter(id__in=sums.keys()).order_by("code"):
        d, c = sums[a.id]
        net = d - c
        dr, cr = (net, ZERO) if net >= 0 else (ZERO, -net)
        if dr == 0 and cr == 0:
            continue
        rows.append({"a": a, "debit": dr, "credit": cr})
        td += dr
        tc += cr
    return render(request, "accounting/trial_balance.html", {
        "rows": rows, "total_debit": td, "total_credit": tc, "as_of": as_of, "balanced": td == tc})
