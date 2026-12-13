# PyInstaller spec — builds the Business ERP desktop app on Windows, macOS or Linux.
# Run from the project root:  pyinstaller packaging/erp.spec --noconfirm
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
datas = [
    (str(ROOT / "templates"), "templates"),
    (str(ROOT / "static"), "static"),
    (str(ROOT / "locale"), "locale"),
]
datas += collect_data_files("django", includes=["**/*.html", "**/*.txt", "**/locale/**/*.mo", "**/*.json"])

hidden = []
SKIP = ("django.contrib.admin", "django.contrib.gis", "django.contrib.admindocs", "django.test", "django.contrib.flatpages",
        "django.contrib.redirects", "django.contrib.sitemaps", "django.contrib.syndication", "django.contrib.sites")
for pkg in ("erp_project", "core", "accounting", "parties", "dashboard", "django", "whitenoise", "waitress",
            "dj_database_url", "psycopg2"):
    hidden += [m for m in collect_submodules(pkg) if not m.startswith(SKIP) and ".tests" not in m]

icon = None
if sys.platform == "win32" and (ROOT / "packaging" / "icon.ico").exists():
    icon = str(ROOT / "packaging" / "icon.ico")
elif sys.platform == "darwin" and (ROOT / "packaging" / "icon.icns").exists():
    icon = str(ROOT / "packaging" / "icon.icns")

a = Analysis([str(ROOT / "launcher.py")], pathex=[str(ROOT)], datas=datas, hiddenimports=hidden,
             excludes=["django.contrib.admin", "django.contrib.gis", "pytest", "IPython", "numpy"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="BusinessERP", console=False, icon=icon,
          disable_windowed_traceback=False)
coll = COLLECT(exe, a.binaries, a.datas, name="BusinessERP")
if sys.platform == "darwin":
    app = BUNDLE(coll, name="BusinessERP.app", icon=icon, bundle_identifier="in.businesserp.app",
                 info_plist={"CFBundleShortVersionString": "1.0.0", "NSHighResolutionCapable": True})
