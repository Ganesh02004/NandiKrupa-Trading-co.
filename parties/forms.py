from django import forms
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from core.customfields import CustomFieldsMixin, StyledFormMixin
from core.models import BusinessSettings
from .models import Party


class PartyForm(StyledFormMixin, CustomFieldsMixin, forms.ModelForm):
    custom_entity = "party"

    class Meta:
        model = Party
        fields = ["name", "code", "is_customer", "is_supplier", "is_lender", "is_other",
                  "contact_person", "phone", "email", "address", "city", "state", "pincode", "tax_id",
                  "credit_days", "opening_type", "opening_balance", "opening_date", "notes", "is_active"]
        widgets = {
            "address": forms.Textarea(attrs={"rows": 2}),
            "notes": forms.Textarea(attrs={"rows": 3}),
            "opening_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not BusinessSettings.get().tax_enabled:
            self.fields.pop("tax_id")
        if self.instance.pk:
            self.fields["code"].disabled = True
            self.fields["code"].help_text = ""
        else:
            self.initial.setdefault("opening_date", timezone.localdate())

    def clean(self):
        data = super().clean()
        if not any(data.get(k) for k in ("is_customer", "is_supplier", "is_lender", "is_other")):
            raise forms.ValidationError(_("Choose at least one role (customer, supplier, lender or other)."))
        if data.get("opening_type") != "NONE":
            amt = data.get("opening_balance")
            if amt is None or amt <= 0:
                self.add_error("opening_balance", _("Enter an amount greater than zero."))
            if not data.get("opening_date"):
                self.add_error("opening_date", _("Enter the opening balance date."))
        code = data.get("code")
        if code and not self.instance.pk and Party.objects.filter(code__iexact=code).exists():
            self.add_error("code", _("This party code is already used."))
        return data
