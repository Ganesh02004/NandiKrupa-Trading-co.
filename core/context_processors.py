from django.urls import reverse
from django.utils.translation import gettext as _

from .models import BusinessSettings, user_level, MODULE_KEYS


def erp(request):
    biz = BusinessSettings.get()
    user = getattr(request, "user", None)
    perms = {m: user_level(user, m) for m in MODULE_KEYS} if user and user.is_authenticated else {}
    theme = "light"
    if user and user.is_authenticated and hasattr(user, "profile"):
        theme = user.profile.theme
    nav = [
        ("dashboard", _("Dashboard"), "bi-speedometer2", "dashboard:home", True),
        ("parties", _("Parties"), "bi-people", "parties:list", True),
        ("inventory", _("Products & Inventory"), "bi-box-seam", None, False),
        ("purchases", _("Purchases"), "bi-cart-plus", None, False),
        ("sales", _("Sales"), "bi-receipt", None, False),
        ("cashbank", _("Cash & Bank"), "bi-bank", "accounting:fa_list", True),
        ("income_expense", _("Expenses & Income"), "bi-wallet2", None, False),
        ("loans", _("Vendor Loans"), "bi-cash-coin", None, False),
        ("accounting", _("Journals"), "bi-journal-text", "accounting:journal_list", True),
        ("reports", _("Reports"), "bi-bar-chart-line", "accounting:trial_balance", True),
    ]
    nav_items = []
    for key, label, icon, url_name, ready in nav:
        if perms.get(key, 0) < 1:
            continue
        nav_items.append({"key": key, "label": label, "icon": icon,
                          "url": reverse(url_name) if url_name else None, "ready": ready})
    active = ""
    rm = getattr(request, "resolver_match", None)
    if rm:
        if rm.app_name == "accounting":
            name = rm.url_name or ""
            active = "cashbank" if name.startswith("fa_") else ("reports" if name == "trial_balance" else "accounting")
        elif rm.app_name == "core":
            active = "setup"
        else:
            active = rm.app_name
    return {
        "active_nav": active,
        "biz": biz,
        "access": perms,
        "nav_items": nav_items,
        "current_theme": theme,
        "can_setup": perms.get("settings", 0) >= 1 or perms.get("users", 0) >= 1,
    }
