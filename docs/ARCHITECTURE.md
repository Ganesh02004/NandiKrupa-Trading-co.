# Architecture

## Stack
| Part | Choice | Why |
|---|---|---|
| Language / framework | Python 3.12 + Django 5.1 | Requested; secure auth, forms, migrations and i18n built in |
| Database | PostgreSQL (multi-user) or SQLite (single PC / testing) | Both free; chosen in `erp_config.ini` |
| Web server | Waitress | Pure Python, works the same on Windows and macOS |
| UI | Django templates + Bootstrap 5.3 + Bootstrap Icons + Chart.js | Fast, responsive, works offline (all files bundled) |
| Desktop packaging | PyInstaller + Inno Setup (Windows) + DMG (macOS) | Built free by GitHub Actions |
| Languages | Django i18n, English + Kannada (`locale/kn`) | Each user picks their language |

## How it runs
```
Main office PC ── BusinessERP app (launcher.py)
                    ├─ runs migrations
                    ├─ Waitress web server on port 8000
                    └─ small control window (address, stop button)
Staff PCs/phones ── web browser → http://<main-pc-ip>:8000
```

## Apps (modules)
| App | Contents |
|---|---|
| `core` | Business settings, roles & permissions, users, audit log, document numbering, custom fields, language/theme, first-run |
| `accounting` | Chart of accounts, double-entry posting engine (`ledger.py`), cash & bank accounts, journals, trial balance |
| `parties` | Customers, suppliers, lenders, opening balances, trade statement |
| `dashboard` | Summary cards and charts, all read from the ledger |

Later phases add `inventory`, `purchases`, `sales`, `cashbook` (receipts/payments/transfers), `expenses`, `loans`, `reports`.

## Data model (Phase 1)
- `Role(name, permissions{module: level})` ← `UserProfile(user, role, language, theme)`
- `BusinessSettings` (single row), `DocumentSequence(key, prefix, next_number, padding)`
- `AuditLog(timestamp, user, action, model, object_id, changes, ip)` — cannot be edited or deleted
- `CustomField(entity, key, label_en, label_kn, field_type, choices, required, show_in_list, order)`;
  values stored in each record's `custom_data` JSON
- `Account(code, name, name_kn, type, parent, system_key)` — chart of accounts tree
- `FinancialAccount(name, type, bank details, opening_balance)` → own child `Account` under Cash or Bank
- `JournalEntry(number, date, description, source_type/id, status, reversal_of, idempotency_key)`
  → `JournalLine(account, party, debit, credit)`
- `Party(code, name, is_customer/is_supplier/is_lender/is_other, contact, opening balance, custom_data)`

## Accounting rules
- Every money event posts one balanced journal through `accounting.ledger.post()`.
- Amounts use `Decimal`, rounded half-up to 2 places. Floats are rejected.
- Debits must equal credits; posting to group accounts is refused.
- Posted journals and lines cannot be changed or deleted. Fixes use `ledger.reverse()`.
- Each post can carry an `idempotency_key`, so a double-click or retry never posts twice.
- Party balances come only from ledger lines with that party:
  receivable = Accounts receivable lines, trade payable = Accounts payable lines,
  loan principal = Loan principal payable lines, interest = Interest payable lines. They are never mixed.
- Opening balances post against *Opening balance equity*. Changing one reverses the old entry and posts a new one.

Planned postings (later phases):
| Event | Debit | Credit |
|---|---|---|
| Purchase bill | Inventory | Accounts payable (supplier) |
| Supplier payment | Accounts payable | Cash/Bank |
| Sales invoice | Accounts receivable | Sales; and COGS / Inventory at weighted-average cost |
| Customer receipt | Cash/Bank | Accounts receivable |
| Loan received | Cash/Bank | Loan principal payable (lender) |
| Interest accrued | Interest expense | Interest payable (lender) |
| Interest paid | Interest payable | Cash/Bank |
| Principal repaid | Loan principal payable | Cash/Bank |
| Transfer between own accounts | Cash/Bank (to) | Cash/Bank (from) |

## Loan interest (Phase 4 plan)
- Per loan: rate + unit (per annum / month / day), simple or compound, flat or reducing balance,
  day count (Actual/365, Actual/366, 30/360), compounding frequency, allocation order.
- Terms history table: a rate change is a dated amendment; old periods keep old terms.
- Interest is calculated per period with `Decimal` and stored with its formula, basis, days and rate.
- Combined payments show a proposed split and need confirmation.
- Unit tests for every method against hand-checked figures.

## Security
- Server-side permission check on every view (`core.permissions.require`).
- Password hashing and validation from Django; sessions are HTTP-only.
- CSRF protection on all forms; safe redirects only; no stack traces shown to users.
- Bank account numbers are masked on screen. Uploaded files are never served publicly.
