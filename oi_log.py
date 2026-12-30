#!/usr/bin/env python3
"""oi_log.py - oi_v1 (spec frozen at errata 98). SHADOW LOG ONLY.
Nothing reads these numbers: not the guard, decisions, plans or the AIs. No AI
call, no key (public Binance and alternative.me endpoints). Writes only the
tables shadow_oi_v1 and shadow_oi_fng in shadow.db. Usage: selftest | check |
run | report
Implementation details not in the spec: run first grades due rows (safe to
repeat), then takes the snapshot unless rows exist for the UTC day; if the
premiumIndex request fails the run stops BEFORE writing, so an outage does not
use up the day; one snapshot time (the premiumIndex request) is used for all
coins; only status OK rows are graded; the two-sided bootstrap re-centres the
daily mean; descriptive items of spec section 9 other than counts are not
coded in v1."""
import os, sys, json, time, sqlite3, math, random, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "shadow.db")
COINS = ("AAVE ADA ALGO APT ARB ATOM AVAX BCH BNB BTC CRV DOGE DOT ENJ ETC ETH "
         "FET FIL GRT HBAR ICP INJ LINK LTC MANA NEAR OP RUNE SAND SEI SHIB SOL "
         "STX SUI TIA TRX UNI WLD XLM XRP").split()
BASE = "https://fapi.binance.com"
FNG_URL = "https://api.alternative.me/fng/?limit=1"
TIMEOUT, PAUSE, STALE_MIN, H24 = 15, 0.25, 90, 24 * 3600000
MIN_COINS, MIN_DAYS, RUN_LIMIT = 20, 20, 80
COLS = [("created_utc", "text"), ("created_ms", "integer"), ("day", "text"),
        ("symbol", "text"), ("api_symbol", "text"), ("status", "text"),
        ("reason", "text"), ("mark_price", "real"), ("funding_rate", "real"),
        ("open_interest", "real"), ("oi_usd", "real"), ("ls_ratio", "real"),
        ("long_pct", "real"), ("ratio_ts", "integer"), ("ratio_age_min", "real"),
        ("round_trip_s", "real"), ("ret_24h", "real"), ("exit_px", "real"),
        ("grade", "text"), ("graded_utc", "text")]


def connect(db=None):
    con = sqlite3.connect(db or DB, timeout=5)
    con.execute("create table if not exists shadow_oi_v1(id integer primary key "
                "autoincrement, " + ", ".join(n + " " + t for n, t in COLS) + ")")
    con.execute("create table if not exists shadow_oi_fng(day text primary key, "
                "value real, label text, created_utc text)")
    return con


def insert(r, db=None):
    con = connect(db)
    names = [c for c, _ in COLS if c in r]
    con.execute("insert into shadow_oi_v1(%s) values(%s)"
                % (",".join(names), ",".join("?" for _ in names)), [r[c] for c in names])
    con.commit()
    con.close()


def api_symbol(coin):
    return "1000SHIBUSDT" if coin == "SHIB" else coin + "USDT"


def get(url):
    t0 = time.time()
    try:
        d = json.load(urllib.request.urlopen(url, timeout=TIMEOUT))
        return d, time.time() - t0, ""
    except Exception as e:
        return None, time.time() - t0, str(e)[:60]


def fnum(x):
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except Exception:
        return None
def parse_premium(d):
    out = {}
    if not isinstance(d, list):
        return out
    for x in d:
        try:
            out[str(x["symbol"])] = (fnum(x.get("markPrice")), fnum(x.get("lastFundingRate")))
        except Exception:
            continue
    return out


def parse_fng(d):
    try:
        x = d["data"][0]
        return fnum(x["value"]), str(x.get("value_classification", ""))
    except Exception:
        return None, ""


