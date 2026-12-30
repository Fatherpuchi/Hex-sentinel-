#!/usr/bin/env python3
"""gate_trace_log.py - gate_trace_v1 (spec frozen at errata 91). SHADOW LOG ONLY.
Never changes a decision, gate or cutoff. No AI call. Writes only the table
shadow_gate_trace in shadow.db. Usage: selftest | check | run | report
Notes: source is read from the call stack (sp, pw, else predict_or_other);
score parts are the GLOBAL rates the guard computes; a baseline needs >= 5
graded coins on that UTC day (else the row is left out of the primary test)."""
import os, re, sys, json, time, sqlite3, random, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "shadow.db")
CUTOFFS, WIN_N, RUN_LIMIT, H24 = "60/80", 4, 60, 24 * 3600000
COLS = [("created_utc", "text"), ("created_ms", "integer"), ("day", "text"),
        ("symbol", "text"), ("source", "text"), ("signal", "text"),
        ("stage1", "text"), ("groq_dir", "text"), ("gemini_dir", "text"),
        ("cons_status", "text"), ("fallback", "integer"), ("score", "real"),
        ("base", "real"), ("trend_adj", "real"), ("rel_status", "text"),
        ("sample", "integer"), ("dir_rate", "real"), ("out_rate", "real"),
        ("qual_rate", "real"), ("win_n", "integer"), ("cutoffs", "text"),
        ("risk_status", "text"), ("final_action", "text"),
        ("orig_action", "text"), ("stage_held", "text"), ("direction", "text"),
        ("price", "real"), ("price_src", "text"), ("dup", "integer"),
        ("exit_px", "real"), ("raw_ret", "real"), ("grade", "text"),
        ("graded_utc", "text")]


def connect(db=None):
    con = sqlite3.connect(db or DB, timeout=5)
    con.execute("create table if not exists shadow_gate_trace(id integer primary "
                "key autoincrement, " + ", ".join(n + " " + t for n, t in COLS) + ")")
    return con


def _dir(text):
    m = re.search(r"DIRECTION:\s*(BUY|SELL|HOLD|WAIT|LONG|SHORT)", str(text or "").upper())
    return {"LONG": "BUY", "SHORT": "SELL"}.get(m.group(1), m.group(1)) if m else None


def _src():
    f = sys._getframe(0)
    while f is not None:
        n = f.f_code.co_name
        if n in ("run_sp", "run_pw"):
            return n[4:]
        f = f.f_back
    return "predict_or_other"


def agreed_dir(cons, signal):
    d = ""
    if isinstance(cons, dict):
        for k in ("direction", "consensus_direction", "final_direction"):
            if cons.get(k):
                d = str(cons[k]).upper()
                break
    if not d:
        d = str(signal or "").upper()
    return "BUY" if d in ("BUY", "LONG") else ("SELL" if d in ("SELL", "SHORT") else None)


def stage_held(stage1, cons_status, risk_status, override, final_action):
    s1 = str(stage1 or "").upper()
    cs = str(cons_status or "").upper()
    rs = str(risk_status or "").upper()
    if s1 != "APPROVED":
        return "STAGE1_BLOCKED"
    if "INVALID" in cs or "INVALID" in rs:
        return "PROVIDER_INVALID"
    if "CONFLICT" in cs or "CONFLICT" in rs:
        return "CONFLICT"
    if override:
        return "AGREEMENT_LOW"
    if str(final_action or "").upper().startswith(("PAPER_HOLD", "BLOCKED")):
        return "OTHER_GUARD"
    return "NONE_HELD"
