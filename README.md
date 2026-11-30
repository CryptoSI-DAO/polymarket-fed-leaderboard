# Polymarket Fed Decision Leaderboard

> ## ⚠️ ERRATUM (2026-11-30) — the P&L figures in this README are WRONG
>
> Polymarket's own accounting for the #1 wallet below (`cigarettes`) shows **Total PnL ≈ −$58K on $628M lifetime volume** (187K markets traded, biggest single win $2.6M) — roughly breakeven, **not** the "+$10.68M at 96.4% win rate" claimed below. The same inflation affects every maker-style wallet in these CSVs.
>
> **Root cause (verified):** `02_analyze.py` double-credits offsetting fills. Its per-outcome share/cash netting collapses maker-style paired legs into phantom "free" share stacks, and redemption math then pays every surviving share $1. Smoking gun: the entire claimed $10.7M sits in **five entries of the same Xi Jinping market**, while Polymarket's official records show the wallet's biggest single win ever is $2.6M — the rest is the same position counted repeatedly. Win-*rates* from this script are equally unreliable.
>
> **Additional data trap:** the v1 Data API caps per-market history at 10,000 trades, so the busiest Fed markets are partially captured here. And note `data-api.polymarket.com/v2/user-pnl`, while per-wallet, returns polluted aggregates (reports $171B volume for this wallet vs $628M actual) — don't use it as ground truth either.
>
> **What remains trustworthy:** market/trade archaeology, the raw pulls, and per-position data from `v2/positions` (cross-checks cleanly against `v2/value` and profile stats). **Do not trust the P&L columns for high-frequency wallets.** Cross-check any wallet against its Polymarket profile before drawing conclusions.

Who actually made money trading **Fed interest-rate decision markets** on Polymarket — and how good were they? *(Original analysis follows — preserved for the record, with the erratum above applying to all P&L figures.)*

This is a small research pipeline (3 Python scripts, stdlib-only, zero dependencies) that pulls the complete trade history of every closed Fed decision market on Polymarket, computes per-wallet realised P&L, and ranks the leaders.

## The headline

**643,129 trades across 16 closed Fed events (71 sub-markets), pulled September 2026.**

| Rank | Wallet | Realised P&L | Volume | Win rate |
|---|---|---|---|---|
| 1 | `0xd218e474…` ("cigarettes") | **$10.68M** | $32.9M | 96.4% |
| 2 | `0xfbfd14dd…` | $5.53M | $861K | 88.1% |
| 3 | `0x386819f3…` | $4.86M | $339K | **100%** (15/15) |
| 4 | `0x8e9eedf2…` | $3.11M | — | 94.3% |
| 5 | `0x7b676d5a…` | $2.59M | — | 65.0% |

A 96% win rate on rate decisions across 56 resolved markets is not luck — the top wallets are almost certainly running informed macro strategies (and/or doubling as market makers on the sides). Full per-wallet detail in `leaders_min10.csv` and `top100_detail.json`.

## Pipeline

| Script | What it does |
|---|---|
| `01_pull_trades.py` | Discovers closed Fed events via Gamma `public-search`, walks every sub-market's trade history via the Data API (10k-offset cap handled explicitly — capped markets are flagged, not skipped silently) |
| `02_analyze.py` | Streams `trades_raw.ndjson`, builds per-wallet/per-market positions, computes realised P&L: `redemption_value − cost_basis` (winning shares redeem at $1, losers at $0) |
| `03_sep2026_follow.py` | Deep-dive: top-10 wallets' recent activity on the September 2026 FOMC board (30d / 7d / 24h + net position) |

No API keys, no auth — everything comes from Polymarket's public Gamma + Data APIs.

## Files

- `leaders.csv` / `leaders_min5.csv` / `leaders_min10.csv` / `leaders_min20.csv` — leaderboards at various minimum-resolved-market thresholds
- `specialists.csv` — wallets profitable only within Fed markets
- `top100_detail.json` — top-100 wallets with per-market breakdowns
- `progress.json`, `pull.log` — puller state

**Not included:** `trades_raw.ndjson` (600MB of raw trades — regenerate with script 01 if you want it).

## Method notes & caveats

- P&L is **realised only** — wallets that held to resolution. Active market makers who flip positions mid-market are compensated via spreads, which this doesn't capture.
- Markets where history exceeded the 10k-trade API cap are marked capped in `progress.json`; their totals may slightly undercount.
- Wallets are pseudonymous on-chain identities. Nothing here alleges anything about any real-world person.
- Research, not financial advice. Past win rates are not future edge — especially against these particular counterparties.

## Reproduce

```bash
python3 01_pull_trades.py   # ~600MB of trades, resumable via progress.json
python3 02_analyze.py       # writes the leaderboards
python3 03_sep2026_follow.py
```

Any Python ≥3.8. No dependencies.
