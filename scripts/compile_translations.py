"""Compile locale/*/LC_MESSAGES/django.po to .mo without needing GNU gettext.
Usage:  python scripts/compile_translations.py"""
import pathlib
import polib

root = pathlib.Path(__file__).resolve().parent.parent / "locale"
for po_path in root.glob("*/LC_MESSAGES/django.po"):
    po = polib.pofile(str(po_path))
    po.save_as_mofile(str(po_path.with_suffix(".mo")))
    print(f"{po_path.parent.parent.name}: {po.percent_translated()}% translated, {len(po.untranslated_entries())} missing")
