#!/usr/bin/env python3
"""stocks_ai_v2: short Groq and Gemini paper opinions on any stock.
Usage: ask NAME | score | selftest. Rules: stocks_ai_v2.md"""
import contextlib, io, os, re, sys, tempfile, time, urllib.parse
import stocks
import stocks_world as w

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "stock_paper.db")
PAT = re.compile(r"\b(BULL|BEAR)\b\W+tp\W*([0-9]+(?:\.[0-9]+)?)\W+sl\W*([0-9]+(?:\.[0-9]+)?)", re.I)
PROMPT = ("Stock %s (%s). Last close %g. Last 48 daily closes, oldest first: %s. EMA20 %g, EMA50 %g, "
          "RSI14 %.0f. Give your view for the next trading session. Reply with ONE line only, exactly "
          "'BULL tp=NUMBER sl=NUMBER' or 'BEAR tp=NUMBER sl=NUMBER'. No other words.")

def parse(text, price):
    m = PAT.search(re.sub(r"(?<=\d),(?=\d{3}\b)", "", str(text or "")))
    if not m:
        return None
    d, tp, sl = m.group(1).upper(), float(m.group(2)), float(m.group(3))
    sides = sl < price < tp if d == "BULL" else tp < price < sl
    if sides and abs(tp / price - 1) <= 0.2 and abs(sl / price - 1) <= 0.2:
        return d, tp, sl
    return None

def key(name):
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(HERE, ".env"))
    except ImportError:
        pass
    return "".join(ch for ch in os.getenv(name, "") if ch.isprintable()).strip()

def groq(prompt):
    import requests
    r = requests.post("https://api.groq.com/openai/v1/chat/completions", timeout=60,
                      headers={"Authorization": "Bearer " + key("GROQ_API_KEY")},
                      json={"model": "openai/gpt-oss-120b", "temperature": 0, "reasoning_effort": "low",
                            "max_completion_tokens": 1500,
                            "messages": [{"role": "user", "content": prompt}]})
    if r.status_code != 200:
        raise RuntimeError("HTTP %d" % r.status_code)
    return r.json()["choices"][0]["message"]["content"]

def gemini(prompt):
    import requests
    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           "gemini-3.1-flash-lite:generateContent")
    code = "no key"
    for name in ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3"):
        k = key(name)
        if not k:
            continue
        r = requests.post(url, timeout=60, headers={"x-goog-api-key": k},
                          json={"contents": [{"parts": [{"text": prompt}]}],
                                "generationConfig": {"temperature": 0}})
        code = "HTTP %d" % r.status_code
        if r.status_code == 200:
            return "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"])
        if r.status_code not in (429, 503):
            break
    raise RuntimeError(code)

def bars(source, sym, now):
    """(currency, completed days as (open_ms, open, high, low, close))"""
    if source == "BINANCE":
        k = stocks.get("/fapi/v1/klines", dict(symbol=sym, interval="1d", limit=120))
        return "USDT", [(int(x[0]),) + tuple(float(v) for v in x[1:5]) for x in k if int(x[6]) < now * 1000]
    if source == "GSE":
        return "GHS", [(t, p, p, p, p) for t, p in w.gse_bars(w.connect(DB), sym)]
    r = w.http(w.YAHOO % urllib.parse.quote(sym))["chart"]["result"][0]
    per = (r["meta"].get("currentTradingPeriod") or {}).get("regular") or {}
    q = r["indicators"]["quote"][0]
    rows = []
    for row in zip(r.get("timestamp") or [], q["open"], q["high"], q["low"], q["close"]):
        live = per and row[0] >= per.get("start", 0) and now < per.get("end", 0)
        if None not in row and not live:
            rows.append((row[0] * 1000,) + tuple(float(v) for v in row[1:]))
    return r["meta"].get("currency", "?"), rows

def find(name, now):
    name = "".join(str(name).split()).upper()
    if "." not in name:
        sym = stocks.resolve(name, stocks.load())[0]
        if sym:
            return ("BINANCE", sym) + bars("BINANCE", sym, now)
        for x in w.http(w.GSE):
            if x["name"].upper() in (name, name + "GH"):
                return ("GSE", x["name"].upper()) + bars("GSE", x["name"].upper(), now)
    return ("YAHOO", name) + bars("YAHOO", name, now)

def connect(path=DB):
    c = w.connect(path)
    c.execute("CREATE TABLE IF NOT EXISTS ai_calls(id INTEGER PRIMARY KEY, day TEXT, created_ms INTEGER, "
              "source TEXT, sym TEXT, ai TEXT, price REAL, dir TEXT, tp REAL, sl REAL, "
              "ret REAL, base REAL, result TEXT)")
    return c

