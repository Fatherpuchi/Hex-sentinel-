#!/usr/bin/env python3
"""r_cmd.py - r_v1 (spec frozen at errata 104). Logic of the hidden command r.
Paper only. This file never calls an AI and never touches a decision; the
pipeline runs from run_r in sentinel_ai.py. Writes only shadow_r_draws and
shadow_r_runs in shadow.db and r_progress.json. Usage: selftest | check
Details not in the spec: a symbol is skipped when exchangeInfo has an
underlyingType that is not COIN (index perpetuals); the pool hash is taken over
the pool the coins were drawn from (after the exclusions); a new r call drops
the unfinished coins of the previous draw."""
import os, re, sys, json, time, sqlite3, hashlib, secrets, random, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "shadow.db")
PROGRESS = os.path.join(HERE, "r_progress.json")
EXCHANGE_INFO = "https://fapi.binance.com/fapi/v1/exchangeInfo"
MAX_PER_CALL, MAX_PER_DAY, MAX_FAILED_PER_DAY = 5, 10, 20
EXCLUDED_BASES = {"USDC", "FDUSD", "TUSD", "USDP", "BUSD", "DAI", "USDE", "USD1",
                  "AEUR", "EUR"}
_RE_A = re.compile(r"^r ?([1-5])?$")
_RE_B = re.compile(r"^([1-5])r$")
_RE_C = re.compile(r"^r (dry|resume)$")


def parse_r(text):
    """('run', n) | ('dry', None) | ('resume', None) | None. Strict on purpose."""
    t = str(text or "").strip().lower()
    m = _RE_C.match(t)
    if m:
        return (m.group(1), None)
    m = _RE_B.match(t)
    if m:
        return ("run", int(m.group(1)))
    m = _RE_A.match(t)
    if m:
        return ("run", int(m.group(1) or 1))
    return None


def filter_pool(info, excluded=()):
    out = set()
    for s in (info or {}).get("symbols", []):
        try:
            sym, base = str(s["symbol"]), str(s["baseAsset"])
            if (s.get("contractType") != "PERPETUAL" or s.get("status") != "TRADING"
                    or s.get("quoteAsset") != "USDT"):
                continue
            ut = s.get("underlyingType")
            if ut is not None and ut != "COIN":
                continue
            if base.startswith("1000") or base in EXCLUDED_BASES:
                continue
            if sym != base + "USDT" or not re.fullmatch(r"[A-Z0-9]+", sym):
                continue
            if sym in excluded:
                continue
            out.add(sym)
        except Exception:
            continue
    return sorted(out)


def fetch_info(timeout=30):
    return json.load(urllib.request.urlopen(EXCHANGE_INFO, timeout=timeout))


def build_pool(excluded=(), fetch=None):
    try:
        info = (fetch or fetch_info)()
    except Exception:
        return None
    return filter_pool(info, excluded) or None


def pool_hash(pool):
    return hashlib.sha256("\n".join(sorted(pool)).encode()).hexdigest()


def draw(pool, n, rng=None):
    rng = rng or secrets.SystemRandom()
    return rng.sample(sorted(pool), min(int(n), len(pool)))
def today_utc():
    return time.strftime("%Y-%m-%d", time.gmtime())


def fresh_state(day=None):
    return {"date": day or today_utc(), "draw_id": None, "picks": [],
            "done": {}, "failed": {}, "failed_total": 0}


def load_progress(path=None, day=None):
    day = day or today_utc()
    try:
        d = json.load(open(path or PROGRESS))
        if d.get("date") == day:
            s = fresh_state(day)
            s.update({k: d[k] for k in s if k in d})
            return s
    except Exception:
        pass
    return fresh_state(day)


def save_progress(state, path=None):
    p = path or PROGRESS
    with open(p + ".tmp", "w") as f:
        json.dump(state, f)
    os.replace(p + ".tmp", p)


def decided_today(here=None, day=None):
    out = set()
    for name in ("sp_progress.json", "pw_progress.json", "r_progress.json"):
        try:
            d = json.load(open(os.path.join(here or HERE, name)))
            if d.get("date") == (day or today_utc()):
                out |= set(d.get("done", {}))
        except Exception:
            pass
    return out


