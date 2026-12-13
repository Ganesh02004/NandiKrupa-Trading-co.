# Business ERP

Accounting, parties, cash & bank — with vendor loans, stock, sales and purchases coming in later phases.
Built with Python + Django. Works in English and ಕನ್ನಡ, in light and dark mode.

---

## Get the Windows and Mac apps (free, using GitHub)

1. Create a free account at github.com.
2. Create a new **private** repository (for example `business-erp`).
3. Upload all files from this folder to the repository.
   (Easiest: on the repository page click **Add file → Upload files**, drag the whole folder in, then click **Commit**.)
4. Click the **Actions** tab. A build called **Build desktop apps** starts by itself.
5. Wait about 10–15 minutes until it shows a green tick.
6. Click the finished build. At the bottom, under **Artifacts**, download:
   - `BusinessERP-Windows` → contains `BusinessERP-Setup-1.0.0.exe`
   - `BusinessERP-macOS-apple-silicon` → for M1/M2/M3/M4 Macs
   - `BusinessERP-macOS-intel` → for older Intel Macs

## Install

**Windows:** double-click `BusinessERP-Setup-….exe` and follow the steps.
Tick *"Allow other computers on my network"* if staff will use it from other PCs.
If Windows shows "Windows protected your PC", click **More info → Run anyway** (the app is not code-signed).

**Mac:** open the `.dmg`, drag **BusinessERP** to **Applications**.
The first time, **right-click the app → Open → Open** (the app is not signed by Apple).

## First start

1. Open **Business ERP**. A small window opens and your browser shows the ERP.
2. Create the owner account (business name, username, password).
3. Other staff on the same Wi-Fi/network open the address shown in the small window, e.g. `http://192.168.1.20:8000`.
4. Closing the small window stops the ERP for everyone.

## Where is my data?

In the folder **BusinessERP** inside your user folder (`C:\Users\<you>\BusinessERP` or `/Users/<you>/BusinessERP`):

| File | What it is |
|---|---|
| `erp.sqlite3` | Your database. **Back it up** (copy it to a USB drive or cloud) regularly. |
| `erp_config.ini` | Settings: database, port, secret key. |

Uninstalling the app does **not** delete this folder.

## Several staff: use PostgreSQL (recommended)

SQLite is fine for one main computer with a few users. For heavier use:

1. Install PostgreSQL (free) on the main computer.
2. Create a database `business_erp` and a user.
3. Open `erp_config.ini` and set:
   `url = postgres://erp_user:YOUR_PASSWORD@localhost:5432/business_erp`
4. Restart Business ERP. Tables are created automatically.

## For developers

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python scripts/compile_translations.py
python manage.py migrate
python manage.py runserver                               # http://127.0.0.1:8000
python manage.py test                                    # run all tests
python manage.py load_demo --yes                         # optional SAMPLE data, names start with [DEMO]
```

Set `ERP_DATA_DIR` to keep test data separate. Translations live in `locale/kn/LC_MESSAGES/django.po`;
run `python scripts/compile_translations.py` after editing it.

See `docs/ARCHITECTURE.md` for the design, and `docs/PHASE1_REPORT.md` for what is done.

> ⚠️ Have an accountant check the account setup before using this as your official books.
