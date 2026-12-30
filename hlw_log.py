#!/usr/bin/env python3
"""hlw_log.py - hl_whales_v1 (spec frozen at errata 102). SHADOW LOG ONLY.
Nothing reads these numbers: not the guard, decisions, plans or the AIs. No AI
call, no key (public Hyperliquid and Binance endpoints). Writes only the table
shadow_hlw_v1 in shadow.db and, once, hl_wallets_v1.json (public addresses).
Usage: selftest | check | seed | run | report
Implementation details not in the spec: ranks, spearman, boot2, klines and
parse_premium are imported from oi_log.py (same method as oi_v1); the
leaderboard is read with json.loads and not stored; the wallet file keeps the
address and the account value at seed time; the daily mean of per-day
correlations needs at least 15 OK graded coins a day; PARTIAL_WALLETS marks
every row of that day; only status OK rows are graded."""
import os, sys, json, time, sqlite3, math, urllib.request
import oi_log as O

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "shadow.db")
WALLETS = os.path.join(HERE, "hl_wallets_v1.json")
INFO = "https://api.hyperliquid.xyz/info"
LB = "https://stats-data.hyperliquid.xyz/Mainnet/leaderboard"
COINS = O.COINS
N_WALLETS, MIN_GROSS, MIN_POS, FAIL_MAX = 100, 250000.0, 3, 10
MIN_COINS, MIN_DAYS, TIMEOUT, PAUSE, H24, RUN_LIMIT = 15, 20, 15, 0.2, 24 * 3600000, 80
COLS = [("created_utc", "text"), ("created_ms", "integer"), ("day", "text"),
        ("symbol", "text"), ("hl_coin", "text"), ("status", "text"),
        ("reason", "text"), ("n_wallets_ok", "integer"), ("n_wallets_fail", "integer"),
        ("long_usd", "real"), ("short_usd", "real"), ("n_long", "integer"),
        ("n_short", "integer"), ("gross", "real"), ("net", "real"),
        ("net_share", "real"), ("mark_price", "real"), ("ret_24h", "real"),
        ("exit_px", "real"), ("grade", "text"), ("graded_utc", "text")]


def connect(db=None):
    con = sqlite3.connect(db or DB, timeout=5)
    con.execute("create table if not exists shadow_hlw_v1(id integer primary key "
                "autoincrement, " + ", ".join(n + " " + t for n, t in COLS) + ")")
    return con


def insert(r, db=None):
    con = connect(db)
    names = [c for c, _ in COLS if c in r]
    con.execute("insert into shadow_hlw_v1(%s) values(%s)"
                % (",".join(names), ",".join("?" for _ in names)), [r[c] for c in names])
    con.commit()
    con.close()


def post(body, timeout=TIMEOUT):
    t0 = time.time()
    try:
        rq = urllib.request.Request(INFO, json.dumps(body).encode(),
                                    {"Content-Type": "application/json"})
        d = json.load(urllib.request.urlopen(rq, timeout=timeout))
        return d, time.time() - t0, ""
    except Exception as e:
        return None, time.time() - t0, str(e)[:60]


def hl_name(coin):
    return "kSHIB" if coin == "SHIB" else coin


def ticker(hl):
    return "SHIB" if hl == "kSHIB" else hl
def fetch_lb():
    raw = urllib.request.urlopen(LB, timeout=120).read()
    return json.loads(raw)


def parse_meta(d):
    out = {}
    try:
        for u, c in zip(d[0]["universe"], d[1]):
            m = O.fnum(c.get("markPx"))
            if m is not None and m > 0:
                out[str(u["name"])] = m
    except Exception:
        return {}
    return out


def parse_state(d):
    try:
        out = []
        for a in d["assetPositions"]:
            p = a["position"]
            s = O.fnum(p["szi"])
            if s is None:
                return None
            if s != 0:
                out.append((str(p["coin"]), s))
        return out
    except Exception:
        return None


