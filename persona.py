#!/usr/bin/env python3
"""persona_v1: display only. Usage: selftest | say | record
Read-only. No network, no AI, no writes."""
import math, os, re, sqlite3, sys, tempfile, time
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
DB_CALLS = os.path.join(HERE, "sentinel.db")
DB_GATE = os.path.join(HERE, "shadow.db")
STOP = re.compile(r"STOP_LOSS[^0-9A-Za-z\n]{0,8}([0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?)")
BAD = re.compile(r"guaranteed|certain|sure thing|easy|moon|cannot lose|will win|\bwill\b|(?<!no )profit", re.I)
T = {
    "STAGE1_BLOCKED": "{coin}: fails the backtest gate. No trade. Next.",
    "PROVIDER_INVALID": "{coin}: an AI provider failed, so no call. Reading nothing into it.",
    "CONFLICT": "{coin}: the AIs split. No call.",
    "AGREEMENT_LOW": ("Standing down on {coin}. Engine and both AIs say {d}, agreement {score}, "
                      "cutoff 60. Holds are scored too."),
    "OTHER_GUARD": "{coin}: a safety guard held it ({risk}). Standing down.",
    "PAPER": "{coin}: paper {d} near {price}, stop {stop}. Test trade, not a bet. No edge proven.",
    "WAIT": "{coin}: nothing to do. Engine says {signal}.",
    "ELSE": "{coin}: {action}. No comment.",
}

def side(x):
    t = str(x or "").upper()
    return "BUY" if "BUY" in t else "SELL" if "SELL" in t else ""

