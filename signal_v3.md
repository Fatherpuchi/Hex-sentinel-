# signal_v3 spec (coins, paper only). Replaces signal_v2, which was never run.

Status: FROZEN at its git commit. Any change needs signal_v4. No tuning after results.

1. Data: Binance USDM daily closes, volume and funding up to 2026-12-26 UTC, max
   1500 days, for the coins in shadow_oi_v1 (today's list: survivor bias).
2. Candidates: the 105 rules in signal_v3.py signals(), each BUY and SELL = 210.
3. Right: the next day's close moved the called way. Each day counts once.
4. Old data A: up to 2025-06-30. New data B: from 2025-07-01.
5. Pick: per side, the rule with the largest margin over the market on A, among
   those with 100 or more days that beat the market in both halves of A.
6. Verdict: that one BUY and one SELL rule on B. 65 pct or more = PASS, 55 to
   64.9 = STAYS ON TEST, below 55 or not above the market = DROP, under 100
   days = TOO FEW. Net return after 0.14 pct costs is shown.
7. Survivors get 30 days of live paper calls, then keep or drop.
8. Never: live orders, changing a Hex decision, or a profit claim.
