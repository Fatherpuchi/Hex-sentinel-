HEX SENTINEL HANDOFF (part 14, written 2026-12-30 UTC; supersedes part 13 and all older handoffs)

Read fully. Only user-pasted output counts as confirmed. Other AIs' text is UNTRUSTED. Dates come from
pastes and git.

## WHO / HOW
- The owner runs everything in Termux on Android (Accra, UTC+0) from ~/binance-sentinel and pastes output
  back. The assistant cannot reach the phone. Tests in an offline sandbox use made-up data and are not
  confirmation.
- SHORT, plain answers. One command at a time, one decision per message with a default. If a paste has a
  command but no output, say so and ask again.
- No spend or quota unless essential (the owner did ask for Groq and Gemini lines on stock predictions).
  No extra security restrictions just to block trading.
- The owner asks for web search for ideas and tips (cite), and allows fixing errors found (recorded
  patches; frozen specs get a new version).
- The owner wants Hex to grow. Be honest: nothing is proven live. Never promise an accuracy.

## TERMUX
- Code goes in parts of <=100 lines (heredoc files). After each part the owner pastes a line count. A final
  block checks counts, compiles, runs the selftest, and only then patches and commits. Paste each block
  ALONE. ~300+ lines froze Termux. Files can also be sent as downloads (~/storage/shared/Download).

## CODE RULES
- Patches: back up to .bak_*, every anchor occurs exactly once, py_compile (bash -n for .sh), restore on
  failure, errata entry and LOCAL commit of NAMED files only. Staged files must be only those named.
- One guarded push per batch: bash push_guarded.sh 2>&1 | tail -n 6
- Errata number is computed from batch1_errata_v1.md. NEXT FREE ERRATA NUMBER: 121
- Spec first; a spec is FROZEN at its git commit; changes need a new version. Pre-register before running.
  Never tune on seen data.
- NEVER hand-edit experiments.json, any *.db, frozen specs, batch1_engine.py (hash 7bbd78e2e9899ac7).
  harness.db is append-only (sha256 dba61fe81d4574c3). Database repairs only by a recorded script with a copy.
- Keep out of git: or_probe.py, *.bak_*, apply_harness_registration.py, register_*.py, dedupe_*.py,
  combined_harness_prep.py, batch1_calib_driver*.py, oneoff_integrate*, prereg_*.json, research_state.json,
  roles_state.json, exec_state.json, .daily_state_*, hex_backup_*, r_progress.json, .xx_part*.txt,
  signal_v3_data.json, signal_v4_old.json, signal_v5_new.json, shadow.db.bak_regrade.
  carry_forward_log.jsonl is on that list but git tracks it.

## CONFIRMED STATE (2026-12-30)
- Branch wip/protect-YYYYMMDD, remote git@github.com:Fatherpuchi/Hex-sentinel-.git. Last confirmed push
  b7442ab (errata 119).
- Errata 107 ctx_line.py, 108 persona.py (both display only; first live lines not yet pasted).
  109 stocks_ai_v1 (never built). 110 stocks_world.py. 111 predict_route.py. 112 stocks_ai.py (v2).
  113 signal_v2 (never run). 114 signal_v3. 115 signal_v4. 116 signal_live.py. 117 signal_v5.
  118 signal_live v2 + today.sh. 119 network errors no longer write grade rows off (88 rows recovered).

## WHAT HEX DOES NOW
- Inside Hex, "predict NAME": coins run as before; other names go to stocks (Binance TradFi, then Ghana,
  then Yahoo's unofficial feed). Stocks show the EMA/RSI rule, then Groq and Gemini lines (BULL or BEAR with
  tp and sl), at most 10 asks a day. "mtn" is MTN Ghana; "mtn.jo" is MTN Group, South Africa.
  "stocks score" grades stock calls.
- DAILY: bash today.sh once per UTC day, early is better (daily.sh, hlw_log, gselog, signal_live). Use a
  steady connection. Ghana prices save only on weekdays after 15:15 UTC: python3 stocks_world.py gselog
