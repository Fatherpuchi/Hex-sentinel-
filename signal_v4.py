#!/usr/bin/env python3
"""signal_v4: v3 rules x 11 filters plus a small trained model. Pick on A, judge on
never-used older data C plus newer data B. Usage: selftest | run. See signal_v4.md"""
import json, math, os, random, sys, time
import signal_v3 as s
HERE = os.path.dirname(os.path.abspath(__file__))
OLD = os.path.join(HERE, "signal_v4_old.json")
OUT = os.path.join(HERE, "signal_v4_result.txt")
DAY = 86400000
def fetch_old(sym, before):
    """daily data ending the day before day number `before`"""
    end = before * DAY - 1
    k = s.get("/fapi/v1/klines", {"symbol": sym, "interval": "1d", "limit": 1500, "endTime": end})
    if not k:
        return None
    start, fund = int(k[0][0]), {}
    while True:
        time.sleep(0.7)
        got = s.get("/fapi/v1/fundingRate", {"symbol": sym, "startTime": start, "endTime": end, "limit": 1000})
        for x in got or []:
            fund.setdefault(int(x["fundingTime"]) // DAY, []).append(float(x["fundingRate"]))
        if not got or len(got) < 1000:
            break
        start = int(got[-1]["fundingTime"]) + 1
    return {"c": {int(x[0]) // DAY: float(x[4]) for x in k}, "v": {int(x[0]) // DAY: float(x[7]) for x in k},
            "f": {d: sum(v) / len(v) for d, v in fund.items()}}
def merge(old, new):
    out = {}
    for sym, coin in new.items():
        o = old.get(sym) or {"c": {}, "v": {}, "f": {}}
        out[sym] = {x: {int(k): v for src in (o, coin) for k, v in src[x].items()} for x in "cvf"}
    return out
def rows(data):
    """(day, next move, [(rule, side)], filters that are on, model inputs) per coin-day"""
    btc, seen = data["BTCUSDT"]["c"], {}
    br = s.ranks({d: btc[d] / btc[d - 1] - 1 for d in btc if d - 1 in btc})
    for coin in data.values():
        c, vol, f = coin["c"], coin["v"], coin["f"]
        rr = {k: s.ranks({d: c[d] / c[d - k] - 1 for d in c if d - k in c}) for k in (1, 2, 3, 5, 7, 14, 30)}
        fr = {w: s.ranks({d: sum(f[d - i] for i in range(w)) / w for d in f
                          if all(d - i in f for i in range(w))}) for w in (1, 3, 7)}
        size = s.ranks({d: abs(c[d] / c[d - 1] - 1) for d in c if d - 1 in c})
        for d in c:
            if d + 1 not in c or d - 100 not in c:
                continue
            keys = [seen.setdefault(k, k) for k in s.signals(d, c, vol, rr, fr, br)]
            ma = sum(c.get(d - i, c[d]) for i in range(50)) / 50
            bma = sum(btc.get(d - i, btc.get(d, 0)) for i in range(50)) / 50
            v20 = [vol.get(d - i) for i in range(1, 21)]
            ratio = vol[d] / (sum(v20) / 20) if None not in v20 and sum(v20) else 1.0
            on = ["all", "up" if c[d] > ma else "down", "hivol" if ratio > 1 else "lovol",
                  "btcup" if btc.get(d, 0) > bma else "btcdown"]
            if d in f:
                on.append("fpos" if f[d] > 0 else "fneg")
            if d in size and not 0.2 < size[d] < 0.8:
                on.append("bigmove" if size[d] >= 0.8 else "calm")
            x = [1.0] + [rr[k].get(d, 0.5) - 0.5 for k in (1, 2, 3, 7, 14, 30)]
            x += [fr[1].get(d, 0.5) - 0.5, fr[7].get(d, 0.5) - 0.5, br.get(d, 0.5) - 0.5]
            x += [size.get(d, 0.5) - 0.5, min(ratio, 5.0) / 5 - 0.2, c[d] / ma - 1]
            yield d, c[d + 1] / c[d] - 1, keys, on, x
def prob(w, x):
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, sum(map(float.__mul__, w, x))))))
def train(sample, epochs=8):
    """logistic regression: chance that the next close is higher"""
    w, rng, sample = [0.0] * len(sample[0][4]), random.Random(1), list(sample)
    for e in range(epochs):
        rng.shuffle(sample)
        for r in sample:
            g = 0.05 / (1 + e) * ((r[1] > 0) - prob(w, r[4]))
            w = [a + g * b for a, b in zip(w, r[4])]
    return w
