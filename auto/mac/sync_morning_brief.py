#!/usr/bin/env python3
"""When sector_coverage_layout.json changes, send an encrypted copy of the list to the Morning Brief project on GitHub.
The page rebuilds itself about a minute later. Reads the JSON only; never edits it.  Usage: sync_morning_brief.py [--dry-run]"""
import base64, datetime as dt, hashlib, html, json, os, subprocess, sys, tempfile, time
WORK = os.path.expanduser("~/Documents/Work")
SRC = WORK + "/sector_coverage_layout.json"
STATE = WORK + "/scripts/.morning_brief_sync.json"
CERT = WORK + "/scripts/morning_brief_public.pem"      # can only lock files, not open them
REPO, BRANCH, PATH = "sishilalala/morning-brief", "price-test", "auto/coverage.enc"
HEADINGS = {"APAC", "Consumer Goods", "Consumer Cyclicals", "Consumer Services", "E-Commerce", "Internet & Media", "Financial Services", "Cloud", "Cloud & Semis", "MedTech", "Software"}
os.environ["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
DRY = "--dry-run" in sys.argv

def tell(msg):
    print(dt.datetime.now().strftime("%Y-%m-%d %H:%M"), msg)
    if not DRY:
        subprocess.run(["osascript", "-e", "on run a", "-e", 'display notification (item 1 of a) with title "Morning Brief 名单同步"', "-e", "end run", msg])

def main():
    for n in range(5):                                  # the file may still be being saved
        try: layout = json.load(open(SRC, encoding="utf-8")); break
        except ValueError: time.sleep(2)
    else: return tell("没有同步：coverage JSON 格式有错误，网页保持原样。")
    old = json.load(open(STATE)) if os.path.exists(STATE) else {}
    cols, tickers, bare, sec = [], [], [], None
    for c in layout["columns"]:
        els = []
        for e in c["elements"]:
            t = html.unescape(e.get("text", "")).strip()
            if e["type"].split()[0] == "hd": sec = t
            tk = e.get("tickers", [])
            if tk and sec not in HEADINGS: return tell("没有同步：有不认识的板块标题「%s」，网页保持原样。" % sec)
            tickers += tk
            if e["type"].split()[0] in ("tk", "bul") and t and not tk: bare.append(t)
            els.append({k: e[k] for k in ("type", "text", "tickers") if k in e})
        cols.append({"elements": els})
    tickers = sorted(set(tickers))
    if not all(isinstance(t, str) and t and " " not in t for t in tickers): return tell("没有同步：有 ticker 格式不对，网页保持原样。")
    if len(tickers) < 0.9 * len(old.get("tickers", [])): return tell("没有同步：名单一下子少了 10%% 以上（%d → %d），请确认。" % (len(old["tickers"]), len(tickers)))
    blob = json.dumps({"columns": cols}, ensure_ascii=False, sort_keys=True).encode()
    digest = hashlib.sha256(blob).hexdigest()
    if digest == old.get("digest") and old.get("branch") == BRANCH: return print("no change")
    added = sorted(set(tickers) - set(old.get("tickers", []))) if old else []
    gone = sorted(set(old.get("tickers", [])) - set(tickers))
    newbare = [t for t in bare if old and t not in old.get("bare", [])]
    if DRY: return print("would send %d tickers; added %s; removed %s; new lines without ticker %s" % (len(tickers), added, gone, newbare))
    with tempfile.TemporaryDirectory() as d:
        open(d + "/c.json", "wb").write(blob)
        subprocess.run(["openssl", "cms", "-encrypt", "-binary", "-aes-256-cbc", "-outform", "DER", "-in", d + "/c.json", "-out", d + "/c.enc", CERT], check=True)
        body = {"message": "Update coverage list", "branch": BRANCH, "content": base64.b64encode(open(d + "/c.enc", "rb").read()).decode()}
    api = "repos/%s/contents/%s" % (REPO, PATH)
    r = subprocess.run(["gh", "api", api + "?ref=" + BRANCH, "--jq", ".sha"], capture_output=True, text=True)
    if r.returncode == 0: body["sha"] = r.stdout.strip()
    r = subprocess.run(["gh", "api", "-X", "PUT", api, "--input", "-", "--silent"], input=json.dumps(body), capture_output=True, text=True)
    if r.returncode: return tell("没有同步成功：连不上 GitHub，下次改动时会再试。")
    json.dump({"digest": digest, "branch": BRANCH, "tickers": tickers, "bare": bare}, open(STATE, "w"), ensure_ascii=False)
    msg = "已同步 %d 家，网页约 1 分钟后更新。" % len(tickers)
    if added: msg += " 新增 " + ", ".join(added[:6]) + "。"
    if gone: msg += " 移除 " + ", ".join(gone[:6]) + "。"
    if newbare: msg += " 注意：「%s」没有填 tickers，不会出现在网页上。" % newbare[0]
    tell(msg)

if __name__ == "__main__":
    main()
