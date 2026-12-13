from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase

from accounting import services
from accounting.models import FinancialAccount
from .models import AuditLog, BusinessSettings, CustomField, DocumentSequence, Role, UserProfile
from .templatetags.erp import format_amount


class FormattingTests(TestCase):
    def test_indian_grouping(self):
        self.assertEqual(format_amount(Decimal("100000")), "1,00,000.00")
        self.assertEqual(format_amount(Decimal("12345678.5")), "1,23,45,678.50")
        self.assertEqual(format_amount(Decimal("-999.995")), "-1,000.00")
        self.assertEqual(format_amount(Decimal("1234567"), indian=False), "1,234,567.00")


class SequenceTests(TestCase):
    def test_next_and_no_lowering(self):
        self.assertEqual(DocumentSequence.next("party"), "P-00001")
        self.assertEqual(DocumentSequence.next("party"), "P-00002")
        admin = User.objects.create_superuser("admin", "a@a.com", "Pass@12345")
        self.client.force_login(admin)
        seq = DocumentSequence.objects.get(key="party")
        r = self.client.post(f"/setup/numbering/{seq.pk}/", {"label": "Party codes", "prefix": "C-", "next_number": "1", "padding": "5"})
        self.assertEqual(r.status_code, 200)  # rejected
        self.client.post(f"/setup/numbering/{seq.pk}/", {"label": "Party codes", "prefix": "C-", "next_number": "50", "padding": "4"})
        self.assertEqual(DocumentSequence.next("party"), "C-0050")


class AccessTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("acc", password="Pass@12345")

    def _role(self, name):
        UserProfile.objects.filter(user=self.u).update(role=Role.objects.get(name=name))
        self.client.force_login(self.u)

    def test_login_required(self):
        r = self.client.get("/parties/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login/", r["Location"])

    def test_no_role_no_access(self):
        self.client.force_login(self.u)
        self.assertEqual(self.client.get("/parties/").status_code, 403)

    def test_accountant(self):
        self._role("Accountant")
        self.assertEqual(self.client.get("/parties/").status_code, 200)
        self.assertEqual(self.client.get("/accounting/cash-bank/").status_code, 200)
        self.assertEqual(self.client.get("/setup/users/").status_code, 403)
        self.assertEqual(self.client.get("/setup/business/").status_code, 403)

    def test_read_only_cannot_create(self):
        self._role("Read-only User")
        self.assertEqual(self.client.get("/parties/").status_code, 200)
        self.assertEqual(self.client.get("/parties/new/").status_code, 403)

    def test_role_matrix_edit_from_ui(self):
        admin = User.objects.create_superuser("admin", "a@a.com", "Pass@12345")
        self.client.force_login(admin)
        role = Role.objects.get(name="Read-only User")
        data = {"name": role.name, "description": "x"}
        data.update({f"perm_{k}": str(v) for k, v in role.permissions.items()})
        data["perm_parties"] = "2"
        self.client.post(f"/setup/roles/{role.pk}/", data)
        role.refresh_from_db()
        self.assertEqual(role.permissions["parties"], 2)
        self.assertTrue(AuditLog.objects.filter(action="permission", object_id=str(role.pk)).exists())
        self._role("Read-only User")
        self.assertEqual(self.client.get("/parties/new/").status_code, 200)

    def test_user_create_from_ui(self):
        admin = User.objects.create_superuser("admin", "a@a.com", "Pass@12345")
        self.client.force_login(admin)
        r = self.client.post("/setup/users/new/", {"username": "staff1", "password1": "Strong#Pass99", "password2": "Strong#Pass99",
                                                   "role": Role.objects.get(name="Accountant").pk, "is_active": "on"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(User.objects.get(username="staff1").profile.role.name, "Accountant")
        self.assertTrue(self.client.login(username="staff1", password="Strong#Pass99"))


class CustomFieldUITests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", "a@a.com", "Pass@12345")
        self.client.force_login(self.admin)

    def test_create_field_from_ui_and_use_on_bank_account(self):
        r = self.client.post("/setup/fields/new/", {"entity": "financial_account", "label_en": "Branch manager", "label_kn": "ಶಾಖಾ ವ್ಯವಸ್ಥಾಪಕ",
                                                    "key": "", "field_type": "text", "order": "10", "is_active": "on"})
        self.assertEqual(r.status_code, 302)
        cf = CustomField.objects.get()
        self.assertEqual(cf.key, "branch_manager")
        r = self.client.post("/accounting/cash-bank/new/", {"name": "Canara Bank", "account_type": "CURRENT", "opening_balance": "0",
                                                           "opening_date": "2026-04-01", "is_active": "on", "cf_branch_manager": "Shetty"})
        self.assertEqual(r.status_code, 302)
        fa = FinancialAccount.objects.get()
        self.assertEqual(fa.custom_data["branch_manager"], "Shetty")
        self.assertContains(self.client.get(f"/accounting/cash-bank/{fa.pk}/"), "Shetty")

    def test_picklist_needs_values_and_key_unique(self):
        r = self.client.post("/setup/fields/new/", {"entity": "party", "label_en": "Grade", "key": "grade", "field_type": "select", "order": "1"})
        self.assertEqual(r.status_code, 200)
        CustomField.objects.create(entity="party", key="grade", label_en="Grade")
        r = self.client.post("/setup/fields/new/", {"entity": "party", "label_en": "Grade 2", "key": "grade", "field_type": "text", "order": "1"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(CustomField.objects.count(), 1)


class LanguageThemeTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", "a@a.com", "Pass@12345")
        self.client.force_login(self.admin)

    def test_switch_to_kannada(self):
        self.client.post("/lang/", {"language": "kn", "next": "/"})
        self.admin.profile.refresh_from_db()
        self.assertEqual(self.admin.profile.language, "kn")
        r = self.client.get("/")
        self.assertContains(r, 'lang="kn"')
        self.assertContains(r, "ಡ್ಯಾಶ್‌ಬೋರ್ಡ್")
        self.client.post("/lang/", {"language": "en", "next": "/"})
        self.assertContains(self.client.get("/"), "Dashboard")

    def test_unsafe_next_ignored(self):
        r = self.client.post("/lang/", {"language": "en", "next": "https://evil.example.com/"})
        self.assertEqual(r["Location"], "/")

    def test_theme(self):
        self.client.post("/setup/theme/", {"theme": "dark"})
        self.assertContains(self.client.get("/"), 'data-bs-theme="dark"')


class AuditTests(TestCase):
    def test_audit_immutable_and_login_logged(self):
        User.objects.create_user("bob", password="Pass@12345")
        self.client.post("/login/", {"username": "bob", "password": "wrong"})
        self.assertTrue(AuditLog.objects.filter(action="login_failed", username="bob").exists())
        a = AuditLog.objects.first()
        with self.assertRaises(PermissionError):
            a.save()
        with self.assertRaises(PermissionError):
            a.delete()


class DashboardTests(TestCase):
    def test_dashboard_figures(self):
        admin = User.objects.create_superuser("admin", "a@a.com", "Pass@12345")
        import datetime
        from django.utils import timezone
        services.create_financial_account(FinancialAccount(name="Bank", account_type="CURRENT", opening_balance=Decimal("50000"),
                                                           opening_date=timezone.localdate()), admin)
        self.client.force_login(admin)
        r = self.client.get("/")
        cards = {c["label"]: c["value"] for c in r.context["cards_balance"]}
        self.assertEqual(cards["Bank balance"], Decimal("50000.00"))
        self.assertEqual(cards["Cash in hand"], Decimal("0"))
        self.assertContains(r, "₹50,000.00")


class FirstRunTests(TestCase):
    def setUp(self):
        from .middleware import FirstRunMiddleware
        FirstRunMiddleware._has_users = False

    def tearDown(self):
        from .middleware import FirstRunMiddleware
        FirstRunMiddleware._has_users = False

    def test_first_run_flow(self):
        r = self.client.get("/parties/")
        self.assertRedirects(r, "/welcome/", fetch_redirect_response=False)
        r = self.client.post("/welcome/", {"business_name": "Sri Lakshmi Traders", "username": "owner",
                                           "password1": "Good#Pass2026", "password2": "Good#Pass2026"})
        self.assertRedirects(r, "/", fetch_redirect_response=False)
        self.assertTrue(User.objects.get(username="owner").is_superuser)
        self.assertEqual(BusinessSettings.get().business_name, "Sri Lakshmi Traders")
        self.assertRedirects(self.client.get("/welcome/"), "/login/", fetch_redirect_response=False)