def tally(byday, days):
    got, mkt = {}, [0.0, 0.0, 0]
    for d in days:
        here, today = byday[d], {}
        mkt[0] += sum(r[1] > 0 for r in here) / len(here)
        mkt[1] += sum(r[1] < 0 for r in here) / len(here)
        mkt[2] += 1
        for _, move, keys, on, _x in here:
            for rule, sgn in keys:
                for f in on:
                    h = today.setdefault((rule, sgn, f), [0, 0, 0.0])
                    h[0], h[1], h[2] = h[0] + (move * sgn > 0), h[1] + 1, h[2] + move * sgn - 0.0014
        for key, (right, n, net) in today.items():
            t = got.setdefault(key, [0, 0.0, 0.0])
            t[0], t[1], t[2] = t[0] + 1, t[1] + right / n, t[2] + net / n
    return got, mkt
# --- end part 1 ---
def stat(table, key):
    """(days, pct right, market pct, net pct)"""
    n, acc, net = table[0].get(key, (0, 0.0, 0.0))
    mkt = 100 * table[1][key[1] < 0] / table[1][2] if table[1][2] else 0.0
    return n, 100 * acc / n if n else 0.0, mkt, 100 * net / n if n else 0.0
def show(tables, key):
    a, c, b = (stat(t, key) for t in tables)
    n = c[0] + b[0]
    acc = (c[0] * c[1] + b[0] * b[1]) / n if n else 0.0
    beats = all(x[1] > x[2] for x in (c, b) if x[0])
    mark = "TOO FEW" if n < 100 else "DROP" if acc < 55 or not beats else "PASS" if acc >= 65 else "STAYS ON TEST"
    return ["%s %s [%s] %.1f on %d unused days: %s" % ("BUY" if key[1] > 0 else "SELL", key[0], key[2], acc, n, mark),
            "  A %.0fv%.0f(%d) C %.0fv%.0f(%d) B %.0fv%.0f(%d)" % (a[1], a[2], a[0], c[1], c[2], c[0], b[1], b[2], b[0])]
