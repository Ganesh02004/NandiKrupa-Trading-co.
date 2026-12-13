from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Sum, Q
from django.db.models.functions import Coalesce
from django.utils.translation import gettext_lazy as _

ZERO = Decimal("0.00")


class Party(models.Model):
    OPENING_TYPES = [("NONE", _("No opening balance")), ("RECEIVABLE", _("They owe us (receivable)")),
                     ("PAYABLE", _("We owe them (payable)"))]

    code = models.CharField(_("Party code"), max_length=30, unique=True, blank=True,
                            help_text=_("Leave empty to generate automatically."))
    name = models.CharField(_("Party name"), max_length=150, db_index=True)
    is_customer = models.BooleanField(_("Customer"), default=False, db_index=True)
    is_supplier = models.BooleanField(_("Supplier"), default=False, db_index=True)
    is_lender = models.BooleanField(_("Lender"), default=False, db_index=True)
    is_other = models.BooleanField(_("Other"), default=False)
    contact_person = models.CharField(_("Contact person"), max_length=120, blank=True)
    phone = models.CharField(_("Phone"), max_length=30, blank=True, db_index=True)
    email = models.EmailField(_("Email"), blank=True)
    address = models.TextField(_("Address"), blank=True)
    city = models.CharField(_("City"), max_length=80, blank=True)
    state = models.CharField(_("State"), max_length=80, blank=True)
    pincode = models.CharField(_("PIN code"), max_length=12, blank=True)
    tax_id = models.CharField(_("Tax / GST number"), max_length=30, blank=True)
    credit_days = models.PositiveIntegerField(_("Credit period (days)"), default=0)
    opening_type = models.CharField(_("Opening balance type"), max_length=12, choices=OPENING_TYPES, default="NONE")
    opening_balance = models.DecimalField(_("Opening balance amount"), max_digits=18, decimal_places=2, default=ZERO)
    opening_date = models.DateField(_("Opening balance date"), null=True, blank=True)
    opening_entry = models.ForeignKey("accounting.JournalEntry", null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+", editable=False)
    notes = models.TextField(_("Notes"), blank=True)
    is_active = models.BooleanField(_("Active"), default=True, db_index=True)
    custom_data = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+", editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "parties"

    def __str__(self):
        return f"{self.name} ({self.code})" if self.code else self.name

    def delete(self, *args, **kwargs):
        if self.journal_lines.exists():
            raise PermissionError("A party with posted transactions cannot be deleted. Mark it inactive instead.")
        return super().delete(*args, **kwargs)

    @property
    def roles(self):
        out = []
        if self.is_customer:
            out.append(("customer", _("Customer")))
        if self.is_supplier:
            out.append(("supplier", _("Supplier")))
        if self.is_lender:
            out.append(("lender", _("Lender")))
        if self.is_other:
            out.append(("other", _("Other")))
        return out

    # --- balances from the ledger (single source of truth) -----------------
    def _sum(self, key, as_of=None):
        from accounting.models import Account, JournalLine
        acct = Account.by_key(key)
        qs = JournalLine.objects.filter(party=self, account_id__in=acct.descendant_ids())
        if as_of:
            qs = qs.filter(entry__date__lte=as_of)
        agg = qs.aggregate(d=Coalesce(Sum("debit"), ZERO), c=Coalesce(Sum("credit"), ZERO))
        return agg["d"], agg["c"]

    def receivable(self, as_of=None):
        d, c = self._sum("ar", as_of)
        return d - c

    def payable(self, as_of=None):
        d, c = self._sum("ap", as_of)
        return c - d

    def loan_principal(self, as_of=None):
        d, c = self._sum("loan_principal", as_of)
        return c - d

    def interest_payable(self, as_of=None):
        d, c = self._sum("interest_payable", as_of)
        return c - d
