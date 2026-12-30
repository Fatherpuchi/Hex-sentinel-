# signal_live_v1 spec (paper record). Frozen at its git commit.

1. Rules, fixed (signal_v4 STAYS ON TEST): SELL fbrk20 [btcdown], SELL rev3_0.05
   [btcdown], BUY rev3_0.05 [lovol], SELL fvol3 [fpos].
2. Once per UTC day: calls from the last completed daily close, coins in
   shadow_oi_v1. Graded on the next daily close, 0.14 pct costs. No back-filling.
3. Day 30 is a check-in only. Verdict for a rule at 30 call days: 65 pct or more
   = PASS, 55 to 64.9 = STAYS, below 55 or not above the market = DROP.
4. Paper only. No Hex decision, agreement score or order uses it.
