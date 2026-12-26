#!/usr/bin/env python3
"""Public news for the page. Big movers are looked up on the day; everyone else once a week.
Sends only the ticker, the public company name and the public price move. Prints counts and cost only."""
import datetime as dt, json, os, re, threading, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor

MODELS = (os.environ.get("NEWS_MODEL") or "perplexity/glm-5.3-flash").split(",")
DAY, WEEK, DAY_LARGE, LARGE_CAP = 5.0, 10.0, 3.0, 200e9        # percent, percent, percent, US$
MAX_MOVERS, MAX_COST = 60, float(os.environ.get("NEWS_MAX_COST") or 1.5)
TAGS = ("财报", "业务", "监管", "分析师", "宏观", "交易", "其他")
JUNK = ["-robinhood.com", "-tickernerd.com", "-coincodex.com", "-walletinvestor.com", "-macrotrends.net", "-newsnow.com", "-newsnow.co.uk",
        "-reddit.com", "-x.com", "-twitter.com", "-facebook.com", "-youtube.com", "-tickeron.com", "-stockanalysis.com", "-morfit.com", "-edgetick.com", "-gurufocus.com",
        "-usmarketstoday.com", "-bstockb.com", "-stocktradersdaily.com", "-modfn.com", "-quantisnow.com", "-fastgraphs.com", "-worldattention.com",
        "-24topnews.com", "-tokenheart.ai", "-callisto.ventures", "-marketbeat.com", "-wallsti.com", "-quiverquant.com", "-zacks.com", "-simplywall.st",
        "-fxleaders.com", "-gate.com", "-mlq.ai", "-cryptobriefing.com", "-newtimespace.com", "-techshotsapp.com", "-barchart.com", "-robrief.com", "-stocktitan.net"]
BILLED = [0.0]                       # everything charged this run, unreadable answers included
PACE = [threading.Lock(), 0.0]      # the account allows one request a second
D = dt.date.fromisoformat


def flags(r):
    """Every threshold the company passes, for the labels on the page."""
    d, w, big = r.get("changePct"), r.get("ret1w"), (r.get("mcapUsd") or 0) >= LARGE_CAP
    return (["day"] if d is not None and abs(d) >= (DAY_LARGE if big else DAY) else []) + (["week"] if w is not None and abs(w) >= WEEK else [])


def why(r):
    """The move that makes a company a big mover, or None."""
    return (flags(r) or [None])[0]


