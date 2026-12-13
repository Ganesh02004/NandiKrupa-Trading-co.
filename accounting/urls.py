from django.urls import path

from . import views

app_name = "accounting"
urlpatterns = [
    path("cash-bank/", views.fa_list, name="fa_list"),
    path("cash-bank/new/", views.fa_create, name="fa_create"),
    path("cash-bank/<int:pk>/", views.fa_detail, name="fa_detail"),
    path("cash-bank/<int:pk>/edit/", views.fa_edit, name="fa_edit"),
    path("journals/", views.journal_list, name="journal_list"),
    path("journals/new/", views.journal_create, name="journal_create"),
    path("journals/<int:pk>/", views.journal_detail, name="journal_detail"),
    path("journals/<int:pk>/reverse/", views.journal_reverse, name="journal_reverse"),
    path("accounts/", views.account_list, name="account_list"),
    path("accounts/new/", views.account_edit, name="account_create"),
    path("accounts/<int:pk>/", views.account_edit, name="account_edit"),
    path("reports/trial-balance/", views.trial_balance, name="trial_balance"),
]
