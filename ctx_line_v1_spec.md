# ctx_line_v1 spec (display only, text spec, no code yet)

Status: FROZEN at its git commit time (see batch1_errata_v1.md). Any change
needs ctx_line_v2.

## 1. Purpose
Print, after each sp, pw or predict decision, one line with the latest numbers
from trackers Hex already collects (oi_v1, orderbook_v2), each with its age, so
the numbers sit next to the call. Display only. It tests nothing and claims
nothing. Honest expectation: no effect on accuracy.

## 2. Hard limits
- Display only. No decision, gate, cutoff (60/80), window (4), plan, stop, TP,
  risk status or live-execution state changes.
- No AI call, no network, no key, no quota. Read-only SELECTs on shadow.db
  (opened mode=ro). No table is created and nothing is written.
- Never added to any AI prompt, facts_v1 or the v2.1 prompt. Never a vote or a
  score input.
- Never raises: on any failure it prints nothing and the run continues.
- The line never interprets the numbers (see the forbidden words in section 5).

## 3. Sources (tables written by oi_log.py and orderbook_log.py)
- shadow_oi_v1: newest row for the symbol with status OK or STALE: oi_usd,
  long_pct, funding_rate, created_ms.
- shadow_orderbook_v2: newest row for the symbol with market FUT and status OK
  or PARTIAL: imb_025, created_ms. If imb_025 is null (band not covered) the
  book part shows n/a.
- Match on the symbol column (coin + USDT, for example SHIBUSDT).

## 4. Line format (wording frozen here)
"CTX {COIN}: oi {oi} | long {long} pct | funding {fund} pct | FUT book imb
{imb} | ages: oi {a1}, book {a2}. Display only, not used by any gate."
(one line; the break above is only for this file)
- {oi}: oi_usd in millions with one decimal ("37.5M"); from 1000M in billions
  with two decimals ("5.42B").
- {long}: long_pct with one decimal. {fund}: funding_rate * 100, three
  decimals, with sign. {imb}: imb_025, two decimals, with sign, or n/a.
- {a1}, {a2}: age from created_ms to now: minutes under 120 ("45m"), hours
  from 120 minutes ("3h", "26h"), n/a if missing.
- A missing part prints n/a for that part only. If neither table has a row the
  line is "CTX {COIN}: no tracker data yet. Display only."
- oi row older than 36 hours: append " (oi stale)". Book row older than 6
  hours: append " (book stale)".

## 5. Output rules (the later selftest checks each one)
C1 One line, at most 220 characters, ASCII only.
C2 Forbidden words, case-insensitive: bullish, bearish, crowded, squeeze, buy,
   sell, signal, whale, pressure. The line reports numbers and ages, nothing
   else.
C3 Deterministic: the same table rows and the same "now" give the same line.
C4 A missing value prints n/a. Nothing is invented or estimated.
C5 The line always contains the words "Display only".
C6 Only the two tables in section 3 are read, and only with SELECT.

## 6. Hook and files (after a separate go)
ctx_line.py (selftest | say COIN | check). One hook beside the gate_trace hook,
before the final return of run_legacy_pipeline, wrapped in try/except. It only
prints. No new table, no DB write, no daily.sh change, no hook in any other
file. The persona line (persona_v1) and this line are separate lines and
neither reads the other.

## 7. What this does NOT do
- No shadow vote, no grading, no hypothesis, no new test. Every tracker keeps
  its own registered primary test (oi_v1, orderbook_v2).
- A "what each tracker would have said" log, graded at 24h, is deliberately NOT
  in v1: it would add comparisons on the same data. It can be proposed in
  ctx_line_v2 only after the oi_v1 and orderbook_v2 primary tests are readable.
- Seeing the numbers next to a call is not evidence that they matter.

## 8. Never
Any use of the printed numbers as a prompt input, gate input, vote, score
weight or reason to change any threshold. A tracker gets a decision role only
through its own frozen spec and a passed forward test.

## 9. Verification
Selftest on a temporary database: formats (37.5M, 5.42B, 3 decimals with sign,
minutes and hours), the stale suffixes, the no-data line, SHIB (SHIBUSDT in the
tables), n/a for a null imbalance, C1 to C6, and that the database file is
unchanged after a call. The first real lines are owner-pasted. Nothing here is
graded for profit.
