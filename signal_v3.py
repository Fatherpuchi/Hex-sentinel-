#!/usr/bin/env python3
"""signal_v3: 105 fixed rules, picked on old data, judged once on newer data.
Usage: selftest | run. Rules: signal_v3.md. No AI, no orders."""
import calendar, json, os, random, sqlite3, sys, time, urllib.parse, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "signal_v3_data.json")
OUT = os.path.join(HERE, "signal_v3_result.txt")
END = calendar.timegm((2026, 12, 27, 0, 0, 0)) * 1000 - 1
SPLIT = calendar.timegm((2025, 7, 1, 0, 0, 0)) // 86400
QS = (0.05, 0.1, 0.2, 0.3)
def get(path, params):
    url = "https://fapi.binance.com" + path + "?" + urllib.parse.urlencode(params)
    for i in range(4):
        try:
            return json.load(urllib.request.urlopen(url, timeout=30))
        except OSError as e:
            if getattr(e, "code", 0) == 400:
                return None
            if getattr(e, "code", 0) == 418 or i == 3:
                raise
        time.sleep(10 * (i + 1))
def fetch(sym):
    k = get("/fapi/v1/klines", {"symbol": sym, "interval": "1d", "limit": 1500, "endTime": END})
    if not k:
        return None
    done = [x for x in k if int(x[6]) <= END]
    start, fund = int(k[0][0]), {}
    while True:
        time.sleep(0.7)
        rows = get("/fapi/v1/fundingRate", {"symbol": sym, "startTime": start, "endTime": END, "limit": 1000})
        for x in rows or []:
            fund.setdefault(int(x["fundingTime"]) // 86400000, []).append(float(x["fundingRate"]))
        if not rows or len(rows) < 1000:
            break
        start = int(rows[-1]["fundingTime"]) + 1
    return {"c": {int(x[0]) // 86400000: float(x[4]) for x in done},
            "v": {int(x[0]) // 86400000: float(x[7]) for x in done},
            "f": {d: sum(v) / len(v) for d, v in fund.items()}}
def ranks(series):
    """day -> share of the prior 90 days that were below that day's value"""
    out = {}
    for d, now in series.items():
        past = [series.get(d - k) for k in range(1, 91)]
        if None not in past:
            out[d] = sum(map(now.__gt__, past)) / 90
    return out
def side(x, lo, hi):
    return 1 if x <= lo else -1 if x >= hi else 0
def signals(d, c, vol, rr, fr, btc):
    """(rule, +1 BUY or -1 SELL) for one coin at the close of day d"""
    out = []
    def add(name, s, mirror=None):
        if s:
            out.append((name, s))
            if mirror:
                out.append((mirror, -s))
    for q in QS:
        for k in (1, 2, 3, 5, 7):
            if d in rr[k]:
                add("rev%d_%g" % (k, q), side(rr[k][d], q, 1 - q))
        for k in (1, 3, 7, 14, 30):
            if d in rr[k]:
                add("mom%d_%g" % (k, q), -side(rr[k][d], q, 1 - q))
        for w in (1, 3, 7):
            if d in fr[w]:
                add("ffade%d_%g" % (w, q), side(fr[w][d], q, 1 - q), "ffol%d_%g" % (w, q))
    past = [c.get(d - i) for i in range(101)]
    for n in (20, 50, 100):
        if None not in past[:n]:
            up = c[d] > sum(past[:n]) / n
            for m in (1, 2, 3, 5):
                if past[m] and (c[d] < past[m] if up else c[d] > past[m]):
                    add("pull%d_%d" % (n, m), 1 if up else -1)
    for n in (10, 20, 55):
        if None not in past[1:n + 1]:
            add("brk%d" % n, 1 if c[d] > max(past[1:n + 1]) else -1 if c[d] < min(past[1:n + 1]) else 0, "fbrk%d" % n)
    for p in (2, 7, 14):
        if None not in past[:p + 1]:
            ch = [past[i] - past[i + 1] for i in range(p)]
            total = sum(map(abs, ch))
            rsi = 100 * sum(x for x in ch if x > 0) / total if total else 50
            for lo in (10, 20, 30):
                add("rsi%d_%d" % (p, lo), side(rsi, lo, 100 - lo))
    for q in (0.1, 0.2):
        if d in btc:
            add("btc_%g" % q, -side(btc[d], q, 1 - q), "fbtc_%g" % q)
    vs = [vol.get(d - i) for i in range(1, 21)]
    if None not in vs and past[1]:
        for m in (2, 3):
            if vol[d] > m * sum(vs) / 20:
                add("vol%d" % m, 1 if c[d] > past[1] else -1, "fvol%d" % m)
    for n in (2, 3, 4):
        if None not in past[:n + 1]:
            ups = [past[i] > past[i + 1] for i in range(n)]
            downs = [past[i] < past[i + 1] for i in range(n)]
            add("strk%d" % n, 1 if all(ups) else -1 if all(downs) else 0, "fstrk%d" % n)
    return out
# --- end part 1 ---
def tally(data):
    """hits[(rule, side)][day] = [right, calls, net]; base[day] = [up, down, coins]"""
    hits, base = {}, {}
    btc = {int(k): v for k, v in data.get("BTCUSDT", {}).get("c", {}).items()}
    btc = ranks({d: btc[d] / btc[d - 1] - 1 for d in btc if d - 1 in btc})
    for s in data.values():
        c, vol, f = ({int(k): v for k, v in s[x].items()} for x in ("c", "v", "f"))
        rr = {k: ranks({d: c[d] / c[d - k] - 1 for d in c if d - k in c}) for k in (1, 2, 3, 5, 7, 14, 30)}
        fr = {w: ranks({d: sum(f[d - i] for i in range(w)) / w for d in f
                        if all(d - i in f for i in range(w))}) for w in (1, 3, 7)}
        for d in c:
            if d + 1 not in c or d - 100 not in c:
                continue
            move = c[d + 1] / c[d] - 1
            b = base.setdefault(d, [0, 0, 0])
            b[0], b[1], b[2] = b[0] + (move > 0), b[1] + (move < 0), b[2] + 1
            for key in signals(d, c, vol, rr, fr, btc):
                h = hits.setdefault(key, {}).setdefault(d, [0, 0, 0.0])
                gain = move * key[1]
                h[0], h[1], h[2] = h[0] + (gain > 0), h[1] + 1, h[2] + gain - 0.0014
    return hits, base
def measure(days, base, sgn, lo, hi):
    use = [d for d in days if lo <= d < hi]
    span = [d for d in base if lo <= d < hi]
    if not use:
        return 0, 0.0, 0.0, 0.0
    acc = sum(days[d][0] / days[d][1] for d in use) / len(use)
    mkt = sum(base[d][sgn < 0] / base[d][2] for d in span) / len(span)
    net = sum(days[d][2] / days[d][1] for d in use) / len(use)
    return len(use), 100 * acc, 100 * mkt, 100 * net
def pick(hits, base, sgn):
    old = sorted(d for d in base if d < SPLIT)
    mid, best = old[len(old) // 2] if old else SPLIT, None
    for (name, s), days in hits.items():
        n, acc, mkt, _ = measure(days, base, sgn, 0, SPLIT)
        if s != sgn or n < 100:
            continue
        halves = [measure(days, base, sgn, lo, hi) for lo, hi in ((0, mid), (mid, SPLIT))]
        if all(h[0] and h[1] > h[2] for h in halves) and (best is None or acc - mkt > best[0]):
            best = (acc - mkt, name, n, acc, mkt)
    return best
def report(data):
    hits, base = tally(data)
    lines = ["%d strategies with calls, %d coins" % (len(hits), len(data))]
    for sgn, word in ((1, "BUY"), (-1, "SELL")):
        best = pick(hits, base, sgn)
        if not best:
            lines.append("BEST %s: none beat the market in both halves of the old data" % word)
            continue
        n, acc, mkt, net = measure(hits[(best[1], sgn)], base, sgn, SPLIT, 10 ** 9)
        mark = ("TOO FEW" if n < 100 else "DROP" if acc < 55 or acc <= mkt
                else "PASS" if acc >= 65 else "STAYS ON TEST")
        lines.append("BEST %s: %s" % (word, best[1]))
        lines.append("  old: %.1f vs market %.1f, %d days" % (best[3], best[4], best[2]))
        lines.append("  new: %.1f vs market %.1f, %d days, net %+.2f%% -> %s" % (acc, mkt, n, net, mark))
    return lines
def run():
    con = sqlite3.connect("file:%s?mode=ro" % os.path.join(HERE, "shadow.db"), uri=True)
    coins = [r[0] for r in con.execute("SELECT DISTINCT symbol FROM shadow_oi_v1 ORDER BY 1")]
    data = {}
    if os.path.exists(CACHE):
        with open(CACHE) as fh:
            data = json.load(fh)
    for i, sym in enumerate(coins):
        if sym not in data:
            data[sym] = fetch(sym) or fetch("1000" + sym)
            with open(CACHE, "w") as fh:
                json.dump(data, fh)
            print("  downloaded %d/%d %s" % (i + 1, len(coins), sym), flush=True)
    print("testing, this takes a few minutes...", flush=True)
    lines = report({k: v for k, v in data.items() if v})
    with open(OUT, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))
def selftest():
    bad, rng = [], random.Random(7)
    def ok(name, cond):
        cond or bad.append(name)
    ok("rank", ranks({d: d for d in range(91)})[90] == 1 and ranks({d: -d for d in range(91)})[90] == 0)
    c, last = {SPLIT - 500: 100.0}, 0.02
    for d in range(SPLIT - 499, SPLIT + 300):
        last = -0.8 * last + rng.uniform(-0.01, 0.01)
        c[d] = c[d - 1] * (1 + last)
    flat = {d: 1.0 for d in c}
    fund, cut = {d: rng.random() for d in c}, SPLIT - 100
    hits, base = tally({"BTCUSDT": {"c": c, "v": flat, "f": fund}})
    later = [{d: v if d <= cut else v * 3 for d, v in x.items()} for x in (c, flat, fund)]
    again = tally({"BTCUSDT": dict(zip("cvf", later))})[0]
    ok("no_lookahead", all({d for d in hits[k] if d < cut} == {d for d in again.get(k, {}) if d < cut} for k in hits))
    ok("many_and_cached", len(hits) >= 100 and tally(json.loads(json.dumps({"BTCUSDT": {"c": c, "v": flat, "f": fund}})))[1] == base)
    best = pick(hits, base, 1)
    ok("finds_planted", best is not None and measure(hits[(best[1], 1)], base, 1, SPLIT, 10 ** 9)[1] >= 65)
    ok("weights", measure({1: [10, 10, 0.0], 2: [0, 1, 0.0]}, {1: [1, 1, 2], 2: [1, 1, 2]}, 1, 0, 9)[1] == 50)
    print("signal_v3 selftest: %s" % ("FAIL " + " ".join(bad) if bad else "all passed"))
    return 1 if bad else 0
if __name__ == "__main__":
    if sys.argv[1:] == ["selftest"]:
        sys.exit(selftest())
    run() if sys.argv[1:] == ["run"] else print("usage: signal_v3.py selftest | run")
# --- end part 2 ---