def analyze(coin, sent_ms, mark, fund, oi_book, ls_book, rtt, err=""):
    t = time.gmtime(sent_ms / 1000.0)
    r = dict(created_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", t), created_ms=sent_ms,
             day=time.strftime("%Y-%m-%d", t), symbol=coin + "USDT",
             api_symbol=api_symbol(coin), status="UNAVAILABLE", reason="",
             round_trip_s=round(rtt, 3))
    if mark is not None:
        r["mark_price"] = mark
    if fund is not None:
        r["funding_rate"] = fund
    if err:
        r["reason"] = err
        return r
    if mark is None or mark <= 0:
        r["reason"] = "missing mark_price"
        return r
    oi = fnum(oi_book.get("openInterest")) if isinstance(oi_book, dict) else None
    if oi is None or oi <= 0:
        r["reason"] = "open interest missing or non-positive"
        return r
    try:
        row = ls_book[0]
        ratio, la, ts = fnum(row["longShortRatio"]), fnum(row["longAccount"]), int(row["timestamp"])
    except Exception:
        r["reason"] = "bad ratio shape"
        return r
    if ratio is None or ratio <= 0 or la is None or not (0 < la < 1):
        r["reason"] = "ratio non-numeric or out of range"
        return r
    age = (sent_ms - ts) / 60000.0
    r.update(open_interest=oi, oi_usd=oi * mark, ls_ratio=ratio, long_pct=la * 100.0,
             ratio_ts=ts, ratio_age_min=round(age, 1))
    if age > STALE_MIN:
        r["status"], r["reason"] = "STALE", "ratio age %.0f min" % age
    else:
        r["status"] = "OK"
    return r


def coin_fetch(coin):
    a = api_symbol(coin)
    oi, r1, e1 = get(BASE + "/fapi/v1/openInterest?symbol=" + a)
    ls, r2, e2 = get(BASE + "/futures/data/globalLongShortAccountRatio"
                     "?symbol=%s&period=1h&limit=1" % a)
    return oi, ls, r1 + r2, e1 or e2


def fmt(v, n=4):
    return "n/a" if v is None else "%.*f" % (n, v)
def check(coins=("AAVE", "BTC", "SHIB")):
    d, rtt, err = get(BASE + "/fapi/v1/premiumIndex")
    pm = parse_premium(d)
    print("premiumIndex: %d symbols | rtt %.2fs | %s" % (len(pm), rtt, err or "ok"))
    for coin in coins:
        sent = int(time.time() * 1000)
        mark, fund = pm.get(api_symbol(coin), (None, None))
        oi, ls, rt, e = coin_fetch(coin)
        r = analyze(coin, sent, mark, fund, oi, ls, rt, e)
        print("%-13s %-11s rtt %.2fs | mark %s | oi_usd %s | long_pct %s | age %s min | %s"
              % (r["api_symbol"], r["status"], rt, fmt(r.get("mark_price")),
                 fmt(r.get("oi_usd"), 0), fmt(r.get("long_pct"), 2),
                 fmt(r.get("ratio_age_min"), 0), r["reason"]))
        time.sleep(PAUSE)
    f, rt, e = get(FNG_URL)
    v, lab = parse_fng(f)
    print("fear and greed: %s %s | %s" % (fmt(v, 0), lab, e or "ok"))
    print("check only: nothing written")


