from django.contrib import messages
from django.contrib.auth import get_user_model, views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _, activate
from django.views.decorators.http import require_POST

from . import audit
from .forms import (BusinessSettingsForm, CustomFieldForm, PasswordResetForm, RoleForm, SequenceForm,
                    UserCreateForm, UserEditForm)
from .models import (AuditLog, BusinessSettings, CustomField, DocumentSequence, Role, UserProfile,
                     VIEW, EDIT, FULL, user_can, CUSTOM_FIELD_ENTITIES)
from .permissions import require

User = get_user_model()


class LoginView(auth_views.LoginView):
    template_name = "core/login.html"
    redirect_authenticated_user = True

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        for f in form.fields.values():
            f.widget.attrs["class"] = "form-control form-control-lg"
        return form


def _safe_next(request, fallback="/"):
    nxt = request.POST.get("next") or request.META.get("HTTP_REFERER") or fallback
    if not url_has_allowed_host_and_scheme(nxt, {request.get_host()}):
        nxt = fallback
    return nxt


@require_POST
def set_language(request):
    lang = request.POST.get("language", "en")
    if lang not in ("en", "kn"):
        lang = "en"
    if request.user.is_authenticated:
        UserProfile.objects.filter(user=request.user).update(language=lang)
    activate(lang)
    resp = HttpResponseRedirect(_safe_next(request))
    resp.set_cookie("django_language", lang, max_age=365 * 24 * 3600, samesite="Lax")
    return resp


@login_required
@require_POST
def set_theme(request):
    theme = request.POST.get("theme")
    if theme in ("light", "dark"):
        UserProfile.objects.filter(user=request.user).update(theme=theme)
    return JsonResponse({"ok": True, "theme": theme})


@login_required
def global_search(request):
    from parties.models import Party
    from accounting.models import JournalEntry, FinancialAccount
    q = (request.GET.get("q") or "").strip()
    results = {"parties": [], "journals": [], "accounts": []}
    if len(q) >= 2:
        if user_can(request.user, "parties"):
            results["parties"] = Party.objects.filter(
                Q(name__icontains=q) | Q(code__icontains=q) | Q(phone__icontains=q) | Q(email__icontains=q))[:10]
        if user_can(request.user, "accounting"):
            results["journals"] = JournalEntry.objects.filter(
                Q(number__icontains=q) | Q(reference__icontains=q) | Q(description__icontains=q))[:10]
        if user_can(request.user, "cashbank"):
            results["accounts"] = FinancialAccount.objects.filter(Q(name__icontains=q) | Q(bank_name__icontains=q))[:10]
    total = sum(len(v) for v in results.values())
    return render(request, "core/search.html", {"q": q, "results": results, "total": total})


@login_required
def logo(request):
    biz = BusinessSettings.get()
    if not biz.logo:
        raise Http404
    return FileResponse(biz.logo.open("rb"))


# ---------------------------------------------------------------------------
# Setup (Salesforce-style admin area)
# ---------------------------------------------------------------------------
@login_required
def setup_home(request):
    if not (user_can(request.user, "settings") or user_can(request.user, "users")):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied
    return render(request, "core/setup_home.html", {
        "user_count": User.objects.count(),
        "role_count": Role.objects.count(),
        "field_count": CustomField.objects.count(),
    })


@require("settings", VIEW)
def business_settings(request):
    biz = BusinessSettings.get()
    can_edit = user_can(request.user, "settings", EDIT)
    if request.method == "POST":
        if not can_edit:
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied
        before = audit.snapshot(biz)
        form = BusinessSettingsForm(request.POST, request.FILES, instance=biz)
        if form.is_valid():
            form.save()
            audit.log("settings", biz, changes=audit.diff(before, audit.snapshot(biz)))
            messages.success(request, _("Settings saved."))
            return redirect("core:business_settings")
    else:
        form = BusinessSettingsForm(instance=biz)
    return render(request, "core/business_settings.html", {"form": form, "can_edit": can_edit})


@require("users", VIEW)
def user_list(request):
    users = User.objects.select_related("profile__role").order_by("username")
    return render(request, "core/user_list.html", {"users": users})


@require("users", EDIT)
@transaction.atomic
def user_create(request):
    form = UserCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        user.set_password(form.cleaned_data["password1"])
        user.save()
        UserProfile.objects.update_or_create(user=user, defaults={"role": form.cleaned_data.get("role")})
        audit.log("create", user, changes={"username": user.username, "role": str(form.cleaned_data.get("role") or "")})
        messages.success(request, _("User created."))
        return redirect("core:user_list")
    return render(request, "core/form_page.html", {"form": form, "title": _("New user"), "back": reverse("core:user_list")})


@require("users", EDIT)
@transaction.atomic
def user_edit(request, pk):
    user = get_object_or_404(User, pk=pk)
    profile, _c = UserProfile.objects.get_or_create(user=user)
    if user.is_superuser and not request.user.is_superuser:
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied
    form = UserEditForm(request.POST or None, instance=user, initial={"role": profile.role})
    if not request.user.is_superuser:
        form.fields.pop("is_superuser")
    if request.method == "POST" and form.is_valid():
        before = {"is_active": user.is_active, "is_superuser": user.is_superuser, "role": str(profile.role or "")}
        if user == request.user and (not form.cleaned_data.get("is_active", True) or
                                     ("is_superuser" in form.cleaned_data and not form.cleaned_data["is_superuser"])):
            messages.error(request, _("You cannot deactivate or remove admin rights from your own account."))
            return redirect("core:user_edit", pk=pk)
        form.save()
        profile.role = form.cleaned_data.get("role")
        profile.save()
        after = {"is_active": user.is_active, "is_superuser": user.is_superuser, "role": str(profile.role or "")}
        audit.log("permission", user, changes=audit.diff(before, after))
        messages.success(request, _("User updated."))
        return redirect("core:user_list")
    return render(request, "core/form_page.html", {"form": form, "title": _("Edit user: %(u)s") % {"u": user.username},
                                                   "back": reverse("core:user_list")})


