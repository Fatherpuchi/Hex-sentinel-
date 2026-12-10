# hl_whales_v1 spec (shadow only, text spec, no code yet)

Status: FROZEN at its git commit time (see batch1_errata_v1.md). Any change
needs hl_whales_v2. Written offline. Endpoint details come from third-party
pages and are UNVERIFIED by a pasted response.

## 1. Purpose
Once a day, record how the largest Hyperliquid perp accounts are positioned per
coin, and test ONE question: across coins on the same UTC day, does the net
long share of those accounts rank with the next-24h return? Nothing reads these
numbers: not the guard, decisions, plans, the AIs or facts_v1. Live execution
stays BLOCKED.

## 2. Sources (public, no key)
- Info: POST https://api.hyperliquid.xyz/info with a JSON body.
  {"type":"metaAndAssetCtxs"}: coin names (universe) and per-coin markPx.
  {"type":"clearinghouseState","user":"0x..."}: assetPositions with coin and
  signed size szi; marginSummary with accountValue.
- Wallet seed, used ONCE: https://stats-data.hyperliquid.xyz/Mainnet/leaderboard
  a public JSON file reported to be about 39 MB. Its field names are not known
  to this spec; the seed code reads the account value field and stops with a
  message if it cannot find one.
- Binance USD-M Futures premiumIndex (mark_price) and 1h klines (grading),
  exactly as in oi_v1.
- If metaAndAssetCtxs or the seed fails on the first check, the code stops and
  hl_whales_v2 is written. Nothing is patched.

## 3. Wallet set (fixed before any data)
- The 100 accounts with the largest account value in the leaderboard file at
  seed time. Size, not profit: ranking by past profit selects winners and would
  bias the test.
- Saved once to hl_wallets_v1.json (public addresses only). `seed` refuses if
  that file exists. The set is never refreshed in v1. A wallet that later holds
  nothing stays in the set and counts as zero.

## 4. Numbers per coin per UTC day
- For each wallet position with szi not 0: notional = szi * markPx (Hyperliquid
  markPx). Hyperliquid coin names are used as-is for the 40 shadow coins,
  except kSHIB, which maps to SHIB. A coin with no Hyperliquid name has no row.
- long_usd, short_usd, n_long, n_short, gross = long_usd + short_usd,
  net = long_usd - short_usd, net_share = net / gross.
- snapshot_utc = time of the first request; mark_price = Binance premiumIndex
  mark at the same run (the entry price for grading).

## 5. Status
- UNAVAILABLE: metaAndAssetCtxs fails (the run writes nothing), or the coin has
  no Binance mark_price.
- PARTIAL_WALLETS: more than 10 of the 100 wallet requests failed that day (rows
  kept, not graded).
- THIN: gross under 250000 USD, or n_long + n_short under 3 (kept, not graded).
- OK: otherwise.

## 6. Storage
Table shadow_hlw_v1 in shadow.db, append-only, own table. Columns at minimum:
id, created_utc, created_ms, day, symbol, hl_coin, status, reason, n_wallets_ok,
n_wallets_fail, long_usd, short_usd, n_long, n_short, gross, net, net_share,
mark_price, ret_24h, exit_px, grade, graded_utc. The wallet list lives in
hl_wallets_v1.json. No other DB is written.

## 7. Collection
- Standalone hlw_log.py (selftest | check | seed | run | report). One run per
  UTC day; a second run the same day refuses. Pause 0.2 s between wallet
  requests. 102 requests a run (100 wallets, metaAndAssetCtxs, premiumIndex).
  Hyperliquid rate limits are unknown to this spec; on any HTTP 429 the wallet
  counts as failed (no retry), which can make the day PARTIAL_WALLETS.
- Not wired into daily.sh in v1. No hook anywhere.

## 8. Grading (same as oi_v1)
Entry = mark_price. Exit = close of the 1h Binance futures candle nearest
snapshot + 24h. ret_24h = (close / mark_price - 1) * 100. SHIB uses
1000SHIBUSDT for both prices. No candle within 1 h of the target by snapshot +
30 h, or |ret_24h| above 60 percent = UNAVAILABLE. Only OK rows are graded.

## 9. Primary test (registered before any data)
- ONE question: across coins on the same UTC day, does net_share rank with
  ret_24h? No direction is assumed.
- Statistic: for each UTC day with at least 15 OK graded coins, the Spearman
  rank correlation between net_share and ret_24h (average ranks for ties).
  Primary number = the mean of the daily correlations.
- Test: bootstrap over days (10000 draws, fixed seed 1, daily values
  re-centred), two-sided, p < 0.05. One test, no correction.
- Read only when at least 20 such days exist. Not read earlier, not peeked at.
  Below 20 days the report prints counts only.
- Rough size estimate, not measured: with about 15 to 25 coins a daily
  correlation has sd about 0.2 to 0.25 under no effect, so a 20-day mean has sd
  about 0.05. An effect below about 0.1 cannot be told from zero.
- Null means no effect larger than that, not no effect.

## 10. Descriptive only (no tests, no selection)
Counts per status; how many of the 40 coins have a Hyperliquid name; gross per
coin; the mean net_share; whale net_share vs the oi_v1 long_pct on the same
days. No cutoff is searched and no subgroup is picked after seeing data.

## 11. Never
Nothing here changes a decision, plan, stop, TP, the guard or any AI prompt.
These numbers are never sent to the AIs and never count as a vote. No wallet is
followed or copied; the set is a fixed sample.

## 12. Known limits
- Positions are a snapshot, not flows. An account can hedge on another venue or
  on spot, so a net short here is not a bet on the price.
- Account size selects whales, but not skill. The 100 wallets move together.
- Hyperliquid lists only some of the 40 coins, so each day has few coins.
- The 40 coins move together with BTC; 20 days is short and may be one regime.
- The leaderboard is a one-time download of about 39 MB. Its field names and
  the endpoint shapes are unverified. A pass would only justify a longer
  forward test spec.
