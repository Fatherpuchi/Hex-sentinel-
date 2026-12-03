#!/usr/bin/env python3
"""orderbook_log.py - orderbook_v2 (spec frozen at errata 94). SHADOW LOG ONLY.
Nothing reads these numbers: not the guard, decisions, plans or the AIs. No AI
call, no key (public Binance depth endpoints). Writes only the table
shadow_orderbook_v2 in shadow.db. Usage: selftest | check | run | report
Implementation details not in the spec: one snapshot pairs with at most one
counterfactual row (the earliest); counterfactual symbols are compared with a
leading 1000 removed; columns of shadow_counterfactual are read, not assumed."""
import os, sys, json, time, sqlite3, math, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "shadow.db")
COINS = ("AAVE ADA ALGO APT ARB ATOM AVAX BCH BNB BTC CRV DOGE DOT ENJ ETC ETH "
         "FET FIL GRT HBAR ICP INJ LINK LTC MANA NEAR OP RUNE SAND SEI SHIB SOL "
         "STX SUI TIA TRX UNI WLD XLM XRP").split()
BANDS = (0.1, 0.25, 0.5)
TAGS = {0.1: "01", 0.25: "025", 0.5: "05"}
URL = {"SPOT": "https://api.binance.com/api/v3/depth?symbol=%s&limit=100",
       "FUT": "https://fapi.binance.com/fapi/v1/depth?symbol=%s&limit=100"}
TIMEOUT, STALE_S, PAUSE, PAIR_MS, MIN_PAIRED = 15, 5.0, 0.25, 3600000, 30
NUM = ["best_bid", "best_ask", "mid", "spread_pct"]
for _t in TAGS.values():
    NUM += ["bid_n_" + _t, "ask_n_" + _t, "imb_" + _t]
for _s in ("bid", "ask"):
    NUM += [_s + "_wall_" + x for x in ("price", "notional", "dist_pct", "share")]
COLS = ([("created_utc", "text"), ("created_ms", "integer"), ("day", "text"),
         ("market", "text"), ("symbol", "text"), ("api_symbol", "text"),
         ("status", "text"), ("reason", "text"), ("last_update_id", "integer"),
         ("round_trip_s", "real")] + [(n, "real") for n in NUM]
        + [("numbers_json", "text")])


def connect(db=None):
    con = sqlite3.connect(db or DB, timeout=5)
    con.execute("create table if not exists shadow_orderbook_v2(id integer primary "
                "key autoincrement, " + ", ".join(n + " " + t for n, t in COLS) + ")")
    return con


def insert(r, db=None):
    con = connect(db)
    names = [c for c, _ in COLS if c in r]
    con.execute("insert into shadow_orderbook_v2(%s) values(%s)"
                % (",".join(names), ",".join("?" for _ in names)), [r[c] for c in names])
    con.commit()
    con.close()


def api_symbol(market, coin):
    return "1000SHIBUSDT" if (market == "FUT" and coin == "SHIB") else coin + "USDT"


def fetch(market, api_sym):
    t0 = time.time()
    try:
        d = json.load(urllib.request.urlopen(URL[market] % api_sym, timeout=TIMEOUT))
        return d, time.time() - t0, ""
    except Exception as e:
        return None, time.time() - t0, str(e)[:60]
def _band(bids, asks, mid, b):
    lo, hi = mid * (1 - b / 100.0), mid * (1 + b / 100.0)
    if not (bids[-1][0] <= lo and asks[-1][0] >= hi):
        return None
    bi = [(p, p * q) for p, q in bids if p >= lo]
    ai = [(p, p * q) for p, q in asks if p <= hi]
    return bi, ai


def _wall(levels, mid, total):
    if not levels:
        return None
    p, n = max(levels, key=lambda x: x[1])
    return p, n, abs(p - mid) / mid * 100.0, (n / total if total > 0 else None)