def ask(r, kind, today, model=None):
    back = {"day": 4, "week": 9, "weekly": 8}[kind]
    since = today - dt.timedelta(days=back)
    move = {"day": f"Its share price moved {r.get('changePct') or 0:+.1f}% in the latest session ({r['histDates'][1]}).",
            "week": f"Its share price moved {r.get('ret1w') or 0:+.1f}% over the past week (to {r['histDates'][1]}).", "weekly": ""}[kind]
    goal = ("Search for why the share price moved, then for other material news." if kind != "weekly" else "Search for material news from the past week.")
    prompt = f"""Company: {r['shortName']} (ticker {r['symbol']}). Today is {today}. {move}
{goal} Prefer company announcements, filings, Reuters, WSJ, Bloomberg, CNBC, FT and major local financial press over stock-commentary sites.
Rules: use only the search results. Only news about this company, or a sector or macro event a source ties to this company. Ignore pages dated before {since}, pages retelling an event that itself happened before {since}, price-prediction pages and automatic stock-summary pages and pages that only list average price targets or ratings.
Never guess a cause: fill "reason" only if a source says the news drove the share price or it is clearly dated company news that a source links to the move; otherwise null. The reason must explain the direction of the move; do not add that nothing else happened.
Write in plain Simplified Chinese in your own words, never copying sentences; keep company names, tickers, guidance, consensus, Y/Y in English; one sentence each, at most 60 characters.
Reply with only this JSON: {{"reason": string or null, "reason_url": url of its source or null, "items": [{{"url": exact url from the search results, "tag": one of {'/'.join(TAGS)}, "zh": sentence}}]}} with at most {5 if kind != 'weekly' else 3} items, most important first, empty list if nothing material."""
    body = {"model": model or MODELS[0], "input": prompt, "max_output_tokens": 8000, "reasoning": {"effort": "low"},
            "tools": [{"type": "web_search", "search_type": "fast", "max_results": 10,
                       "filters": {"search_after_date_filter": since.strftime("%m/%d/%Y"), "search_domain_filter": JUNK}}]}
    q = urllib.request.Request("https://api.perplexity.ai/v1/agent", data=json.dumps(body).encode(),
                               headers={"Authorization": "Bearer " + os.environ["PERPLEXITY_API_KEY"], "Content-Type": "application/json"})
    for n in range(5):                                  # the account's rate limit is low: wait as told, then try again
        with PACE[0]:
            time.sleep(max(0, PACE[1] + 1.2 - time.time())); PACE[1] = time.time()
        try:
            with urllib.request.urlopen(q, timeout=180) as f: x = json.load(f)
            break
        except urllib.error.HTTPError as e:
            if e.code != 429 or n == 4: raise
            time.sleep(min(60, float(e.headers.get("Retry-After") or 0) or 8 * 2 ** n))
    cost = ((x.get("usage") or {}).get("cost") or {}).get("total_cost") or 0
    with PACE[0]: BILLED[0] += cost
    found = {i["url"]: i for o in x.get("output", []) if o.get("type") == "search_results" for i in o.get("results", []) if i.get("url")}
    text = " ".join(c.get("text", "") for o in x.get("output", []) if o.get("type") == "message" for c in o.get("content", []))
    m = re.search(r"\{.*\}", text, re.S)
    if not m: raise ValueError("no answer")
    a = json.loads(m[0])
    def dated(u):                                       # date and address come from the search result, never from the model
        d = str((found.get(u) or {}).get("date") or "")[:10]
        if re.search(r"/quotes?[/?.]|/quote_", u or ""): return None
        return d if re.fullmatch(r"\d{4}-\d\d-\d\d", d) and since <= D(d) <= today + dt.timedelta(days=1) else None
    site = lambda u: re.sub(r"^www\.", "", u.split("/")[2])
    items = [{"date": dated(i["url"]), "tag": i.get("tag") if i.get("tag") in TAGS else "其他", "zh": str(i["zh"])[:120], "source": site(i["url"]), "url": i["url"]}
             for i in a.get("items") or [] if i.get("zh") and dated(i.get("url"))]
    ru = a.get("reason_url")
    reason = {"zh": str(a["reason"])[:120], "date": dated(ru), "source": site(ru), "url": ru} if a.get("reason") and dated(ru) else None
    return {"items": items, "reason": reason}, cost