def aggregate(pos_lists, marks, coins=COINS):
    acc = {}
    for plist in pos_lists:
        for hl, szi in plist:
            t = ticker(hl)
            if t not in coins or hl not in marks:
                continue
            a = acc.setdefault(t, dict(long_usd=0.0, short_usd=0.0, n_long=0, n_short=0))
            n = szi * marks[hl]
            if n > 0:
                a["long_usd"] += n
                a["n_long"] += 1
            else:
                a["short_usd"] += -n
                a["n_short"] += 1
    return acc


def load_wallets(path=None):
    try:
        d = json.load(open(path or WALLETS))
        return [w["address"] for w in d["wallets"]]
    except Exception:
        return []


def seed(path=None, fetch=None):
    path = path or WALLETS
    if os.path.exists(path):
        print("refused: %s exists (seed runs once)" % os.path.basename(path))
        return None
    try:
        raw = (fetch or fetch_lb)()
    except Exception as e:
        print("seed failed (nothing written): " + str(e)[:80])
        return None
    rows = raw.get("leaderboardRows") if isinstance(raw, dict) else raw
    if not isinstance(rows, list):
        print("seed stopped: unknown leaderboard shape; nothing written, write hl_whales_v2")
        return None
    got = []
    for x in rows:
        if not isinstance(x, dict):
            continue
        a = x.get("ethAddress") or x.get("address") or x.get("user")
        v = O.fnum(x.get("accountValue"))
        if isinstance(a, str) and a.startswith("0x") and v is not None and v > 0:
            got.append((v, a.lower()))
    if len(got) < N_WALLETS:
        print("seed stopped: only %d usable rows, needs %d; nothing written" % (len(got), N_WALLETS))
        return None
    got.sort(reverse=True)
    top = got[:N_WALLETS]
    doc = {"seeded_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "source": LB,
           "rule": "largest accountValue", "wallets": [{"address": a, "account_value": v} for v, a in top]}
    with open(path, "w") as f:
        json.dump(doc, f, indent=1)
    print("seeded %d wallets from %d rows; account value %.0f down to %.0f"
          % (len(top), len(got), top[0][0], top[-1][0]))
    return top
def check(coins=COINS):
    d, rtt, err = post({"type": "metaAndAssetCtxs"})
    marks = parse_meta(d)
    have = [c for c in coins if hl_name(c) in marks]
    print("metaAndAssetCtxs: %d marks | rtt %.2fs | %s" % (len(marks), rtt, err or "ok"))
    print("shadow coins with a Hyperliquid mark: %d of %d" % (len(have), len(coins)))
    print("missing: " + " ".join(c for c in coins if c not in have))
    ws = load_wallets()
    if not ws:
        print("no wallet file yet: run seed (one download of about 39 MB)")
    for a in ws[:3]:
        s, rt, e = post({"type": "clearinghouseState", "user": a})
        pl = parse_state(s)
        print("wallet %s...%s | rtt %.2fs | %s" % (a[:6], a[-4:], rt,
              ("%d open positions" % len(pl)) if pl is not None else "FAILED " + e))
        time.sleep(PAUSE)
    print("check only: nothing written")


