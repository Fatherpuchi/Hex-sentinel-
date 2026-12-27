#!/usr/bin/env python3
"""stocks_world_v1: paper calls for stocks that are not on Binance.
Usage: predict NAME | score | gselog | selftest
Sources: Ghana (dev.kwayisi.org) and Yahoo's unofficial chart feed.
Rule: EMA20/50 + RSI14 on DAILY closes. Move under 0.25 sd = VOID. One saved
call per stock per UTC day. Entry: first close after the call; exit: the next."""
import calendar, contextlib, io, json, math, os, sqlite3, sys, tempfile, time
import urllib.error, urllib.parse, urllib.request
from stocks import signal

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stock_paper.db")
GSE = "https://dev.kwayisi.org/apis/gse/live"
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/%s?range=1y&interval=1d"
NOTE = "PAPER ONLY. This rule showed no edge on coins and is untested on these stocks. Not advice."

def http(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for i in range(3):
        try:
            return json.load(urllib.request.urlopen(req, timeout=25))
        except urllib.error.HTTPError as e:
            if e.code == 404 or i == 2:
                raise
        except OSError:
            if i == 2:
                raise
        time.sleep(2 * (i + 1))

def connect(path=DB):
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE IF NOT EXISTS world_preds(id INTEGER PRIMARY KEY, source TEXT, sym TEXT, "
              "day TEXT, created_ms INTEGER, direction TEXT, thr REAL, entry REAL, exit_px REAL, ret REAL, result TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS gse_daily(day TEXT, sym TEXT, close REAL, volume REAL, PRIMARY KEY(day, sym))")
    return c

def yahoo(sym, fetch, now):
    r = fetch(YAHOO % urllib.parse.quote(sym))["chart"]["result"][0]
    meta = r["meta"]
    per = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
    bars = []
    for t, px in zip(r.get("timestamp") or [], r["indicators"]["quote"][0]["close"]):
        live = per and t >= per.get("start", 0) and now < per.get("end", 0)
        if px and not live:
            bars.append((t * 1000, float(px)))
    name = meta.get("longName") or meta.get("shortName") or meta["symbol"]
    return meta["symbol"], name, meta.get("currency", "?"), bars

def gse_bars(c, sym):
    rows = c.execute("SELECT day, close FROM gse_daily WHERE sym=? ORDER BY day", (sym,))
    return [(calendar.timegm(time.strptime(d, "%Y-%m-%d")) * 1000 + 36000000, px) for d, px in rows]

def fmt(v):
    return "%.2f" % v if v >= 1 else "%.4f" % v

def call(c, source, sym, name, cur, bars, now):
    print("%s: %s [%s] from %s" % (sym, name, cur, source))
    if len(bars) < 60:
        print("Only %d daily closes. The rule needs 60: no call yet." % len(bars))
        return None
    cl = [b[1] for b in bars][-100:]
    d, e20, e50, rs = signal(cl)
    lr = [math.log(cl[i] / cl[i - 1]) for i in range(1, len(cl))]
    mean = sum(lr) / len(lr)
    thr = 0.25 * math.sqrt(sum((x - mean) ** 2 for x in lr) / (len(lr) - 1))
    last = time.strftime("%Y-%m-%d", time.gmtime(bars[-1][0] / 1000))
    print("last close %s (%s) | EMA20 %s | EMA50 %s | RSI %.0f" % (fmt(cl[-1]), last, fmt(e20), fmt(e50), rs))
    print("rule output: %s   (moves under %.2f%% are void)" % (d, thr * 100))
    print(NOTE)
    if now - bars[-1][0] / 1000 > 6 * 86400:
        print("WARNING: that close is over 6 days old, so nothing is saved.")
        return None
    day = time.strftime("%Y-%m-%d", time.gmtime(now))
    if d != "NO CALL" and not c.execute("SELECT 1 FROM world_preds WHERE sym=? AND day=?", (sym, day)).fetchone():
        c.execute("INSERT INTO world_preds(source,sym,day,created_ms,direction,thr) VALUES(?,?,?,?,?,?)",
                  (source, sym, day, int(now * 1000), d, thr))
        c.commit()
        print("Paper call saved. Grade later with: stocks score")
    return d

def gselog(path=DB, fetch=http, now=None):
    now = now or time.time()
    t = time.gmtime(now)
    if t.tm_wday > 4 or (t.tm_hour, t.tm_min) < (15, 15):
        print("GSE log: run on a weekday after 15:15 UTC. Nothing written.")
        return 0
    c = connect(path)
    day = time.strftime("%Y-%m-%d", t)
    rows = [(x["name"].upper(), float(x["price"]), float(x["volume"])) for x in fetch(GSE)]
    last = c.execute("SELECT MAX(day) FROM gse_daily WHERE day<?", (day,)).fetchone()[0]
    old = set(c.execute("SELECT sym, close, volume FROM gse_daily WHERE day=?", (last,)))
    if old and old == set(rows):
        print("GSE log: same as %s (holiday or stale). Nothing written." % last)
        return 0
    c.executemany("INSERT OR IGNORE INTO gse_daily VALUES(?,?,?,?)", [(day,) + r for r in rows])
    c.commit()
    print("GSE log: %d stocks for %s" % (len(rows), day))
    return len(rows)

# --- end part 1 ---
def predict(text, near=(), path=DB, fetch=http, now=None):
    now = now or time.time()
    text = "".join(str(text).split()).upper()
    c = connect(path)
    if "." not in text:
        try:
            for x in fetch(GSE):
                sym = x["name"].upper()
                if sym in (text, text + "GH"):
                    print("Ghana match. Today's price GHS %s. For another market use a suffix, e.g. MTN.JO" % x["price"])
                    return call(c, "GSE", sym, "Ghana Stock Exchange", "GHS", gse_bars(c, sym), now)
        except Exception as e:
            print("Ghana source unreachable: %s" % str(e)[:60])
    try:
        sym, name, cur, bars = yahoo(text, fetch, now)
    except Exception as e:
        hint = " Binance has: " + ", ".join(near) if near else ""
        print("No data for %s (%s).%s" % (text, str(e)[:50], hint))
        return None
    return call(c, "YAHOO", sym, name, cur, bars, now)

def score(path=DB, fetch=http, now=None):
    now = now or time.time()
    c = connect(path)
    todo = c.execute("SELECT id,source,sym,created_ms,direction,thr FROM world_preds WHERE result IS NULL").fetchall()
    for pid, source, sym, made, d, thr in todo:
        try:
            bars = gse_bars(c, sym) if source == "GSE" else yahoo(sym, fetch, now)[3]
        except Exception as e:
            print("%s: could not fetch (%s)" % (sym, str(e)[:50]))
            continue
        after = [b[1] for b in bars if b[0] > made]
        if len(after) < 2:
            continue
        ret = math.log(after[1] / after[0])
        res = "VOID" if abs(ret) < thr else ("HIT" if (ret > 0) == (d == "UP") else "MISS")
        c.execute("UPDATE world_preds SET entry=?,exit_px=?,ret=?,result=? WHERE id=?",
                  (after[0], after[1], ret, res, pid))
        print("%s %s: %s %+.2f%%" % (sym, d, res, ret * 100))
    c.commit()
    n = dict(c.execute("SELECT COALESCE(result,'PENDING'), COUNT(*) FROM world_preds GROUP BY 1"))
    print("World stocks: %s. Under 100 counted calls this says nothing." % (n or "no calls yet"))

def selftest():
    bad, now = [], calendar.timegm((2026, 12, 28, 16, 0, 0))
    def ok(name, cond):
        if not cond:
            bad.append(name)
    ts = [int(now) - (80 - i) * 86400 for i in range(80)]
    chart = {"chart": {"result": [{"meta": {"symbol": "ABC", "currency": "USD",
             "currentTradingPeriod": {"regular": {"start": ts[-1], "end": int(now) + 3600}}},
             "timestamp": ts, "indicators": {"quote": [{"close": [500 - i for i in range(80)]}]}}]}}
    live = [{"name": "MTNGH", "price": 6.74, "volume": 10}]
    def fake(url):
        if url == GSE:
            return live
        if "ABC" in url:
            return chart
        raise OSError("404")
    with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out:
        p = os.path.join(d, "t.db")
        ok("open_bar_dropped", len(yahoo("ABC", fake, now)[3]) == 79)
        predict("abc", (), p, fake, now)
        predict("abc", (), p, fake, now)
        c = connect(p)
        ok("one_per_day", c.execute("SELECT COUNT(*), MAX(direction) FROM world_preds").fetchone() == (1, "DOWN"))
        c.execute("DELETE FROM world_preds")
        c.execute("INSERT INTO world_preds(source,sym,day,created_ms,direction,thr) VALUES"
                  "('YAHOO','ABC','x',?,'DOWN',0.001)", ((ts[-10] + 1) * 1000,))
        c.commit()
        score(p, fake, now + 7200)
        ok("graded", c.execute("SELECT entry,exit_px,result FROM world_preds").fetchone() == (429.0, 428.0, "HIT"))
        ok("mtn_is_ghana", predict("mtn", (), p, fake, now) is None and "Ghana match" in out.getvalue())
        ok("unknown", predict("zzzz", (), p, fake, now) is None and "No data for ZZZZ" in out.getvalue())
        ok("gse_early", gselog(p, fake, now - 7200) == 0)
        ok("gse_log", gselog(p, fake, now) == 1 and len(gse_bars(c, "MTNGH")) == 1)
        ok("gse_stale", gselog(p, fake, now + 86400) == 0)
        c.close()
    print("stocks_world selftest: %s" % ("FAIL " + " ".join(bad) if bad else "all passed"))
    return 1 if bad else 0

if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["selftest"]:
        sys.exit(selftest())
    elif a[:1] == ["score"]:
        score()
    elif a[:1] == ["gselog"]:
        gselog()
    elif a[:1] == ["predict"] and len(a) > 1:
        predict("".join(a[1:]))
    else:
        print("usage: stocks_world.py predict NAME | score | gselog | selftest")
# --- end part 2 ---