def run(db=None, prem_fn=None, coin_fn=None, fng_fn=None, coins=COINS,
        pause=PAUSE, grade_fn=None):
    prem_fn = prem_fn or (lambda: get(BASE + "/fapi/v1/premiumIndex"))
    coin_fn = coin_fn or coin_fetch
    fng_fn = fng_fn or (lambda: get(FNG_URL))
    (grade_fn or grade)(db)
    today = time.strftime("%Y-%m-%d", time.gmtime())
    con = connect(db)
    n = con.execute("select count(*) from shadow_oi_v1 where day=?", (today,)).fetchone()[0]
    con.close()
    if n:
        print("refused: %d rows already logged for UTC day %s (one run per day)" % (n, today))
        return None
    sent = int(time.time() * 1000)
    d, rtt, err = prem_fn()
    pm = parse_premium(d)
    if not pm:
        print("premiumIndex failed (%s): nothing written, run again later" % (err or "empty"))
        return None
    counts = {}
    for coin in coins:
        mark, fund = pm.get(api_symbol(coin), (None, None))
        oi, ls, rt, e = coin_fn(coin)
        r = analyze(coin, sent, mark, fund, oi, ls, rt, e)
        insert(r, db)
        counts[r["status"]] = counts.get(r["status"], 0) + 1
        if pause:
            time.sleep(pause)
    f, _, _ = fng_fn()
    v, lab = parse_fng(f)
    if v is not None:
        con = connect(db)
        con.execute("insert or ignore into shadow_oi_fng(day,value,label,created_utc) "
                    "values(?,?,?,?)", (today, v, lab, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
        con.commit()
        con.close()
    print("oi run %s: %s | fear and greed %s" % (today, dict(sorted(counts.items())), fmt(v, 0)))
    if coins and not counts.get("OK") and not counts.get("STALE"):
        print("WARNING: every row is UNAVAILABLE. Per the spec: stop and write oi_v2.")
    return counts
def klines(api_sym, tgt):
    url = ("%s/fapi/v1/klines?symbol=%s&interval=1h&startTime=%d&limit=3"
           % (BASE, api_sym, tgt - 7200000))
    d = json.load(urllib.request.urlopen(url, timeout=TIMEOUT))
    return [(int(k[6]), float(k[4])) for k in d]


def grade(db=None, fetch=None, now=None, limit=RUN_LIMIT, pause=0.15):
    fetch = fetch or klines
    now = now or int(time.time() * 1000)
    con = connect(db)
    rows = con.execute("select id,api_symbol,created_ms,mark_price from shadow_oi_v1 "
                       "where status='OK' and grade is null and created_ms<=? "
                       "order by id limit ?", (now - H24, limit)).fetchall()
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now / 1000.0))
    ok = un = pend = 0
    for i, sym, cms, px in rows:
        tgt, ret, cl, bad = cms + H24, None, None, False
        final = now >= cms + 30 * 3600000
        try:
            ks = fetch(sym, tgt)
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
            con.execute("update shadow_oi_v1 set grade='UNAVAILABLE', graded_utc=? "
                        "where id=?", (stamp, i))
            un += 1
        elif ret is not None:
            con.execute("update shadow_oi_v1 set exit_px=?, ret_24h=?, grade='OK', "
                        "graded_utc=? where id=?", (cl, ret, stamp, i))
            ok += 1
        else:
            pend += 1
    con.commit()
    nd = con.execute("select count(*) from shadow_oi_v1 where status='OK' and "
                     "grade is null and created_ms>?", (now - H24,)).fetchone()[0]
    con.close()
    print("oi grade: OK %d, UNAVAILABLE %d, pending %d, not due yet %d (limit %d per run)"
          % (ok, un, pend, nd, limit))
    return ok, un, pend
