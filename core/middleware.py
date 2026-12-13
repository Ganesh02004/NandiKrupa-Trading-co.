import threading

_local = threading.local()


def get_current_request():
    return getattr(_local, "request", None)


class CurrentUserMiddleware:
    """Keeps the current request available for audit logging."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        _local.request = request
        try:
            return self.get_response(request)
        finally:
            _local.request = None


class UserLanguageMiddleware:
    """Signed-in users get the language saved in their profile (set from the header switch)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.utils import translation
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            profile = getattr(user, "profile", None)
            if profile and profile.language:
                translation.activate(profile.language)
                request.LANGUAGE_CODE = profile.language
        response = self.get_response(request)
        response.headers.setdefault("Content-Language", translation.get_language())
        return response


class FirstRunMiddleware:
    """Until the first admin account exists, every page goes to the first-run screen."""

    _has_users = False

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not FirstRunMiddleware._has_users:
            from django.contrib.auth import get_user_model
            from django.shortcuts import redirect
            if get_user_model().objects.exists():
                FirstRunMiddleware._has_users = True
            elif not request.path.startswith(("/welcome/", "/static/", "/lang/")):
                return redirect("first_run")
        return self.get_response(request)
