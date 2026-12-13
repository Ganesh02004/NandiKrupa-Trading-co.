# Phase 1 report

## Done and tested (44 automated tests pass)
- **Login / logout**, first-run screen to create the owner account, failed-login logging.
- **Roles and permissions** editable in Setup (none / view / edit / full per module), checked on the server.
  Default roles: Owner/Admin, Accountant, Inventory Staff, Read-only User.
- **Users**: create, edit, deactivate, set password, assign role.
- **Company settings**: name, logo, currency, decimals, Indian digit grouping, date format, financial year, loan defaults.
- **Custom fields (no code)**: add text, number, date, picklist, checkbox, email, phone, website fields to Parties
  and Cash/Bank accounts, with English + Kannada labels, required flag, list columns and CSV export.
- **Document numbering** editable (cannot be lowered).
- **Audit log** of creates, edits, postings, reversals, logins and permission changes. Cannot be edited.
- **Chart of accounts** (28 default accounts, with Kannada names), add/edit accounts.
- **Double-entry engine**: balanced, immutable journals, reversal with reason, duplicate-post protection.
- **Manual journals** with live debit/credit totals.
- **Cash & bank accounts** with opening balance and cash/bank book (running balance, date filter).
- **Parties**: customers, suppliers, lenders, other; multiple roles; opening receivable/payable; list views,
  search, sort, paging, CSV export; record page with highlights, details, trade statement (CSV), loans
  subtotal kept separate, history.
- **Dashboard**: balance-as-of cards and period cards from the ledger, all clickable; cash in/out,
  expense and loan charts; period picker.
- **Trial balance** report.
- **Global search**, **English / ಕನ್ನಡ** switch (saved per user), **light / dark mode** (saved per user),
  mobile layout, print styles.
- **Desktop packaging**: launcher, PyInstaller spec (tested on Linux), Windows installer script,
  macOS DMG, GitHub Actions workflow.

## Not done yet (next phases)
- Products, stock, purchases, sales, returns (Phase 2)
- Receipts, payments, transfers screens; income/expense entry; P&L, balance sheet, general ledger (Phase 3)
- Vendor loans and interest (Phase 4)
- PDF export, backup/restore screen (Phase 5)

## Known limitations
- The Windows and Mac apps could only be built on GitHub (they cannot be built on Linux). The Linux build
  of the same spec was tested and works.
- Apps are not code-signed, so Windows/macOS show a warning the first time.
- Chart month names stay in English.
- SQLite suits one main PC with a few users; use PostgreSQL for heavier use.
