# r_v1 spec (hidden command r, paper only, text spec, no code yet)

Status: FROZEN at its git commit time (see batch1_errata_v1.md). Any change
needs r_v2. Written offline.

## 1. Purpose
A hidden Hex command r that draws coins at random from the whole Binance USD-M
perpetual universe (not only the 45 sp coins) and runs the normal predict
pipeline on each, paper only. It gives broader decisions to gate_trace and the
counterfactual log and shows whether the pipeline behaves the same away from
the 45 coins. It tests nothing itself. No hypothesis. It changes no decision.

## 2. Hard limits
- Paper only. Live execution stays BLOCKED. No gate, guard, cutoff (60/80),
  window (4), weight, prompt or plan changes. Every coin runs through the
  unchanged run_legacy_pipeline.
- The AIs never see the pool, the draw or the word random. Each call is about
  one coin only.
- sp, pw, predict and every other command are untouched.

## 3. Syntax (these patterns only; anything else is not r)
r | r N | rN | Nr | r N with a space, N from 1 to 5 (r means 1); r dry;
r resume. Words such as rating or risk must never match. Per call cap 5.
Daily cap: 10 r coins per UTC day (a quota guard of about 4 AI calls a coin).

## 4. Pool (rebuilt at every draw)
- Binance USD-M exchange info (public): contractType PERPETUAL, status TRADING,
  quote asset USDT. Stock-style (TradFi) perpetuals are excluded.
- Spot is NOT required: futures-only coins are in the pool. What candle
  source Stage 1 uses for a coin with no Spot market is UNVERIFIED. A coin
  whose Stage 1 fails counts as a failed coin like in sp, and 3 failures in a
  row stop the run (SP_MAX_CONSECUTIVE_FAILS).
- Excluded: a base asset starting with 1000 (no mapping is guessed), the
  stablecoin and fiat bases USDC FDUSD TUSD USDP BUSD DAI USDE USD1 AEUR EUR, and
  any coin already decided today in sp, pw or r.
- If the pool cannot be built nothing runs and no fallback list is used. The
  pool size is printed and stored.

## 5. Draw
- Python secrets.SystemRandom: uniform, without replacement, from the sorted
  pool. No seed, so a draw cannot be replayed. No weighting by rank, volume,
  past results or how Hex predicted a coin. Never picked by outcome.
- Stored in table shadow_r_draws: time, pool size, pool hash (sha256 of the
  sorted symbols), N and the picks. The picks are the record.
- r dry shows the pool size and today's r count and draws nothing.

## 6. Run
- Handler run_r in sentinel_ai.py, beside the sp and pw handlers (code later).
  For each drawn coin it calls run_legacy_pipeline exactly as pw does, with
  the same hooks (counterfactual log, v2.1 shadow hooks), pauses
  SP_DELAY_SECONDS (120 s) between coins and stops after
  SP_MAX_CONSECUTIVE_FAILS (3) failures in a row.
- Futures-only coins: read in sentinel_ai.py (lines 6385-6396). The pipeline
  prints that the coin trades on Futures only and uses futures candles for
  Stage 1. A symbol on neither market ends in SystemExit(1) and counts as a
  failed coin. Stage 1 on a coin with a short futures history is UNSEEN.
- A failed coin is not redrawn in the same call. r resume continues the
  unfinished coins of the last draw only. A new r call draws again.

## 7. Caps
- N at most 5 per call. At most 10 coins per UTC day that reach a final
  action. Stage 1 runs before any AI call, so a failed coin costs no AI quota;
  failed attempts are capped separately at 20 per UTC day.

## 8. Storage
- shadow_r_draws: id, created_utc, day, pool_size, pool_sha256, n, picks_json.
- shadow_r_runs: id, created_utc, symbol, draw_id, status, signal,
  final_action, risk_status, price.
- r_progress.json: date, draw id, done, failed. Hidden file, not in git.
- r itself writes only these. The gate_trace and counterfactual hooks write
  their own rows inside the pipeline, as for sp.

## 9. Labels
gate_trace_log reads its source from the call stack (it only knows run_sp and
run_pw), so r coins show source predict_or_other. They are identified by
joining shadow_r_runs on symbol and time. gate_trace_log.py is NOT changed.

## 10. What r does not do
No test, no hypothesis, no grading of its own. The calls are graded only by
the existing counterfactual and gate_trace logic. No claim about profit.

## 11. Never
Pass the pool, the draw or the word random to any AI prompt. Seed the
generator. Reuse or replay a draw. Weight coins by anything. Exceed the caps.
Change the guard, the prompts or any frozen spec. Enable live execution.

## 12. Known limits
- r calls write ai_consensus_audit rows like any call. That table feeds the
  global agreement score, so r calls move the score. The guard code and its
  cutoffs are unchanged, but the number it reads changes.
- Obscure coins may get thin web evidence and market-cap context, and may
  fail Stage 1. 1000-prefixed coins are excluded in v1 for lack of a mapping.
- A random coin set is not a representative sample of the market.

## 13. Verification (later selftest)
Syntax: r, r2, 2r, r 3, r dry, r resume match; rating, risk, run, r9, r0 do
not. Caps. Pool filters on a fake exchange info. Draw: without replacement, at
most N, and a statistical check over 20000 draws from a pool of 10 (each
symbol within 5 sd of its expected count). Progress file round trip. The
first real draw is owner-pasted.
