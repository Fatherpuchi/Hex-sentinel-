#!/usr/bin/env python3
"""signal_live_v1: daily paper record for the 4 signal_v4 survivors.
Usage: run | selftest. No AI, no orders. See signal_live_v1.md"""
import contextlib, io, os, sqlite3, sys, tempfile, time
import signal_v3 as s3
import signal_v4 as s4
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shadow.db")
DAY = 86400000
WANT = [("fbrk20", -1, "btcdown"), ("rev3_0.05", -1, "btcdown"), ("rev3_0.05", 1, "lovol"), ("fvol3", -1, "fpos"),
        ("rev7_0.1", -1, "btcdown"), ("ffol3_0.05", -1, "up+btcdown"), ("ffol7_0.05", -1, "up+btcdown")]
class Solo(dict):
    def values(self):
        return [self["coin"]]
def fetch(sym, day):
    end = (day + 1) * DAY - 1
    for name in (sym, "1000" + sym):
        k = s3.get("/fapi/v1/klines", {"symbol": name, "interval": "1d", "limit": 200, "endTime": end})
        if k:
            start, fund = (day - 110) * DAY, {}
            while True:
                time.sleep(0.7)
                got = s3.get("/fapi/v1/fundingRate", {"symbol": name, "startTime": start, "endTime": end, "limit": 1000})
                for x in got or []:
                    fund.setdefault(int(x["fundingTime"]) // DAY, []).append(float(x["fundingRate"]))
                if not got or len(got) < 1000:
                    break
                start = int(got[-1]["fundingTime"]) + 1
            return {"c": {int(x[0]) // DAY: float(x[4]) for x in k}, "v": {int(x[0]) // DAY: float(x[7]) for x in k},
                    "f": {d: sum(v) / len(v) for d, v in fund.items()}}
def calls_for(data, day):
    """same code path as the test: signal_v4.rows on one coin at a time"""
    out = []
    for sym, coin in data.items():
        if day not in coin["c"]:
            continue
        probe = dict(coin, c={**coin["c"], day + 1: coin["c"][day]})
        for d, _, keys, on, _x in s4.rows(Solo(BTCUSDT=data["BTCUSDT"], coin=probe)):
            if d == day:
                out += [(sym, r, s, f) for r, s, f in WANT if (r, s) in keys and all(p in on for p in f.split("+"))]
    return out
def run(path=DB, now=None, get=fetch):
    now = now or time.time()
    day = int(now // 86400) - 1
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE IF NOT EXISTS signal_live(day INTEGER, sym TEXT, rule TEXT, side INTEGER, filt TEXT, "
              "entry REAL, created_ms INTEGER, net REAL, hit INTEGER, PRIMARY KEY(day, sym, rule, side, filt))")
    c.execute("CREATE TABLE IF NOT EXISTS signal_live_days(day INTEGER PRIMARY KEY, up REAL, down REAL)")
    coins = [r[0] for r in c.execute("SELECT DISTINCT symbol FROM shadow_oi_v1 ORDER BY 1")]
    data = {sym: d for sym in coins for d in [get(sym, day)] if d}
    for rowid, d, sym, side, entry in c.execute("SELECT rowid,day,sym,side,entry FROM signal_live "
                                                "WHERE net IS NULL AND day<?", (day,)).fetchall():
        after = data.get(sym, {}).get("c", {}).get(d + 1)
        if after:
            ret = side * (after / entry - 1)
            c.execute("UPDATE signal_live SET net=?, hit=? WHERE rowid=?", (ret - 0.0014, ret > 0, rowid))
    for (d,) in c.execute("SELECT day FROM signal_live_days WHERE up IS NULL AND day<?", (day,)).fetchall():
        moves = [x["c"][d + 1] - x["c"][d] for x in data.values() if d in x["c"] and d + 1 in x["c"]]
        if moves:
            c.execute("UPDATE signal_live_days SET up=?, down=? WHERE day=?",
                      (sum(m > 0 for m in moves) / len(moves), sum(m < 0 for m in moves) / len(moves), d))
    when = time.strftime("%Y-%m-%d", time.gmtime(day * 86400))
    if "BTCUSDT" not in data:
        print("BTC data missing, nothing logged")
    elif not c.execute("SELECT 1 FROM signal_live_days WHERE day=?", (day,)).fetchone():
        for sym, rule, side, filt in calls_for(data, day):
            c.execute("INSERT INTO signal_live VALUES(?,?,?,?,?,?,?,NULL,NULL)",
                      (day, sym, rule, side, filt, data[sym]["c"][day], int(now * 1000)))
        c.execute("INSERT INTO signal_live_days VALUES(?,NULL,NULL)", (day,))
    c.commit()
    print("Paper calls from the %s close, for the next day (%d coins):" % (when, len(data)))
    today = c.execute("SELECT side,sym,rule,filt FROM signal_live WHERE day=? ORDER BY side,sym", (day,)).fetchall()
    for side, sym, rule, filt in today:
        print("  %-4s %-6s %s [%s]" % ("BUY" if side > 0 else "SELL", sym.replace("USDT", ""), rule, filt))
    if not today:
        print("  none today")
    for rule, side, filt in WANT:
        got = c.execute("SELECT AVG(hit), AVG(net) FROM signal_live WHERE rule=? AND side=? AND filt=? "
                        "AND net IS NOT NULL GROUP BY day", (rule, side, filt)).fetchall()
        mkt = c.execute("SELECT AVG(%s) FROM signal_live_days" % ("up" if side > 0 else "down")).fetchone()[0]
        line = "no graded calls yet" if not got else "%d call days, %.0f%% right vs market %.0f%%, net %+.2f%%" % (
            len(got), 100 * sum(g[0] for g in got) / len(got), 100 * (mkt or 0), 100 * sum(g[1] for g in got) / len(got))
        print("%s %s [%s]: %s" % ("BUY" if side > 0 else "SELL", rule, filt, line))
    print("PAPER ONLY. Unproven live.")
# --- end part 1 ---
def selftest():
    def coin(closes, vol=1.0):
        return {"c": dict(enumerate(closes)), "v": {d: 1.0 for d in range(len(closes) - 1)} | {len(closes) - 1: vol},
                "f": {d: 0.001 for d in range(len(closes))}}
    flat = [100 + (d % 5) for d in range(200)]
    data = {"BTCUSDT": coin([1000 - d for d in range(201)]), "UPUSDT": coin(flat + [130]), "DNUSDT": coin(flat + [70], 0.5)}
    got, bad = calls_for(data, 200), []
    def ok(name, cond):
        cond or bad.append(name)
    ok("breakout_sell", ("UPUSDT", "fbrk20", -1, "btcdown") in got and ("UPUSDT", "rev3_0.05", -1, "btcdown") in got)
    ok("pair_filter", ("UPUSDT", "ffol3_0.05", -1, "up+btcdown") in got)
    ok("drop_buy", ("DNUSDT", "rev3_0.05", 1, "lovol") in got)
    with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out:
        p = os.path.join(d, "t.db")
        c = sqlite3.connect(p)
        c.execute("CREATE TABLE shadow_oi_v1(symbol)")
        c.executemany("INSERT INTO shadow_oi_v1 VALUES(?)", [(k,) for k in data])
        c.commit()
        def get(sym, day):
            x, extra = data[sym], day == 201
            return dict(x, c=x["c"] | ({201: x["c"][200] * 0.9} if extra else {}), v=x["v"] | ({201: 1.0} if extra else {}))
        run(p, 201.5 * 86400, get)
        run(p, 201.6 * 86400, get)
        ok("once", c.execute("SELECT COUNT(*) FROM signal_live").fetchone()[0] == len(got))
        run(p, 202.5 * 86400, get)
        row = c.execute("SELECT hit, ROUND(net,4) FROM signal_live WHERE sym='UPUSDT' AND rule='fbrk20' AND day=200").fetchone()
        ok("graded", row == (1, 0.0986) and "call days" in out.getvalue())
        c.close()
    print("signal_live selftest: %s" % ("FAIL " + " ".join(bad) if bad else "all passed"))
    return 1 if bad else 0
if __name__ == "__main__":
    if sys.argv[1:] == ["selftest"]:
        sys.exit(selftest())
    run() if sys.argv[1:] == ["run"] else print("usage: signal_live.py run | selftest")
# --- end part 2 ---