def ranks(v):
    idx = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(idx):
        j = i
        while j + 1 < len(idx) and v[idx[j + 1]] == v[idx[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1
        for k in range(i, j + 1):
            r[idx[k]] = avg
        i = j + 1
    return r


def spearman(x, y):
    if len(x) != len(y) or len(x) < 3:
        return None
    a, b = ranks(x), ranks(y)
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    sa = sum((u - ma) ** 2 for u in a)
    sb = sum((u - mb) ** 2 for u in b)
    if sa == 0 or sb == 0:
        return None
    return sum((u - ma) * (w - mb) for u, w in zip(a, b)) / math.sqrt(sa * sb)


def daily_corrs(rows):
    by = {}
    for r in rows:
        if (r.get("grade") == "OK" and r.get("long_pct") is not None
                and r.get("ret_24h") is not None):
            by.setdefault(r["day"], []).append((r["long_pct"], r["ret_24h"]))
    out = {}
    for d, v in sorted(by.items()):
        if len(v) >= MIN_COINS:
            c = spearman([a for a, _ in v], [b for _, b in v])
            if c is not None:
                out[d] = c
    return out


def boot2(vals, draws=10000, seed=1):
    n = len(vals)
    obs = sum(vals) / float(n)
    cen = [v - obs for v in vals]
    rnd, ge = random.Random(seed), 0
    for _ in range(draws):
        s = sum(rnd.choice(cen) for _ in range(n)) / float(n)
        if abs(s) >= abs(obs):
            ge += 1
    return obs, (ge + 1) / float(draws + 1)


def report(db=None):
    con = connect(db)
    cur = con.execute("select day,status,grade,long_pct,ret_24h from shadow_oi_v1")
    rows = [dict(zip(("day", "status", "grade", "long_pct", "ret_24h"), x))
            for x in cur.fetchall()]
    fng = con.execute("select count(*) from shadow_oi_fng").fetchone()[0]
    con.close()
    st = {}
    for r in rows:
        k = (str(r["status"]), str(r["grade"] or "-"))
        st[k] = st.get(k, 0) + 1
    print("oi report: %d rows over %d snapshot days | fear and greed days %d"
          % (len(rows), len({r["day"] for r in rows}), fng))
    for (s, g), c in sorted(st.items()):
        print("  %-11s grade %-12s %d" % (s, g, c))
    dc = daily_corrs(rows)
    print("days with >= %d OK graded coins: %d" % (MIN_COINS, len(dc)))
    if len(dc) < MIN_DAYS:
        print("PRIMARY: not readable yet (needs %d such days); no correlation shown" % MIN_DAYS)
        return
    obs, p = boot2(list(dc.values()))
    print("PRIMARY: mean daily Spearman(long_pct, ret_24h) %+.3f over %d days | "
          "two-sided bootstrap p %.4f" % (obs, len(dc), p))
    print("No pass bar, no causal claim. A pass only justifies a longer forward test spec.")
def selftest():
    import tempfile, io, contextlib
    T = 1700000000000

    def tmp():
        return os.path.join(tempfile.mkdtemp(), "t.db")

    def out(fn, *a, **k):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            res = fn(*a, **k)
        return res, buf.getvalue()

    def ls(age_min=30, la="0.6"):
        return [{"longShortRatio": "1.5", "longAccount": la, "shortAccount": "0.4",
                 "timestamp": T - age_min * 60000}]

    def an(mark=100.0, oi="500", lsb=None, err=""):
        return analyze("AAA", T, mark, 0.0001, {"openInterest": oi},
                       ls() if lsb is None else lsb, 0.2, err)
    assert api_symbol("SHIB") == "1000SHIBUSDT" and api_symbol("BTC") == "BTCUSDT"
    assert parse_premium([{"symbol": "X", "markPrice": "2", "lastFundingRate": "0.1"}]) == {"X": (2.0, 0.1)}
    assert parse_premium("bad") == {} and parse_fng({}) == (None, "")
    assert parse_fng({"data": [{"value": "40", "value_classification": "Fear"}]}) == (40.0, "Fear")
    r = an()
    assert r["status"] == "OK" and abs(r["oi_usd"] - 50000) < 1e-6, r
    assert abs(r["long_pct"] - 60.0) < 1e-9 and abs(r["ratio_age_min"] - 30.0) < 1e-9, r
    assert an(lsb=ls(100))["status"] == "STALE"
    for kw, why in ((dict(mark=None), "missing mark"), (dict(oi="0"), "open interest"),
                    (dict(lsb=[]), "bad ratio shape"), (dict(lsb=ls(la="1.2")), "ratio non-numeric"),
                    (dict(err="timeout"), "timeout")):
        x = an(**kw)
        assert x["status"] == "UNAVAILABLE" and x["reason"].startswith(why), (kw, x)
    now_ms = lambda: int(time.time() * 1000)
    lsl = lambda c: ({"openInterest": "10"}, [{"longShortRatio": "1", "longAccount": "0.5",
                     "shortAccount": "0.5", "timestamp": now_ms() - 600000}], 0.2, "")
    prem = lambda: ([{"symbol": "AAAUSDT", "markPrice": "100", "lastFundingRate": "0.0001"},
                     {"symbol": "BBBUSDT", "markPrice": "50", "lastFundingRate": "0"}], 0.1, "")
    fng = lambda: ({"data": [{"value": "40", "value_classification": "Fear"}]}, 0.1, "")
    nog = lambda d: None
    db = tmp()
    c, _ = out(run, db, prem, lsl, fng, ("AAA", "BBB"), 0, nog)
    assert c == {"OK": 2}, c
    c2, t2 = out(run, db, prem, lsl, fng, ("AAA", "BBB"), 0, nog)
    assert c2 is None and "refused" in t2
    k = connect(db)
    assert k.execute("select count(*) from shadow_oi_v1").fetchone()[0] == 2
    assert k.execute("select count(*) from shadow_oi_fng").fetchone()[0] == 1
    c3, t3 = out(run, tmp(), lambda: (None, 0.1, "x"), lsl, fng, ("AAA",), 0, nog)
    assert c3 is None and "nothing written" in t3
    c4, t4 = out(run, tmp(), prem, lambda c: (None, None, 0.1, "x"), fng, ("AAA", "BBB"), 0, nog)
    assert c4 == {"UNAVAILABLE": 2} and "WARNING" in t4, (c4, t4)
    base = dict(day="2023-11-14", status="OK", mark_price=100.0, created_ms=T)
    gdb = tmp()
    for sym, kw in (("AAA", {}), ("BBB", {}), ("CCC", dict(status="STALE")),
                    ("DDD", {}), ("EEE", dict(created_ms=T + 2 * 3600000))):
        insert(dict(base, symbol=sym + "USDT", api_symbol=sym + "USDT", **kw), gdb)

    def fk(s, t):
        if s == "AAAUSDT":
            return [(t, 110.0)]
        if s == "BBBUSDT":
            return [(t, 200.0)]
        if s == "DDDUSDT":
            return [(t + 5 * 3600000, 100.0)]
        raise RuntimeError("x")
    g1, _ = out(grade, gdb, fk, T + 25 * 3600000, 80, 0)
    assert g1 == (1, 1, 1), g1
    q = dict(connect(gdb).execute("select symbol, grade from shadow_oi_v1").fetchall())
    assert q == {"AAAUSDT": "OK", "BBBUSDT": "UNAVAILABLE", "CCCUSDT": None,
                 "DDDUSDT": None, "EEEUSDT": None}, q
    a = connect(gdb).execute("select ret_24h from shadow_oi_v1 where symbol='AAAUSDT'").fetchone()[0]
    assert abs(a - 10.0) < 1e-6, a
    g2, _ = out(grade, gdb, fk, T + 31 * 3600000, 80, 0)
    assert g2 == (0, 1, 1), g2
    assert ranks([10, 20, 20, 30]) == [1.0, 2.5, 2.5, 4.0]
    assert abs(spearman([1, 2, 3, 4], [10, 20, 30, 40]) - 1.0) < 1e-9
    assert abs(spearman([1, 2, 3, 4], [4, 3, 2, 1]) + 1.0) < 1e-9
    assert abs(spearman([1, 2, 3, 4, 5], [1, 3, 2, 5, 4]) - 0.8) < 1e-9
    assert spearman([1, 1, 1], [1, 2, 3]) is None and spearman([1, 2], [1, 2]) is None
    o, p = boot2([0.1, -0.1] * 10)
    assert abs(o) < 1e-9 and p > 0.5, (o, p)
    short = [dict(day="d", grade="OK", long_pct=float(i), ret_24h=i * 0.1) for i in range(10)]
    assert daily_corrs(short) == {}

    def fill(dbp, d0, d1, nc):
        k = connect(dbp)
        k.executemany("insert into shadow_oi_v1(day,created_ms,symbol,status,grade,long_pct,"
                      "ret_24h) values(?,?,?,?,?,?,?)",
                      [("2026-12-%02d" % (d + 1), T, "C%02dUSDT" % i, "OK", "OK", float(i), i * 0.1)
                       for d in range(d0, d1) for i in range(nc)])
        k.commit()
        k.close()
    d6 = tmp()
    fill(d6, 0, 19, 22)
    _, t6 = out(report, d6)
    assert "days with >= 20 OK graded coins: 19" in t6 and "not readable yet" in t6, t6
    assert "PRIMARY: mean" not in t6, t6
    fill(d6, 19, 20, 22)
    _, t7 = out(report, d6)
    assert "PRIMARY: mean daily Spearman" in t7 and "+1.000 over 20 days" in t7, t7
    _, t8 = out(report, tmp())
    assert "0 rows" in t8 and "not readable yet" in t8, t8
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
        print("usage: oi_log.py selftest | check | run | report")
