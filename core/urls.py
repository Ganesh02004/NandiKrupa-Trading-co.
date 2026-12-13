from django.urls import path

from . import views

app_name = "core"
urlpatterns = [
    path("", views.setup_home, name="setup_home"),
    path("theme/", views.set_theme, name="set_theme"),
    path("search/", views.global_search, name="search"),
    path("logo/", views.logo, name="logo"),
    path("business/", views.business_settings, name="business_settings"),
    path("users/", views.user_list, name="user_list"),
    path("users/new/", views.user_create, name="user_create"),
    path("users/<int:pk>/", views.user_edit, name="user_edit"),
    path("users/<int:pk>/password/", views.user_password, name="user_password"),
    path("roles/", views.role_list, name="role_list"),
    path("roles/new/", views.role_edit, name="role_create"),
    path("roles/<int:pk>/", views.role_edit, name="role_edit"),
    path("fields/", views.custom_field_list, name="custom_field_list"),
    path("fields/new/", views.custom_field_edit, name="custom_field_create"),
    path("fields/<int:pk>/", views.custom_field_edit, name="custom_field_edit"),
    path("numbering/", views.sequence_list, name="sequence_list"),
    path("numbering/<int:pk>/", views.sequence_edit, name="sequence_edit"),
    path("audit/", views.audit_list, name="audit_list"),
]
