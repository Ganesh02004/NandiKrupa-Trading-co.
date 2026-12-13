from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db.models.signals import post_migrate, post_save
from django.dispatch import receiver

from .models import UserProfile, Role


@receiver(post_migrate)
def setup_defaults(sender, **kwargs):
    if sender.name != "dashboard":  # run once, after the last app migrates
        return
    from .setup import run_setup
    run_setup()


@receiver(post_save, sender=get_user_model())
def create_profile(sender, instance, created, **kwargs):
    if created:
        role = Role.objects.filter(name="Owner / Admin").first() if instance.is_superuser else None
        UserProfile.objects.get_or_create(user=instance, defaults={"role": role})


@receiver(user_logged_in)
def on_login(sender, request, user, **kwargs):
    from . import audit
    audit.log("login", user, user=user, model="auth.User")


@receiver(user_logged_out)
def on_logout(sender, request, user, **kwargs):
    if user:
        from . import audit
        audit.log("logout", user, user=user, model="auth.User")


@receiver(user_login_failed)
def on_login_failed(sender, credentials, request=None, **kwargs):
    from .models import AuditLog
    AuditLog.objects.create(action="login_failed", username=str(credentials.get("username", ""))[:150],
                            model="auth.User", ip_address=request.META.get("REMOTE_ADDR") if request else None)
