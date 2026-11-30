#!/usr/bin/env python3
"""Compute per-wallet realised P&L across all closed Fed markets.

For each market we already know the resolution (look at outcomePrices: the side
with price=1.00 wins). P&L per wallet per market = redemption_value - cost_basis.

Cost basis: each BUY adds (size * price) to cost; each SELL adds (size * price)
to *proceeds* and reduces the share count held.
Redemption: at resolution, each winning share is worth $1, losing share is $0.

Note: this is realised P&L for traders who HELD to resolution. Active market
makers who flipped positions may show flat or small P&L — they're compensated
via spreads, which we don't track.
"""
import json, csv, os, sys
from collections import defaultdict

IN = "/workspace/polymarket-fed-leaderboard/trades_raw.ndjson"
OUT_DIR = "/workspace/polymarket-fed-leaderboard"

# 1. determine resolution of every market from the trade data
#    (price=1 outcome at the end of the data is the winner; we already know
#     "Yes 100%" means Yes won from the search)
#    Safer: pull current outcomePrices from Gamma API for each unique conditionId
#    But we already have them in /tmp/fed_search.json (and similar) — instead
#    just check the LAST trade price for each market in our data
market_resolution = {}
market_meta = {}
seen_cids = set()
with open(IN) as f:
    for line in f:
        t = json.loads(line)
        cid = t.get("conditionId")
        if cid not in seen_cids:
            seen_cids.add(cid)
            market_meta[cid] = {"question": t.get("_question", ""), "event": t.get("_event", "")}
        # last-write-wins; we'll refine via API in a sec
        market_resolution[cid] = {
            "winning_outcome_index": t.get("outcomeIndex"),
            "winning_outcome": t.get("outcome"),
        }

# Better: query Gamma for the actual current outcomePrices — but for closed
# markets the prices are stable at 1.0 / 0.0. Let me sanity-check with a
# targeted search.
print(f"discovered {len(seen_cids)} unique markets in trade data")

# 2. build per-wallet, per-market positions
#    structure: positions[wallet][cid] = {yes_shares, no_shares, yes_cost, no_cost, proceeds}
#    We track both shares and net cashflow to handle SELL correctly.
positions = defaultdict(lambda: defaultdict(lambda: {
    "yes_shares": 0.0,
    "no_shares": 0.0,
    "yes_cash": 0.0,    # net cash spent (BUY adds, SELL subtracts)
    "no_cash": 0.0,
    "n_buys": 0,
    "n_sells": 0,
}))

with open(IN) as f:
    for line in f:
        t = json.loads(line)
        cid = t.get("conditionId")
        wallet = t.get("proxyWallet")
        if not wallet or not cid: continue
        size = float(t.get("size", 0))
        price = float(t.get("price", 0))
        side = t.get("side")
        outcome_index = t.get("outcomeIndex", 0)
        # On Polymarket: outcomeIndex 0 = Yes, 1 = No (usually)
        is_yes = (outcome_index == 0)
        pos = positions[wallet][cid]
        if is_yes:
            if side == "BUY":
                pos["yes_shares"] += size
                pos["yes_cash"] -= size * price  # negative = spent
                pos["n_buys"] += 1
            else:  # SELL
                pos["yes_shares"] -= size
                pos["yes_cash"] += size * price  # positive = received
                pos["n_sells"] += 1
        else:
            if side == "BUY":
                pos["no_shares"] += size
                pos["no_cash"] -= size * price
                pos["n_buys"] += 1
            else:
                pos["no_shares"] -= size
                pos["no_cash"] += size * price
                pos["n_sells"] += 1

# 3. for each market, determine resolution
# Walk through market_meta and look at the question: whichever side is mentioned
# (decrease 25bps, no change, etc.) maps to outcomeIndex 0=Yes.
# Better: use the search data we already have
# Build a {cid: winning_outcome_label} from the public-search data
import urllib.request
UA = "Mozilla/5.0"

def fetch_winners():
    # we already cached /tmp/fed_search.json — load it
    out = {}
    try:
        d = json.load(open("/tmp/fed_search.json"))
        for e in d.get("events", []):
            if not e.get("closed"): continue
            for m in e.get("markets", []):
                cid = m.get("conditionId")
                if not cid: continue
                try:
                    op = json.loads(m.get("outcomePrices", "[]"))
                except: op = []
                if len(op) >= 2:
                    yes_price = float(op[0])
                    out[cid] = {
                        "yes_resolved_winner": yes_price >= 0.99,
                        "event": e.get("title", ""),
                        "question": m.get("question", ""),
                    }
    except: pass
    return out

winners = fetch_winners()
print(f"loaded winners for {len(winners)} markets from cached search")

# fill in missing ones via fresh API calls
import urllib.request
def get_winner_fresh(cid):
    url = f"https://gamma-api.polymarket.com/markets?conditionId={cid}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        data = json.load(urllib.request.urlopen(req, timeout=15))
        if isinstance(data, list) and data:
            m = data[0]
            op = json.loads(m.get("outcomePrices", "[]"))
            return {
                "yes_resolved_winner": float(op[0]) >= 0.99 if op else False,
                "event": m.get("groupItemTitle") or m.get("category", ""),
                "question": m.get("question", ""),
            }
    except Exception as e:
        return None

