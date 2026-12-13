"""Collect translatable strings (no gettext tools needed)."""
import re, sys, json, pathlib
root = pathlib.Path(sys.argv[1])
ids, plurals = {}, {}
tpl_trans = re.compile(r"""{%\s*trans\s+(["'])(.*?)\1""")
tpl_underscore = re.compile(r"""_\((["'])(.*?)\1\)""")
blk = re.compile(r"{%\s*blocktrans(?P<args>[^%]*)%}(?P<body>.*?){%\s*endblocktrans\s*%}", re.S)
py = re.compile(r"""(?<![\w.])(?:_|gettext|gettext_lazy)\(\s*(["'])((?:\\.|(?!\1).)*)\1""")
def norm_blk(s):
    return re.sub(r"{{\s*(\w+)\s*}}", r"%(\1)s", s)
for p in list(root.rglob("templates/**/*.html")):
    t = p.read_text(encoding="utf-8")
    for m in tpl_trans.finditer(t): ids[m.group(2)] = str(p)
    for m in tpl_underscore.finditer(t): ids[m.group(2)] = str(p)
    for m in blk.finditer(t):
        body = m.group("body")
        if "{% plural %}" in body:
            a, b = body.split("{% plural %}")
            plurals[norm_blk(a)] = norm_blk(b)
        else:
            ids[norm_blk(body)] = str(p)
for p in root.rglob("*.py"):
    if "migrations" in p.parts or "tests" in p.name: continue
    t = p.read_text(encoding="utf-8")
    for m in py.finditer(t):
        s = m.group(2).encode().decode("unicode_escape").encode("latin1").decode("utf-8")
        ids[s] = str(p)
json.dump({"ids": sorted(ids), "plurals": plurals}, open(sys.argv[2], "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print(len(ids), "strings,", len(plurals), "plurals")
