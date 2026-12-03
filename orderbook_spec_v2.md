# orderbook_v2 spec (shadow only, text spec, no code yet)

Status: FROZEN at its git commit time (errata 94). Any change needs orderbook_v3.
orderbook_spec_v1.md stays frozen and is never coded; v2 replaces it for code.

## Purpose
Log descriptive order-book liquidity numbers per coin from BOTH the Binance
Spot book and the USD-M Futures book, and later test, descriptively, whether
the Futures imbalance relates to the next 24h return. Nothing reads these
numbers: not the guard, decisions, plans, the AIs, or facts_v1. Live execution
stays BLOCKED.

## Sources (public, no key, one request per coin per market)
- SPOT: GET https://api.binance.com/api/v3/depth?symbol=<SYM>&limit=100
  Shape confirmed by a user-pasted request in v1 (AAVEUSDT, 2026-10-20): keys
  lastUpdateId, bids, asks; 100 levels per side; [price, qty] as strings; bids
  high to low, asks low to high.
- FUTURES: GET https://fapi.binance.com/fapi/v1/depth?symbol=<SYM>&limit=100
  Written from memory of the USD-M API. NOT verified by a pasted response.
  Expected keys lastUpdateId, bids, asks, same level format. If the request
  fails or a key is missing the row is UNAVAILABLE. No shape is guessed.
- Request weight (about 5 for limit 100) is from third-party sources, not
  verified against response headers.
- Universe: the 40 shadow coins. Symbol = coin + USDT on both markets, except
  FUTURES SHIB = 1000SHIBUSDT. The SPOT SHIB symbol is unconfirmed: if its
  request fails the row is UNAVAILABLE. No mapping is guessed.
- Futures qty is in coin units (1000 SHIB units for 1000SHIBUSDT), so
  price*qty is USDT notional. Band edges and imbalance use ratios, so the 1000x
  scaling does not change them.
- First-run gate: the first `check` is pasted by the owner. If FUTURES fails
  for every coin, the code stops and a v3 spec is written; nothing is patched.

## Numbers per snapshot (same for each market)
- best_bid, best_ask, mid = (best_bid + best_ask) / 2,
  spread_pct = (best_ask - best_bid) / mid * 100.
- Bands b in {0.1, 0.25, 0.5} percent of mid. Bid notional B = sum(price*qty)
  over bids with price >= mid*(1-b/100). Ask notional A = same over asks with
  price <= mid*(1+b/100).
- A band is covered only if the deepest returned level on EACH side lies at or
  beyond the band edge. If not covered, that band is n/a for both sides. Never
  estimated.
- Imbalance per covered band I = (B - A) / (B + A). n/a if B + A == 0.
- Largest wall per side inside the 0.5% band (only if that band is covered,
  else n/a): price, notional, distance % from mid, share of that side's 0.5%
  band notional.
- snapshot_utc = local clock when the request was sent; lastUpdateId stored;
  round trip seconds stored.

## Status (same for each market)
- UNAVAILABLE: request error or timeout (15 s, no retry), non-numeric values,
  empty side, best_bid >= best_ask, bids or asks not sorted, mid <= 0.
- STALE: round trip > 5 s (numbers kept, excluded from grading).
- PARTIAL: any band n/a (numbers kept for covered bands).
- OK: otherwise.
- No price cross-check against a report price (none exists in a standalone run).
## Storage
Table shadow_orderbook_v2 in shadow.db, append-only, own table. Columns at
minimum: id, created_utc, market (SPOT or FUT), symbol, api_symbol, status,
reason, last_update_id, round_trip_s, best_bid, best_ask, mid, spread_pct, per
band (0.1, 0.25, 0.5) bid_notional, ask_notional, imbalance, wall fields,
numbers_json. The raw book is not stored. No other DB is written.

## Collection
- Standalone script orderbook_log.py (check | run | report | selftest), run
  once a day right before `sp`. Per coin: one SPOT then one FUT request, 0.25 s
  pause between requests. Does not modify run_sp, run_pw, or any hook.
- One run per UTC day. A second run on the same UTC day refuses. There is no
  "new" flag in v2.

## Evaluation (registered before any data)
- ONE primary question: does the sign of the FUTURES 0.25% imbalance agree
  with the sign of the next-24h return?
- Pairing: a FUT snapshot pairs with a shadow_counterfactual row only if same
  coin, snapshot_utc <= row created_utc, and no more than 60 minutes earlier.
  Never use a snapshot taken after the call. Unpaired snapshots are logs only
  and are never graded.
- Return = move_pct of the paired shadow_counterfactual row (same entry/exit
  method as counterfactual_grade.py).
- Excluded from grading and counted separately: status not OK or
  PARTIAL-with-0.25%-covered, STALE, imbalance exactly 0 or n/a, move_pct
  exactly 0.
- Comparator: always-up baseline. Statistic: hit rate of the imbalance sign
  minus the always-up hit rate, with its binomial sd. No pass bar. No causal
  claim.
- The report refuses below 30 graded paired rows. 30 is a minimum for
  reading, not evidence of reliability. Not read earlier, not peeked at.
- Null means: no effect larger than the detectable size for this sample. It
  does not mean no effect exists.
- SPOT numbers and the FUT-minus-SPOT imbalance difference are DESCRIPTIVE
  only: no test, no selection of the better market after seeing data.
- Bands, limit and status rules are not tuned on seen data.

## Never
- Order-book numbers must not trigger BUY/SELL, change a decision, plan, stop,
  TP, or the agreement guard.
- Full books are never sent to the AIs.

## Known limits
- Displayed orders can be cancelled or fake; one exchange only.
- A snapshot is stale within minutes while the main horizon is 24H.
- 100 levels may not reach the 0.5% band for liquid coins (BTC, ETH): those
  rows are PARTIAL on both markets.
- Pairing is only with shadow_counterfactual rows (held agreed calls), so
  paired rows accumulate slowly; the rate per day is not known.
- Not in v2: evaluating all snapshots against klines returns (needs v3).
- The Futures endpoint and weight are unverified until the first check.
