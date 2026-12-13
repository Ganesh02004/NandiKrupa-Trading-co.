import csv
from decimal import Decimal

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import DecimalField, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.translation import gettext as _, gettext_lazy

from accounting.models import Account, JournalLine
from core import audit
from core.models import AuditLog, CustomField, VIEW, EDIT, user_can
from core.permissions import require
from . import services
from .forms import PartyForm
from .models import Party

ZERO = Decimal("0.00")
DEC = DecimalField(max_digits=18, decimal_places=2)

LIST_VIEWS = [
    ("all", gettext_lazy("All active parties")),
    ("customers", gettext_lazy("Customers")),
    ("suppliers", gettext_lazy("Suppliers")),
    ("lenders", gettext_lazy("Lenders")),
    ("receivable", gettext_lazy("Customers who owe us")),
    ("payable", gettext_lazy("Suppliers we owe")),
    ("inactive", gettext_lazy("Inactive parties")),
]
SORTABLE = {"name", "code", "phone", "city", "receivable", "payable", "created_at"}


def _balance_subquery(key, sign):
    ids = Account.by_key(key).descendant_ids()
    base = JournalLine.objects.filter(party=OuterRef("pk"), account_id__in=ids).values("party")
    d = base.annotate(t=Sum("debit")).values("t")
    c = base.annotate(t=Sum("credit")).values("t")
    dq = Coalesce(Subquery(d, output_field=DEC), Value(ZERO), output_field=DEC)
    cq = Coalesce(Subquery(c, output_field=DEC), Value(ZERO), output_field=DEC)
    return dq - cq if sign > 0 else cq - dq


def annotated_parties():
    return Party.objects.annotate(receivable=_balance_subquery("ar", 1), payable=_balance_subquery("ap", -1))


def _filtered(request):
    view = request.GET.get("view", "all")
    qs = annotated_parties()
    if view == "inactive":
        qs = qs.filter(is_active=False)
    else:
        qs = qs.filter(is_active=True)
        if view == "customers":
            qs = qs.filter(is_customer=True)
        elif view == "suppliers":
            qs = qs.filter(is_supplier=True)
        elif view == "lenders":
            qs = qs.filter(is_lender=True)
        elif view == "receivable":
            qs = qs.filter(receivable__gt=0)
        elif view == "payable":
            qs = qs.filter(payable__gt=0)
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(code__icontains=q) | Q(phone__icontains=q) |
                       Q(email__icontains=q) | Q(city__icontains=q))
    sort = request.GET.get("sort", "name")
    if sort.lstrip("-") in SORTABLE:
        qs = qs.order_by(sort, "name")
    return qs, view, q


@require("parties", VIEW)
def party_list(request):
    qs, view, q = _filtered(request)
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    return render(request, "parties/party_list.html", {
        "page": page, "view": view, "q": q, "list_views": LIST_VIEWS,
        "view_label": dict(LIST_VIEWS).get(view, LIST_VIEWS[0][1]),
        "custom_fields": CustomField.for_entity("party").filter(show_in_list=True),
        "can_edit": user_can(request.user, "parties", EDIT),
    })


@require("parties", VIEW)
def party_export(request):
    qs, view, q = _filtered(request)
    cfs = list(CustomField.for_entity("party"))
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = 'attachment; filename="parties.csv"'
    resp.write("﻿")  # Excel-friendly UTF-8 (Kannada text)
    w = csv.writer(resp)
    w.writerow(["Code", "Name", "Customer", "Supplier", "Lender", "Other", "Phone", "Email", "City",
                "Receivable", "Payable", "Active"] + [cf.label_en for cf in cfs])
    for p in qs:
        w.writerow([p.code, p.name, p.is_customer, p.is_supplier, p.is_lender, p.is_other, p.phone, p.email,
                    p.city, p.receivable, p.payable, p.is_active] + [(p.custom_data or {}).get(cf.key, "") for cf in cfs])
    audit.log("update", None, model="parties.Party", object_repr="CSV export", changes={"rows": qs.count()})
    return resp


@require("parties", EDIT)
def party_create(request):
    initial = {}
    role = request.GET.get("role")
    if role in ("customer", "supplier", "lender", "other"):
        initial[f"is_{role}"] = True
    form = PartyForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        party = services.create_party(form.save(commit=False), request.user)
        messages.success(request, _("Party %(n)s created.") % {"n": party.name})
        return redirect("parties:detail", pk=party.pk)
    return render(request, "parties/party_form.html", {"form": form, "title": _("New party")})


@require("parties", EDIT)
def party_edit(request, pk):
    party = get_object_or_404(Party, pk=pk)
    before = audit.snapshot(party)
    form = PartyForm(request.POST or None, instance=party)
    if request.method == "POST" and form.is_valid():
        services.update_party(form.save(commit=False), before, request.user)
        messages.success(request, _("Party saved."))
        return redirect("parties:detail", pk=party.pk)
    return render(request, "parties/party_form.html", {"form": form, "title": _("Edit %(n)s") % {"n": party.name}, "party": party})


@require("parties", VIEW)
def party_detail(request, pk):
    party = get_object_or_404(Party, pk=pk)
    start = parse_date(request.GET.get("from") or "")
    end = parse_date(request.GET.get("to") or "")
    statement = services.trade_statement(party, start, end)
    show_loans = user_can(request.user, "loans", VIEW)
    history = AuditLog.objects.filter(model="parties.Party", object_id=str(party.pk))[:50]
    return render(request, "parties/party_detail.html", {
        "party": party, "statement": statement, "start": start, "end": end,
        "receivable": party.receivable(), "payable": party.payable(),
        "loan_principal": party.loan_principal() if show_loans else None,
        "interest_payable": party.interest_payable() if show_loans else None,
        "show_loans": show_loans, "history": history,
        "custom_fields": CustomField.for_entity("party"),
        "tab": request.GET.get("tab", "details"),
        "can_edit": user_can(request.user, "parties", EDIT),
    })


@require("parties", VIEW)
def party_statement_csv(request, pk):
    party = get_object_or_404(Party, pk=pk)
    st = services.trade_statement(party, parse_date(request.GET.get("from") or ""), parse_date(request.GET.get("to") or ""))
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="statement_{party.code}.csv"'
    resp.write("﻿")
    w = csv.writer(resp)
    w.writerow(["Date", "Journal", "Description", "Account", "Debit", "Credit", "Balance (+ they owe us)"])
    w.writerow(["", "", "Opening balance", "", "", "", st["opening"]])
    for r in st["rows"]:
        w.writerow([r["entry"].date, r["entry"].number, r["entry"].description, r["line"].account.name,
                    r["debit"], r["credit"], r["balance"]])
    w.writerow(["", "", "Closing balance", "", st["total_debit"], st["total_credit"], st["closing"]])
    return resp
