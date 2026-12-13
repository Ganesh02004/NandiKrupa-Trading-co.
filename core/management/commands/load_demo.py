"""Loads clearly-marked SAMPLE data for trying the app. Never run on real books."""
import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from accounting import ledger, services as acc_services
from accounting.models import Account, FinancialAccount
from parties import services as party_services
from parties.models import Party

D = Decimal


class Command(BaseCommand):
    help = "Load SAMPLE demo data (names start with [DEMO])."

    def add_arguments(self, parser):
        parser.add_argument("--yes", action="store_true", help="Confirm you want sample data in this database")

    def handle(self, *args, **opts):
        if not opts["yes"]:
            raise CommandError("This adds SAMPLE data. Run again with --yes to confirm.")
        if Party.objects.filter(name__startswith="[DEMO]").exists():
            self.stdout.write("Demo data already loaded.")
            return
        user = get_user_model().objects.filter(is_superuser=True).first()
        start = timezone.localdate().replace(day=1) - datetime.timedelta(days=60)
        cash = acc_services.create_financial_account(FinancialAccount(
            name="[DEMO] Cash box", account_type="CASH", opening_balance=D("25000"), opening_date=start), user)
        bank = acc_services.create_financial_account(FinancialAccount(
            name="[DEMO] Canara Bank current", account_type="CURRENT", bank_name="Canara Bank",
            account_number="0123456789012", opening_balance=D("350000"), opening_date=start), user)
        people = [
            ("[DEMO] Manjunath Stores", dict(is_customer=True, city="Mysuru", opening_type="RECEIVABLE", opening_balance=D("18500"))),
            ("[DEMO] Sri Durga Enterprises", dict(is_customer=True, city="Hubballi", opening_type="RECEIVABLE", opening_balance=D("42750.50"))),
            ("[DEMO] Ganesh Wholesale", dict(is_supplier=True, city="Bengaluru", opening_type="PAYABLE", opening_balance=D("63200"))),
            ("[DEMO] Shree Steel Traders", dict(is_supplier=True, is_lender=True, city="Belagavi", opening_type="PAYABLE", opening_balance=D("15000"))),
            ("[DEMO] Kaveri Finance", dict(is_lender=True, city="Mandya")),
        ]
        for name, kw in people:
            party_services.create_party(Party(name=name, phone="98450" + str(abs(hash(name)) % 100000).zfill(5),
                                              opening_date=start, **kw), user)
        L = ledger.Line
        for i, (acct, amt) in enumerate([("exp_rent", "15000"), ("exp_electricity", "3240"), ("exp_transport", "5600"),
                                         ("exp_salaries", "48000"), ("exp_office", "1890")]):
            ledger.post(date=start + datetime.timedelta(days=10 + i * 9), description=f"[DEMO] {Account.by_key(acct).name}",
                        lines=[L(Account.by_key(acct), debit=D(amt)), L(bank.ledger_account, credit=D(amt))], user=user,
                        source_type="manual")
        ledger.post(date=start + datetime.timedelta(days=20), description="[DEMO] Cash deposited to bank", source_type="transfer",
                    lines=[L(bank.ledger_account, debit=D("10000")), L(cash.ledger_account, credit=D("10000"))], user=user)
        self.stdout.write(self.style.SUCCESS("Sample data loaded. All names start with [DEMO]."))
