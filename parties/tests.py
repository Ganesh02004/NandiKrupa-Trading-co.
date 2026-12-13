import csv
import datetime
import io
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase

from accounting import ledger
from accounting.ledger import Line
from accounting.models import Account, JournalEntry
from core.audit import snapshot
from core.models import AuditLog, CustomField, Role, UserProfile
from . import services
from .models import Party

D = Decimal
DAY = datetime.date(2026, 4, 1)


class PartyServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser("admin", "a@a.com", "Pass@12345")

    def test_auto_code(self):
        p1 = services.create_party(Party(name="Ravi Traders", is_customer=True), self.user)
        p2 = services.create_party(Party(name="Kumar Agencies", is_supplier=True), self.user)
        self.assertEqual(p1.code, "P-00001")
        self.assertEqual(p2.code, "P-00002")

    def test_opening_receivable_and_payable(self):
        c = services.create_party(Party(name="Cust", is_customer=True, opening_type="RECEIVABLE",
                                        opening_balance=D("1500"), opening_date=DAY), self.user)
        s = services.create_party(Party(name="Supp", is_supplier=True, opening_type="PAYABLE",
                                        opening_balance=D("800.50"), opening_date=DAY), self.user)
        self.assertEqual(c.receivable(), D("1500.00"))
        self.assertEqual(c.payable(), D("0"))
        self.assertEqual(s.payable(), D("800.50"))
        self.assertEqual(Account.by_key("ar").balance(), D("1500.00"))
        self.assertEqual(Account.by_key("ap").balance(), D("800.50"))

    def test_change_opening_reverses_old(self):
        p = services.create_party(Party(name="Cust", is_customer=True, opening_type="RECEIVABLE",
                                        opening_balance=D("1000"), opening_date=DAY), self.user)
        before = snapshot(p)
        p.opening_balance = D("1200")
        services.update_party(p, before, self.user)
        self.assertEqual(p.receivable(), D("1200.00"))
        self.assertEqual(JournalEntry.objects.filter(source_type="party_opening", status="REVERSED").count(), 1)
        before = snapshot(p)
        p.opening_type = "NONE"
        services.update_party(p, before, self.user)
        self.assertEqual(p.receivable(), D("0.00"))

    def test_supplier_and_lender_kept_separate(self):
        p = services.create_party(Party(name="Shree Steel", is_supplier=True, is_lender=True, opening_type="PAYABLE",
                                        opening_balance=D("5000"), opening_date=DAY), self.user)
        # a loan posted to the loan liability account (Phase 4 will create these through the loan module)
        bank = Account.objects.create(code="1299", name="Test bank", account_type="ASSET", parent=Account.by_key("bank"))
        ledger.post(date=DAY, description="Loan received", lines=[
            Line(bank, debit=D("100000")), Line(Account.by_key("loan_principal"), credit=D("100000"), party=p)])
        self.assertEqual(p.payable(), D("5000.00"))
        self.assertEqual(p.loan_principal(), D("100000.00"))
        st = services.trade_statement(p)
        self.assertEqual(st["closing"], D("-5000.00"))  # loan not in trade statement

    def test_statement_running_balance(self):
        p = services.create_party(Party(name="Both", is_customer=True, is_supplier=True, opening_type="RECEIVABLE",
                                        opening_balance=D("1000"), opening_date=DAY), self.user)
        cash = Account.objects.create(code="1199", name="Till", account_type="ASSET", parent=Account.by_key("cash"))
        ledger.post(date=DAY + datetime.timedelta(days=5), description="Receipt", lines=[
            Line(cash, debit=D("400")), Line(Account.by_key("ar"), credit=D("400"), party=p)])
        st = services.trade_statement(p)
        self.assertEqual([r["balance"] for r in st["rows"]], [D("1000.00"), D("600.00")])
        st2 = services.trade_statement(p, start=DAY + datetime.timedelta(days=2))
        self.assertEqual(st2["opening"], D("1000.00"))
        self.assertEqual(st2["closing"], D("600.00"))

    def test_cannot_delete_party_with_postings(self):
        p = services.create_party(Party(name="X", is_customer=True, opening_type="RECEIVABLE",
                                        opening_balance=D("1"), opening_date=DAY), self.user)
        with self.assertRaises(PermissionError):
            p.delete()


class PartyViewTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", "a@a.com", "Pass@12345")
        self.client.force_login(self.admin)

    def _post(self, **extra):
        data = {"name": "Manjunath Stores", "is_customer": "on", "phone": "9876543210", "credit_days": "30",
                "opening_type": "RECEIVABLE", "opening_balance": "2500", "opening_date": "2026-04-01", "is_active": "on"}
        data.update(extra)
        return self.client.post("/parties/new/", data)

    def test_create_via_form(self):
        r = self._post()
        self.assertEqual(r.status_code, 302)
        p = Party.objects.get(name="Manjunath Stores")
        self.assertEqual(p.receivable(), D("2500.00"))
        self.assertTrue(AuditLog.objects.filter(action="create", model="parties.Party", object_id=str(p.pk)).exists())
        r = self.client.get(f"/parties/{p.pk}/?tab=statement")
        self.assertContains(r, "2,500.00")

    def test_role_required(self):
        r = self._post(is_customer="")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Party.objects.exists())

    def test_list_views_and_search(self):
        self._post()
        self._post(name="Ganesh Suppliers", is_customer="", is_supplier="on", opening_type="PAYABLE")
        r = self.client.get("/parties/?view=receivable")
        self.assertEqual([p.name for p in r.context["page"]], ["Manjunath Stores"])
        r = self.client.get("/parties/?view=payable")
        self.assertEqual([p.name for p in r.context["page"]], ["Ganesh Suppliers"])
        r = self.client.get("/parties/?q=ganesh")
        self.assertEqual(len(r.context["page"]), 1)
        r = self.client.get("/parties/?sort=-receivable")
        self.assertEqual(r.context["page"][0].name, "Manjunath Stores")

    def test_custom_field_end_to_end(self):
        CustomField.objects.create(entity="party", key="area", label_en="Area", label_kn="ಪ್ರದೇಶ",
                                   field_type="select", choices="North\nSouth", required=True, show_in_list=True)
        r = self.client.get("/parties/new/")
        self.assertContains(r, 'name="cf_area"')
        r = self._post()  # missing required custom field
        self.assertEqual(r.status_code, 200)
        r = self._post(cf_area="South")
        self.assertEqual(r.status_code, 302)
        p = Party.objects.get()
        self.assertEqual(p.custom_data["area"], "South")
        self.assertContains(self.client.get("/parties/"), "South")
        rows = list(csv.reader(io.StringIO(self.client.get("/parties/export/").content.decode("utf-8-sig"))))
        self.assertIn("Area", rows[0])
        self.assertIn("South", rows[1])

    def test_inventory_staff_cannot_see_loans_or_cash(self):
        self._post()
        u = User.objects.create_user("store", password="Pass@12345")
        UserProfile.objects.filter(user=u).update(role=Role.objects.get(name="Inventory Staff"))
        self.client.force_login(u)
        p = Party.objects.get()
        r = self.client.get(f"/parties/{p.pk}/")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.context["show_loans"])
        self.assertEqual(self.client.get("/accounting/cash-bank/").status_code, 403)
        self.assertEqual(self.client.get("/setup/users/").status_code, 403)