@require("users", EDIT)
def user_password(request, pk):
    user = get_object_or_404(User, pk=pk)
    if user.is_superuser and not request.user.is_superuser:
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied
    form = PasswordResetForm(user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user.set_password(form.cleaned_data["password1"])
        user.save()
        audit.log("permission", user, changes={"password": "reset"})
        messages.success(request, _("Password changed."))
        return redirect("core:user_list")
    return render(request, "core/form_page.html", {"form": form, "title": _("Set password: %(u)s") % {"u": user.username},
                                                   "back": reverse("core:user_list")})


@require("users", VIEW)
def role_list(request):
    from .models import MODULES
    return render(request, "core/role_list.html", {"roles": Role.objects.all(), "modules": MODULES})


@require("users", EDIT)
def role_edit(request, pk=None):
    role = get_object_or_404(Role, pk=pk) if pk else Role()
    form = RoleForm(request.POST or None, instance=role)
    if request.method == "POST" and form.is_valid():
        before = dict(role.permissions or {}) if pk else {}
        role = form.save()
        audit.log("permission", role, changes=audit.diff(before, role.permissions))
        messages.success(request, _("Role saved."))
        return redirect("core:role_list")
    return render(request, "core/role_form.html", {"form": form, "role": role})


@require("settings", VIEW)
def custom_field_list(request):
    entity = request.GET.get("object", "")
    fields = CustomField.objects.all()
    if entity:
        fields = fields.filter(entity=entity)
    return render(request, "core/custom_field_list.html", {"fields": fields, "entities": CUSTOM_FIELD_ENTITIES, "entity": entity})


@require("settings", EDIT)
def custom_field_edit(request, pk=None):
    cf = get_object_or_404(CustomField, pk=pk) if pk else CustomField(entity=request.GET.get("object", "party"))
    form = CustomFieldForm(request.POST or None, instance=cf)
    if request.method == "POST" and form.is_valid():
        before = audit.snapshot(cf) if pk else {}
        cf = form.save()
        audit.log("update" if pk else "create", cf, changes=audit.diff(before, audit.snapshot(cf)))
        messages.success(request, _("Field saved. It now appears on the form."))
        return redirect(reverse("core:custom_field_list") + f"?object={cf.entity}")
    return render(request, "core/custom_field_form.html", {"form": form, "cf": cf})


@require("settings", VIEW)
def sequence_list(request):
    return render(request, "core/sequence_list.html", {"sequences": DocumentSequence.objects.all()})


@require("settings", EDIT)
def sequence_edit(request, pk):
    seq = get_object_or_404(DocumentSequence, pk=pk)
    form = SequenceForm(request.POST or None, instance=seq)
    if request.method == "POST" and form.is_valid():
        before = audit.snapshot(seq)
        form.save()
        audit.log("settings", seq, changes=audit.diff(before, audit.snapshot(seq)))
        messages.success(request, _("Numbering saved."))
        return redirect("core:sequence_list")
    return render(request, "core/form_page.html", {"form": form, "title": _("Document numbering: %(s)s") % {"s": seq.label},
                                                   "back": reverse("core:sequence_list")})


@require("settings", VIEW)
def audit_list(request):
    qs = AuditLog.objects.select_related("user")
    q = request.GET.get("q", "").strip()
    action = request.GET.get("action", "")
    if q:
        qs = qs.filter(Q(object_repr__icontains=q) | Q(username__icontains=q) | Q(model__icontains=q))
    if action:
        qs = qs.filter(action=action)
    if request.GET.get("from"):
        qs = qs.filter(timestamp__date__gte=request.GET["from"])
    if request.GET.get("to"):
        qs = qs.filter(timestamp__date__lte=request.GET["to"])
    page = Paginator(qs, 50).get_page(request.GET.get("page"))
    return render(request, "core/audit_list.html", {"page": page, "actions": AuditLog.ACTIONS, "q": q, "action": action})


@transaction.atomic
def first_run(request):
    """Create the first administrator. Only works while no user exists."""
    from django.contrib.auth import login
    from .forms import FirstRunForm
    from .middleware import FirstRunMiddleware
    if User.objects.exists():
        return redirect("login")
    form = FirstRunForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        biz = BusinessSettings.get()
        biz.business_name = form.cleaned_data["business_name"]
        biz.save()
        user = User.objects.create_superuser(form.cleaned_data["username"], form.cleaned_data.get("email") or "",
                                             form.cleaned_data["password1"], first_name=form.cleaned_data.get("full_name") or "")
        FirstRunMiddleware._has_users = True
        login(request, user)
        audit.log("create", user, changes={"first_run": True}, user=user)
        messages.success(request, _("Welcome! Your ERP is ready."))
        return redirect("dashboard:home")
    return render(request, "core/first_run.html", {"form": form})