def build_row(v, source, now=None):
    now = now or int(time.time() * 1000)
    g = v.get("reliability_guard")
    g = g if isinstance(g, dict) else {}
    rel = g.get("reliability") if isinstance(g.get("reliability"), dict) else {}
    cons = v.get("multi_ai_consensus")
    cons = cons if isinstance(cons, dict) else {}
    try:
        px = float(v.get("current_price") or 0)
    except Exception:
        px = 0.0
    t = time.gmtime(now / 1000)
    r = dict(created_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", t), created_ms=now,
             day=time.strftime("%Y-%m-%d", t), symbol=str(v.get("symbol") or "").upper(),
             source=source, signal=str(v.get("signal") or "").upper(),
             stage1=str(v.get("status") or "").upper(),
             groq_dir=_dir(v.get("groq_assessment")),
             gemini_dir=_dir(v.get("gemini_assessment")),
             cons_status=cons.get("status"),
             fallback=1 if v.get("openrouter_fallback_used") else 0,
             score=rel.get("score"), base=rel.get("base_score"),
             trend_adj=rel.get("trend_adjustment"), rel_status=rel.get("status"),
             sample=rel.get("sample_size"), dir_rate=rel.get("direction_agreement_rate"),
             out_rate=rel.get("outcome_agreement_rate"),
             qual_rate=rel.get("consensus_quality_rate"), win_n=WIN_N, cutoffs=CUTOFFS,
             risk_status=v.get("risk_status"), final_action=v.get("final_action"),
             orig_action=g.get("original_action"),
             direction=agreed_dir(cons, v.get("signal")),
             price=px if px > 0 else None, price_src="current_price")
    r["stage_held"] = stage_held(r["stage1"], cons.get("status"), r["risk_status"],
                                 g.get("override_applied"), r["final_action"])
    return r


def insert(r, db=None):
    con = connect(db)
    n = con.execute("select count(*) from shadow_gate_trace where symbol=? and day=? and length(stage1)>0",
                    (r["symbol"], r["day"])).fetchone()[0]
    r["dup"] = 1 if n else 0
    names = [c for c, _ in COLS if c in r]
    con.execute("insert into shadow_gate_trace(%s) values(%s)"
                % (",".join(names), ",".join("?" for _ in names)), [r[c] for c in names])
    con.commit()
    con.close()


def log_decision(v, db=None):
    try:
        r = build_row(v, _src())
        if not r["symbol"]:
            return
        if not r["stage1"]:
            print("  (gate trace: Stage 1 value missing, row not logged)")
            return
        insert(r, db)
        print("  gate trace: %s | stage_held %s | score %s (log only)"
              % (r["symbol"], r["stage_held"], r["score"]))
    except Exception as e:
        print("  (gate trace not logged: " + str(e)[:50] + ")")


def klines(sym, tgt):
    s = "1000SHIBUSDT" if sym == "SHIBUSDT" else sym
    sc = 1000.0 if sym == "SHIBUSDT" else 1.0
    url = ("https://fapi.binance.com/fapi/v1/klines?symbol=%s&interval=1h"
           "&startTime=%d&limit=3" % (s, tgt - 7200000))
    d = json.load(urllib.request.urlopen(url, timeout=20))
    return [(int(k[6]), float(k[4]) / sc) for k in d]
def run(db=None, fetch=None, now=None, limit=RUN_LIMIT, pause=0.15):
    fetch = fetch or klines
    now = now or int(time.time() * 1000)
    con = connect(db)
    rows = con.execute("select id,symbol,created_ms,price from shadow_gate_trace "
                       "where grade is null and dup=0 and created_ms<=? order by id "
                       "limit ?", (now - H24, limit)).fetchall()
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now / 1000))
    ok = un = pend = 0
    for i, sym, cms, px in rows:
        tgt, ret, cl, err = cms + H24, None, None, False
        if not (px and px > 0 and sym):
            final = True
        else:
            final = now >= cms + 30 * 3600000
            try:
                ks = fetch(sym, tgt)
                if ks:
                    ct, c = min(ks, key=lambda k: abs(k[0] - tgt))
                    if abs(ct - tgt) <= 3600000:
                        ret, cl = (c / px - 1) * 100, c
                        if abs(ret) > 60:
                            ret = None
            except Exception as e:
                if isinstance(e, OSError) and getattr(e, 'code', None) != 400:
                    final = False  # network trouble: retry later
                err = True
            if pause:
                time.sleep(pause)
        if err:
            pend += 1
        elif ret is not None:
            con.execute("update shadow_gate_trace set exit_px=?, raw_ret=?, grade='OK',"
                        " graded_utc=? where id=?", (cl, ret, stamp, i))
            ok += 1
        elif final:
            con.execute("update shadow_gate_trace set grade='UNAVAILABLE', graded_utc=?"
                        " where id=?", (stamp, i))
            un += 1
        else:
            pend += 1
    con.commit()
    nd = con.execute("select count(*) from shadow_gate_trace where grade is null and "
                     "dup=0 and created_ms>?", (now - H24,)).fetchone()[0]
    print("gate_trace run: graded OK %d, UNAVAILABLE %d, pending %d, not due yet %d"
          " (limit %d per run)" % (ok, un, pend, nd, limit))
    return ok, un, pend


