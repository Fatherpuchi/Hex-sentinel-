# signal_v4 spec (coins, paper only)

Status: FROZEN at its git commit. Any change needs signal_v5. No tuning after results.

1. Candidates: the 105 rules of signal_v3, each under no filter or one of 10
   filters, BUY and SELL, plus a logistic model (13 inputs, calls its top and
   bottom 5 pct). Code: signal_v4.py.
2. Data: A = the signal_v3 download up to 2025-06-30, used to train and pick.
   C = daily data older than that download, never used before. B = from
   2025-07-01; seen before for two signal_v3 rules only.
3. Pick: per side, the 5 candidates with the largest margin over the market on A,
   100 or more days, beating the market in both halves of A.
4. Verdict on C and B together: 65 pct or more = PASS, 55 to 64.9 = STAYS ON
   TEST, below 55 or not above the market in C or in B = DROP, under 100 days =
   TOO FEW. Each day counts once.
5. Also reported: both model sides, and signal_v3 vol3 SELL on C (re-check).
6. Factor table: average change on A against the same rule with no filter. It
   describes, it does not decide.
7. Survivors get 30 days of live paper calls. C and B count as used after this.
8. Never: live orders, changing a Hex decision, or a profit claim.
