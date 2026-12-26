#!/usr/bin/env python3
"""Next earnings dates. Company-announced dates in the owner's calendar come first, then the newer of calendar and snapshot estimates.
Only companies found in neither are looked up through the Perplexity API, at most once a week each. Prints counts only.
usage: dates.py private.json coverage.json calendar.html|- gaps.json dates.json"""
import datetime as dt, json, os, pathlib, re, sys, time, urllib.request
import daily

MAX_CALLS, RETRY_DAYS = 12, 7
TODAY = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=8)).date()
load = lambda p: json.loads(pathlib.Path(p).read_text(encoding="utf-8"))


def future(d):
    try: return bool(d) and dt.date.fromisoformat(d[:10]) >= TODAY
    except ValueError: return False


def read_calendar(path):
    s = pathlib.Path(path).read_text(encoding="utf-8")
    m = re.search(r"window\.ECC_DATA\s*=\s*", s)
    d = json.JSONDecoder().raw_decode(s, m.end())[0]
    out = {}
    for c in d["companies"]:
        e = c.get("next") or {}
        t = re.search(r"\b\d\d:\d\d\b", str(e.get("time") or ""))
        out[c["ticker"]] = {"date": (e.get("date") or "")[:10], "time": t[0] + " ET" if t else None,
                            "official": str(e.get("status") or "").lower().startswith(("confirmed", "official"))}
    if len(out) < 100 or not any(future(v["date"]) for v in out.values()): raise ValueError("calendar looks incomplete")
    return d["meta"]["asOf"][:10], out


def period(c, b):
    """The new calendar has no fiscal period: keep the known label only when it is clearly the same report."""
    try: near = abs((dt.date.fromisoformat(c["date"]) - dt.date.fromisoformat(b["nextEarnings"])).days) <= 30
    except (KeyError, TypeError, ValueError): return None
    return b.get("fiscalPeriod") if near else None


def ask(symbol, name):
    prompt = (f"What is the next upcoming earnings release date for {name} (ticker {symbol})? Today is {TODAY}. "
              'Reply with only this JSON: {"date": "YYYY-MM-DD" or null}. Use null if no source gives an expected date after today.')
    body = {"model": "perplexity/sonar", "input": prompt, "tools": [{"type": "finance_search"}, {"type": "web_search"}]}
    r = urllib.request.Request("https://api.perplexity.ai/v1/agent", data=json.dumps(body).encode(),
                               headers={"Authorization": "Bearer " + os.environ["PERPLEXITY_API_KEY"], "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=120) as f: x = json.load(f)
    text = " ".join(c.get("text", "") for o in x.get("output", []) if o.get("type") == "message" for c in o.get("content", []))
    m = re.search(r'"date"\s*:\s*"(\d{4}-\d\d-\d\d)"', text)
    cost = ((x.get("usage") or {}).get("cost") or {}).get("total_cost") or 0
    ok = m and future(m[1]) and dt.date.fromisoformat(m[1]) <= TODAY + dt.timedelta(days=200)
    return (m[1] if ok else None), cost


def main():
    priv, cov = load(sys.argv[1]), load(sys.argv[2])
    gaps = load(sys.argv[4]) if os.path.exists(sys.argv[4]) else {}
    as_of, cal = priv["calendarAsOf"], {}
    if sys.argv[3] != "-":
        try: as_of, cal = read_calendar(sys.argv[3])
        except Exception as e: print("calendar not usable:", type(e).__name__)
    items, n, calls, cost, failed = {}, {"official": 0, "calendar": 0, "snapshot": 0, "api": 0, "web": 0, "none": 0}, 0, 0.0, {}
    for u in daily.universe(cov, priv):
        s = u["symbol"]; b = priv["base"].get(s, {}); c = dict(cal.get(s, {}));
        if c: c["period"] = period(c, b)
        web = b.get("dateSrc") == "web"
        from_base = {"date": b.get("nextEarnings"), "time": b.get("earningsTime"), "period": b.get("fiscalPeriod")}
        got = None
        if c.get("official") and future(c["date"]): got = ("official", c)
        elif not cal and b.get("earningsEst") is False and future(b.get("nextEarnings")): got = ("official", from_base)
        else:
            opts = [(as_of, "calendar", c)] if future(c.get("date")) else []
            if not web and future(b.get("nextEarnings")): opts.append((priv["newsAsOf"], "snapshot", from_base))
            if opts: _, src, v = max(opts, key=lambda o: o[0]); got = (src, v)
        if not got:                                                     # in neither: the API, sparingly
            g = gaps.get(s, {})
            old = not g or (TODAY - dt.date.fromisoformat(g["asked"])).days >= RETRY_DAYS
            if not future(g.get("date")) and old and calls < MAX_CALLS and os.environ.get("PERPLEXITY_API_KEY"):
                calls += 1
                try:
                    d, x = ask(s, u["name_hint"] or b.get("name") or s); cost += x; g = gaps[s] = {"date": d, "asked": str(TODAY)}
                except Exception as e:
                    k = "HTTP %s" % e.code if hasattr(e, "code") else type(e).__name__; failed[k] = failed.get(k, 0) + 1
                    if k in ("HTTP 401", "HTTP 402", "HTTP 403"): calls = MAX_CALLS
            if future(g.get("date")): got = ("api", {"date": g["date"]})
            elif web and future(b.get("nextEarnings")): got = ("web", from_base)
        n[got[0] if got else "none"] += 1
        if got: items[s] = {"nextEarnings": got[1]["date"], "earningsTime": got[1].get("time"), "fiscalPeriod": got[1].get("period"), "earningsEst": got[0] != "official"}
    gaps["_spent"] = gaps.get("_spent", 0.0) + cost
    pathlib.Path(sys.argv[4]).write_text(json.dumps(gaps), encoding="utf-8")
    pathlib.Path(sys.argv[5]).write_text(json.dumps({"asOf": as_of, "items": items}), encoding="utf-8")
    print("dates:", n, "| calendar as of", as_of, "| API lookups", calls, "cost $%.4f" % cost, "failed", failed, "| covered but not in calendar", sum(u["symbol"] not in cal for u in daily.universe(cov, priv)) if cal else "-")


if __name__ == "__main__":
    try: main()
    except Exception as e:
        t = e.__traceback__
        while t.tb_next: t = t.tb_next
        sys.exit(f"failed: {type(e).__name__} at line {t.tb_lineno}")
