#!/usr/bin/env python3
"""ctx_line_v1: display only. Usage: selftest | say COIN | check
Read-only SELECTs on shadow.db. No network, no AI, no writes."""
import os, sqlite3, sys, tempfile, time
from pathlib import Path

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shadow.db")
Q_OI = ("SELECT oi_usd, long_pct, funding_rate, created_ms FROM shadow_oi_v1 "
        "WHERE symbol=? AND status IN ('OK','STALE') ORDER BY created_ms DESC LIMIT 1")
Q_BK = ("SELECT imb_025, created_ms FROM shadow_orderbook_v2 WHERE symbol=? "
        "AND market='FUT' AND status IN ('OK','PARTIAL') ORDER BY created_ms DESC LIMIT 1")

def open_ro(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=2)

def money(v):
    if v is None:
        return "n/a"
    m = v / 1e6
    return "%.2fB" % (m / 1000) if round(m, 1) >= 1000 else "%.1fM" % m

def num(fmt, v, k=1):
    return "n/a" if v is None else fmt % (v * k)

def age(ms, now_ms):
    if ms is None:
        return "n/a"
    mins = max(0, int(now_ms - ms) // 60000)
    return "%dm" % mins if mins < 120 else "%dh" % (mins // 60)

def newest(con, sql, sym):
    try:
        return con.execute(sql, (sym,)).fetchone()
    except sqlite3.OperationalError as e:
        if "no such table" in str(e):
            return None
        raise

def line(coin, path=DB, now_ms=None):
    try:
        coin = str(coin).strip().upper()
        if coin.endswith("USDT") and len(coin) > 4:
            coin = coin[:-4]
        if not coin or not coin.isascii() or not coin.isalnum():
            return ""
        now_ms = now_ms or int(time.time() * 1000)
        con = open_ro(path)
        try:
            oi = newest(con, Q_OI, coin + "USDT")
            bk = newest(con, Q_BK, coin + "USDT")
        finally:
            con.close()
        if not oi and not bk:
            return "CTX %s: no tracker data yet. Display only." % coin
        usd, lp, fr, t1 = oi or (None,) * 4
        imb, t2 = bk or (None, None)
        out = ("CTX %s: oi %s | long %s pct | funding %s pct | FUT book imb %s | "
               "ages: oi %s, book %s. Display only, not used by any gate." % (
                   coin, money(usd), num("%.1f", lp), num("%+.3f", fr, 100),
                   num("%+.2f", imb), age(t1, now_ms), age(t2, now_ms)))
        if t1 is not None and now_ms - t1 > 36 * 3600000:
            out += " (oi stale)"
        if t2 is not None and now_ms - t2 > 6 * 3600000:
            out += " (book stale)"
        return out[:220]
    except Exception:
        return ""

def say(coin):
    text = line(coin)
    if text:
        print(text)

# --- end part 1 ---
def check():
    con = open_ro(DB)
    for table, sql in (("shadow_oi_v1", Q_OI), ("shadow_orderbook_v2", Q_BK)):
        try:
            con.execute(sql, ("BTCUSDT",)).fetchall()
            n = con.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
            print("%s: columns ok, %d rows" % (table, n))
        except sqlite3.OperationalError as e:
            print("%s: PROBLEM: %s" % (table, e))
    con.close()

def selftest():
    now, hr, bad = 10**12, 3600000, []
    def ok(name, cond):
        if not cond:
            bad.append(name)
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "t.db")
        con = sqlite3.connect(p)
        con.execute("CREATE TABLE shadow_oi_v1(symbol,status,oi_usd,long_pct,funding_rate,created_ms)")
        con.execute("CREATE TABLE shadow_orderbook_v2(symbol,market,status,imb_025,created_ms)")
        con.executemany("INSERT INTO shadow_oi_v1 VALUES(?,?,?,?,?,?)", [
            ("SHIBUSDT", "OK", 37.5e6, 61.24, 0.0001, now - 3 * hr),
            ("SHIBUSDT", "UNAVAILABLE", None, None, None, now),
            ("OLDUSDT", "STALE", 5.42e9, 50.0, -0.00005, now - 40 * hr)])
        con.executemany("INSERT INTO shadow_orderbook_v2 VALUES(?,?,?,?,?)", [
            ("SHIBUSDT", "FUT", "OK", -0.123, now - 45 * 60000),
            ("SHIBUSDT", "SPOT", "OK", 0.9, now),
            ("OLDUSDT", "FUT", "PARTIAL", None, now - 7 * hr)])
        con.commit()
        con.close()
        before = Path(p).read_bytes()
        a, b, c = (line(x, p, now) for x in ("SHIB", "OLDUSDT", "NONE"))
        ok("full", a == "CTX SHIB: oi 37.5M | long 61.2 pct | funding +0.010 pct | FUT book imb "
           "-0.12 | ages: oi 3h, book 45m. Display only, not used by any gate.")
        ok("billions_null_stale", "oi 5.42B" in b and "funding -0.005" in b
           and "imb n/a" in b and b.endswith("(oi stale) (book stale)"))
        ok("nodata", c == "CTX NONE: no tracker data yet. Display only.")
        ok("same", a == line("shib", p, now))
        ok("ages", age(now - 119 * 60000, now) == "119m" and age(now - 2 * hr, now) == "2h"
           and age(now - 26 * hr, now) == "26h" and age(None, now) == "n/a")
        words = "bullish bearish crowded squeeze buy sell signal whale pressure".split()
        for t in (a, b, c):
            ok("rules", t.isascii() and len(t) <= 220 and "\n" not in t
               and "Display only" in t and not any(w in t.lower() for w in words))
        ok("unchanged", Path(p).read_bytes() == before)
        ok("nodb", line("SHIB", os.path.join(d, "missing.db"), now) == "")
    print("ctx_line selftest: %s" % ("FAIL " + " ".join(bad) if bad else "all passed"))
    return 1 if bad else 0

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "selftest":
        sys.exit(selftest())
    elif cmd == "check":
        check()
    elif cmd == "say" and len(sys.argv) > 2:
        say(sys.argv[2])
    else:
        print("usage: ctx_line.py selftest | say COIN | check")
# --- end part 2 ---