def analyze(book, rtt, market, coin, sent_ms, err=""):
    t = time.gmtime(sent_ms / 1000.0)
    r = dict(created_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", t), created_ms=sent_ms,
             day=time.strftime("%Y-%m-%d", t), market=market, symbol=coin + "USDT",
             api_symbol=api_symbol(market, coin), round_trip_s=round(rtt, 3),
             status="UNAVAILABLE", reason="")
    if book is None:
        r["reason"] = err or "request error"
        return r
    try:
        bids = [(float(x[0]), float(x[1])) for x in book["bids"]]
        asks = [(float(x[0]), float(x[1])) for x in book["asks"]]
        r["last_update_id"] = int(book["lastUpdateId"])
    except Exception as e:
        r["reason"] = "bad shape or non-numeric: " + str(e)[:40]
        return r
    if not bids or not asks:
        r["reason"] = "empty side"
        return r
    if any(not (math.isfinite(p) and math.isfinite(q) and p > 0 and q >= 0)
           for p, q in bids + asks):
        r["reason"] = "non-numeric or non-positive value"
        return r
    if (any(bids[i][0] < bids[i + 1][0] for i in range(len(bids) - 1))
            or any(asks[i][0] > asks[i + 1][0] for i in range(len(asks) - 1))):
        r["reason"] = "bids or asks not sorted"
        return r
    bb, ba = bids[0][0], asks[0][0]
    if bb >= ba:
        r["reason"] = "best_bid >= best_ask"
        return r
    mid = (bb + ba) / 2.0
    if mid <= 0:
        r["reason"] = "mid <= 0"
        return r
    r.update(best_bid=bb, best_ask=ba, mid=mid, spread_pct=(ba - bb) / mid * 100.0)
    partial = False
    for b in BANDS:
        tg = TAGS[b]
        got = _band(bids, asks, mid, b)
        if got is None:
            partial = True
            continue
        bi, ai = got
        B, A = sum(x[1] for x in bi), sum(x[1] for x in ai)
        r["bid_n_" + tg], r["ask_n_" + tg] = B, A
        r["imb_" + tg] = (B - A) / (B + A) if B + A > 0 else None
        if b == 0.5:
            for side, lv, tot in (("bid", bi, B), ("ask", ai, A)):
                w = _wall(lv, mid, tot)
                if w:
                    for k, v in zip(("price", "notional", "dist_pct", "share"), w):
                        r["%s_wall_%s" % (side, k)] = v
    r["numbers_json"] = json.dumps({k: r.get(k) for k in NUM})
    if rtt > STALE_S:
        r["status"], r["reason"] = "STALE", "round trip %.1f s" % rtt
    elif partial:
        r["status"], r["reason"] = "PARTIAL", "a band is not covered by 100 levels"
    else:
        r["status"] = "OK"
    return r
def _f(v, n=4):
    return "n/a" if v is None else "%.*f" % (n, v)


def check(coins=("AAVE", "BTC", "SHIB")):
    for coin in coins:
        for m in ("SPOT", "FUT"):
            sent = int(time.time() * 1000)
            book, rtt, err = fetch(m, api_symbol(m, coin))
            r = analyze(book, rtt, m, coin, sent, err)
            print("%-4s %-13s %-11s rtt %.2fs | spread %s | imb0.25 %s | %s"
                  % (m, r["api_symbol"], r["status"], rtt, _f(r.get("spread_pct"), 4),
                     _f(r.get("imb_025")), r["reason"]))
            time.sleep(PAUSE)
    print("check only: nothing written")


def run(db=None, fetcher=None, coins=COINS, pause=PAUSE):
    fetcher = fetcher or fetch
    today = time.strftime("%Y-%m-%d", time.gmtime())
    con = connect(db)
    n = con.execute("select count(*) from shadow_orderbook_v2 where day=?",
                    (today,)).fetchone()[0]
    con.close()
    if n:
        print("refused: %d rows already logged for UTC day %s (one run per day)"
              % (n, today))
        return None
    counts = {}
    for coin in coins:
        for m in ("SPOT", "FUT"):
            sent = int(time.time() * 1000)
            book, rtt, err = fetcher(m, api_symbol(m, coin))
            r = analyze(book, rtt, m, coin, sent, err)
            insert(r, db)
            k = (m, r["status"])
            counts[k] = counts.get(k, 0) + 1
            if pause:
                time.sleep(pause)
    for m in ("SPOT", "FUT"):
        st = {s: c for (mm, s), c in sorted(counts.items()) if mm == m}
        print("orderbook run %s: %s" % (m, st))
    fut = [c for (mm, s), c in counts.items() if mm == "FUT" and s != "UNAVAILABLE"]
    if coins and not fut:
        print("WARNING: every FUT row is UNAVAILABLE. Per the spec: stop and write v3.")
    return counts


