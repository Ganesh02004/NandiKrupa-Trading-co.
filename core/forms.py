import re

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.utils.translation import gettext_lazy as _

from .customfields import StyledFormMixin
from .models import BusinessSettings, CustomField, DocumentSequence, Role, MODULES, LEVELS

User = get_user_model()

ALLOWED_LOGO = (".png", ".jpg", ".jpeg", ".gif", ".webp")


class BusinessSettingsForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = BusinessSettings
        exclude = ["updated_at", "costing_method"]
        widgets = {"address": forms.Textarea(attrs={"rows": 3}),
                   "fy_start_month": forms.Select(choices=[(i, i) for i in range(1, 13)])}

    def clean_logo(self):
        f = self.cleaned_data.get("logo")
        if f and hasattr(f, "name") and not f.name.lower().endswith(ALLOWED_LOGO):
            raise forms.ValidationError(_("Upload a PNG, JPG, GIF or WEBP image."))
        if f and hasattr(f, "size") and f.size > 2 * 1024 * 1024:
            raise forms.ValidationError(_("Logo must be smaller than 2 MB."))
        return f

    def clean_currency_decimals(self):
        v = self.cleaned_data["currency_decimals"]
        if v > 4:
            raise forms.ValidationError(_("Use 0 to 4 decimal places."))
        return v


class UserCreateForm(StyledFormMixin, forms.ModelForm):
    password1 = forms.CharField(label=_("Password"), widget=forms.PasswordInput)
    password2 = forms.CharField(label=_("Confirm password"), widget=forms.PasswordInput)
    role = forms.ModelChoiceField(label=_("Role"), queryset=Role.objects.all(), required=False)

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "email", "is_active"]

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p1 != p2:
            self.add_error("password2", _("Passwords do not match."))
        elif p1:
            try:
                validate_password(p1, self.instance)
            except forms.ValidationError as e:
                self.add_error("password1", e)
        return data


class UserEditForm(StyledFormMixin, forms.ModelForm):
    role = forms.ModelChoiceField(label=_("Role"), queryset=Role.objects.all(), required=False)

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "is_active", "is_superuser"]
        labels = {"is_superuser": _("Administrator (full access to everything)")}


class PasswordResetForm(StyledFormMixin, forms.Form):
    password1 = forms.CharField(label=_("New password"), widget=forms.PasswordInput)
    password2 = forms.CharField(label=_("Confirm password"), widget=forms.PasswordInput)

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        data = super().clean()
        if data.get("password1") != data.get("password2"):
            raise forms.ValidationError(_("Passwords do not match."))
        validate_password(data.get("password1") or "", self.user)
        return data


class RoleForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Role
        fields = ["name", "description"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        perms = self.instance.permissions if self.instance and self.instance.pk else {}
        for key, label in MODULES:
            self.fields[f"perm_{key}"] = forms.TypedChoiceField(
                label=label, choices=LEVELS, coerce=int, initial=perms.get(key, 0),
                widget=forms.Select(attrs={"class": "form-select form-select-sm"}))

    def module_fields(self):
        return [self[f"perm_{k}"] for k, _l in MODULES]

    def save(self, commit=True):
        role = super().save(commit=False)
        role.permissions = {k: self.cleaned_data[f"perm_{k}"] for k, _l in MODULES}
        if commit:
            role.save()
        return role


class CustomFieldForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = CustomField
        fields = ["entity", "label_en", "label_kn", "key", "field_type", "choices", "required",
                  "help_text", "show_in_list", "order", "is_active"]
        widgets = {"choices": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["key"].required = False
        if self.instance.pk:
            self.fields["key"].disabled = True
            self.fields["entity"].disabled = True

    def clean_key(self):
        if self.instance.pk:
            return self.instance.key
        key = (self.cleaned_data.get("key") or "").strip().lower()
        if not key:
            key = re.sub(r"[^a-z0-9]+", "_", (self.data.get("label_en") or "").lower()).strip("_")
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,49}", key or ""):
            raise forms.ValidationError(_("Start with a letter; use only letters, numbers and underscores."))
        return key

    def clean(self):
        data = super().clean()
        if data.get("field_type") == "select" and not [c for c in (data.get("choices") or "").splitlines() if c.strip()]:
            self.add_error("choices", _("Add at least one picklist value."))
        entity, key = data.get("entity") or self.instance.entity, data.get("key")
        if key and CustomField.objects.filter(entity=entity, key=key).exclude(pk=self.instance.pk).exists():
            self.add_error("key", _("A field with this API name already exists."))
        return data


class SequenceForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = DocumentSequence
        fields = ["label", "prefix", "next_number", "padding"]

    def clean_padding(self):
        v = self.cleaned_data["padding"]
        if not 1 <= v <= 10:
            raise forms.ValidationError(_("Use 1 to 10 digits."))
        return v

    def clean_next_number(self):
        v = self.cleaned_data["next_number"]
        if self.instance.pk and v < self.instance.next_number:
            raise forms.ValidationError(_("The next number cannot be lowered (it would create duplicate numbers)."))
        return v


class FirstRunForm(StyledFormMixin, forms.Form):
    business_name = forms.CharField(label=_("Business name"), max_length=150)
    full_name = forms.CharField(label=_("Your name"), max_length=150, required=False)
    username = forms.CharField(label=_("Username"), max_length=150)
    email = forms.EmailField(label=_("Email"), required=False)
    password1 = forms.CharField(label=_("Password"), widget=forms.PasswordInput)
    password2 = forms.CharField(label=_("Confirm password"), widget=forms.PasswordInput)

    def clean_username(self):
        u = self.cleaned_data["username"].strip()
        if not re.fullmatch(r"[\w.@+-]+", u):
            raise forms.ValidationError(_("Use letters, numbers and @ . + - _ only."))
        return u

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p1 != p2:
            self.add_error("password2", _("Passwords do not match."))
        elif p1:
            try:
                validate_password(p1)
            except forms.ValidationError as e:
                self.add_error("password1", e)
        return data
