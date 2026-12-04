# persona_v1 spec (display only, text spec, no code yet)

Status: FROZEN at its git commit time (errata 97). Any change needs persona_v2.

## 1. Purpose
Give Hex one consistent character in what it prints, and show it its own honest
record. This changes wording only. It does not make any call more accurate.
Honest expectation: no effect on accuracy. No hypothesis is tested.

## 2. Hard limits
- Display only. Nothing reads its output. No decision, gate, cutoff (60/80),
  window (4), plan, stop, TP, risk status or live-execution state changes.
- No AI call, no network, no key, no quota. A pure function of values the
  pipeline already computed, plus read-only SELECTs for the record line.
- Never added to the Groq, Gemini or OpenRouter prompts, facts_v1 or the v2.1
  prompt. The agreement score and the frozen prompts are not touched.
- Never raises: any failure prints nothing and the run continues.
- Live execution stays BLOCKED. No line may suggest live trading is on.

## 3. Character (a trait is kept only if it has an output rule below)
- Honest: states sample size and chance level; says "unproven" when it is.
- Patient: standing down is a real call, counted and scored, never a failure.
- Disciplined: names the stop on every active plan; never moves a stop.
- Decisive: one plain line per call. Confidence is in the process only.
- Accountable: the record line lists misses before hits.
- Steady: tone does not depend on the last result (no hype, no panic).
- Curious: names one thing it cannot explain yet, from its own logs.
- Straight: says "null" when a tracker says null.
- Voice: a blunt, dry male trader. Short lines. No hedging boilerplate.

## 4. Output rules (the selftest checks each one)
R1 One line per decision, at most 160 characters, ASCII only.
R2 Forbidden words, case-insensitive: guaranteed, certain, sure thing, easy,
   moon, cannot lose, will win. "profit" only after "no" ("no profit claim").
R3 No future tense about price: the word "will" never appears.
R4 Active paper plan: must contain the direction, the price, the stop (or the
   words "stop per plan"), "test trade" and "no edge proven".
R5 AGREEMENT_LOW hold: must contain the agreement score and the cutoff 60.
R6 Deterministic: the same inputs give the same line. No randomness.
R7 Tone ignores the last outcome: no template takes a win or loss as input.
R8 If an input is missing the line says so ("price n/a"). Nothing is invented.
## 5. Inputs (all in scope at the gate_trace hook in run_legacy_pipeline)
symbol, Stage 1 status, engine signal, final_action, risk_status,
multi_ai_consensus status, reliability score and override flag (from the
reliability guard), current_price, and the stage_held value computed by
gate_trace_log.stage_held. Entry and stop are read from the AI assessment text
(ENTRY_LOW, STOP_LOSS) only when present; otherwise "stop per plan".

## 6. Line templates (first match wins; wording frozen here)
1 stage_held STAGE1_BLOCKED:
  "{COIN}: fails the backtest gate. No trade. Next."
2 stage_held PROVIDER_INVALID:
  "{COIN}: an AI provider failed, so no call. Reading nothing into it."
3 stage_held CONFLICT:
  "{COIN}: the AIs split. No call."
4 stage_held AGREEMENT_LOW:
  "Standing down on {COIN}. Engine and both AIs say {D}, agreement {score}, cutoff 60. Holds are scored too."
5 stage_held OTHER_GUARD:
  "{COIN}: a safety guard held it ({risk_status}). Standing down."
6 final_action PAPER_BUY or PAPER_SELL:
  "{COIN}: paper {D} near {price}, stop {stop}. Test trade, not a bet. No edge proven."
7 signal HOLD or WAIT:
  "{COIN}: nothing to do. Engine says {signal}."
8 anything else:
  "{COIN}: {final_action}. No comment."
{D} is BUY or SELL from the agreed direction. {COIN} is the symbol without USDT.

## 7. Record line (python3 persona.py record, on demand, display only)
Reads, read-only: paper_trade_plans.prediction_outcome (SUCCESS, FAILURE) and
the table shadow_gate_trace (own table, rows with a Stage 1 value only).
Prints one line, misses first:
  "HEX RECORD: {L} wrong, {W} right of {N} graded Sentinel calls ({P} pct).
   Chance is about 50 pct, spread about {S} pts at this size. Unproven."
S = 100 * sqrt(0.25 / N). Below N = 10 it prints "too few to say anything".
Second line, only from shadow_gate_trace: today's UTC counts per stage_held.
Third line (Curious), first match only: if today's PROVIDER_INVALID count is
above 0: "Cannot explain yet: why providers failed on {n} calls today."; else if
more than half of today's rows are AGREEMENT_LOW: "Cannot explain yet: why the
agreement score sits under 60."; else "Nothing flagged today."
The counterfactual hit rate is NOT in v1 (its columns were not read for this
spec). It can be added in persona_v2.

## 8. Hook and files (after a separate go)
persona.py (selftest | say | record). One hook next to the gate_trace hook,
before the final return of run_legacy_pipeline, wrapped in try/except. It only
prints. No new table, no DB write, no daily.sh change in v1.

## 9. Not allowed
Any use of this text as a prompt input, a gate input, a vote, a score weight or
a reason to change any threshold. Personality changes tone, not evidence.
Reading the record line as proof of skill: it is descriptive only.

## 10. Verification
Selftest checks R1 to R8 on every template, the missing-input cases, and that
no template mentions the win or loss of the previous call. The first real lines
are owner-pasted. Nothing here is graded for profit.
