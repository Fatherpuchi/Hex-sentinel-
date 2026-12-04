# oi_v1 spec (shadow only, text spec, no code yet)

Status: FROZEN at its git commit time (see batch1_errata_v1.md). Any change
needs oi_v2. Written offline. Endpoints are from memory and UNVERIFIED.

## 1. Purpose
Log, once a day, how crowded each coin is on Binance USD-M Futures (open
interest and the share of accounts long) and test ONE question: does the
crowding rank across coins relate to the next-24h return rank? Nothing reads
these numbers: not the guard, decisions, plans, the AIs or facts_v1. Live
execution stays BLOCKED.

## 2. Sources (public, no key)
- premiumIndex, all symbols in one request:
  GET https://fapi.binance.com/fapi/v1/premiumIndex
  Used for markPrice and lastFundingRate.
- Open interest, one request per coin:
  GET https://fapi.binance.com/fapi/v1/openInterest?symbol=<SYM>
  Expected key openInterest (coins).
- Global long/short account ratio, one request per coin:
  GET https://fapi.binance.com/futures/data/globalLongShortAccountRatio
  ?symbol=<SYM>&period=1h&limit=1
  Expected keys longShortRatio, longAccount, shortAccount, timestamp.
- Fear & Greed (descriptive only, one request per run):
  GET https://api.alternative.me/fng/?limit=1
- All four are written from memory, NOT verified by a pasted response. If a
  request fails or a key is missing the row is UNAVAILABLE. No shape is guessed.
- First-run gate: the first `check` is pasted by the owner. If open interest
  or the ratio fails for every coin, stop and write oi_v2. Nothing is patched.
- Universe: the 40 shadow coins. Symbol = coin + USDT, except
  SHIB = 1000SHIBUSDT.

## 3. Numbers per coin per UTC day
- mark_price, funding_rate (from premiumIndex).
- open_interest (coins), oi_usd = open_interest * mark_price.
- ls_ratio = longShortRatio (global accounts), long_pct = longAccount * 100.
- ratio_ts = timestamp returned, ratio_age_min = snapshot time - ratio_ts.
- snapshot_utc = local clock when the first request is sent; round trip
  seconds per coin.
- The 24h change in open interest is NOT stored in the snapshot. A report may
  compute it from the coin's own rows 24h apart (descriptive only).

## 4. Status
- UNAVAILABLE: request error or timeout (15 s, no retry), non-numeric or
  non-positive open interest, ls_ratio <= 0, missing mark_price.
- STALE: ratio_age_min > 90 (kept, not graded).
- OK: otherwise.

## 5. Storage
Table shadow_oi_v1 in shadow.db, append-only, own table. Columns at minimum:
id, created_utc, created_ms, day, symbol, api_symbol, status, reason,
mark_price, funding_rate, open_interest, oi_usd, ls_ratio, long_pct, ratio_ts,
ratio_age_min, round_trip_s, ret_24h, exit_px, grade, graded_utc.
Fear and Greed goes in its own small table shadow_oi_fng (day, value, label).
No other DB is written.

## 6. Collection
- Standalone oi_log.py (selftest | check | run | report). One run per UTC day;
  a second run on the same UTC day refuses. 0.25 s pause between coins.
  Does not touch run_sp, run_pw, daily.sh or any hook in v1.
- Run by hand at about the same time each day. The snapshot time is stored;
  the grading window is snapshot + 24h, not the calendar day.

## 7. Grading (self-contained)
- Entry = mark_price at the snapshot. Exit = close of the 1h futures candle
  nearest snapshot + 24h (public klines, same api symbol). ret_24h =
  (close / mark_price - 1) * 100. SHIB uses 1000SHIBUSDT for both prices, so
  no scaling is needed.
- No candle within 1 h of the target by snapshot + 30 h = UNAVAILABLE.
  |ret_24h| above 60 percent = UNAVAILABLE (bad data).

## 8. Primary test (registered before any data)
- ONE question: across coins on the same UTC day, does long_pct (share of
  accounts long) rank with the next-24h return? No direction is assumed.
- Statistic: for each UTC day with at least 20 OK graded coins, the Spearman
  rank correlation between long_pct and ret_24h (average ranks for ties).
  Primary number = the mean of the daily correlations.
- Test: bootstrap over days (10000 draws, fixed seed 1), two-sided, p < 0.05.
  One test, no correction.
- Read only when at least 20 such days exist. Not read earlier, not peeked at.
  Below 20 days the report prints counts only.
- Rough size estimate, not measured: with about 40 coins a daily correlation
  has sd about 0.16 under no effect, so the mean of 20 days has sd about 0.04.
  An effect below about 0.1 cannot be told from zero.
- Null means no effect larger than that, not no effect.

## 9. Descriptive only (no tests, no selection)
oi_usd rank vs return rank; funding vs return; the 24h change in open interest
from a coin's own rows; Fear and Greed vs the mean daily correlation; counts
per status. No cutoff is searched and no subgroup is picked after seeing data.

## 10. Never
Nothing here changes a decision, plan, stop, TP, the guard or any AI prompt.
These numbers are never sent to the AIs and never count as a vote.

## 11. Known limits
- The global account ratio counts accounts, not money; small accounts dominate.
- One snapshot a day; the ratio is hourly and can lag up to 90 minutes.
- Binance only. The 40 coins move together with BTC, so they are not independent.
- 20 days is short. A pass would only justify a longer forward test spec.