def run(db=None, meta_fn=None, state_fn=None, prem_fn=None, coins=COINS,
        pause=PAUSE, grade_fn=None, wallets=None):
    meta_fn = meta_fn or (lambda: post({"type": "metaAndAssetCtxs"}))
    state_fn = state_fn or (lambda a: post({"type": "clearinghouseState", "user": a}))
    prem_fn = prem_fn or (lambda: O.get(O.BASE + "/fapi/v1/premiumIndex"))
    (grade_fn or grade)(db)
    today = time.strftime("%Y-%m-%d", time.gmtime())
    con = connect(db)
    n = con.execute("select count(*) from shadow_hlw_v1 where day=?", (today,)).fetchone()[0]
    con.close()
    if n:
        print("refused: %d rows already logged for UTC day %s (one run per day)" % (n, today))
        return None
    ws = wallets if wallets is not None else load_wallets()
    if not ws:
        print("no wallet file: run seed first; nothing written")
        return None
    sent = int(time.time() * 1000)
    d, _, err = meta_fn()
    marks = parse_meta(d)
    if not marks:
        print("metaAndAssetCtxs failed (%s): nothing written, run again later" % (err or "empty"))
        return None
    pd_, _, perr = prem_fn()
    pm = O.parse_premium(pd_)
    if not pm:
        print("premiumIndex failed (%s): nothing written, run again later" % (perr or "empty"))
        return None
    lists, fail = [], 0
    for a in ws:
        s, _, _ = state_fn(a)
        pl = parse_state(s)
        if pl is None:
            fail += 1
        else:
            lists.append(pl)
        if pause:
            time.sleep(pause)
    acc = aggregate(lists, marks, coins)
    t = time.gmtime(sent / 1000.0)
    counts = {}
    for coin in coins:
        hl = hl_name(coin)
        if hl not in marks:
            continue
        a = acc.get(coin, dict(long_usd=0.0, short_usd=0.0, n_long=0, n_short=0))
        gross = a["long_usd"] + a["short_usd"]
        net = a["long_usd"] - a["short_usd"]
        mb = pm.get(O.api_symbol(coin), (None, None))[0]
        r = dict(created_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", t), created_ms=sent,
                 day=today, symbol=coin + "USDT", hl_coin=hl, n_wallets_ok=len(lists),
                 n_wallets_fail=fail, long_usd=a["long_usd"], short_usd=a["short_usd"],
                 n_long=a["n_long"], n_short=a["n_short"], gross=gross, net=net,
                 net_share=(net / gross) if gross > 0 else None, reason="")
        if mb:
            r["mark_price"] = mb
        if mb is None or mb <= 0:
            r["status"], r["reason"] = "UNAVAILABLE", "no Binance mark_price"
        elif fail > FAIL_MAX:
            r["status"], r["reason"] = "PARTIAL_WALLETS", "%d of %d wallet requests failed" % (fail, len(ws))
        elif gross < MIN_GROSS or a["n_long"] + a["n_short"] < MIN_POS:
            r["status"], r["reason"] = "THIN", "gross %.0f, positions %d" % (gross, a["n_long"] + a["n_short"])
        else:
            r["status"] = "OK"
        insert(r, db)
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print("hlw run %s: %s | wallets ok %d, failed %d" % (today, dict(sorted(counts.items())), len(lists), fail))
    return counts
def grade(db=None, fetch=None, now=None, limit=RUN_LIMIT, pause=0.15):
    fetch = fetch or O.klines
    now = now or int(time.time() * 1000)
    con = connect(db)
    rows = con.execute("select id,symbol,created_ms,mark_price from shadow_hlw_v1 "
                       "where status='OK' and grade is null and created_ms<=? "
                       "order by id limit ?", (now - H24, limit)).fetchall()
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now / 1000.0))
    ok = un = pend = 0
    for i, sym, cms, px in rows:
        tgt, ret, cl, bad = cms + H24, None, None, False
        final = now >= cms + 30 * 3600000
        try:
            ks = fetch(O.api_symbol(sym[:-4]), tgt)
            if ks and px and px > 0:
                ct, c = min(ks, key=lambda k: abs(k[0] - tgt))
                if abs(ct - tgt) <= 3600000:
                    ret, cl = (c / px - 1) * 100, c
                    if abs(ret) > 60:
                        ret, bad = None, True
        except Exception as e:
            if isinstance(e, OSError) and getattr(e, 'code', None) != 400:
                final = False  # network trouble: retry later
            ret = None
        if pause:
            time.sleep(pause)
        if bad or (ret is None and final):
            con.execute("update shadow_hlw_v1 set grade='UNAVAILABLE', graded_utc=? "
                        "where id=?", (stamp, i))
            un += 1
        elif ret is not None:
            con.execute("update shadow_hlw_v1 set exit_px=?, ret_24h=?, grade='OK', "
                        "graded_utc=? where id=?", (cl, ret, stamp, i))
            ok += 1
        else:
            pend += 1
    con.commit()
    nd = con.execute("select count(*) from shadow_hlw_v1 where status='OK' and "
                     "grade is null and created_ms>?", (now - H24,)).fetchone()[0]
    con.close()
    print("hlw grade: OK %d, UNAVAILABLE %d, pending %d, not due yet %d (limit %d per run)"
          % (ok, un, pend, nd, limit))
    return ok, un, pend


