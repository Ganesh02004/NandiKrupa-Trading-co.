from decimal import Decimal
import datetime

from .middleware import get_current_request
from .models import AuditLog


def _jsonable(value):
    if isinstance(value, (Decimal,)):
        return str(value)
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if hasattr(value, "pk"):
        return str(value)
    return value


def snapshot(instance, fields=None):
    """Plain dict of a model instance's concrete field values."""
    data = {}
    for f in instance._meta.concrete_fields:
        if fields and f.name not in fields:
            continue
        data[f.name] = _jsonable(getattr(instance, f.attname))
    return data


def diff(before, after):
    changes = {}
    for key in set(before) | set(after):
        if before.get(key) != after.get(key):
            changes[key] = {"from": before.get(key), "to": after.get(key)}
    return changes


def log(action, obj=None, changes=None, user=None, model=None, object_repr=None):
    request = get_current_request()
    if user is None and request is not None and getattr(request, "user", None) and request.user.is_authenticated:
        user = request.user
    ip = None
    if request is not None:
        ip = request.META.get("REMOTE_ADDR")
    return AuditLog.objects.create(
        user=user,
        username=getattr(user, "username", "") if user else "",
        action=action,
        model=model or (obj._meta.label if obj is not None else ""),
        object_id=str(obj.pk) if obj is not None and obj.pk is not None else "",
        object_repr=(object_repr or (str(obj) if obj is not None else ""))[:255],
        changes=_jsonable(changes or {}),
        ip_address=ip,
    )
