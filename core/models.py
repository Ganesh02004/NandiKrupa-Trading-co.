from django.conf import settings
from django.db import models, transaction
from django.utils.translation import gettext_lazy as _, get_language

# ---------------------------------------------------------------------------
# Modules and access levels (Salesforce-style "profiles" editable in Setup)
# ---------------------------------------------------------------------------
MODULES = [
    ("dashboard", _("Dashboard")),
    ("parties", _("Parties")),
    ("inventory", _("Products & Inventory")),
    ("purchases", _("Purchases")),
    ("sales", _("Sales")),
    ("cashbank", _("Cash & Bank")),
    ("income_expense", _("Expenses & Income")),
    ("loans", _("Vendor Loans")),
    ("accounting", _("Accounting")),
    ("reports", _("Reports")),
    ("settings", _("Settings")),
    ("users", _("User Management")),
]
MODULE_KEYS = [m[0] for m in MODULES]

NONE, VIEW, EDIT, FULL = 0, 1, 2, 3
LEVELS = [
    (NONE, _("No access")),
    (VIEW, _("View")),
    (EDIT, _("Create & edit")),
    (FULL, _("Full (post, reverse)")),
]


class Role(models.Model):
    name = models.CharField(_("Role name"), max_length=80, unique=True)
    description = models.CharField(_("Description"), max_length=255, blank=True)
    permissions = models.JSONField(default=dict, help_text="module -> level")
    is_system = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def level(self, module):
        try:
            return int(self.permissions.get(module, NONE))
        except (TypeError, ValueError):
            return NONE


class UserProfile(models.Model):
    THEMES = [("light", _("Light")), ("dark", _("Dark"))]
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    role = models.ForeignKey(Role, null=True, blank=True, on_delete=models.SET_NULL, verbose_name=_("Role"))
    language = models.CharField(_("Language"), max_length=8, default="en", choices=settings.LANGUAGES)
    theme = models.CharField(_("Theme"), max_length=8, default="light", choices=THEMES)
    phone = models.CharField(_("Phone"), max_length=30, blank=True)

    def __str__(self):
        return f"Profile of {self.user}"


def user_level(user, module):
    """Access level of a user for a module. Superusers have full access."""
    if not user or not user.is_authenticated or not user.is_active:
        return NONE
    if user.is_superuser:
        return FULL
    profile = getattr(user, "profile", None)
    if profile is None or profile.role is None:
        return NONE
    return profile.role.level(module)


def user_can(user, module, level=VIEW):
    return user_level(user, module) >= level


# ---------------------------------------------------------------------------
# Business settings (single row)
# ---------------------------------------------------------------------------
class BusinessSettings(models.Model):
    DATE_FORMATS = [("d-m-Y", "31-12-2026"), ("d/m/Y", "31/12/2026"), ("Y-m-d", "2026-12-31"), ("d M Y", "31 Dec 2026")]
    COSTING = [("WAVG", _("Weighted average"))]
    DAY_COUNT = [("ACT365", "Actual/365"), ("ACT366", "Actual/366"), ("30360", "30/360")]
    ALLOCATION = [("INTEREST_FIRST", _("Interest first")), ("PRINCIPAL_FIRST", _("Principal first"))]

    business_name = models.CharField(_("Business name"), max_length=150, default="My Business")
    address = models.TextField(_("Address"), blank=True)
    phone = models.CharField(_("Phone"), max_length=30, blank=True)
    email = models.EmailField(_("Email"), blank=True)
    logo = models.FileField(_("Logo"), upload_to="logo/", blank=True)
    currency_code = models.CharField(_("Currency code"), max_length=3, default="INR")
    currency_symbol = models.CharField(_("Currency symbol"), max_length=5, default="₹")
    currency_decimals = models.PositiveSmallIntegerField(_("Currency decimal places"), default=2)
    indian_number_format = models.BooleanField(_("Indian digit grouping (1,00,000)"), default=True)
    timezone = models.CharField(_("Timezone"), max_length=50, default="Asia/Kolkata")
    date_format = models.CharField(_("Date format"), max_length=10, choices=DATE_FORMATS, default="d-m-Y")
    fy_start_month = models.PositiveSmallIntegerField(_("Financial year start month"), default=4)
    tax_enabled = models.BooleanField(_("Enable tax fields"), default=False)
    costing_method = models.CharField(_("Inventory costing method"), max_length=8, choices=COSTING, default="WAVG")
    allow_negative_stock = models.BooleanField(_("Allow negative stock (with warning)"), default=False)
    loan_default_day_count = models.CharField(_("Default loan day count"), max_length=8, choices=DAY_COUNT, default="ACT365")
    loan_default_allocation = models.CharField(_("Default repayment allocation"), max_length=20, choices=ALLOCATION, default="INTEREST_FIRST")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Business settings")

    def __str__(self):
        return self.business_name

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Business settings cannot be deleted.")

    @classmethod
    def get(cls):
        obj, _created = cls.objects.get_or_create(pk=1)
        return obj


