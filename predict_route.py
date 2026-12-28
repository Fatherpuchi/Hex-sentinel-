#!/usr/bin/env python3
"""predict_route_v1: coin or stock? Usage: selftest | check NAME..."""
import sys, urllib.error, urllib.request
import stocks

SPOT = "https://api.binance.com/api/v3/ticker/price?symbol=%s"
FUT = "https://fapi.binance.com/fapi/v1/ticker/price?symbol=%s"

def listed(url):
    try:
        urllib.request.urlopen(url, timeout=15).read()
        return True
    except urllib.error.HTTPError as e:
        if e.code == 400:
            return False
        raise

def is_stock(name, meta=None, has=listed):
    name = name.upper()
    if name.endswith("USDT"):
        return False
    if "." in name or name + "USDT" in (meta or stocks.meta)():
        return True
    return not (has(SPOT % (name + "USDT")) or has(FUT % (name + "USDT")))

def stock(name):
    if not is_stock(name):
        return False
    print("\n%s is not a crypto coin here, so this is a stock paper call." % name)
    stocks.predict(name)
    try:
        import stocks_ai
        stocks_ai.ask(name)
    except Exception as e:
        print("AI: unavailable (%s)" % type(e).__name__)
    return True

def selftest():
    def meta():
        return {"AAPLUSDT": 1}
    def has(url):
        return url == SPOT % "BNBUSDT"
    got = [is_stock(n, meta, has) for n in ("bnb", "aapl", "mtn", "mtn.jo", "ethusdt")]
    ok = got == [False, True, True, True, False]
    print("predict_route selftest: %s" % ("all passed" if ok else "FAIL %s" % got))
    return 0 if ok else 1

if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["selftest"]:
        sys.exit(selftest())
    for n in a[1:]:
        print(n.upper(), "->", "stock" if is_stock(n) else "coin")