def fmt(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return ""
    if not 0 < f < float("inf"):
        return ""
    return ("%.10f" % f if f < 1 else "%.4f" % f).rstrip("0").rstrip(".")

def plan_stop(texts, d, px):
    found = set()
    for text in texts:
        m = STOP.search(str(text or ""))
        if m:
            found.add(float(m.group(1).replace(",", "")))
    if len(found) == 1 and fmt(px):
        s, p = found.pop(), float(px)
        if abs(s - p) < 0.5 * p and ((d == "BUY" and s < p) or (d == "SELL" and s > p)):
            return fmt(s)
    return "per plan"

def render(coin, held, signal="", action="", risk="", score=None, d="", px=None, stop="per plan"):
    if held in T:
        key = held
    elif action in ("PAPER_BUY", "PAPER_SELL"):
        key, d = "PAPER", action.split("_")[1]
    else:
        key = "WAIT" if signal in ("HOLD", "WAIT") else "ELSE"
    try:
        shown = "%g" % round(float(score), 2)
    except (TypeError, ValueError):
        shown = "n/a"
    t = T[key].format(coin=coin, d=d or "n/a", score=shown, risk=str(risk or "n/a")[:60],
                      price=fmt(px) or "price n/a", stop=stop, signal=signal,
                      action=str(action or "action n/a")[:60])
    if not t.isascii() or len(t) > 160 or "\n" in t or BAD.search(t):
        return ""
    return t

def line(v):
    try:
        import gate_trace_log as gtl
        r = gtl.build_row(v, "persona")
        coin = str(r.get("symbol") or "")
        coin = coin[:-4] if coin.endswith("USDT") else coin
        if not coin:
            return ""
        signal = str(r.get("signal") or "")
        action = str(v.get("final_action") or "").upper()
        d = side(signal)
        if not (d and side(r.get("groq_dir")) == d and side(r.get("gemini_dir")) == d):
            d = ""
        px = v.get("current_price")
        texts = (v.get("groq_assessment"), v.get("gemini_assessment"))
        return render(coin, r.get("stage_held"), signal, action, v.get("risk_status"),
                      r.get("score"), d, px, plan_stop(texts, side(action), px))
    except Exception:
        return ""

def say(v):
    text = line(v)
    if text:
        print(text)

CASES = [("STAGE1_BLOCKED", "BUY", ""), ("PROVIDER_INVALID", "BUY", ""), ("CONFLICT", "BUY", ""),
         ("AGREEMENT_LOW", "BUY", "PAPER_HOLD"), ("OTHER_GUARD", "BUY", "PAPER_HOLD"),
         ("NONE_HELD", "BUY", "PAPER_BUY"), ("NONE_HELD", "HOLD", ""), ("NONE_HELD", "BUY", "SKIPPED")]

def demo(case):
    held, signal, action = case
    return render("COIN", held, signal, action, "RISK_CHECK", 55.49, "BUY", 1.25, "1.2")

# --- end part 1 ---
def query(path, sql, args=()):
    con = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()

def record(calls=DB_CALLS, gate=DB_GATE, day=None):
    out = []
    try:
        got = dict(query(calls, "SELECT prediction_outcome, COUNT(*) FROM paper_trade_plans GROUP BY 1"))
        won, lost = got.get("SUCCESS", 0), got.get("FAILURE", 0)
        n = won + lost
        if n < 10:
            out.append("HEX RECORD: too few to say anything")
        else:
            out.append("HEX RECORD: %d wrong, %d right of %d graded Sentinel calls (%.1f pct). "
                       "Chance is about 50 pct, spread about %.1f pts at this size. Unproven."
                       % (lost, won, n, 100.0 * won / n, 100 * math.sqrt(0.25 / n)))
    except sqlite3.Error:
        out.append("HEX RECORD: calls table n/a")
    try:
        day = day or time.strftime("%Y-%m-%d", time.gmtime())
        rows = dict(query(gate, "SELECT stage_held, COUNT(*) FROM shadow_gate_trace "
                                "WHERE day=? AND stage1<>'' GROUP BY 1", (day,)))
        seen = ", ".join("%s %d" % (k, rows[k]) for k in sorted(rows, key=str))
        out.append("TODAY (UTC): " + (seen or "no gate rows"))
        failed, low = rows.get("PROVIDER_INVALID", 0), rows.get("AGREEMENT_LOW", 0)
        if failed:
            out.append("Cannot explain yet: why providers failed on %d calls today." % failed)
        elif 2 * low > sum(rows.values()):
            out.append("Cannot explain yet: why the agreement score sits under 60.")
        else:
            out.append("Nothing flagged today.")
    except sqlite3.Error:
        out.append("TODAY (UTC): gate table n/a")
    return out

def selftest():
    bad = []
    def ok(name, cond):
        if not cond:
            bad.append(name)
    got = [demo(c) for c in CASES]
    ok("eight", len(set(got)) == 8 and all(got))
    ok("same", got == [demo(c) for c in CASES])
    ok("no_last_result", not any(re.search(r"\b(won|lost|last)\b", t, re.I) for t in got))
    ok("held", "say BUY, agreement 55.49, cutoff 60" in got[3])
    ok("plan", all(w in got[5] for w in ("BUY", "1.25", "stop 1.2.", "Test trade", "No edge proven")))
    miss = render("COIN", "NONE_HELD", "BUY", "PAPER_BUY")
    ok("missing", "price n/a" in miss and "stop per plan" in miss)
    ok("filters", render("MOON", "CONFLICT") == "" and render("X", "OTHER_GUARD", risk="it will") == "")
    ok("stop_ok", plan_stop(["STOP_LOSS: 64,000.5", "'STOP_LOSS': 64000.5"], "BUY", 65000) == "64000.5")
    ok("stop_differ", plan_stop(["STOP_LOSS: 1", "STOP_LOSS: 2"], "BUY", 3) == "per plan")
    ok("stop_wrong_side", plan_stop(["STOP_LOSS: 70000"], "BUY", 65000) == "per plan")
    v = {"symbol": "AAVEUSDT", "status": "REJECTED"}
    ok("real_gate", line(v) == "AAVE: fails the backtest gate. No trade. Next.")
    v = {"symbol": "AAVEUSDT", "status": "APPROVED", "multi_ai_consensus": {"status": "INVALID"}}
    ok("real_invalid", line(v).startswith("AAVE: an AI provider failed"))
    with tempfile.TemporaryDirectory() as d:
        c, g = os.path.join(d, "c.db"), os.path.join(d, "g.db")
        con = sqlite3.connect(c)
        con.execute("CREATE TABLE paper_trade_plans(prediction_outcome)")
        con.executemany("INSERT INTO paper_trade_plans VALUES(?)",
                        [("SUCCESS",)] * 14 + [("FAILURE",)] * 11 + [(None,)])
        con.commit()
        con.close()
        con = sqlite3.connect(g)
        con.execute("CREATE TABLE shadow_gate_trace(day,stage1,stage_held)")
        con.executemany("INSERT INTO shadow_gate_trace VALUES(?,?,?)", [
            ("d", "APPROVED", "PROVIDER_INVALID"), ("d", "REJECTED", "STAGE1_BLOCKED"), ("d", "", "X")])
        con.commit()
        con.close()
        before = Path(c).read_bytes() + Path(g).read_bytes()
        out = record(c, g, "d")
        ok("record", out[0].startswith("HEX RECORD: 11 wrong, 14 right of 25 ")
           and "(56.0 pct)" in out[0] and "about 10.0 pts" in out[0])
        ok("today", out[1] == "TODAY (UTC): PROVIDER_INVALID 1, STAGE1_BLOCKED 1"
           and "failed on 1 calls" in out[2])
        ok("empty_day", record(c, g, "z")[1:] == ["TODAY (UTC): no gate rows", "Nothing flagged today."])
        ok("unchanged", Path(c).read_bytes() + Path(g).read_bytes() == before)
        ok("nodb", record(os.path.join(d, "no.db"), g, "d")[0].endswith("n/a"))
    print("persona selftest: %s" % ("FAIL " + " ".join(bad) if bad else "all passed"))
    return 1 if bad else 0

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "selftest":
        sys.exit(selftest())
    elif cmd == "record":
        print("\n".join(record()))
    elif cmd == "say":
        for case in CASES:
            print("SAMPLE (made-up values) " + demo(case))
    else:
        print("usage: persona.py selftest | say | record")
# --- end part 2 ---
