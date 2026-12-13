from django.contrib.auth import views as auth_views
from django.urls import include, path

from core import views as core_views

urlpatterns = [
    path("login/", core_views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("welcome/", core_views.first_run, name="first_run"),
    path("lang/", core_views.set_language, name="set_language"),
    path("", include("dashboard.urls")),
    path("setup/", include("core.urls")),
    path("parties/", include("parties.urls")),
    path("accounting/", include("accounting.urls")),
]

handler403 = "core.errors.forbidden"
handler404 = "core.errors.not_found"
handler500 = "core.errors.server_error"