def load(con):
    cur = con.execute("select * from shadow_gate_trace where dup=0 and length(stage1)>0")
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def in_M(r):
    s = r.get("score")
    return (r.get("dup") == 0 and r.get("stage_held") == "AGREEMENT_LOW"
            and r.get("direction") in ("BUY", "SELL") and r.get("stage1") == "APPROVED"
            and s is not None and 50 <= s < 60)


def m_units(rows):
    by = {}
    for r in rows:
        if r.get("grade") == "OK" and r.get("raw_ret") is not None:
            by.setdefault(r["day"], []).append(r["raw_ret"])
    out = []
    for r in rows:
        if not in_M(r) or r.get("grade") not in ("OK", "UNAVAILABLE"):
            continue
        rets = by.get(r["day"], [])
        if len(rets) < 5:
            continue
        buy = r["direction"] == "BUY"
        p = sum(1 for x in rets if (x > 0 if buy else x < 0)) / float(len(rets))
        if r["grade"] == "OK":
            sr = r["raw_ret"] if buy else -r["raw_ret"]
            if sr == 0:
                continue
            hit = 1 if sr > 0 else 0
        else:
            hit = 0
        out.append((r["day"], hit, p))
    return out
def boot(units, draws=10000, seed=1):
    by = {}
    for d, h, p in units:
        a = by.setdefault(d, [0, 0.0])
        a[0] += h
        a[1] += p
    days = list(by.values())
    obs = sum(a[0] - a[1] for a in days)
    rnd, ge = random.Random(seed), 0
    for _ in range(draws):
        s = 0.0
        for _ in days:
            x = rnd.choice(days)
            s += x[0] - x[1]
        if s - obs >= obs:
            ge += 1
    return obs, (ge + 1) / float(draws + 1)


def report(db=None):
    rows = load(connect(db))
    held = {}
    for r in rows:
        held[r["stage_held"]] = held.get(r["stage_held"], 0) + 1
    print("gate_trace report: %d first-rows | stage_held %s" % (len(rows), dict(sorted(held.items()))))
    u = m_units(rows)
    days = len({x[0] for x in u})
    print("group M rows %d | usable units %d | days %d"
          % (sum(1 for r in rows if in_M(r)), len(u), days))
    if len(u) < 30 or days < 20:
        print("PRIMARY: not readable yet (needs 30 units and 20 days); no hit rates shown")
        return
    obs, p = boot(u)
    print("PRIMARY: hits %d, expected %.1f, diff %+.1f, one-sided bootstrap p %.4f"
          % (sum(x[1] for x in u), sum(x[2] for x in u), obs, p))
    for lo, hi in ((0, 50), (50, 60), (60, 80), (80, 101)):
        g = [r for r in rows if r.get("grade") == "OK" and r.get("direction") in ("BUY", "SELL")
             and r.get("score") is not None and lo <= r["score"] < hi and r["raw_ret"] != 0]
        h = sum(1 for r in g if (r["raw_ret"] > 0) == (r["direction"] == "BUY"))
        print("  band %d-%d: n=%d hits=%d" % (lo, hi, len(g), h))


def check():
    try:
        con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
        n = con.execute("select count(*) from shadow_gate_trace").fetchone()[0]
        print("rows", n)
        for x in con.execute("select created_utc,symbol,source,stage_held,score from "
                             "shadow_gate_trace order by id desc limit 3"):
            print(" ", x)
    except Exception as e:
        print("no table yet or error:", str(e)[:60])
