from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q, Sum
from django.db.models.functions import Coalesce
from django.utils.translation import gettext_lazy as _, get_language

ZERO = Decimal("0.00")
MONEY = dict(max_digits=18, decimal_places=2)


class Account(models.Model):
    """Chart of accounts."""

    ASSET, LIABILITY, EQUITY, INCOME, EXPENSE = "ASSET", "LIABILITY", "EQUITY", "INCOME", "EXPENSE"
    TYPES = [
        (ASSET, _("Asset")), (LIABILITY, _("Liability")), (EQUITY, _("Equity")),
        (INCOME, _("Income")), (EXPENSE, _("Expense")),
    ]
    DEBIT_NORMAL = {ASSET, EXPENSE}

    code = models.CharField(_("Code"), max_length=20, unique=True)
    name = models.CharField(_("Account name"), max_length=120)
    name_kn = models.CharField(_("Name (Kannada)"), max_length=120, blank=True)
    account_type = models.CharField(_("Type"), max_length=10, choices=TYPES)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children", verbose_name=_("Parent account"))
    system_key = models.CharField(max_length=40, unique=True, null=True, blank=True)
    is_system = models.BooleanField(default=False)
    is_active = models.BooleanField(_("Active"), default=True)
    description = models.CharField(_("Description"), max_length=255, blank=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} · {self.display_name}"

    @property
    def display_name(self):
        if get_language() == "kn" and self.name_kn:
            return self.name_kn
        return self.name

    @property
    def is_debit_normal(self):
        return self.account_type in self.DEBIT_NORMAL

    @classmethod
    def by_key(cls, key):
        return cls.objects.get(system_key=key)

    def descendant_ids(self):
        ids, frontier = [self.id], [self.id]
        while frontier:
            frontier = list(Account.objects.filter(parent_id__in=frontier).values_list("id", flat=True))
            ids.extend(frontier)
        return ids

    def balance(self, as_of=None, start=None, include_children=True, **line_filters):
        """Balance in the account's normal direction (positive = normal)."""
        ids = self.descendant_ids() if include_children else [self.id]
        qs = JournalLine.objects.filter(account_id__in=ids, **line_filters)
        if as_of:
            qs = qs.filter(entry__date__lte=as_of)
        if start:
            qs = qs.filter(entry__date__gte=start)
        agg = qs.aggregate(d=Coalesce(Sum("debit"), ZERO), c=Coalesce(Sum("credit"), ZERO))
        return agg["d"] - agg["c"] if self.is_debit_normal else agg["c"] - agg["d"]


class FinancialAccount(models.Model):
    """A cash or bank account. Each one has its own ledger account."""

    TYPES = [("CASH", _("Cash in hand")), ("CURRENT", _("Current account")),
             ("SAVINGS", _("Savings account")), ("OTHER", _("Other bank/cash account"))]

    name = models.CharField(_("Account name"), max_length=120, unique=True)
    account_type = models.CharField(_("Account type"), max_length=10, choices=TYPES)
    bank_name = models.CharField(_("Bank name"), max_length=120, blank=True)
    account_number = models.CharField(_("Account number / reference"), max_length=40, blank=True)
    ifsc = models.CharField(_("IFSC / branch code"), max_length=20, blank=True)
    opening_balance = models.DecimalField(_("Opening balance"), default=ZERO, **MONEY)
    opening_date = models.DateField(_("Opening date"))
    ledger_account = models.OneToOneField(Account, on_delete=models.PROTECT, related_name="financial_account", editable=False)
    opening_entry = models.ForeignKey("JournalEntry", null=True, blank=True, on_delete=models.SET_NULL, related_name="+", editable=False)
    is_active = models.BooleanField(_("Active"), default=True)
    custom_data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["account_type", "name"]

    def __str__(self):
        return self.name

    @property
    def is_cash(self):
        return self.account_type == "CASH"

    @property
    def masked_number(self):
        n = self.account_number
        if not n:
            return ""
        return "•" * max(len(n) - 4, 0) + n[-4:]

    def balance(self, as_of=None):
        return self.ledger_account.balance(as_of=as_of, include_children=False)


class JournalEntry(models.Model):
    """A balanced, immutable journal. Corrections are made by reversal."""

    POSTED, REVERSED = "POSTED", "REVERSED"
    STATUSES = [(POSTED, _("Posted")), (REVERSED, _("Reversed"))]

    number = models.CharField(_("Journal no."), max_length=30, unique=True)
    date = models.DateField(_("Date"), db_index=True)
    description = models.CharField(_("Description"), max_length=255)
    reference = models.CharField(_("Reference"), max_length=60, blank=True, db_index=True)
    source_type = models.CharField(_("Source"), max_length=40, db_index=True, default="manual")
    source_id = models.CharField(max_length=40, blank=True, db_index=True)
    status = models.CharField(_("Status"), max_length=10, choices=STATUSES, default=POSTED, db_index=True)
    reversal_of = models.OneToOneField("self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversed_by")
    reversal_reason = models.CharField(_("Reversal reason"), max_length=255, blank=True)
    idempotency_key = models.CharField(max_length=64, unique=True, null=True, blank=True)
    total = models.DecimalField(default=ZERO, **MONEY)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name_plural = "journal entries"

    def __str__(self):
        return f"{self.number} · {self.description}"

    def delete(self, *args, **kwargs):
        raise PermissionError("Posted journals cannot be deleted. Reverse them instead.")

    @property
    def is_reversal(self):
        return self.reversal_of_id is not None

    @property
    def can_reverse(self):
        return self.status == self.POSTED and not self.is_reversal


class JournalLine(models.Model):
    entry = models.ForeignKey(JournalEntry, on_delete=models.PROTECT, related_name="lines")
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="lines")
    party = models.ForeignKey("parties.Party", null=True, blank=True, on_delete=models.PROTECT, related_name="journal_lines")
    description = models.CharField(max_length=255, blank=True)
    debit = models.DecimalField(default=ZERO, **MONEY)
    credit = models.DecimalField(default=ZERO, **MONEY)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=Q(debit__gte=0) & Q(credit__gte=0), name="jl_non_negative"),
            models.CheckConstraint(condition=(Q(debit=0) & Q(credit__gt=0)) | (Q(credit=0) & Q(debit__gt=0)), name="jl_one_side"),
        ]
        indexes = [models.Index(fields=["account", "party"])]

    def save(self, *args, **kwargs):
        if self.pk:
            raise PermissionError("Journal lines are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Journal lines cannot be deleted.")
