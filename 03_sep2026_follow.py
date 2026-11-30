#!/usr/bin/env python3
"""Deep dive: top-10 wallets' RECENT activity on Sept 2026 FOMC markets.
Show last 30d, last 7d, last 24h, plus net position."""
import json, urllib.request, time
from collections import defaultdict
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"
SEP2026 = [
    ("0x5e464d85eb49f22d876f3ed6168a7db5e2288e9ae1eb91effd2758e994676f86", "50+ bps cut", 0.001),
    ("0xac02cbb049e46d6a3627c0fdf52fa554982a9025d45968207b362acb6ca4b830", "25 bps cut", 0.005),
    ("0xa3b36b2d6104d34af4e6c6215fc818e43352e78a748fbfb0b85e3a35f71dec9a", "no change", 0.425),
    ("0x876506d8b2bd7a0d3fa4fe18c024eee6e1dd81ee24c26795dadd6cfe4a7b5d0d", "25 bps hike", 0.555),
    ("0x2e4b58fc18dbffd74d5275d89fb070943f21992763c45dcadd81391b83bde13c", "50+ bps hike", 0.007),
]
TOP10 = [
    ("0xd218e474776403a330142299f7796e8ba32eb5c9", "cigarettes"),
    ("0xfbfd14dd4bb607373119de95f1d4b21c3b6c0029", "?"),
    ("0x386819f3c86b123f6c42a874331dedcd3a9e5683", "?"),
    ("0x8e9eedf20dfa70956d49f608a205e402d9df38e4", "?"),
    ("0x7b676d5a6379855773d405fcf19b9aa577651b07", "?"),
    ("0x63d43bbb87f85af03b8f2f9e2fad7b54334fa2f1", "?"),
    ("0x48185887c8dc95de60ee89722f1d0ee7894cbf0b", "?"),
    ("0x0914c946a8e2843113494be5676c0c82c02b9c93", "?"),
    ("0x2a21da2e20fa5b69381d7d44bd73f879c1aefb6c", "?"),
    ("0x727bfdcb0ae1a00eca35c4d0a9b85f4e42d4d1a2", "?"),
]

def get(url, retries=3):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            return json.load(urllib.request.urlopen(req, timeout=30))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            if "max historical trades offset" in body:
                return {"_capped": True}
            last = e; time.sleep(0.6 * (2**i))
        except Exception as e:
            last = e; time.sleep(0.6 * (2**i))
    raise last

now = int(time.time())
DAY = 86400
buckets = {"24h": now-DAY, "7d": now-7*DAY, "30d": now-30*DAY, "all": 0}

# pull all 5 markets
market_data = {}
for cid, label, _ in SEP2026:
    trades = []
    offset = 0
    while True:
        data = get(f"https://data-api.polymarket.com/trades?market={cid}&limit=500&offset={offset}")
        if isinstance(data, dict) and data.get("_capped"): break
        if isinstance(data, dict): data = data.get("data", data.get("trades", []))
        if not data: break
        trades.extend(data)
        if len(data) < 500: break
        offset += 500
        time.sleep(0.15)
    market_data[cid] = trades
    print(f"  {label:<14}: pulled {len(trades):>5} trades", flush=True)

# for each top wallet, find their trades across all 5 markets
print()
print("=" * 100)
print("PER-WALLET BREAKDOWN — top 10 wallets on Sept 2026 FOMC markets")
print("=" * 100)