# ---------------------------------------------------------------------------
# Document numbering
# ---------------------------------------------------------------------------
class DocumentSequence(models.Model):
    key = models.CharField(_("Document type"), max_length=40, unique=True)
    label = models.CharField(_("Name"), max_length=80)
    prefix = models.CharField(_("Prefix"), max_length=20, blank=True)
    next_number = models.PositiveIntegerField(_("Next number"), default=1)
    padding = models.PositiveSmallIntegerField(_("Digits"), default=5)

    class Meta:
        ordering = ["label"]

    def __str__(self):
        return self.label

    def preview(self):
        return f"{self.prefix}{str(self.next_number).zfill(self.padding)}"

    @classmethod
    def next(cls, key, default_prefix="", label=None):
        """Atomically take the next number (row is locked until commit)."""
        with transaction.atomic():
            seq, _c = cls.objects.select_for_update().get_or_create(
                key=key, defaults={"prefix": default_prefix, "label": label or key.title()}
            )
            number = seq.preview()
            seq.next_number += 1
            seq.save(update_fields=["next_number"])
            return number


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------
class AuditLog(models.Model):
    ACTIONS = [
        ("create", _("Created")), ("update", _("Updated")), ("delete", _("Deleted")),
        ("post", _("Posted")), ("reverse", _("Reversed")), ("login", _("Logged in")),
        ("logout", _("Logged out")), ("login_failed", _("Login failed")),
        ("permission", _("Permission change")), ("settings", _("Settings change")),
    ]
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    username = models.CharField(max_length=150, blank=True)
    action = models.CharField(max_length=20, choices=ACTIONS, db_index=True)
    model = models.CharField(max_length=80, blank=True, db_index=True)
    object_id = models.CharField(max_length=40, blank=True, db_index=True)
    object_repr = models.CharField(max_length=255, blank=True)
    changes = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-timestamp", "-id"]

    def save(self, *args, **kwargs):
        if self.pk:
            raise PermissionError("Audit records cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Audit records cannot be deleted.")


# ---------------------------------------------------------------------------
# Custom fields defined from the UI (no code changes needed)
# ---------------------------------------------------------------------------
CUSTOM_FIELD_ENTITIES = [
    ("party", _("Party")),
    ("financial_account", _("Cash/Bank account")),
]


class CustomField(models.Model):
    TYPES = [
        ("text", _("Text")), ("textarea", _("Long text")), ("number", _("Whole number")),
        ("decimal", _("Decimal number")), ("date", _("Date")), ("checkbox", _("Checkbox")),
        ("select", _("Picklist")), ("email", _("Email")), ("phone", _("Phone")), ("url", _("Website")),
    ]
    entity = models.CharField(_("Object"), max_length=40, choices=CUSTOM_FIELD_ENTITIES)
    key = models.SlugField(_("API name"), max_length=50, help_text=_("Letters, numbers and underscores only. Cannot be changed later."))
    label_en = models.CharField(_("Label (English)"), max_length=100)
    label_kn = models.CharField(_("Label (Kannada)"), max_length=100, blank=True)
    field_type = models.CharField(_("Field type"), max_length=12, choices=TYPES, default="text")
    choices = models.TextField(_("Picklist values"), blank=True, help_text=_("One value per line"))
    required = models.BooleanField(_("Required"), default=False)
    help_text = models.CharField(_("Help text"), max_length=200, blank=True)
    show_in_list = models.BooleanField(_("Show as column in list view"), default=False)
    order = models.PositiveIntegerField(_("Display order"), default=10)
    is_active = models.BooleanField(_("Active"), default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["entity", "order", "id"]
        constraints = [models.UniqueConstraint(fields=["entity", "key"], name="uniq_custom_field_key")]

    def __str__(self):
        return f"{self.get_entity_display()}: {self.label}"

    @property
    def label(self):
        if get_language() == "kn" and self.label_kn:
            return self.label_kn
        return self.label_en

    def choice_list(self):
        return [c.strip() for c in self.choices.splitlines() if c.strip()]

    @classmethod
    def for_entity(cls, entity, active_only=True):
        qs = cls.objects.filter(entity=entity)
        return qs.filter(is_active=True) if active_only else qs