def update(rows, store, base, today):
    """store: {"weekly": date, "co": {symbol: {...}}}. Returns it updated; rows get their news fields."""
    co, start = store.setdefault("co", {}), not store.get("weekly")
    bad = lambda src: any(src == b[1:] or src.endswith("." + b[1:]) for b in JUNK)
    for c in co.values():                               # the block list also applies to what was saved before
        c["items"] = [i for i in c.get("items", []) if not bad(i["source"])]
        if c.get("reason") and bad(c["reason"]["source"]): c.pop("reason"); c.pop("moveDay", None)
    last = D(store["weekly"]) if not start else None
    weekly = start or ((today - last).days >= 1 and today.weekday() == 0) or (today - last).days >= 8
    jobs = []
    for r in rows:
        s, c = r["symbol"], co.get(r["symbol"], {})
        k = None if r.get("staleSince") else why(r); day = r["histDates"][1]
        r["mover"] = k; r["moves"] = [] if r.get("staleSince") else flags(r)
        fresh = c.get("moveDay") == day if k == "day" else bool(c.get("moveDay")) and (D(day) - D(c["moveDay"])).days < 5
        if k and not fresh: jobs.append((r, k))
        elif (weekly or not c.get("asked")) and not r.get("staleSince"): jobs.append((r, "weekly"))
    size = lambda j: max(abs(j[0].get("changePct") or 0), abs(j[0].get("ret1w") or 0) / 2)
    movers = sorted([j for j in jobs if j[1] != "weekly"], key=size, reverse=True)
    jobs = movers[:MAX_MOVERS] + [j for j in jobs if j[1] == "weekly"]
    limit = int(os.environ.get("NEWS_LIMIT") or 0)
    if limit: jobs = jobs[:limit]
    spent, lock, n = [0.0], threading.Lock(), {"day": 0, "week": 0, "weekly": 0, "reason": 0, "nothing": 0, "skipped": 0}; failed = {}

    def one(j):
        r, k = j
        if spent[0] >= MAX_COST or failed.get("stop"): n["skipped"] += 1; return
        try:
            try: a, c = ask(r, k, today, MODELS[jobs.index(j) % len(MODELS)])
            except ValueError: a, c = ask(r, k, today)   # an unreadable answer gets one more try
        except Exception as e:
            e = "HTTP %s" % e.code if hasattr(e, "code") else type(e).__name__
            with lock:
                failed[e] = failed.get(e, 0) + 1
                if e in ("HTTP 401", "HTTP 402", "HTTP 403"): failed["stop"] = 1
            return
        with lock:
            spent[0] += c; n[k] += 1; n["reason"] += k != "weekly" and bool(a["reason"]); n["nothing"] += not a["items"]
            e = co.setdefault(r["symbol"], {}); seen = {i["url"] for i in a["items"]}
            e["items"] = a["items"] + [i for i in e.get("items", []) if i["url"] not in seen]
            e["asked"] = str(today)
            if k != "weekly": e.update(moveDay=r["histDates"][1], moveKind=k, reason=a["reason"])
    if os.environ.get("PERPLEXITY_API_KEY") and jobs:
        with ThreadPoolExecutor(6) as ex: list(ex.map(one, jobs))
        done = n["weekly"] + n["day"] + n["week"]
        if weekly and not limit and done >= 0.8 * len(jobs): store["weekly"] = str(today)
    store["spent"] = store.get("spent", 0.0) + BILLED[0]
    if failed.get("stop"): store["blocked"] = True
    elif n["day"] + n["week"] + n["weekly"]: store["blocked"] = False
    print(f"news: movers {sum(bool(r.get('mover')) for r in rows)}, lookups {n}, failed {failed}, cost ${spent[0]:.4f}, weekly as of {store.get('weekly')}")
    for r in rows:
        c, b = co.get(r["symbol"], {}), base.get(r["symbol"], {})
        old = [] if c.get("asked") else b.get("news", [])       # the December snapshot, only until a first lookup
        keep = [i for i in c.get("items", []) + old if i.get("date") and (today - D(i["date"][:10])).days <= 21]
        c["items"] = [i for i in c.get("items", []) if (today - D(i["date"][:10])).days <= 21]
        for k in ("news", "newsTakeaway", "newsUpdated"): r.pop(k, None)
        if keep: r["news"] = sorted(keep, key=lambda i: i["date"], reverse=True)[:7]
        if c.get("asked"): r["newsUpdated"] = c["asked"]
        if r.get("mover") and c.get("moveDay"):
            x = c.get("reason")
            r["moveReason"] = {"kind": r["mover"], "day": c["moveDay"], **(x or {})}
    return store


LOW = 10.0


def ledger(store, other_spent):
    """Estimated API balance: the last balance the owner read off the billing page, minus what has been charged since.
    Perplexity offers no way to read the balance. A new value in the API_BALANCE secret restarts the count."""
    total, given = store.get("spent", 0.0) + other_spent, (os.environ.get("API_BALANCE") or "").strip().lstrip("$")
    if not re.fullmatch(r"\d+(\.\d+)?", given): return None
    if (store.get("ledger") or {}).get("given") != given: store["ledger"] = {"given": given, "base": total - BILLED[0]}
    left = float(given) - (total - store["ledger"]["base"])
    print("API balance estimate:", "LOW" if left < LOW else "fine")
    return {"left": round(left, 2), "low": left < LOW, "blocked": bool(store.get("blocked"))}
