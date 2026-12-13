import datetime
from decimal import Decimal

from django.db.models import Sum
from django.db.models.functions import Coalesce, TruncMonth
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.translation import gettext as _

from accounting.models import Account, JournalLine, ZERO
from core.models import BusinessSettings, VIEW, user_can
from core.permissions import require


def fy_start(today, month):
    year = today.year if today.month >= month else today.year - 1
    return datetime.date(year, month, 1)


def resolve_period(request):
    today = timezone.localdate()
    preset = request.GET.get("period", "month")
    start, end = parse_date(request.GET.get("from") or ""), parse_date(request.GET.get("to") or "")
    if preset == "custom" and start and end:
        return start, end, preset
    if preset == "last_month":
        first_this = today.replace(day=1)
        end = first_this - datetime.timedelta(days=1)
        return end.replace(day=1), end, preset
    if preset == "fy":
        return fy_start(today, BusinessSettings.get().fy_start_month), today, preset
    return today.replace(day=1), today, "month"


def _activity(key, start, end, normal_debit):
    acct = Account.by_key(key)
    agg = JournalLine.objects.filter(account_id__in=acct.descendant_ids(), entry__date__gte=start, entry__date__lte=end) \
        .aggregate(d=Coalesce(Sum("debit"), ZERO), c=Coalesce(Sum("credit"), ZERO))
    return agg["d"] - agg["c"] if normal_debit else agg["c"] - agg["d"]


def _journals(key):
    return reverse("accounting:journal_list") + f"?account={Account.by_key(key).pk}"


@require("dashboard", VIEW)
def home(request):
    start, end, preset = resolve_period(request)
    u = request.user
    show_fin = user_can(u, "accounting") or user_can(u, "reports") or user_can(u, "cashbank")
    show_loans = user_can(u, "loans")
    cards_balance, cards_period, charts = [], [], {}

    if show_fin:
        bal = lambda k: Account.by_key(k).balance(as_of=end)
        cards_balance = [
            {"label": _("Cash in hand"), "value": bal("cash"), "icon": "bi-cash-stack", "color": "teal", "url": reverse("accounting:fa_list")},
            {"label": _("Bank balance"), "value": bal("bank"), "icon": "bi-bank", "color": "blue", "url": reverse("accounting:fa_list")},
            {"label": _("Customer receivables"), "value": bal("ar"), "icon": "bi-arrow-down-left-circle", "color": "green", "url": reverse("parties:list") + "?view=receivable"},
            {"label": _("Supplier payables"), "value": bal("ap"), "icon": "bi-arrow-up-right-circle", "color": "orange", "url": reverse("parties:list") + "?view=payable"},
            {"label": _("Inventory value"), "value": bal("inventory"), "icon": "bi-box-seam", "color": "purple", "url": _journals("inventory")},
        ]
        if show_loans:
            cards_balance += [
                {"label": _("Loan principal outstanding"), "value": bal("loan_principal"), "icon": "bi-cash-coin", "color": "red", "url": _journals("loan_principal")},
                {"label": _("Interest accrued, unpaid"), "value": bal("interest_payable"), "icon": "bi-percent", "color": "pink", "url": _journals("interest_payable")},
            ]
        sales = _activity("sales", start, end, False)
        other_income = _activity("other_income", start, end, False)
        cogs = _activity("cogs", start, end, True)
        opex = _activity("operating_expenses", start, end, True)
        interest = _activity("interest_expense", start, end, True)
        purchases = JournalLine.objects.filter(account_id__in=Account.by_key("inventory").descendant_ids(),
                                               entry__date__gte=start, entry__date__lte=end,
                                               entry__source_type="purchase_bill").aggregate(t=Coalesce(Sum("debit"), ZERO))["t"]
        gross = sales - cogs
        net = sales + other_income - cogs - opex - interest
        cards_period = [
            {"label": _("Sales"), "value": sales, "icon": "bi-graph-up-arrow", "color": "green", "url": _journals("sales")},
            {"label": _("Purchases"), "value": purchases, "icon": "bi-cart", "color": "blue", "url": _journals("inventory")},
            {"label": _("Expenses"), "value": opex + interest, "icon": "bi-wallet2", "color": "orange", "url": _journals("expenses")},
            {"label": _("Gross profit"), "value": gross, "icon": "bi-bar-chart", "color": "teal", "url": reverse("accounting:trial_balance")},
            {"label": _("Net profit"), "value": net, "icon": "bi-trophy", "color": "purple", "url": reverse("accounting:trial_balance")},
        ]

        # Cash in vs out by month (cash + bank ledgers), last 6 months up to `end`
        cb_ids = Account.by_key("cash").descendant_ids() + Account.by_key("bank").descendant_ids()
        six_ago = (end.replace(day=1) - datetime.timedelta(days=155)).replace(day=1)
        monthly = (JournalLine.objects.filter(account_id__in=cb_ids, entry__date__gte=six_ago, entry__date__lte=end)
                   .exclude(entry__source_type__in=["fa_opening", "transfer"])
                   .annotate(m=TruncMonth("entry__date")).values("m")
                   .annotate(i=Coalesce(Sum("debit"), ZERO), o=Coalesce(Sum("credit"), ZERO)).order_by("m"))
        months, cin, cout = [], [], []
        cursor = six_ago
        data = {r["m"]: r for r in monthly}
        while cursor <= end:
            r = data.get(cursor, {})
            months.append(cursor.strftime("%b %Y"))
            cin.append(float(r.get("i", 0)))   # floats only for drawing the chart
            cout.append(float(r.get("o", 0)))
            cursor = (cursor + datetime.timedelta(days=32)).replace(day=1)
        charts["cash"] = {"labels": months, "in": cin, "out": cout}

        exp = (JournalLine.objects.filter(account_id__in=Account.by_key("expenses").descendant_ids(),
                                          entry__date__gte=start, entry__date__lte=end)
               .values("account__name", "account__name_kn").annotate(d=Coalesce(Sum("debit"), ZERO), c=Coalesce(Sum("credit"), ZERO)))
        lang_kn = getattr(request, "LANGUAGE_CODE", "en") == "kn"
        exp_rows = [((r["account__name_kn"] if lang_kn and r["account__name_kn"] else r["account__name"]), float(r["d"] - r["c"]))
                    for r in exp if r["d"] - r["c"] > 0]
        charts["expenses"] = {"labels": [e[0] for e in exp_rows], "values": [e[1] for e in exp_rows]}

        if show_loans:
            loans = (JournalLine.objects.filter(account_id__in=Account.by_key("loan_principal").descendant_ids(),
                                                entry__date__lte=end, party__isnull=False)
                     .values("party__name").annotate(d=Coalesce(Sum("debit"), ZERO), c=Coalesce(Sum("credit"), ZERO)))
            rows = [(r["party__name"], float(r["c"] - r["d"])) for r in loans if r["c"] - r["d"] > 0]
            charts["loans"] = {"labels": [r[0] for r in rows], "values": [r[1] for r in rows]}

    from parties.models import Party
    counts = {
        "customers": Party.objects.filter(is_active=True, is_customer=True).count(),
        "suppliers": Party.objects.filter(is_active=True, is_supplier=True).count(),
        "lenders": Party.objects.filter(is_active=True, is_lender=True).count(),
    } if user_can(u, "parties") else None

    return render(request, "dashboard/home.html", {
        "start": start, "end": end, "preset": preset, "cards_balance": cards_balance, "cards_period": cards_period,
        "charts": charts, "show_fin": show_fin, "show_loans": show_loans, "counts": counts,
    })
