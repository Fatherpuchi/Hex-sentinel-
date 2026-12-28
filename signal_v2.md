# signal_v2 spec (coins, paper only). Replaces the old engine as what Hex measures.

Status: FROZEN at its git commit. Any change needs signal_v3. No tuning after results.

1. Data: Binance USDM daily candles and funding for the sp coin list, up to
   2026-12-26 UTC, as far back as Binance returns (max 1500 days). The list is
   today's list, so dead coins are missing (survivor bias).
2. Rules, decided at a daily close. No call otherwise.
   R1 bounce: 1-day return under the 10th percentile of the coin's prior 90
      days = BUY; over the 90th = SELL.
   R2 momentum: 7-day return over the 90th percentile of the prior 90 = BUY;
      under the 10th = SELL.
   R3 funding: day's mean funding under the 10th percentile of the prior 90
      days = BUY; over the 90th = SELL.
   R4 pullback: close above the 50-day average and 3-day return below 0 = BUY;
      close below it and 3-day return above 0 = SELL.
3. Right: the next day's close moved the called way.
4. Counting: BUY and SELL apart. Each day counts once (that day's share of right
   calls), because coins move together. Under 100 days with calls = TOO FEW.
5. Baseline: share of coins that moved that way, averaged over all days of the
   same period.
6. Marks: 65 pct or more = PASS. 55 to 64.9 = STAYS ON TEST. Below 55, or not
   above the baseline = DROP. Average net return after 0.14 pct costs is shown.
7. Periods: A up to 2025-06-30, B from 2025-07-01. A rule side runs on B only if
   it is not dropped on A. Its B result is the verdict.
8. Survivors get 30 days of live paper calls, same marks, every call recorded
   even if a Hex gate blocks it. At day 30: keep or drop.
9. Never: live orders, changing a Hex decision, or a profit claim.