def caps(state, n):
    left = MAX_PER_DAY - len(state["done"])
    if left <= 0:
        return 0, "daily cap reached (%d r coins today)" % MAX_PER_DAY
    if state["failed_total"] >= MAX_FAILED_PER_DAY:
        return 0, "daily failed-attempt cap reached (%d)" % MAX_FAILED_PER_DAY
    return max(1, min(int(n), MAX_PER_CALL, left)), ""


def unfinished(state):
    return [s for s in state["picks"]
            if s not in state["done"] and s not in state["failed"]]


def mark_done(state, sym, info):
    state["done"][sym] = info
    state["failed"].pop(sym, None)


def mark_failed(state, sym, msg):
    state["failed"][sym] = str(msg)[:80]
    state["failed_total"] += 1


def plan_call(state, n, excluded=None, fetch=None, rng=None, pick=True):
    n_eff, why = caps(state, n)
    if why:
        return dict(ok=False, reason=why, pool=[], picks=[], n=0)
    ex = set(decided_today() if excluded is None else excluded) | set(state["done"])
    pool = build_pool(ex, fetch)
    if not pool:
        return dict(ok=False, pool=[], picks=[], n=n_eff,
                    reason="pool could not be built (nothing runs, no fallback list)")
    return dict(ok=True, reason="", pool=pool, n=n_eff,
                picks=draw(pool, n_eff, rng) if pick else [])
def utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def connect(db=None):
    con = sqlite3.connect(db or DB, timeout=5)
    con.execute("create table if not exists shadow_r_draws(id integer primary key "
                "autoincrement, created_utc text, day text, pool_size integer, "
                "pool_sha256 text, n integer, picks_json text)")
    con.execute("create table if not exists shadow_r_runs(id integer primary key "
                "autoincrement, created_utc text, symbol text, draw_id integer, "
                "status text, signal text, final_action text, risk_status text, "
                "price real)")
    return con


def new_draw(plan, db=None):
    con = connect(db)
    cur = con.execute("insert into shadow_r_draws(created_utc,day,pool_size,"
                      "pool_sha256,n,picks_json) values(?,?,?,?,?,?)",
                      (utc_now(), today_utc(), len(plan["pool"]), pool_hash(plan["pool"]),
                      len(plan["picks"]), json.dumps(plan["picks"])))
    con.commit()
    did = cur.lastrowid
    con.close()
    return did


def begin(state, plan, db=None, path=None):
    did = new_draw(plan, db)
    state["draw_id"] = did
    state["picks"] = list(plan["picks"])
    save_progress(state, path)
    return did


def log_run(draw_id, sym, status, result=None, db=None):
    r = result if isinstance(result, dict) else {}
    try:
        px = float(r.get("current_price") or 0)
    except Exception:
        px = 0.0
    con = connect(db)
    con.execute("insert into shadow_r_runs(created_utc,symbol,draw_id,status,signal,"
                "final_action,risk_status,price) values(?,?,?,?,?,?,?,?)",
                (utc_now(), sym, draw_id, status, str(r.get("signal") or ""),
                 str(r.get("final_action") or ""), str(r.get("risk_status") or ""),
                 px or None))
    con.commit()
    con.close()


def check():
    t0 = time.time()
    try:
        info = fetch_info()
    except Exception as e:
        print("exchangeInfo failed: " + str(e)[:60])
        return
    syms = info.get("symbols", [])
    pool = filter_pool(info)
    ex = decided_today()
    st = load_progress()
    print("exchangeInfo: %d symbols | rtt %.1fs" % (len(syms), time.time() - t0))
    print("pool before today's exclusions: %d | decided today in sp, pw or r: %d | "
          "drawable now: %d" % (len(pool), len(ex), len([s for s in pool if s not in ex])))
    print("first 5: %s | last 5: %s" % (" ".join(pool[:5]), " ".join(pool[-5:])))
    print("BTCUSDT in pool: %s | underlyingType field present: %s | not COIN: %d"
          % ("BTCUSDT" in pool, any("underlyingType" in s for s in syms),
             sum(1 for s in syms if s.get("underlyingType") not in (None, "COIN"))))
    print("r today: %d done, %d failed attempts" % (len(st["done"]), st["failed_total"]))
    print("check only: nothing drawn, nothing written")