def pairs(db=None):
    """FUT snapshot -> earliest shadow_counterfactual row of the same coin, with
    snapshot_utc <= row created_utc and at most 60 min earlier."""
    con = connect(db)
    ob = con.execute("select id,symbol,created_ms,status,imb_025 from "
                     "shadow_orderbook_v2 where market='FUT'").fetchall()
    con.close()
    try:
        c2 = sqlite3.connect("file:%s?mode=ro" % (db or DB), uri=True)
        cur = c2.execute("select * from shadow_counterfactual")
        names = [d[0] for d in cur.description]
        cf = [dict(zip(names, x)) for x in cur.fetchall()]
        c2.close()
    except Exception:
        return [], "no shadow_counterfactual table"
    need = {"symbol", "created_ms", "move_pct"}
    if not need <= set(names):
        return [], "shadow_counterfactual lacks columns %s" % sorted(need - set(names))
    out, used = [], set()
    for oid, sym, cms, st, imb in sorted(ob, key=lambda x: x[2]):
        best = None
        for row in cf:
            rs = str(row["symbol"]).upper().replace("1000", "", 1)
            if rs != sym.replace("1000", "", 1) or row["id"] in used:
                continue
            d = (row["created_ms"] or 0) - cms
            if 0 <= d <= PAIR_MS and (best is None or row["created_ms"] < best["created_ms"]):
                best = row
        if best is not None:
            used.add(best["id"])
            out.append((oid, sym, st, imb, best["move_pct"]))
    return out, ""
def grade_units(db=None):
    prs, why = pairs(db)
    if why:
        return [], {}, 0, why
    units, ex = [], {}
    for oid, sym, st, imb, mv in prs:
        try:
            mv = float(mv)
        except Exception:
            mv = None
        if st not in ("OK", "PARTIAL"):
            k = str(st)
        elif imb is None or imb == 0:
            k = "imbalance n/a or 0"
        elif mv is None or mv == 0:
            k = "move n/a or 0"
        else:
            units.append((1 if (imb > 0) == (mv > 0) else 0, 1 if mv > 0 else 0))
            continue
        ex[k] = ex.get(k, 0) + 1
    return units, ex, len(prs), ""


def stats(units):
    n = len(units)
    h = sum(u[0] for u in units) / float(n)
    up = sum(u[1] for u in units) / float(n)
    d = [u[0] - u[1] for u in units]
    m = sum(d) / float(n)
    var = sum((x - m) ** 2 for x in d) / (n - 1) if n > 1 else 0.0
    return n, h, up, h - up, math.sqrt(var / n), math.sqrt(up * (1 - up) / n)


def report(db=None):
    con = connect(db)
    rows = con.execute("select market,status,count(*) from shadow_orderbook_v2 "
                       "group by 1,2 order by 1,2").fetchall()
    days = con.execute("select count(distinct day) from shadow_orderbook_v2").fetchone()[0]
    con.close()
    print("orderbook report: %d snapshot days" % days)
    for m, s, c in rows:
        print("  %-4s %-11s %d" % (m, s, c))
    units, ex, npair, why = grade_units(db)
    if why:
        print("pairing: " + why)
        return
    print("paired FUT rows %d | graded %d | excluded %s"
          % (npair, len(units), ex or "none"))
    if len(units) < MIN_PAIRED:
        print("PRIMARY: refused below %d graded paired rows; no hit rates shown"
              % MIN_PAIRED)
        return
    n, h, up, d, se, sdb = stats(units)
    print("PRIMARY (FUT 0.25%% imbalance sign): n=%d | hit %.1f%% | always-up %.1f%% | "
          "diff %+.1f pts | paired se %.1f pts | binomial sd of the hit rate %.1f pts"
          % (n, 100 * h, 100 * up, 100 * d, 100 * se, 100 * sdb))
    print("No pass bar, no causal claim. The FUT-minus-SPOT difference is not computed in v2 code.")
