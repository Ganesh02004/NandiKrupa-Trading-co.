import datetime
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase

from core.models import Role, UserProfile
from parties.models import Party
from . import ledger, services
from .ledger import Line, LedgerError
from .models import Account, FinancialAccount, JournalEntry, JournalLine

D = Decimal
TODAY = datetime.date(2026, 4, 1)


class LedgerTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser("admin", "a@a.com", "Pass@12345")
        self.cash = services.create_financial_account(
            FinancialAccount(name="Cash box", account_type="CASH", opening_balance=D("0"), opening_date=TODAY), self.user)
        self.capital = Account.by_key("owner_capital")

    def test_money_rounding_and_no_float(self):
        self.assertEqual(ledger.money("10.005"), D("10.01"))
        self.assertEqual(ledger.money("10.004"), D("10.00"))
        with self.assertRaises(LedgerError):
            ledger.money(0.1)

    def test_balanced_post(self):
        e = ledger.post(date=TODAY, description="Capital", user=self.user, lines=[
            Line(self.cash.ledger_account, debit=D("5000")), Line(self.capital, credit=D("5000"))])
        self.assertEqual(e.lines.count(), 2)
        self.assertEqual(e.total, D("5000.00"))
        self.assertEqual(self.cash.balance(), D("5000.00"))
        self.assertEqual(self.capital.balance(), D("5000.00"))

    def test_unbalanced_rejected(self):
        with self.assertRaises(LedgerError):
            ledger.post(date=TODAY, description="Bad", lines=[
                Line(self.cash.ledger_account, debit=D("100")), Line(self.capital, credit=D("99.99"))])
        self.assertEqual(JournalEntry.objects.count(), 0)

    def test_group_account_rejected(self):
        with self.assertRaises(LedgerError):
            ledger.post(date=TODAY, description="Bad", lines=[
                Line(Account.by_key("cash"), debit=D("1")), Line(self.capital, credit=D("1"))])

    def test_single_line_and_both_sides_rejected(self):
        with self.assertRaises(LedgerError):
            ledger.post(date=TODAY, description="Bad", lines=[Line(self.cash.ledger_account, debit=D("1"))])
        with self.assertRaises(LedgerError):
            ledger.post(date=TODAY, description="Bad", lines=[
                Line(self.cash.ledger_account, debit=D("1"), credit=D("1")), Line(self.capital, credit=D("1"))])

    def test_idempotent_retry(self):
        kw = dict(date=TODAY, description="Once", idempotency_key="abc", lines=[
            Line(self.cash.ledger_account, debit=D("10")), Line(self.capital, credit=D("10"))])
        e1 = ledger.post(**kw)
        e2 = ledger.post(**kw)
        self.assertEqual(e1.pk, e2.pk)
        self.assertEqual(self.cash.balance(), D("10.00"))

    def test_immutable(self):
        e = ledger.post(date=TODAY, description="X", lines=[
            Line(self.cash.ledger_account, debit=D("10")), Line(self.capital, credit=D("10"))])
        line = e.lines.first()
        line.debit = D("20")
        with self.assertRaises(PermissionError):
            line.save()
        with self.assertRaises(PermissionError):
            line.delete()
        with self.assertRaises(PermissionError):
            e.delete()

    def test_reversal(self):
        e = ledger.post(date=TODAY, description="X", lines=[
            Line(self.cash.ledger_account, debit=D("750.50")), Line(self.capital, credit=D("750.50"))])
        with self.assertRaises(LedgerError):
            ledger.reverse(e, reason="  ")
        rev = ledger.reverse(e, reason="Entered by mistake", user=self.user)
        e.refresh_from_db()
        self.assertEqual(e.status, JournalEntry.REVERSED)
        self.assertEqual(rev.reversal_of_id, e.pk)
        self.assertEqual(self.cash.balance(), D("0.00"))
        self.assertTrue(JournalEntry.objects.filter(pk=e.pk).exists())  # original stays visible
        with self.assertRaises(LedgerError):
            ledger.reverse(e, reason="again")
        with self.assertRaises(LedgerError):
            ledger.reverse(rev, reason="reverse the reversal")

    def test_trial_balance_always_balances(self):
        bank = services.create_financial_account(
            FinancialAccount(name="SBI Current", account_type="CURRENT", opening_balance=D("100000"), opening_date=TODAY), self.user)
        ledger.post(date=TODAY, description="Rent", lines=[
            Line(Account.by_key("exp_rent"), debit=D("12000")), Line(bank.ledger_account, credit=D("12000"))])
        from django.db.models import Sum
        agg = JournalLine.objects.aggregate(d=Sum("debit"), c=Sum("credit"))
        self.assertEqual(agg["d"], agg["c"])
        self.assertEqual(bank.balance(), D("88000.00"))
        self.assertEqual(bank.ledger_account.parent, Account.by_key("bank"))


class FinancialAccountTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser("admin", "a@a.com", "Pass@12345")

    def test_opening_balance_and_change(self):
        fa = services.create_financial_account(
            FinancialAccount(name="HDFC", account_type="SAVINGS", opening_balance=D("2500.75"), opening_date=TODAY), self.user)
        self.assertEqual(fa.balance(), D("2500.75"))
        self.assertEqual(Account.by_key("opening_balance").balance(), D("2500.75"))
        from core.audit import snapshot
        before = snapshot(fa)
        fa.opening_balance = D("3000")
        services.update_financial_account(fa, before, self.user)
        self.assertEqual(fa.balance(), D("3000.00"))
        self.assertEqual(JournalEntry.objects.filter(source_type="fa_opening").count(), 3)  # old, reversal, new
        self.assertEqual(JournalEntry.objects.filter(status="REVERSED").count(), 1)

    def test_masked_number(self):
        fa = FinancialAccount(account_number="123456789012")
        self.assertEqual(fa.masked_number, "••••••••9012")

    def test_balance_as_of(self):
        fa = services.create_financial_account(
            FinancialAccount(name="Cash", account_type="CASH", opening_balance=D("100"), opening_date=TODAY), self.user)
        self.assertEqual(fa.balance(as_of=TODAY - datetime.timedelta(days=1)), D("0"))
        self.assertEqual(fa.balance(as_of=TODAY), D("100.00"))


class JournalViewTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", "a@a.com", "Pass@12345")
        self.client.force_login(self.admin)
        self.cash = services.create_financial_account(
            FinancialAccount(name="Cash", account_type="CASH", opening_balance=D("1000"), opening_date=TODAY), self.admin)

    def _data(self, key="k1", d="250", c="250"):
        return {
            "date": "2026-04-02", "description": "Electricity bill", "reference": "EB-1", "idempotency_key": key,
            "lines-TOTAL_FORMS": "2", "lines-INITIAL_FORMS": "0", "lines-MIN_NUM_FORMS": "2", "lines-MAX_NUM_FORMS": "1000",
            "lines-0-account": Account.by_key("exp_electricity").pk, "lines-0-debit": d,
            "lines-1-account": self.cash.ledger_account.pk, "lines-1-credit": c,
        }

    def test_post_manual_journal_and_no_duplicate_on_retry(self):
        r = self.client.post("/accounting/journals/new/", self._data())
        self.assertEqual(r.status_code, 302)
        r = self.client.post("/accounting/journals/new/", self._data())  # double click / retry
        self.assertEqual(JournalEntry.objects.filter(source_type="manual").count(), 1)
        self.assertEqual(self.cash.balance(), D("750.00"))

    def test_unbalanced_manual_journal_shows_error(self):
        r = self.client.post("/accounting/journals/new/", self._data(key="k2", c="200"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "not balanced")
        self.assertEqual(JournalEntry.objects.filter(source_type="manual").count(), 0)

    def test_reverse_via_view_requires_reason(self):
        self.client.post("/accounting/journals/new/", self._data())
        e = JournalEntry.objects.get(source_type="manual")
        self.client.post(f"/accounting/journals/{e.pk}/reverse/", {"reason": "", "date": "2026-04-03"})
        e.refresh_from_db()
        self.assertEqual(e.status, "POSTED")
        r = self.client.post(f"/accounting/journals/{e.pk}/reverse/", {"reason": "Wrong amount", "date": "2026-04-03"})
        e.refresh_from_db()
        self.assertEqual(e.status, "REVERSED")
        self.assertEqual(self.cash.balance(), D("1000.00"))

    def test_trial_balance_page(self):
        self.client.post("/accounting/journals/new/", self._data())
        r = self.client.get("/accounting/reports/trial-balance/?as_of=2026-12-31")
        self.assertEqual(r.context["total_debit"], r.context["total_credit"])
        self.assertTrue(r.context["balanced"])

    def test_read_only_cannot_post(self):
        u = User.objects.create_user("viewer", password="Pass@12345")
        UserProfile.objects.filter(user=u).update(role=Role.objects.get(name="Read-only User"))
        self.client.force_login(u)
        self.assertEqual(self.client.get("/accounting/journals/").status_code, 200)
        self.assertEqual(self.client.post("/accounting/journals/new/", self._data(key="z")).status_code, 403)