def selftest():
    import tempfile, io, contextlib

    def tmp(name):
        return os.path.join(tempfile.mkdtemp(), name)

    def boom():
        raise RuntimeError("x")
    good = {"r": ("run", 1), "r1": ("run", 1), "r2": ("run", 2), "r 2": ("run", 2),
            "2r": ("run", 2), " R3 ": ("run", 3), "5r": ("run", 5),
            "r dry": ("dry", None), "r resume": ("resume", None)}
    for t, want in good.items():
        assert parse_r(t) == want, (t, parse_r(t))
    for t in ("rating", "risk", "run", "r9", "r0", "6r", "0r", "r dry now", "r  2", "rr",
              "", None, "r 10", "r dryx", "sp", "pw resume"):
        assert parse_r(t) is None, (t, parse_r(t))

    def sym(s, base, **k):
        d = dict(symbol=s, baseAsset=base, contractType="PERPETUAL",
                 status="TRADING", quoteAsset="USDT")
        d.update(k)
        return d
    info = {"symbols": [sym("AAAUSDT", "AAA"), sym("BBBUSDT", "BBB", underlyingType="COIN"),
            sym("CCCUSDT", "CCC", status="BREAK"),
            sym("DDDUSDT", "DDD", contractType="CURRENT_QUARTER"),
            sym("EEEUSDT", "EEE", quoteAsset="USDC"), sym("1000FFFUSDT", "1000FFF"),
            sym("USDCUSDT", "USDC"), sym("GGGUSDT", "GGG", underlyingType="INDEX"),
            sym("HHHUSDT", "HHH", underlyingType="TRADIFI"), sym("III_250101", "III"),
            sym("JJJUSDT", "JJJ"), {"symbol": "bad"}]}
    assert filter_pool(info) == ["AAAUSDT", "BBBUSDT", "JJJUSDT"], filter_pool(info)
    assert filter_pool(info, {"BBBUSDT"}) == ["AAAUSDT", "JJJUSDT"]
    assert filter_pool(None) == [] and filter_pool({}) == []
    assert build_pool((), lambda: info) == ["AAAUSDT", "BBBUSDT", "JJJUSDT"]
    assert build_pool((), boom) is None and build_pool((), lambda: {"symbols": []}) is None
    assert pool_hash(["b", "a"]) == pool_hash(["a", "b"]) and len(pool_hash(["a"])) == 64
    assert pool_hash(["a", "b"]) != pool_hash(["a", "c"])
    pool = ["S%02d" % i for i in range(10)]
    d3 = draw(pool, 3)
    assert len(d3) == 3 and len(set(d3)) == 3 and set(d3) <= set(pool), d3
    assert len(set(draw(pool, 99))) == 10
    assert draw(pool, 3, random.Random(1)) == draw(pool, 3, random.Random(1))
    cnt = {}
    for _ in range(20000):
        for s in draw(pool, 1):
            cnt[s] = cnt.get(s, 0) + 1
    assert len(cnt) == 10 and all(abs(v - 2000) < 212 for v in cnt.values()), cnt
    pp = tmp("p.json")
    st = load_progress(pp, "2026-12-15")
    assert st == fresh_state("2026-12-15"), st
    st["done"]["AAAUSDT"] = {"x": 1}
    save_progress(st, pp)
    assert load_progress(pp, "2026-12-15")["done"] == {"AAAUSDT": {"x": 1}}
    assert load_progress(pp, "2026-12-16") == fresh_state("2026-12-16")
    with open(pp, "w") as f:
        f.write("junk")
    assert load_progress(pp, "2026-12-15") == fresh_state("2026-12-15")
    s = fresh_state()
    assert caps(s, 3) == (3, "") and caps(s, 9) == (5, "") and caps(s, 0) == (1, "")
    s["done"] = {"S%d" % i: {} for i in range(8)}
    assert caps(s, 5) == (2, "")
    s["done"] = {"S%d" % i: {} for i in range(10)}
    n0, w0 = caps(s, 1)
    assert n0 == 0 and "daily cap" in w0, (n0, w0)
    s = fresh_state()
    s["failed_total"] = 20
    n1, w1 = caps(s, 1)
    assert n1 == 0 and "failed-attempt" in w1, (n1, w1)
    s = fresh_state()
    s["picks"] = ["A", "B", "C"]
    mark_done(s, "A", {"fa": "PAPER_HOLD"})
    mark_failed(s, "B", "x" * 200)
    assert unfinished(s) == ["C"] and s["failed_total"] == 1 and len(s["failed"]["B"]) == 80, s
    mark_done(s, "B", {})
    assert "B" not in s["failed"] and unfinished(s) == ["C"] and s["failed_total"] == 1, s
    names = {"AAAUSDT", "BBBUSDT", "JJJUSDT"}
    s = fresh_state()
    p1 = plan_call(s, 2, set(), lambda: info, random.Random(3))
    assert p1["ok"] and p1["n"] == 2 and len(set(p1["picks"])) == 2 and set(p1["picks"]) <= names, p1
    p2 = plan_call(s, 5, {"AAAUSDT", "BBBUSDT"}, lambda: info, random.Random(3))
    assert p2["ok"] and p2["picks"] == ["JJJUSDT"] and p2["pool"] == ["JJJUSDT"], p2
    p3 = plan_call(s, 1, set(), boom)
    assert not p3["ok"] and "pool could not be built" in p3["reason"], p3
    p4 = plan_call(s, 3, names, lambda: info)
    assert not p4["ok"] and "pool could not be built" in p4["reason"], p4
    p5 = plan_call(s, 3, set(), lambda: info, pick=False)
    assert p5["ok"] and p5["picks"] == [] and p5["n"] == 3 and len(p5["pool"]) == 3, p5
    s6 = fresh_state()
    s6["done"] = {"S%d" % i: {} for i in range(10)}
    p6 = plan_call(s6, 1, set(), lambda: info)
    assert not p6["ok"] and "daily cap" in p6["reason"], p6
    s7 = fresh_state()
    s7["done"] = {"AAAUSDT": {}}
    p7 = plan_call(s7, 5, set(), lambda: info)
    assert "AAAUSDT" not in p7["pool"] and len(p7["picks"]) == 2, p7
    td = tempfile.mkdtemp()
    for name, d in (("sp_progress.json", {"date": "2026-12-15", "done": {"AAAUSDT": {}}}),
                    ("pw_progress.json", {"date": "2026-12-14", "done": {"BBBUSDT": {}}}),
                    ("r_progress.json", {"date": "2026-12-15", "done": {"CCCUSDT": {}}})):
        with open(os.path.join(td, name), "w") as f:
            json.dump(d, f)
    assert decided_today(td, "2026-12-15") == {"AAAUSDT", "CCCUSDT"}
    assert decided_today(tempfile.mkdtemp(), "2026-12-15") == set()
    db, pth = tmp("t.db"), tmp("pr.json")
    s = fresh_state()
    plan = dict(ok=True, reason="", pool=sorted(names), picks=["BBBUSDT", "AAAUSDT"], n=2)
    did = begin(s, plan, db, pth)
    assert did == 1 and s["draw_id"] == 1 and s["picks"] == ["BBBUSDT", "AAAUSDT"], s
    assert load_progress(pth)["picks"] == ["BBBUSDT", "AAAUSDT"]
    row = connect(db).execute("select pool_size,pool_sha256,n,picks_json,day from shadow_r_draws").fetchone()
    assert row[0] == 3 and row[1] == pool_hash(plan["pool"]) and row[2] == 2, row
    assert json.loads(row[3]) == plan["picks"] and row[4] == today_utc(), row
    log_run(did, "BBBUSDT", "DONE", {"signal": "SELL", "final_action": "PAPER_HOLD",
            "risk_status": "X", "current_price": 1.5}, db)
    log_run(did, "AAAUSDT", "FAILED", None, db)
    rr = connect(db).execute("select symbol,draw_id,status,signal,final_action,risk_status,"
                             "price from shadow_r_runs order by id").fetchall()
    assert rr == [("BBBUSDT", 1, "DONE", "SELL", "PAPER_HOLD", "X", 1.5),
                  ("AAAUSDT", 1, "FAILED", "", "", "", None)], rr
    print("selftest OK")


if __name__ == "__main__":
    c = sys.argv[1] if len(sys.argv) > 1 else ""
    f = dict(selftest=selftest, check=check).get(c)
    f() if f else print("usage: r_cmd.py selftest | check")