def daily_corrs(rows):
    by = {}
    for r in rows:
        if (r.get("grade") == "OK" and r.get("net_share") is not None
                and r.get("ret_24h") is not None):
            by.setdefault(r["day"], []).append((r["net_share"], r["ret_24h"]))
    out = {}
    for d, v in sorted(by.items()):
        if len(v) >= MIN_COINS:
            c = O.spearman([a for a, _ in v], [b for _, b in v])
            if c is not None:
                out[d] = c
    return out


def report(db=None):
    con = connect(db)
    cur = con.execute("select day,status,grade,net_share,ret_24h from shadow_hlw_v1")
    rows = [dict(zip(("day", "status", "grade", "net_share", "ret_24h"), x))
            for x in cur.fetchall()]
    con.close()
    st = {}
    for r in rows:
        k = (str(r["status"]), str(r["grade"] or "-"))
        st[k] = st.get(k, 0) + 1
    print("hlw report: %d rows over %d snapshot days" % (len(rows), len({r["day"] for r in rows})))
    for (s, g), c in sorted(st.items()):
        print("  %-16s grade %-12s %d" % (s, g, c))
    dc = daily_corrs(rows)
    print("days with >= %d OK graded coins: %d" % (MIN_COINS, len(dc)))
    if len(dc) < MIN_DAYS:
        print("PRIMARY: not readable yet (needs %d such days); no correlation shown" % MIN_DAYS)
        return
    obs, p = O.boot2(list(dc.values()))
    print("PRIMARY: mean daily Spearman(net_share, ret_24h) %+.3f over %d days | "
          "two-sided bootstrap p %.4f" % (obs, len(dc), p))
    print("No pass bar, no causal claim. A pass only justifies a longer forward test spec.")
