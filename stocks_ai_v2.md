# stocks_ai_v2 spec (paper only). Replaces stocks_ai_v1, which was never built.

1. Runs after a stock predict, or by stocks_ai.py ask NAME. Max 10 asks per UTC day.
2. Any source: Binance TradFi, Ghana, Yahoo. Needs 48 completed daily closes.
3. Calls: Groq openai/gpt-oss-120b, Gemini gemini-3.1-flash-lite (next key only
   on 429 or 503). No search, no fallback.
4. Prompt: symbol, currency, last close, 48 daily closes, EMA20, EMA50, RSI14.
   Not the rule output, not the other AI's answer, no persona.
5. Answer: BULL or BEAR with tp and sl on the right sides of the last close and
   within 20 pct. Else INVALID and not graded.
6. Screen: each AI's line only. No score, no reasons, no combined verdict.
7. Grading: first session after the call, entry at its open. Open already past
   tp or sl = GAP. SL touched = exit at sl, else TP touched = exit at tp, else
   the close. Costs 0.14 pct Binance, 0.5 pct others (real costs may be higher).
8. Reading: first ask per symbol per day; no verdict before 100 graded calls per
   AI over 20 or more days; mean net return against always BULL on the same asks.
9. Never an input to coin decisions, the agreement score, gates or orders.
