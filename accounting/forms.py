from decimal import Decimal

from django import forms
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from core.customfields import CustomFieldsMixin, StyledFormMixin
from parties.models import Party
from .models import Account, FinancialAccount

ZERO = Decimal("0.00")


def postable_accounts():
    return Account.objects.filter(is_active=True, children__isnull=True).order_by("code")


class FinancialAccountForm(StyledFormMixin, CustomFieldsMixin, forms.ModelForm):
    custom_entity = "financial_account"

    class Meta:
        model = FinancialAccount
        fields = ["name", "account_type", "bank_name", "account_number", "ifsc",
                  "opening_balance", "opening_date", "is_active"]
        widgets = {"opening_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.initial.setdefault("opening_date", timezone.localdate())
        else:
            self.fields["account_type"].disabled = True
            self.fields["account_type"].help_text = _("Type cannot be changed after creation.")


class AccountForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Account
        fields = ["code", "name", "name_kn", "account_type", "parent", "description", "is_active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["parent"].queryset = Account.objects.exclude(pk=self.instance.pk).order_by("code")
        if self.instance.pk and self.instance.is_system:
            for f in ("code", "account_type", "parent"):
                self.fields[f].disabled = True

    def clean(self):
        data = super().clean()
        parent = data.get("parent")
        if parent and data.get("account_type") and parent.account_type != data["account_type"]:
            self.add_error("parent", _("Parent must be of the same type."))
        if parent and parent.lines.exists():
            self.add_error("parent", _("This account already has postings and cannot become a group."))
        return data


class JournalHeaderForm(StyledFormMixin, forms.Form):
    date = forms.DateField(label=_("Date"), widget=forms.DateInput(attrs={"type": "date"}), initial=timezone.localdate)
    description = forms.CharField(label=_("Description"), max_length=255)
    reference = forms.CharField(label=_("Reference"), max_length=60, required=False)
    idempotency_key = forms.CharField(widget=forms.HiddenInput, required=False)


class JournalLineForm(forms.Form):
    account = forms.ModelChoiceField(queryset=Account.objects.none(), required=False,
                                     widget=forms.Select(attrs={"class": "form-select form-select-sm"}))
    party = forms.ModelChoiceField(queryset=Party.objects.none(), required=False,
                                   widget=forms.Select(attrs={"class": "form-select form-select-sm"}))
    description = forms.CharField(max_length=255, required=False,
                                  widget=forms.TextInput(attrs={"class": "form-control form-control-sm"}))
    debit = forms.DecimalField(max_digits=18, decimal_places=2, required=False, min_value=0,
                               widget=forms.NumberInput(attrs={"class": "form-control form-control-sm text-end amt-debit", "step": "0.01"}))
    credit = forms.DecimalField(max_digits=18, decimal_places=2, required=False, min_value=0,
                                widget=forms.NumberInput(attrs={"class": "form-control form-control-sm text-end amt-credit", "step": "0.01"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["account"].queryset = postable_accounts()
        self.fields["party"].queryset = Party.objects.filter(is_active=True)

    def clean(self):
        data = super().clean()
        d, c = data.get("debit") or ZERO, data.get("credit") or ZERO
        if not data.get("account") and (d or c):
            raise forms.ValidationError(_("Choose an account."))
        if d and c:
            raise forms.ValidationError(_("Enter either a debit or a credit, not both."))
        acct = data.get("account")
        if acct and acct.system_key in ("ar", "ap") and not data.get("party") and (d or c):
            raise forms.ValidationError(_("Receivable/payable lines need a party."))
        return data


JournalLineFormSet = forms.formset_factory(JournalLineForm, extra=0, min_num=2, validate_min=True)


class ReverseForm(StyledFormMixin, forms.Form):
    reason = forms.CharField(label=_("Reason for reversal"), max_length=255)
    date = forms.DateField(label=_("Reversal date"), widget=forms.DateInput(attrs={"type": "date"}), initial=timezone.localdate)
