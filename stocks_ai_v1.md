# stocks_ai_v1 spec (paper only)

Status: FROZEN at its git commit. Any change needs stocks_ai_v2.

1. Command: stocks.py ask TICKER. Trading TradFi perpetuals only. Runs only
   when typed. Max 10 asks per UTC day.
2. Calls: one Groq (openai/gpt-oss-120b) and one Gemini
   (gemini-3.1-flash-lite, next key only on 429 or 503). No search, no fallback.
3. Prompt: symbol, type, price, last 48 closed 1h closes, EMA20, EMA50, RSI14.
   Not the rule's output, not the other AI's answer, no persona.
4. Answer: BULL or BEAR, tp, sl. Valid only if BULL sl < price < tp, or BEAR
   tp < price < sl, both within 20 pct of price. Else n/a and not graded.
5. Screen: price line, Rule, Groq, Gemini. No score, no reasons, no combined
   verdict. Opposite answers are both shown.
6. Storage: table ai_calls in stock_paper.db, one row per AI per ask.
7. Grading (after 24h, by stocks.py score): 5m candles opening after the ask.
   SL touched = exit at sl, else TP touched = exit at tp (both in one candle
   counts as SL), else exit at the last close in 24h. Net return = signed move
   minus 0.14 pct costs. Funding ignored.
8. Reading: first ask per symbol per UTC day only. No verdict before 100 graded
   calls per AI over 20 or more days. Judged on mean net return against always
   BULL held 24h on the same asks, not on win rate.
9. Never: any input to coin decisions, the agreement score, gates or live
   orders. No profit claim.
