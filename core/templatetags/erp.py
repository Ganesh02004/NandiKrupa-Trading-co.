from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

from django import template
from django.utils.safestring import mark_safe
from django.utils.html import format_html

from core.models import BusinessSettings

register = template.Library()


def _indian_group(int_part: str) -> str:
    if len(int_part) <= 3:
        return int_part
    last3 = int_part[-3:]
    rest = int_part[:-3]
    groups = []
    while len(rest) > 2:
        groups.insert(0, rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.insert(0, rest)
    return ",".join(groups + [last3])


def format_amount(value, decimals=2, indian=True):
    try:
        d = Decimal(value or 0)
    except (InvalidOperation, TypeError, ValueError):
        return str(value)
    q = Decimal(1).scaleb(-decimals)
    d = d.quantize(q, rounding=ROUND_HALF_UP)
    sign = "-" if d < 0 else ""
    d = abs(d)
    int_part, _, frac = f"{d:.{decimals}f}".partition(".")
    grouped = _indian_group(int_part) if indian else f"{int(int_part):,}"
    return f"{sign}{grouped}" + (f".{frac}" if decimals else "")


@register.filter
def money(value, symbol=True):
    biz = BusinessSettings.get()
    text = format_amount(value, biz.currency_decimals, biz.indian_number_format)
    if symbol in (True, "True", "yes", 1):
        if text.startswith("-"):
            return f"-{biz.currency_symbol}{text[1:]}"
        return f"{biz.currency_symbol}{text}"
    return text


@register.filter
def amount(value):
    return money(value, False)


@register.filter
def bizdate(value):
    if not value:
        return ""
    from django.utils.dateformat import format as dformat
    return dformat(value, BusinessSettings.get().date_format)


@register.filter
def get_item(d, key):
    if isinstance(d, dict):
        return d.get(key, "")
    return ""


@register.filter
def custom_value(obj, field):
    """Display value of a custom field on a record."""
    val = (obj.custom_data or {}).get(field.key, "")
    if field.field_type == "checkbox":
        return mark_safe('<i class="bi bi-check-square-fill text-success"></i>') if val else mark_safe('<i class="bi bi-square text-body-tertiary"></i>')
    if val in (None, ""):
        return ""
    if field.field_type == "url":
        return format_html('<a href="{}" target="_blank" rel="noopener noreferrer">{}</a>', val, val)
    if field.field_type == "email":
        return format_html('<a href="mailto:{}">{}</a>', val, val)
    return val


@register.simple_tag(takes_context=True)
def sort_link(context, field, label):
    request = context["request"]
    params = request.GET.copy()
    current = params.get("sort", "")
    new = f"-{field}" if current == field else field
    params["sort"] = new
    params.pop("page", None)
    icon = ""
    if current == field:
        icon = ' <i class="bi bi-caret-up-fill small"></i>'
    elif current == f"-{field}":
        icon = ' <i class="bi bi-caret-down-fill small"></i>'
    return format_html('<a class="sort-link" href="?{}">{}{}</a>', params.urlencode(), label, mark_safe(icon))


@register.simple_tag(takes_context=True)
def page_url(context, page):
    params = context["request"].GET.copy()
    params["page"] = page
    return "?" + params.urlencode()


@register.filter
def absval(value):
    try:
        return abs(Decimal(value))
    except (InvalidOperation, TypeError, ValueError):
        return value