# --- end part 1 ---
def ask(name, path=DB, now=None, finder=find, callers=None):
    now = now or time.time()
    try:
        source, sym, cur, rows = finder(name, now)
    except Exception as e:
        return print("AI: no price data for %s (%s)" % (name, type(e).__name__))
    if len(rows) < 48:
        return print("AI: skipped, %s has %d days of history and needs 48." % (sym, len(rows)))
    c = connect(path)
    day = time.strftime("%Y-%m-%d", time.gmtime(now))
    if c.execute("SELECT COUNT(DISTINCT created_ms) FROM ai_calls WHERE day=?", (day,)).fetchone()[0] >= 10:
        return print("AI: daily limit of 10 reached.")
    closes = [r[4] for r in rows][-100:]
    _, e20, e50, rs = stocks.signal(closes)
    price = closes[-1]
    prompt = PROMPT % (sym, cur, price, ", ".join("%g" % x for x in closes[-48:]), e20, e50, rs)
    print("AI opinions, next session, from close %s %s (paper only):" % (w.fmt(price), cur))
    for who, fn in callers or (("Groq", groq), ("Gemini", gemini)):
        try:
            got = parse(fn(prompt), price)
        except Exception as e:
            print("%-7s n/a (%s)" % (who + ":", str(e)[:40] if isinstance(e, RuntimeError) else type(e).__name__))
            continue
        d, tp, sl = got or (None, None, None)
        print("%-7s %s" % (who + ":", "%s tp %s sl %s" % (d, w.fmt(tp), w.fmt(sl)) if got else "n/a (unusable answer)"))
        c.execute("INSERT INTO ai_calls(day,created_ms,source,sym,ai,price,dir,tp,sl,result) VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (day, int(now * 1000), source, sym, who, price, d, tp, sl, None if got else "INVALID"))
    c.commit()

def score(path=DB, now=None, load=bars):
    now = now or time.time()
    c = connect(path)
    todo = c.execute("SELECT id,source,sym,created_ms,dir,tp,sl FROM ai_calls WHERE result IS NULL").fetchall()
    for pid, source, sym, made, d, tp, sl in todo:
        try:
            nxt = next((r for r in load(source, sym, now)[1] if r[0] > made), None)
        except Exception:
            continue
        if not nxt:
            continue
        _, o, h, l, cl = nxt
        up, ret, base, res = d == "BULL", None, None, "GAP"
        if sl < o < tp if up else tp < o < sl:
            stop, hit = (l <= sl, h >= tp) if up else (h >= sl, l <= tp)
            out = sl if stop else tp if hit else cl
            cost = 0.0014 if source == "BINANCE" else 0.005
            ret, base = (out / o - 1) * (1 if up else -1) - cost, cl / o - 1 - cost
            res = "WIN" if ret > 0 else "LOSS"
        c.execute("UPDATE ai_calls SET ret=?,base=?,result=? WHERE id=?", (ret, base, res, pid))
    c.commit()
    first = "SELECT MIN(id) FROM ai_calls GROUP BY day, sym, ai"
    for ai, n, avg, base in c.execute("SELECT ai,COUNT(ret),AVG(ret),AVG(base) FROM ai_calls "
                                      "WHERE id IN (%s) GROUP BY ai" % first):
        line = "none graded yet" if not n else "%d graded, average %+.2f%% (always BULL %+.2f%%)" % (n, avg * 100, base * 100)
        print("%s: %s. No verdict before 100." % (ai, line))

def selftest():
    bad, now = [], 2000000000
    def ok(name, cond):
        if not cond:
            bad.append(name)
    rows = [((now - (60 - i) * 86400) * 1000, 100.0, 101.0, 99.0, 100.0) for i in range(60)]
    def finder(name, at):
        return "YAHOO", "ABC", "USD", rows
    calls = (("Groq", lambda p: "BULL tp=110 sl=95"), ("Gemini", lambda p: "**BEAR** tp: 90, sl: 105."))
    ok("parse", parse("BULL tp=1,100 sl=950", 1000) == ("BULL", 1100.0, 950.0))
    ok("wrong_side", parse("BULL tp=90 sl=95", 100) is None and parse("BEAR tp=50 sl=101", 100) is None)
    with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out:
        p = os.path.join(d, "t.db")
        ask("abc", p, now, finder, calls)
        ok("lines", "BULL tp 110.00 sl 95.00" in out.getvalue() and "BEAR tp 90.00 sl 105.00" in out.getvalue())
        day2 = ((now + 86400) * 1000, 100.0, 111.0, 94.0, 102.0)
        score(p, now + 200000, lambda s, y, n: ("USD", rows + [day2]))
        got = connect(p).execute("SELECT result, ROUND(ret,4) FROM ai_calls ORDER BY id").fetchall()
        ok("stop_first_and_cost", got == [("LOSS", -0.055), ("LOSS", -0.055)])
        for i in range(12):
            ask("abc", p, now + i + 1, finder, calls)
        ok("limit", connect(p).execute("SELECT COUNT(DISTINCT created_ms) FROM ai_calls").fetchone()[0] == 10)
        ask("abc", p, now, lambda n, t: ("GSE", "X", "GHS", rows[:3]), calls)
        ok("short_history", "has 3 days of history" in out.getvalue())
    print("stocks_ai selftest: %s" % ("FAIL " + " ".join(bad) if bad else "all passed"))
    return 1 if bad else 0

if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["selftest"]:
        sys.exit(selftest())
    elif a[:1] == ["score"]:
        score()
    elif a[:1] == ["ask"] and len(a) > 1:
        ask("".join(a[1:]))
    else:
        print("usage: stocks_ai.py ask NAME | score | selftest")
# --- end part 2 ---