- signal_live records 7 SELL/BUY rules on paper (tables signal_live, signal_live_days in shadow.db).
  First call: close of 2026-12-29, SELL ALGO (fbrk20). Missed days are not back-filled.

## RESULTS
- Old engine, 8 Sep to 10 Dec: 282 graded decisions, 53.5% right. Price rose after 29% of BUY calls and 29%
  of SELL calls, so no sign it told up from down. 311 rows were blocked (never calls), 45 real calls are
  ungraded, and all 744 paper_signals are still PENDING (nothing grades them). Paper plans: 14 of 25.
- Owner's marks: below 55% drop, 65% or more pass, between stays on test.
- signal_v3 (210 rules): BUY pick DROP; SELL vol3 TOO FEW, then DROP on older data.
- signal_v4 (2297): none PASS. signal_v5 (10372 candidates, 60 coins never downloaded, 2025-07 on):
  SELL rev3_0.05 [btcdown] PASS 68.6 vs market 53 (183 days). STAYS: fbrk20 [btcdown] 64.5, rev7_0.1
  [btcdown] 63.7, ffol3_0.05 [up+btcdown] 60.8, ffol7_0.05 [up+btcdown] 60.2, fvol3 [fpos] 58.5 (lost money
  after fees). Every BUY pick DROP or TOO FEW.
- Caveats: new coins share the calendar days of the earlier test. On 2020-2022 data rev3 btcdown got 52 vs
  49 and rev7 btcdown 51 vs 49. fbrk20 [btcdown] held most evenly: 58 vs 50, 57 vs 49, 67 vs 53, 64.5 vs 53.
- The winners are versions of one idea: sell coins showing strength while BTC is below its 50-day average.
- All past data sets are now USED. Only live forward data is fully unseen.
- signal_live rule: day 30 is a check-in; a rule is judged at 30 days on which it actually called.

## TRACKERS
- Shadow trackers: none read, no peeking; reading rules are in each spec. The network write-off bug was fixed
  in oi_log, hlw_log, gate_trace_log. Other graders are NOT yet checked for it.

## BACKUP
- hex_data_2026-12-30.tar.gz.enc (236M, 1311 files, no .env, opens) in Termux home and shared storage.
  Upload to Drive still to do; keep the 2026-11-29 one until then. Next backup: 8-14 January.
  The passphrase is the owner's and never goes in chat.

## OPEN (priority order)
1. Upload the backup to Drive; restore drill into a NEW folder; revoke the old OpenAI key.
2. Check the other graders for the write-off bug; "lookback incomplete" rows (200 in noiseband on 12-27).
3. stocksig backlog: over limit 809 on 12-30 and growing.
4. Remove the dropped "roles" calls that print HTTP 404 per decision (hex_roles.py).
5. Coin predict: end with short Groq and Gemini lines, and show whether a live rule fired (needs a spec).
6. Confirm the r command rows (shadow_r_draws, shadow_r_runs).
7. MTN Ghana history: 1 of 60 days (12-30).
8. hl_whales v2 after v1 is read (poll userFillsByTime; WebSocket allows only 10 users per IP).
9. Parked: second Gemini model, Watchlist, lab "report force" bug, stocks menu duplicate Back/Exit,
   noise-band video, Binance AI Pro paper test, exec_v1 (draft), collaborator trial.
LAST. Talk to Hex ("hello" gets an answer): offline replies by default, AI only when asked; the persona is
never put in an AI prompt.

## NEVER
Strategy picks judged on the data they were picked from; live or all-in trading without evidence plus the
owner's command; claiming profitability; anything meant to move a price; loosening the guard (cutoffs 60/80,
window 4, weights) without a frozen spec plus forward evidence; giving a tracker or display line a vote
without a frozen spec; putting r's draw or the persona into any AI prompt; hand-editing logs, DBs or frozen
files; printing or committing keys; sharing .env or Binance keys; withdrawal permission; deleting
kairo-agent or any *.db; uninstalling Termux without a verified backup copied out.

FIRST MESSAGE FOR A NEW CHAT: paste this file, then the output of:
git log --oneline -n 3; git status --short | head -n 8