top_wallets = {w for w, _ in TOP10}
for w_addr, w_pseudo in TOP10:
    by_market = defaultdict(list)
    for cid, trades in market_data.items():
        for t in trades:
            if t.get("proxyWallet") == w_addr:
                by_market[cid].append(t)
    if not any(by_market.values()):
        print(f"\n  {w_addr[:14]}  ({w_pseudo})  — NO trades on any Sept 2026 market")
        continue
    print(f"\n  {w_addr[:14]}  ({w_pseudo})")
    for cid, label, current_price in SEP2026:
        trades = by_market.get(cid, [])
        if not trades: continue
        # tally by recency
        for b_name, b_cut in buckets.items():
            sub = [t for t in trades if int(t.get("timestamp", 0)) >= b_cut]
            if not sub: continue
            buys = sum(float(t["size"])*float(t["price"]) for t in sub if t.get("side")=="BUY")
            sells = sum(float(t["size"])*float(t["price"]) for t in sub if t.get("side")=="SELL")
            net_cash = buys - sells  # positive = net buyer
            net_shares = sum(float(t["size"]) if t.get("side")=="BUY" else -float(t["size"]) for t in sub)
            side_summary = "BUY" if net_cash > 0 else "SELL"
            print(f"    [{b_name:>4}] {label:<14}  {len(sub):>2} trades  {side_summary} {abs(net_cash):>10,.0f} USDC  ({net_shares:+.0f} shares)  mkt @ {current_price*100:.1f}%")

# also: which wallets are NEW to Sept 2026 (only show recent activity, not historical)
print()
print("=" * 100)
print("RECENT-ONLY (last 30 days) — wallets that put fresh money on Sept 2026")
print("=" * 100)
print()
print(f"{'#':>2} {'Wallet':<14} {'Pseudo':<22} {'Outcome':<14} {'Side':<5} {'USDC':>10} {'Shares':>9} {'Mkt price':>9}")
print("-" * 100)
recent_summary = []
for w_addr, w_pseudo in TOP10:
    for cid, label, current_price in SEP2026:
        trades = [t for t in market_data.get(cid, []) if t.get("proxyWallet") == w_addr]
        recent = [t for t in trades if int(t.get("timestamp", 0)) >= now-30*DAY]
        if not recent: continue
        # find pseudonym from any trade
        pseudo = next((t.get("pseudonym","?") for t in trades if t.get("pseudonym")), "?")
        buys = sum(float(t["size"])*float(t["price"]) for t in recent if t.get("side")=="BUY")
        sells = sum(float(t["size"])*float(t["price"]) for t in recent if t.get("side")=="SELL")
        net_cash = buys - sells
        net_shares = sum(float(t["size"]) if t.get("side")=="BUY" else -float(t["size"]) for t in recent)
        if abs(net_cash) < 50: continue  # skip dust
        recent_summary.append((w_addr, pseudo, label, "BUY" if net_cash>0 else "SELL", abs(net_cash), net_shares, current_price))

# sort by USDC size
recent_summary.sort(key=lambda r: -r[4])
for i, (w, p, label, side, usdc, shares, mp) in enumerate(recent_summary, 1):
    print(f"{i:>2} {w[:12]:<14} {p[:20]:<22} {label:<14} {side:<5} ${usdc:>9,.0f} {shares:>+8.0f} {mp*100:>8.1f}%")

# AGGREGATE
print()
print("=" * 100)
print("AGGREGATE — net USDC of all top-10 wallets per outcome (last 30d)")
print("=" * 100)
agg = defaultdict(float)
for w_addr, _ in TOP10:
    for cid, label, _ in SEP2026:
        trades = [t for t in market_data.get(cid, []) if t.get("proxyWallet") == w_addr]
        recent = [t for t in trades if int(t.get("timestamp", 0)) >= now-30*DAY]
        for t in recent:
            sign = 1 if t.get("side")=="BUY" else -1
            agg[label] += sign * float(t["size"]) * float(t["price"])
print()
for label in ["50+ bps cut", "25 bps cut", "no change", "25 bps hike", "50+ bps hike"]:
    bar = "█" * int(min(60, abs(agg[label]) / 1000))
    sign = "+" if agg[label] > 0 else "-"
    print(f"  {label:<14}  net USDC: {sign}${abs(agg[label]):>10,.0f}  {bar}")
