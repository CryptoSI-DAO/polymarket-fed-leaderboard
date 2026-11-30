#!/usr/bin/env python3
"""Pull all trades for the closed Fed events.

Data API caps offset at 10,000 per market (returns 400 'max historical trades
offset of 10000 exceeded' beyond that). We catch the 400, mark the market as
capped, and move on.
"""
import json, urllib.request, urllib.error, time, os, sys

OUT = "/workspace/polymarket-fed-leaderboard/trades_raw.ndjson"
PROGRESS = "/workspace/polymarket-fed-leaderboard/progress.json"
LOG = "/workspace/polymarket-fed-leaderboard/pull.log"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

def get(url, retries=3):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            return json.load(urllib.request.urlopen(req, timeout=30))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            if "max historical trades offset" in body:
                return {"_capped": True, "_offset": e.code}
            last = e
            time.sleep(0.5 * (2 ** i))
        except (urllib.error.URLError, TimeoutError) as e:
            last = e
            time.sleep(0.5 * (2 ** i))
    raise last

# clear previous output
open(OUT, "w").close()
log_f = open(LOG, "w")

def log(msg):
    print(msg, flush=True)
    log_f.write(msg + "\n"); log_f.flush()

# 1. discover all closed Fed markets
log("→ discovering closed Fed markets...")
search = get("https://gamma-api.polymarket.com/public-search?q=Fed%20decision&limit_per_type=20")
closed_events = [e for e in search.get("events", []) if e.get("closed")
                 and ("Fed decision" in e.get("title", "") or "Fed Decision" in e.get("title", ""))]
log(f"  found {len(closed_events)} closed Fed events")

# collect only the 50bps / 25bps / no-change sub-markets
markets = []
for e in closed_events:
    for m in e.get("markets", []):
        cid = m.get("conditionId")
        if cid:
            markets.append({
                "event": e.get("title", ""),
                "question": m.get("question", ""),
                "conditionId": cid,
                "volume": m.get("volume", 0),
            })
log(f"  → {len(markets)} sub-markets to pull")

# 2. paginate /trades per market
progress = {"markets": {}, "capped_markets": [], "total_trades": 0, "total_bytes": 0}
out = open(OUT, "a")
total_bytes = 0
t0 = time.time()
LIMIT = 500

for i, m in enumerate(markets, 1):
    cid = m["conditionId"]
    offset = 0
    pulled = 0
    capped = False
    while True:
        url = f"https://data-api.polymarket.com/trades?market={cid}&limit={LIMIT}&offset={offset}"
        data = get(url)
        if isinstance(data, dict) and data.get("_capped"):
            capped = True
            break
        if isinstance(data, dict): data = data.get("data", data.get("trades", []))
        if not data: break
        for t in data:
            t["_event"] = m["event"]
            t["_question"] = m["question"]
            line = json.dumps(t, separators=(",", ":")) + "\n"
            out.write(line); total_bytes += len(line); pulled += 1
        if len(data) < LIMIT: break
        offset += LIMIT
        time.sleep(0.12)
    progress["markets"][cid] = pulled
    progress["total_trades"] += pulled
    progress["total_bytes"] = total_bytes
    if capped:
        progress["capped_markets"].append({"cid": cid, "q": m["question"][:60], "pulled": pulled})
    flag = " [CAPPED @10k]" if capped else ""
    log(f"  [{i:>2}/{len(markets)}] {m['event'][:25]:<25}  {m['question'][:48]:<48}  {pulled:>5}{flag}")

out.close()
progress["elapsed_sec"] = time.time() - t0
with open(PROGRESS, "w") as f: json.dump(progress, f, indent=2)

# final summary BEFORE closing the log
log("")
log(f"✓ done: {progress['total_trades']} trades, {total_bytes/1e6:.1f} MB raw, {progress['elapsed_sec']:.0f}s")
if progress["capped_markets"]:
    log(f"  {len(progress['capped_markets'])} market(s) hit the 10,000 offset cap")
log_f.close()