def report(old, new):
    cut, byday = min(int(d) for d in new["BTCUSDT"]["c"]), {}
    for r in rows(merge(old, new)):
        byday.setdefault(r[0], []).append(r)
    days = sorted(byday)
    a = [d for d in days if cut <= d < s.SPLIT]
    sample = [r for d in a for r in byday[d]]
    w = train(sample)
    ps = sorted(prob(w, r[4]) for r in sample)
    lo, hi = ps[len(ps) // 20], ps[len(ps) - 1 - len(ps) // 20]
    for d in days:
        for r in byday[d]:
            p = prob(w, r[4])
            if p >= hi or p <= lo:
                r[2].append(("model", 1 if p >= hi else -1))
    A, H1, H2 = (tally(byday, x) for x in (a, a[:len(a) // 2], a[len(a) // 2:]))
    tables = (A, tally(byday, [d for d in days if d < cut]), tally(byday, [d for d in days if d >= s.SPLIT]))
    lines = ["%d strategies, unused old days %d" % (len(A[0]), tables[1][1][2])]
    lines += show(tables, ("model", 1, "all")) + show(tables, ("model", -1, "all"))
    lines += ["last find, re-checked:"] + show(tables, ("vol3", -1, "all"))
    for sgn in (1, -1):
        good, diff = [], {}
        for key in A[0]:
            n, acc, mkt, _ = stat(A, key)
            if key[1] != sgn or key[0] == "model" or n < 100:
                continue
            if all(stat(H, key)[0] and stat(H, key)[1] > stat(H, key)[2] for H in (H1, H2)):
                good.append((acc - mkt, key))
            base = stat(A, (key[0], sgn, "all"))
            if key[2] != "all" and base[0] >= 100:
                diff.setdefault(key[2], []).append(acc - base[1])
        for _, key in sorted(good, reverse=True)[:5]:
            lines += show(tables, key)
        ranked = sorted(((sum(v) / len(v), f) for f, v in diff.items()), reverse=True)
        lines.append("%s factors: %s" % ("BUY" if sgn > 0 else "SELL", ", ".join("%s %+.1f" % (f, v) for v, f in ranked)))
    return lines
def run():
    with open(s.CACHE) as fh:
        new = {k: v for k, v in json.load(fh).items() if v}
    old = {}
    if os.path.exists(OLD):
        with open(OLD) as fh:
            old = json.load(fh)
    for i, (sym, coin) in enumerate(new.items()):
        if sym not in old:
            first = min(int(d) for d in coin["c"])
            old[sym] = fetch_old(sym, first) or fetch_old("1000" + sym, first)
            with open(OLD, "w") as fh:
                json.dump(old, fh)
            print("  older data %d/%d %s" % (i + 1, len(new), sym), flush=True)
    print("training and testing, several minutes...", flush=True)
    lines = report(old, new)
    with open(OUT, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))
def selftest():
    bad, rng = [], random.Random(7)
    def ok(name, cond):
        cond or bad.append(name)
    c, last, start = {s.SPLIT - 900: 100.0}, 0.02, s.SPLIT - 500
    for d in range(s.SPLIT - 899, s.SPLIT + 300):
        last = -0.8 * last + rng.uniform(-0.01, 0.01)
        c[d] = c[d - 1] * (1 + last)
    def part(lo, hi):
        ds = [d for d in c if lo <= d < hi]
        return {"c": {str(d): c[d] for d in ds}, "v": {str(d): 1.0 + rng.random() for d in ds},
                "f": {str(d): rng.random() - 0.5 for d in ds}}
    old, new = {"BTCUSDT": part(0, start)}, {"BTCUSDT": part(start, 10 ** 9)}
    data, cut = merge(old, new), s.SPLIT - 100
    before = {r[0]: (r[2], r[3], r[4]) for r in rows(data) if r[0] < cut}
    later = {"BTCUSDT": {x: {d: v if d <= cut else v * 3 for d, v in data["BTCUSDT"][x].items()} for x in "cvf"}}
    ok("no_lookahead", before == {r[0]: (r[2], r[3], r[4]) for r in rows(later) if r[0] < cut})
    lines = report(old, new)
    ok("model_finds_planted", lines[1].startswith("BUY model") and float(lines[1].split()[3]) >= 65)
    ok("rules_find_planted", any(x.endswith("PASS") for x in lines))
    ok("many", int(lines[0].split()[0]) > 500)
    ok("factors", sum(" factors: " in x for x in lines) == 2)
    table, empty = ({("x", 1, "all"): [120, 60.0, 0.0]}, [60.0, 60.0, 120]), ({}, [1.0, 1.0, 2])
    ok("too_few", show((table, empty, empty), ("x", 1, "all"))[0].endswith("TOO FEW"))
    ok("drop", show((table, table, table), ("x", 1, "all"))[0].endswith("DROP"))
    print("signal_v4 selftest: %s" % ("FAIL " + " ".join(bad) if bad else "all passed"))
    return 1 if bad else 0
if __name__ == "__main__":
    if sys.argv[1:] == ["selftest"]:
        sys.exit(selftest())
    run() if sys.argv[1:] == ["run"] else print("usage: signal_v4.py selftest | run")
# --- end part 2 ---
