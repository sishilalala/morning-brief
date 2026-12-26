#!/usr/bin/env python3
"""Daily page build. The repository is public: this file prints counts only, never names.
usage: daily.py private.json coverage.json out.html [dates.json] [news.json]"""
import collections, datetime as dt, html, json, os, pathlib, re, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

SITE = pathlib.Path(__file__).resolve().parent / "site"
D = dt.date.fromisoformat
MIN_OK, STALE_DAYS = 0.95, 12


def fetch(t):
    url = "https://query1.finance.yahoo.com/v8/finance/chart/" + urllib.parse.quote(t) + "?range=6mo&interval=1d"
    for n in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as f:
                r = json.load(f)["chart"]["result"][0]
            m = r["meta"]
            day = lambda s: dt.datetime.fromtimestamp(s + m.get("gmtoffset", 0), dt.timezone.utc).strftime("%Y-%m-%d")
            c = [[day(a), round(b, 4)] for a, b in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if b is not None]
            p = m.get("currentTradingPeriod", {}).get("regular", {})
            if not c:
                return t, {"error": "empty"}
            return t, {"name": m.get("longName") or m.get("shortName"), "price": m["regularMarketPrice"], "currency": m["currency"],
                       "hi": m.get("fiftyTwoWeekHigh"), "lo": m.get("fiftyTwoWeekLow"), "time": m["regularMarketTime"], "day": day(m["regularMarketTime"]),
                       "open": p.get("start"), "close": p.get("end"), "exch": m.get("fullExchangeName"), "c": c}
        except Exception as e:
            err = "HTTP %s" % e.code if hasattr(e, "code") else type(e).__name__
            time.sleep(4 * (n + 1))
    return t, {"error": err}


def universe(cov, priv):
    """Coverage list, straight from the coverage JSON; names and sub-headings come from the private file."""
    head = {v["en"]: k for k, v in priv["sectors"].items()}; head["Cloud"] = "cloud"
    seen, sec, sub = {}, None, None
    for c in cov["columns"]:
        for e in c["elements"]:
            k = e["type"].split()[0]; t = html.unescape(e.get("text", "")).strip()
            if k == "hd": sec = head.get(t); sub = t
            elif k in ("sb", "cat"): sub = priv["subs"].get(t, t)
            for s in e.get("tickers", []):
                if not sec: raise ValueError("ticker under an unknown sector heading")
                b = "Semis" if t.startswith("Semis") else "Cloud Providers" if sec == "cloud" else sub
                u = seen.setdefault(s, {"symbol": s, "name_hint": priv["names"].get(s), "sectors": [], "subs": []})
                if sec not in u["sectors"]: u["sectors"].append(sec)
                if b not in u["subs"]: u["subs"].append(b)
    for u in seen.values(): u["sectors"].sort(key=lambda k: k == "cloud")
    return list(seen.values())


