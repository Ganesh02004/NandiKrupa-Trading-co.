"""Adds UI-defined custom fields to any Django form and stores values in `custom_data`."""
import datetime
from decimal import Decimal

from django import forms

from .models import CustomField

PREFIX = "cf_"


def build_field(cf: CustomField):
    common = {"label": cf.label, "required": cf.required, "help_text": cf.help_text}
    t = cf.field_type
    if t == "textarea":
        return forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), **common)
    if t == "number":
        return forms.IntegerField(**common)
    if t == "decimal":
        return forms.DecimalField(max_digits=18, decimal_places=4, **common)
    if t == "date":
        return forms.DateField(widget=forms.DateInput(attrs={"type": "date"}), **common)
    if t == "checkbox":
        common["required"] = False
        return forms.BooleanField(**common)
    if t == "select":
        choices = [("", "---------")] + [(c, c) for c in cf.choice_list()]
        return forms.ChoiceField(choices=choices, **common)
    if t == "email":
        return forms.EmailField(**common)
    if t == "url":
        return forms.URLField(**common)
    if t == "phone":
        return forms.CharField(max_length=30, **common)
    return forms.CharField(max_length=255, **common)


def _to_python(cf, raw):
    if raw in (None, ""):
        return None
    if cf.field_type == "date" and isinstance(raw, str):
        return datetime.date.fromisoformat(raw)
    if cf.field_type == "decimal":
        return Decimal(str(raw))
    return raw


def _to_json(value):
    if isinstance(value, datetime.date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


class CustomFieldsMixin:
    """Mixin for ModelForms whose model has a `custom_data` JSONField."""

    custom_entity = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.custom_fields = list(CustomField.for_entity(self.custom_entity))
        data = (getattr(self.instance, "custom_data", None) or {}) if self.instance else {}
        for cf in self.custom_fields:
            name = PREFIX + cf.key
            self.fields[name] = build_field(cf)
            if cf.key in data:
                self.initial[name] = _to_python(cf, data[cf.key])

    def custom_bound_fields(self):
        return [self[PREFIX + cf.key] for cf in self.custom_fields]

    def standard_bound_fields(self):
        return [bf for bf in self if not bf.name.startswith(PREFIX)]

    def save(self, commit=True):
        obj = super().save(commit=False)
        data = dict(obj.custom_data or {})
        for cf in self.custom_fields:
            data[cf.key] = _to_json(self.cleaned_data.get(PREFIX + cf.key))
        obj.custom_data = data
        if commit:
            obj.save()
            self.save_m2m()
        return obj


def style_form(form):
    """Apply Bootstrap classes to every widget."""
    for field in form.fields.values():
        w = field.widget
        if isinstance(w, forms.CheckboxInput):
            w.attrs.setdefault("class", "form-check-input")
        elif isinstance(w, (forms.Select, forms.SelectMultiple)):
            w.attrs.setdefault("class", "form-select")
        elif isinstance(w, forms.CheckboxSelectMultiple):
            pass
        else:
            w.attrs.setdefault("class", "form-control")
    return form


class StyledFormMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_form(self)