def selftest():
    import tempfile, io, contextlib
    T = 1700000000000

    def bk(n, qb, qa):
        return {"lastUpdateId": 42,
                "bids": [["%.3f" % (99.995 - 0.01 * i), str(qb)] for i in range(n)],
                "asks": [["%.3f" % (100.005 + 0.01 * i), str(qa)] for i in range(n)]}
    def bad(book, why):
        r = analyze(book, 0.1, "FUT", "BTC", T)
        assert r["status"] == "UNAVAILABLE" and r["reason"].startswith(why), r
    def tmp():
        return os.path.join(tempfile.mkdtemp(), "t.db")
    def snap(db, sym, st, imb):
        insert(dict(created_ms=T, market="FUT", symbol=sym, status=st, imb_025=imb), db)
    def mkcf(db, rows):
        con = sqlite3.connect(db)
        con.execute("create table shadow_counterfactual(id integer primary key, "
                    "symbol text, created_ms integer, move_pct real)")
        con.executemany("insert into shadow_counterfactual values(?,?,?,?)", rows)
        con.commit()
        con.close()
    def out(db):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            report(db)
        return buf.getvalue()
    assert api_symbol("FUT", "SHIB") == "1000SHIBUSDT" and api_symbol("SPOT", "SHIB") == "SHIBUSDT"
    assert api_symbol("FUT", "BTC") == "BTCUSDT"
    r = analyze(bk(60, 3, 1), 0.2, "FUT", "SHIB", T)
    assert r["status"] == "OK" and r["api_symbol"] == "1000SHIBUSDT", r
    assert r["created_utc"] == "2023-11-14T22:13:20Z" and r["day"] == "2023-11-14", r
    assert abs(r["spread_pct"] - 0.01) < 1e-6 and abs(r["imb_025"] - 0.49906) < 1e-4, r
    assert abs(r["bid_wall_price"] - 99.995) < 1e-9 and 0 < r["bid_wall_share"] < 1, r
    assert json.loads(r["numbers_json"])["imb_025"] == r["imb_025"]
    p = analyze(bk(20, 3, 1), 0.2, "SPOT", "BTC", T)
    assert p["status"] == "PARTIAL" and p["imb_01"] is not None and p.get("imb_025") is None, p
    assert analyze(bk(60, 3, 1), 6.0, "FUT", "BTC", T)["status"] == "STALE"
    bad(None, "request")
    bad({"lastUpdateId": 1, "bids": [], "asks": [["101", "1"]]}, "empty side")
    bad({"lastUpdateId": 1, "bids": [["x", "1"]], "asks": [["101", "1"]]}, "bad shape")
    bad({"lastUpdateId": 1, "bids": [["99", "1"], ["100", "1"]], "asks": [["101", "1"]]}, "bids or asks")
    bad({"lastUpdateId": 1, "bids": [["100.1", "1"]], "asks": [["100.0", "1"]]}, "best_bid")
    db = tmp()
    for s, st, i in (("AAA", "OK", 0.3), ("BBB", "OK", -0.2), ("CCC", "OK", 0.1), ("DDD", "STALE", 0.2),
                     ("EEE", "OK", 0.0), ("FFF", "OK", 0.2), ("GGG", "OK", 0.2)):
        snap(db, s + "USDT", st, i)
    mkcf(db, [(1, "AAAUSDT", T + 600000, 2.0), (2, "BBBUSDT", T + 600000, 1.5),
              (3, "CCCUSDT", T - 1000, 1.0), (4, "DDDUSDT", T + 600000, 1.0),
              (5, "EEEUSDT", T + 600000, 1.0), (6, "FFFUSDT", T + 600000, 0.0),
              (7, "GGGUSDT", T + 2 * PAIR_MS, 1.0)])
    u, ex, npair, why = grade_units(db)
    assert not why and npair == 5 and sorted(u) == [(0, 1), (1, 1)], (u, ex, npair, why)
    assert ex == {"STALE": 1, "imbalance n/a or 0": 1, "move n/a or 0": 1}, ex
    assert pairs(tmp()) == ([], "no shadow_counterfactual table")
    t = out(db)
    assert "refused below 30" in t and "PRIMARY (FUT" not in t, t
    db2 = tmp()
    for k in range(30):
        snap(db2, "C%02dUSDT" % k, "OK", 0.2 if k < 20 else -0.2)
    mkcf(db2, [(k + 1, "C%02dUSDT" % k, T + 600000, 1.0) for k in range(30)])
    t = out(db2)
    assert "PRIMARY (FUT" in t and "hit 66.7%" in t and "always-up 100.0%" in t, t
    units = [(1, 1)] * 20 + [(0, 1)] * 5 + [(1, 0)] * 3 + [(0, 0)] * 2
    n, h, up, d, se, sdb = stats(units)
    assert n == 30 and abs(h - 23 / 30.0) < 1e-9 and abs(up - 25 / 30.0) < 1e-9 and abs(d + 2 / 30.0) < 1e-9 and se > 0
    db3 = tmp()
    ft = lambda m, s: (bk(60, 3, 1), 0.2, "")
    c = run(db3, ft, coins=("AAA", "BBB"), pause=0)
    assert c == {("SPOT", "OK"): 2, ("FUT", "OK"): 2}, c
    assert run(db3, ft, coins=("AAA",), pause=0) is None
    assert connect(db3).execute("select count(*) from shadow_orderbook_v2").fetchone()[0] == 4
    c = run(tmp(), lambda m, s: (None, 0.1, "x"), coins=("AAA",), pause=0)
    assert c == {("SPOT", "UNAVAILABLE"): 1, ("FUT", "UNAVAILABLE"): 1}, c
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
        print("usage: orderbook_log.py selftest | check | run | report")