def selftest():
    import tempfile
    sh = stage_held
    assert sh("APPROVED", "AGREEMENT", "X", True, "PAPER_HOLD") == "AGREEMENT_LOW"
    assert sh("BLOCKED", "AGREEMENT", "X", False, "BLOCKED") == "STAGE1_BLOCKED"
    assert sh("APPROVED", "INVALID", "AI_CONSENSUS_INVALID", False, "PAPER_HOLD") == "PROVIDER_INVALID"
    assert sh("APPROVED", "CONFLICT", "", False, "PAPER_HOLD") == "CONFLICT"
    assert sh("APPROVED", "AGREEMENT", "", False, "PAPER_HOLD") == "OTHER_GUARD"
    assert sh("APPROVED", "AGREEMENT", "", False, "PAPER_SELL") == "NONE_HELD"
    assert _dir("ASSESSMENT: BEARISH\nDIRECTION: sell\nENTRY") == "SELL" and _dir("x") is None

    def run_sp():
        return _src()
    assert run_sp() == "sp" and _src() == "predict_or_other"
    rel = {"score": 55.4, "base_score": 55.2, "trend_adjustment": 0.2, "status": "LOW", "sample_size": 446}
    v = dict(symbol="RLCUSDT", status="APPROVED", signal="SELL", current_price=0.3033,
             groq_assessment="DIRECTION: SELL", gemini_assessment="DIRECTION: SELL",
             openrouter_fallback_used=False, multi_ai_consensus={"status": "AGREEMENT"},
             reliability_guard={"override_applied": True, "original_action": "PAPER_SELL", "reliability": rel},
             risk_status="AI_CONSENSUS_LOW_RELIABILITY", final_action="PAPER_HOLD")
    now = 1700000000000
    r = build_row(v, "pw", now)
    assert r["stage_held"] == "AGREEMENT_LOW" and r["direction"] == "SELL" and r["score"] == 55.4, r
    db = os.path.join(tempfile.mkdtemp(), "t.db")
    insert(dict(r), db)
    insert(dict(r), db)
    con = connect(db)
    assert [x[0] for x in con.execute("select dup from shadow_gate_trace order by id")] == [0, 1]
    run(db, lambda s, t: [(t, 0.3033 * 1.10)], now + 2 * H24, pause=0)
    g = connect(db).execute("select grade, raw_ret from shadow_gate_trace where dup=0").fetchone()
    assert g[0] == "OK" and abs(g[1] - 10.0) < 1e-6, g

    def mk(day, held, dirn, ret, score=None):
        return dict(day=day, grade="OK", raw_ret=ret, stage_held=held, direction=dirn,
                    stage1="APPROVED", score=score, dup=0)
    assert in_M(mk("d", "AGREEMENT_LOW", "BUY", 1.0, 50.0))
    assert not in_M(mk("d", "AGREEMENT_LOW", "BUY", 1.0, 60.0))
    assert not in_M(mk("d", "AGREEMENT_LOW", "BUY", 1.0, 49.9))
    rows = []
    for k in range(25):
        day = "2026-12-%02d" % (k + 1)
        rows += [mk(day, "NONE_HELD", None, 1.0 if i < 2 else -1.0) for i in range(10)]
        rows.append(mk(day, "AGREEMENT_LOW", "BUY", 2.0, 55.0))
    u = m_units(rows)
    assert len(u) == 25 and all(x[1] == 1 for x in u)
    obs, p = boot(u)
    assert obs > 15 and p < 0.05, (obs, p)
    obs2, p2 = boot([("d%d" % i, i % 2, 0.5) for i in range(30)])
    assert abs(obs2) < 1e-9 and p2 > 0.2, (obs2, p2)
    import io, contextlib
    v2 = dict(v)
    v2.pop("status")
    db4 = os.path.join(tempfile.mkdtemp(), "t4.db")
    with contextlib.redirect_stdout(io.StringIO()):
        log_decision(v2, db4)
    assert connect(db4).execute("select count(*) from shadow_gate_trace").fetchone()[0] == 0
    with contextlib.redirect_stdout(io.StringIO()):
        log_decision(v, db4)
    assert connect(db4).execute("select count(*) from shadow_gate_trace").fetchone()[0] == 1
    db5 = os.path.join(tempfile.mkdtemp(), "t5.db")
    insert(build_row(v2, "sp", now), db5)
    insert(build_row(v, "sp", now), db5)
    assert [x[0] for x in connect(db5).execute("select dup from shadow_gate_trace order by id")] == [0, 0]
    assert len(load(connect(db5))) == 1
    print("selftest OK")


if __name__ == "__main__":
    c = sys.argv[1] if len(sys.argv) > 1 else ""
    if c == "selftest":
        selftest()
    elif c == "check":
        check()
    elif c == "run":
        run()
    elif c == "report":
        report()
    else:
        print("usage: gate_trace_log.py selftest | check | run | report")
