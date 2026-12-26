"""Prints the structure (field names, types, counts) of the calendar data. Never prints values."""
import json, re, sys, collections
try: s = open(sys.argv[1], encoding="utf-8").read()
except Exception as e: sys.exit("not opened: " + type(e).__name__)
print("size", len(s), "still locked", "staticryptEncryptedMsg" in s)
for m in re.finditer(r"<script([^>]*)>", s):
    a = re.sub(r'src="[^"]{40,}"', "src=long", m[1]); e = s.find("</script>", m.end()); print("script", a[:80], e - m.end())
dec = json.JSONDecoder(); seen = 0
def shape(x, d=0):
    if isinstance(x, dict):
        ks = list(x)
        if len(ks) > 40 or any(re.fullmatch(r"[A-Z0-9.\-]{1,12}", k) for k in ks): return "map[%d] of %s" % (len(ks), shape(x[ks[0]], d + 1) if ks else "")
        return "{" + ", ".join(k + ":" + (shape(v, d + 1) if d < 4 else type(v).__name__) for k, v in x.items()) + "}"
    if isinstance(x, list): return "list[%d] of %s" % (len(x), shape(x[0], d + 1) if x else "")
    if isinstance(x, str): return "date" if re.match(r"\d{4}-\d\d-\d\d", x) else "str"
    return type(x).__name__
pos = 0
for m in re.finditer(r"(?:(window\.\w+|(?:const|let|var)\s+[\w$]+|[\w$]+)\s*=\s*|<script[^>]*json[^>]*>\s*|JSON\.parse\()(?=[\[{])", s):
    if m.end() < pos: continue
    try: x, n = dec.raw_decode(s, m.end())
    except ValueError: continue
    if n - m.end() < 3000: continue
    pos = n; print("DATA", (m[1] or "json block")[:40], n - m.end(), shape(x)[:3000])

import collections
def tok(c):
    print("date status values", dict(collections.Counter(str(((x.get("nextEvent") or {}).get("dateStatus"))) for x in c)), "with date", sum(bool((x.get("nextEvent") or {}).get("date")) for x in c), "keys", sorted({k for x in c for k in x}))
for m in re.finditer(r"window\.\w+\s*=\s*(?=\{)", s):
    try: x,_=dec.raw_decode(s,m.end())
    except ValueError: continue
    if isinstance(x.get("companies"),list): tok(x["companies"])
print("fetch calls", len(re.findall(r"fetch\(", s)), "script src", [u[:80] for u in re.findall(r"<script[^>]+src=\"([^\"]+)", s) if not u.startswith("data:")])