def selftest():
    import tempfile, io, contextlib
    T = 1700000000000

    def tmp(name="t.db"):
        return os.path.join(tempfile.mkdtemp(), name)

    def out(fn, *a, **k):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            res = fn(*a, **k)
        return res, buf.getvalue()

    def boom():
        raise RuntimeError("x")
    assert hl_name("SHIB") == "kSHIB" and hl_name("BTC") == "BTC" and ticker("kSHIB") == "SHIB"
    meta = [{"universe": [{"name": "BTC"}, {"name": "kSHIB"}, {"name": "ZZZ"}]},
            [{"markPx": "50000"}, {"markPx": "0.02"}, {"markPx": "0"}]]
    assert parse_meta(meta) == {"BTC": 50000.0, "kSHIB": 0.02}, parse_meta(meta)
    assert parse_meta("bad") == {} and parse_meta(None) == {}
    pos = lambda c, s: {"position": {"coin": c, "szi": s}}
    st = {"assetPositions": [pos("BTC", "0.5"), pos("ETH", "-10"), pos("SOL", "0.0")]}
    assert parse_state(st) == [("BTC", 0.5), ("ETH", -10.0)], parse_state(st)
    assert parse_state({"assetPositions": []}) == []
    assert parse_state(None) is None and parse_state({"x": 1}) is None
    assert parse_state({"assetPositions": [pos("A", "x")]}) is None
    marks = {"BTC": 50000.0, "kSHIB": 0.02, "ETH": 2000.0}
    acc = aggregate([[("BTC", 1.0), ("ETH", -5.0), ("kSHIB", 1000000.0)],
                     [("BTC", -0.5), ("OTHER", 3.0)]], marks, ("BTC", "SHIB", "ETH"))
    assert acc["BTC"] == dict(long_usd=50000.0, short_usd=25000.0, n_long=1, n_short=1), acc
    assert acc["ETH"] == dict(long_usd=0.0, short_usd=10000.0, n_long=0, n_short=1), acc
    assert abs(acc["SHIB"]["long_usd"] - 20000.0) < 1e-6 and "OTHER" not in acc, acc
    assert load_wallets(tmp("nope.json")) == []
    rows = [{"ethAddress": "0x%040d" % i, "accountValue": str(1000.0 + i)} for i in range(150)]
    bad = [{"ethAddress": "zz", "accountValue": "99999"},
           {"ethAddress": "0x" + "f" * 40, "accountValue": "-5"}, "junk"]
    wp = tmp("w.json")
    top, t1 = out(seed, wp, lambda: rows + bad)
    assert top and len(top) == 100 and top[0][0] == 1149.0 and top[-1][0] == 1050.0, t1
    assert "seeded 100 wallets from 150 rows" in t1, t1
    ws = load_wallets(wp)
    assert len(ws) == 100 and ws[0] == "0x%040d" % 149 and ws[-1] == "0x%040d" % 50, (ws[:1], ws[-1:])
    r2, t2 = out(seed, wp, lambda: rows)
    assert r2 is None and "refused" in t2, t2
    w3 = tmp("w3.json")
    r3, t3 = out(seed, w3, lambda: {"foo": 1})
    assert r3 is None and "unknown leaderboard shape" in t3 and not os.path.exists(w3), t3
    r4, t4 = out(seed, w3, lambda: rows[:50])
    assert r4 is None and "only 50 usable" in t4 and not os.path.exists(w3), t4
    r5, t5 = out(seed, w3, boom)
    assert r5 is None and "seed failed" in t5 and not os.path.exists(w3), t5
    r6, t6 = out(seed, w3, lambda: {"leaderboardRows": rows})
    assert r6 and len(r6) == 100 and os.path.exists(w3), t6
    meta2 = [{"universe": [{"name": "BTC"}, {"name": "ETH"}, {"name": "kSHIB"}]},
             [{"markPx": "50000"}, {"markPx": "2000"}, {"markPx": "0.02"}]]
    pm2 = [{"symbol": "BTCUSDT", "markPrice": "50100", "lastFundingRate": "0"},
           {"symbol": "ETHUSDT", "markPrice": "2010", "lastFundingRate": "0"}]
    mf, pf, nog = (lambda: (meta2, 0.0, "")), (lambda: (pm2, 0.0, "")), (lambda d: None)
    sts = {"0xa": {"assetPositions": [pos("BTC", "3"), pos("ETH", "-10")]},
           "0xb": {"assetPositions": [pos("BTC", "2")]}, "0xc": {"assetPositions": [pos("BTC", "-1")]}}
    kw = dict(meta_fn=mf, prem_fn=pf, pause=0, grade_fn=nog)
    sf = lambda a: (sts[a], 0.0, "")
    db = tmp()
    c, _ = out(run, db, state_fn=sf, coins=("BTC", "ETH", "SHIB", "DOGE"), wallets=["0xa", "0xb", "0xc"], **kw)
    assert c == {"OK": 1, "THIN": 1, "UNAVAILABLE": 1}, c
    q = connect(db).execute("select status,net_share,mark_price,n_wallets_ok,n_wallets_fail from "
                            "shadow_hlw_v1 where symbol='BTCUSDT'").fetchone()
    assert q[0] == "OK" and abs(q[1] - 2 / 3.0) < 1e-9 and q[2] == 50100.0 and q[3:5] == (3, 0), q
    assert connect(db).execute("select count(*) from shadow_hlw_v1").fetchone()[0] == 3
    c2, t2 = out(run, db, state_fn=sf, wallets=["0xa"], **kw)
    assert c2 is None and "refused" in t2, t2
    bad = lambda a: (None, 0.0, "")
    c3, t3 = out(run, tmp(), state_fn=bad, wallets=["0xa"], meta_fn=lambda: (None, 0.0, "x"), prem_fn=pf, pause=0, grade_fn=nog)
    assert c3 is None and "metaAndAssetCtxs failed" in t3, t3
    c4, t4 = out(run, tmp(), state_fn=bad, wallets=["0xa"], meta_fn=mf, prem_fn=lambda: (None, 0.0, "x"), pause=0, grade_fn=nog)
    assert c4 is None and "premiumIndex failed" in t4, t4
    c5, t5 = out(run, tmp(), state_fn=bad, wallets=[], **kw)
    assert c5 is None and "no wallet file" in t5, t5
    c6, _ = out(run, tmp(), state_fn=lambda a: (sts["0xa"] if a == "0x00" else None, 0.0, ""),
                coins=("BTC",), wallets=["0x%02d" % i for i in range(12)], **kw)
    assert c6 == {"PARTIAL_WALLETS": 1}, c6
    gdb = tmp()
    for s, st in (("BTCUSDT", "OK"), ("ETHUSDT", "OK"), ("SHIBUSDT", "OK"), ("XRPUSDT", "OK"), ("ADAUSDT", "THIN")):
        insert(dict(created_ms=T, day="2023-11-14", symbol=s, status=st, mark_price=100.0), gdb)
    seen = []

    def fk(s, t):
        seen.append(s)
        if s == "ETHUSDT":
            return [(t, 200.0)]
        if s == "XRPUSDT":
            raise RuntimeError("x")
        return [(t, 110.0)]
    g1, _ = out(grade, gdb, fk, T + 25 * 3600000, 80, 0)
    assert g1 == (2, 1, 1) and seen[:3] == ["BTCUSDT", "ETHUSDT", "1000SHIBUSDT"], (g1, seen)
    gr = dict(connect(gdb).execute("select symbol, grade from shadow_hlw_v1").fetchall())
    assert gr == {"BTCUSDT": "OK", "ETHUSDT": "UNAVAILABLE", "SHIBUSDT": "OK", "XRPUSDT": None, "ADAUSDT": None}, gr
    b = connect(gdb).execute("select ret_24h from shadow_hlw_v1 where symbol='BTCUSDT'").fetchone()[0]
    assert abs(b - 10.0) < 1e-6, b
    g2, _ = out(grade, gdb, fk, T + 31 * 3600000, 80, 0)
    assert g2 == (0, 1, 0), g2
    short = [dict(day="d", grade="OK", net_share=float(i), ret_24h=i * 0.1) for i in range(14)]
    assert daily_corrs(short) == {}

    def fill(dbp, d0, d1, nc):
        k = connect(dbp)
        k.executemany("insert into shadow_hlw_v1(day,created_ms,symbol,status,grade,net_share,ret_24h) "
                      "values(?,?,?,?,?,?,?)", [("2026-12-%02d" % (d + 1), T, "C%02dUSDT" % i, "OK", "OK",
                      i / 100.0, i * 0.1) for d in range(d0, d1) for i in range(nc)])
        k.commit()
        k.close()
    d6 = tmp()
    fill(d6, 0, 19, 16)
    _, t6 = out(report, d6)
    assert "days with >= 15 OK graded coins: 19" in t6 and "not readable yet" in t6 and "PRIMARY: mean" not in t6, t6
    fill(d6, 19, 20, 16)
    _, t7 = out(report, d6)
    assert "PRIMARY: mean daily Spearman" in t7 and "+1.000 over 20 days" in t7, t7
    _, t8 = out(report, tmp())
    assert "0 rows" in t8 and "not readable yet" in t8, t8
    print("selftest OK")


if __name__ == "__main__":
    c = sys.argv[1] if len(sys.argv) > 1 else ""
    f = dict(selftest=selftest, check=check, seed=seed, run=run, report=report).get(c)
    f() if f else print("usage: hlw_log.py selftest | check | seed | run | report")
