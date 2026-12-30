#!/usr/bin/env python3
"""signal_v5: 105 rules x 51 filter sets x 2 sides. Pick on the 40 old coins before
2025-07-01, judge on 60 never-downloaded coins after it. Usage: selftest | run"""
import calendar, json, os, random, sys
import signal_v3 as s3
import signal_v4 as s4
HERE = os.path.dirname(os.path.abspath(__file__))
NEW = os.path.join(HERE, "signal_v5_new.json")
OUT = os.path.join(HERE, "signal_v5_result.txt")
LISTED = calendar.timegm((2024, 1, 1, 0, 0, 0)) * 1000
KEEP = [("fbrk20", -1, "btcdown"), ("rev3_0.05", -1, "btcdown"), ("rev3_0.05", 1, "lovol"), ("fvol3", -1, "fpos")]
class Others(dict):
    def values(self):
        return [v for k, v in self.items() if k != "BTCUSDT"]
def choose(info, used):
    got = [(x["onboardDate"], x["symbol"]) for x in info["symbols"]
           if x.get("contractType") == "PERPETUAL" and x.get("quoteAsset") == "USDT" and x.get("status") == "TRADING"
           and x.get("underlyingType") == "COIN" and x["onboardDate"] < LISTED
           and x["symbol"] not in used and x["symbol"].replace("1000", "", 1) not in used]
    return [sym for _, sym in sorted(got)[:60]]
def by_day(rows):
    out = {}
    for d, move, keys, on, x in rows:
        one = on[1:]
        pairs = [a + "+" + b for i, a in enumerate(one) for b in one[i + 1:]]
        out.setdefault(d, []).append((d, move, keys, on + pairs, None))
    return out
def line(A, J, key):
    a, j = s4.stat(A, key), s4.stat(J, key)
    mark = "TOO FEW" if j[0] < 100 else "DROP" if j[1] < 55 or j[1] <= j[2] else "PASS" if j[1] >= 65 else "STAYS"
    return "%s %s [%s] %s\n  new %.1fv%.0f (%dd) net %+.2f%% old %.0fv%.0f" % (
        "BUY" if key[1] > 0 else "SELL", key[0], key[2], mark, j[1], j[2], j[0], j[3], a[1], a[2])
def report(old, new):
    old = s4.merge({}, old)
    days = by_day(s4.rows(old))
    a = sorted(d for d in days if d < s3.SPLIT)
    A, H1, H2 = (s4.tally(days, x) for x in (a, a[:len(a) // 2], a[len(a) // 2:]))
    data = Others(s4.merge({}, new), BTCUSDT=old["BTCUSDT"])
    fresh = by_day(s4.rows(data))
    J = s4.tally(fresh, [d for d in fresh if d >= s3.SPLIT])
    lines = ["%d strategies, judged on %d new coins" % (len(A[0]), len(new)), "THE FOUR ON RECORD:"]
    lines += [line(A, J, k) for k in KEEP]
    for sgn in (1, -1):
        good, seen = [], set()
        for key in A[0]:
            n, acc, mkt, _ = s4.stat(A, key)
            if key[1] == sgn and n >= 100 and all(s4.stat(H, key)[0] and s4.stat(H, key)[1] > s4.stat(H, key)[2]
                                                   for H in (H1, H2)):
                good.append((acc - mkt, key))
        lines.append("TOP %s:" % ("BUY" if sgn > 0 else "SELL"))
        for _, key in sorted(good, reverse=True):
            if key[0] not in seen and len(seen) < 5:
                seen.add(key[0])
                lines.append(line(A, J, key))
    return lines
def run():
    with open(s3.CACHE) as fh:
        old = {k: v for k, v in json.load(fh).items() if v}
    new = {}
    if os.path.exists(NEW):
        with open(NEW) as fh:
            new = json.load(fh)
    new["_list"] = new.get("_list") or choose(s3.get("/fapi/v1/exchangeInfo", {}), set(old))
    for i, sym in enumerate(new["_list"]):
        if sym not in new:
            new[sym] = s3.fetch(sym)
            with open(NEW, "w") as fh:
                json.dump(new, fh)
            print("  new coin %d/%d %s" % (i + 1, len(new["_list"]), sym), flush=True)
    print("testing about 10,700 strategies, several minutes...", flush=True)
    lines = report(old, {k: v for k, v in new.items() if k != "_list" and v})
    with open(OUT, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))
def selftest():
    bad = []
    def ok(name, cond):
        cond or bad.append(name)
    def x(sym, kind="COIN", when=0):
        return {"symbol": sym, "contractType": "PERPETUAL", "quoteAsset": "USDT", "status": "TRADING",
                "underlyingType": kind, "onboardDate": when}
    info = {"symbols": [x("AUSDT"), x("BUSDT"), x("1000CUSDT"), x("DUSDT", "INDEX"), x("EUSDT", when=LISTED)]}
    ok("choose", choose(info, {"BUSDT", "CUSDT"}) == ["AUSDT"])
    ok("pairs", by_day([(1, 0.1, [], ["all", "up", "hivol"], 0)])[1][0][3] == ["all", "up", "hivol", "up+hivol"])
    def coin(seed):
        rng, c, last = random.Random(seed), {s3.SPLIT - 500: 100.0}, 0.02
        for d in range(s3.SPLIT - 499, s3.SPLIT + 300):
            last = -0.8 * last + rng.uniform(-0.01, 0.01)
            c[d] = c[d - 1] * (1 + last)
        return {"c": c, "v": {d: 1.0 + rng.random() for d in c}, "f": {d: rng.random() - 0.5 for d in c}}
    lines = report({"BTCUSDT": coin(1), "BUSDT": coin(2)}, {"N%d" % i: coin(10 + i) for i in range(3)})
    ok("count", int(lines[0].split()[0]) > 3000 and "3 new coins" in lines[0])
    ok("finds_planted", any(" PASS\n" in t for t in lines))
    ok("four", lines[1] == "THE FOUR ON RECORD:" and "fbrk20 [btcdown]" in lines[2])
    print("signal_v5 selftest: %s" % ("FAIL " + " ".join(bad) if bad else "all passed"))
    return 1 if bad else 0
if __name__ == "__main__":
    if sys.argv[1:] == ["selftest"]:
        sys.exit(selftest())
    run() if sys.argv[1:] == ["run"] else print("usage: signal_v5.py selftest | run")