def build(priv, uni, quotes, now, dates=None, fx=None):
    at = dt.datetime.fromtimestamp(now, dt.timezone.utc)
    today = (at + dt.timedelta(hours=8)).date()
    start = today - dt.timedelta(days=95)
    rows, missing, stale = [], [], []
    for u in uni:
        s = u["symbol"]; q = quotes.get(s) or {"error": "not fetched"}; o = priv["base"].get(s, {})
        label = f"{s} · {u['name_hint'] or o.get('name') or s}"
        if "error" in q:
            missing.append(label); continue
        c = [tuple(x) for x in q["c"]]
        if c[-1][0] == q["day"]: c[-1] = (q["day"], q["price"])      # the day's bar can lag the quote
        elif c[-1][0] < q["day"]: c.append((q["day"], q["price"]))
        r = {"symbol": s, "name": o.get("name") or q["name"] or s, "price": q["price"], "currency": q["currency"], "yearHigh": q["hi"], "yearLow": q["lo"],
             "marketStatus": "open" if q["open"] and q["open"] <= now < q["close"] else "closed",
             "quoteTime": dt.datetime.fromtimestamp(q["time"], dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"), "exchange": q["exch"]}
        if len(c) > 1:
            r["prevClose"] = c[-2][1]; r["change"] = q["price"] - c[-2][1]; r["changePct"] = (q["price"] / c[-2][1] - 1) * 100
        h = [x for x in c if D(x[0]) >= start] or c[-1:]
        r["hist"] = [x[1] for x in h]; r["histDates"] = [h[0][0], h[-1][0]]
        if len(h) > 1: r["ret3m"] = (h[-1][1] / h[0][1] - 1) * 100
        b = [x for x in c if D(x[0]) <= D(c[-1][0]) - dt.timedelta(days=7)]
        if b: r["ret1w"] = (c[-1][1] / b[-1][1] - 1) * 100; r["wkFrom"] = b[-1][0]; r["wkTo"] = c[-1][0]
        r["sectors"] = u["sectors"]; r["subs"] = u["subs"]; r["shortName"] = u["name_hint"] or r["name"]
        for k in ("news", "newsUpdated", "newsTakeaway"):
            if k in o: r[k] = o[k]
        e = dates["items"].get(s, {}) if dates else o
        for k in ("nextEarnings", "earningsTime", "fiscalPeriod", "earningsEst"):
            if e.get(k) is not None: r[k] = e[k]
        if o.get("shares"): r["marketCap"] = o["shares"] * q["price"]    # last known share count x latest price
        if r.get("marketCap") and (fx or {}).get(q["currency"].upper()): r["mcapUsd"] = r["marketCap"] * fx[q["currency"].upper()]
        if (today - D(q["day"])).days > STALE_DAYS:
            r["staleSince"] = q["day"]; stale.append(f"{label} (last {q['day']})")
            for k in ("ret1w", "wkFrom", "wkTo", "change", "changePct"): r.pop(k, None)
        if r["yearHigh"]: r["vsHigh"] = (r["price"] / r["yearHigh"] - 1) * 100
        if r.get("nextEarnings"):
            n = (D(r["nextEarnings"]) - today).days
            if n < 0:
                for k in ("nextEarnings", "earningsTime", "fiscalPeriod", "earningsEst"): r.pop(k, None)
            else: r["daysToEarnings"] = n
        rows.append(r)
    return {"generatedAt": at.isoformat(timespec="seconds"), "asOfDate": str(today), "historyWindow": [str(start), str(today)], "sectors": priv["sectors"],
            "unlisted": priv["unlisted"], "missing": missing, "stale": stale, "rows": rows, "analystAsOf": priv["newsAsOf"], "calendarAsOf": dates["asOf"] if dates else priv["calendarAsOf"]}


def page(data):
    read = lambda n: (SITE / n).read_text(encoding="utf-8")
    out, js = read("index.html"), read("app.js")
    out = out.replace('href="favicon.svg"', 'href="data:image/svg+xml,' + urllib.parse.quote(read("favicon.svg")) + '"')
    out = out.replace('<link rel="stylesheet" href="styles.css" />', "<style>\n" + read("styles.css") + "\n</style>")
    js, n = re.subn(r"fetch\('data\.json\?v=' \+ Date\.now\(\)\)\.then\(r => r\.json\(\)\)\.then\(d => \{", "Promise.resolve(window.__DATA__).then(d => {", js)
    tag = '<script src="app.js"></script>'
    assert n == 1 and tag in out
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return out.replace(tag, "<script>window.__DATA__ = " + blob + ";</script>\n<script>\n" + js + "\n</script>")


def main():
    priv = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
    uni = universe(json.loads(pathlib.Path(sys.argv[2]).read_text(encoding="utf-8")), priv)
    names = [u["symbol"] for u in uni]
    if len(names) < 100: sys.exit("coverage list looks incomplete: keeping the previous page")
    now = time.time()
    with ThreadPoolExecutor(3) as ex: quotes = dict(ex.map(fetch, names))
    errors = collections.Counter(q["error"] for q in quotes.values() if "error" in q)
    cur = {q["currency"].upper() for q in quotes.values() if "error" not in q} - {"USD"}
    pair = {c: ("GBP" if c == "GBP" else c) + "USD=X" for c in cur}
    fx = {"USD": 1.0}
    for c, p in pair.items():
        x = fetch(p)[1]
        if "error" not in x: fx[c] = x["price"]
    ok = len(names) - sum(errors.values())
    print(f"prices: {ok} of {len(names)}; errors {dict(errors)}")
    if ok < MIN_OK * len(names): sys.exit("too few prices: keeping the previous page")
    dates = json.loads(pathlib.Path(sys.argv[4]).read_text(encoding="utf-8")) if len(sys.argv) > 4 and pathlib.Path(sys.argv[4]).exists() else None
    data = build(priv, uni, quotes, now, dates, fx)
    if len(sys.argv) > 5:
        import news
        f = pathlib.Path(sys.argv[5]); today = D(data["asOfDate"])
        store = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        store = news.update(data["rows"], store, priv["base"], today)
        g = f.with_name("gaps.json"); g = json.loads(g.read_text(encoding="utf-8")) if g.exists() else {}
        data["api"] = news.ledger(store, g.get("_spent", 0.0))
        f.write_text(json.dumps(store, ensure_ascii=False), encoding="utf-8")
        if store.get("weekly"): data["analystAsOf"] = store["weekly"]
        print("currencies without a rate", len(cur) - len(fx) + 1)
    pathlib.Path(sys.argv[3]).write_text(page(data), encoding="utf-8")
    print(f"rows {len(data['rows'])}, missing {len(data['missing'])}, stale {len(data['stale'])}")


if __name__ == "__main__":
    try: main()
    except Exception as e:                       # a traceback or message could name a company
        t = e.__traceback__
        while t.tb_next: t = t.tb_next
        sys.exit(f"failed: {type(e).__name__} at line {t.tb_lineno}")