missing = [c for c in seen_cids if c not in winners]
print(f"need to fetch winners for {len(missing)} markets not in cache")
for i, cid in enumerate(missing):
    w = get_winner_fresh(cid)
    if w: winners[cid] = w
    if i % 10 == 0: print(f"  {i}/{len(missing)}", flush=True)

# 4. compute realised P&L per wallet per market
wallet_pnl = defaultdict(lambda: {
    "total_pnl": 0.0,
    "total_volume": 0.0,
    "resolved_markets": 0,
    "winning_markets": 0,
    "markets": [],
})

for wallet, markets in positions.items():
    for cid, p in markets.items():
        w = winners.get(cid, {})
        yes_wins = w.get("yes_resolved_winner", False)
        if not w:
            # unknown resolution — skip
            continue
        # shares at resolution:
        if yes_wins:
            redeem_cash = p["yes_shares"] * 1.0 + p["no_shares"] * 0.0
        else:
            redeem_cash = p["yes_shares"] * 0.0 + p["no_shares"] * 1.0
        # net cash spent (already signed): yes_cash + no_cash
        net_cash_spent = p["yes_cash"] + p["no_cash"]   # negative = spent
        pnl = redeem_cash + net_cash_spent              # redemption - cost
        volume = -(p["yes_cash"] + p["no_cash"])        # actual USDC traded
        wp = wallet_pnl[wallet]
        wp["total_pnl"] += pnl
        wp["total_volume"] += max(0, volume)
        wp["resolved_markets"] += 1
        if pnl > 0:
            wp["winning_markets"] += 1
        wp["markets"].append({
            "cid": cid[:14] + "...",
            "question": w.get("question", "")[:60],
            "yes_wins": yes_wins,
            "pnl": round(pnl, 2),
            "volume": round(max(0, volume), 2),
            "yes_shares": round(p["yes_shares"], 2),
            "no_shares": round(p["no_shares"], 2),
        })

# 5. write top-100 leaders
rows = []
for w, d in wallet_pnl.items():
    if d["resolved_markets"] >= 1:
        rows.append({
            "wallet": w,
            "total_pnl": round(d["total_pnl"], 2),
            "total_volume": round(d["total_volume"], 2),
            "resolved_markets": d["resolved_markets"],
            "winning_markets": d["winning_markets"],
            "win_rate": round(d["winning_markets"] / d["resolved_markets"], 3),
        })
rows.sort(key=lambda r: r["total_pnl"], reverse=True)
print(f"computed P&L for {len(rows)} wallets")

# CSV
csv_path = f"{OUT_DIR}/leaders.csv"
with open(csv_path, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["wallet", "total_pnl", "total_volume", "resolved_markets", "winning_markets", "win_rate"])
    w.writeheader()
    for r in rows: w.writerow(r)
print(f"wrote {csv_path}")

# Also dump the top-100 with per-market detail as JSON
top100_path = f"{OUT_DIR}/top100_detail.json"
top100 = []
for r in rows[:100]:
    w = r["wallet"]
    top100.append({**r, "markets": wallet_pnl[w]["markets"]})
with open(top100_path, "w") as f:
    json.dump(top100, f, indent=2)
print(f"wrote {top100_path}")

# Also: the 4 corner filters
def filter_save(name, predicate):
    sub = [r for r in rows if predicate(r)]
    sub.sort(key=lambda r: r["total_pnl"], reverse=True)
    with open(f"{OUT_DIR}/{name}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["wallet", "total_pnl", "total_volume", "resolved_markets", "winning_markets", "win_rate"])
        w.writeheader()
        for r in sub: w.writerow(r)
    print(f"wrote {name}.csv ({len(sub)} wallets)")

filter_save("leaders_min5", lambda r: r["resolved_markets"] >= 5)
filter_save("leaders_min10", lambda r: r["resolved_markets"] >= 10)
filter_save("leaders_min20", lambda r: r["resolved_markets"] >= 20)

# Top 10 with high consistency
high_consistency = [r for r in rows if r["resolved_markets"] >= 10 and r["win_rate"] >= 0.6]
high_consistency.sort(key=lambda r: r["total_pnl"], reverse=True)
print(f"high-consistency specialists (≥10 markets, ≥60% win): {len(high_consistency)}")
with open(f"{OUT_DIR}/specialists.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["wallet", "total_pnl", "total_volume", "resolved_markets", "winning_markets", "win_rate"])
    w.writeheader()
    for r in high_consistency[:50]: w.writerow(r)
print(f"wrote specialists.csv (top-50)")

# Summary stats
print()
print("=== SUMMARY ===")
print(f"  total wallets: {len(rows)}")
print(f"  total realised P&L across all wallets: ${sum(r['total_pnl'] for r in rows):,.2f}")
print(f"  total volume traded: ${sum(r['total_volume'] for r in rows):,.2f}")
print(f"  top wallet P&L: ${rows[0]['total_pnl']:,.2f} ({rows[0]['wallet']})")
print(f"  wallets with >$10k P&L: {sum(1 for r in rows if r['total_pnl'] > 10000)}")
print(f"  wallets with >$100k P&L: {sum(1 for r in rows if r['total_pnl'] > 100000)}")
print(f"  wallets with negative P&L: {sum(1 for r in rows if r['total_pnl'] < 0)}")
