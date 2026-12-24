"""Test: can GitHub reach Yahoo daily prices? Prints counts only, never names."""
import collections, datetime as dt, json, os, time, urllib.error, urllib.parse, urllib.request
tickers = os.environ["COVERAGE_TICKERS"].split()
ok, errors, ages, start = 0, collections.Counter(), collections.Counter(), time.time()
now = dt.datetime.now(dt.timezone.utc)
for t in tickers:
    url = "https://query1.finance.yahoo.com/v8/finance/chart/" + urllib.parse.quote(t) + "?range=6mo&interval=1d"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20) as r:
            x = json.load(r)["chart"]["result"][0]
        closes = [c for c in x["indicators"]["quote"][0]["close"] if c is not None]
        if len(closes) < 2 or not x["meta"].get("regularMarketPrice"):
            errors["empty"] += 1
        else:
            ok += 1
            ages[(now - dt.datetime.fromtimestamp(x["meta"]["regularMarketTime"], dt.timezone.utc)).days] += 1
    except urllib.error.HTTPError as e:
        errors["HTTP %d" % e.code] += 1
        if errors["HTTP 429"] >= 10:
            print("stopped early: Yahoo is refusing requests")
            break
    except Exception as e:
        errors[type(e).__name__] += 1
    time.sleep(0.4)
print("RESULT total=%d ok=%d errors=%s days_since_last_trade=%s seconds=%d" % (len(tickers), ok, dict(errors), dict(sorted(ages.items())), time.time() - start))
