from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .models import VIEW, EDIT, FULL, user_can  # noqa: F401


def require(module, level=VIEW):
    """View decorator: login + module access level, checked on the server."""

    def decorator(view):
        @login_required
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not user_can(request.user, module, level):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return wrapped

    return decorator
