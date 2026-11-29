import numpy as np, pandas as pd
from lib import etf_daily, report, V
NIGHT, SPREAD = 0.00025, 0.0001
out = {}
for sym in ["QQQ", "SPY"]:
    D = etf_daily(sym)
    ibs = (D.c1555 - D.l) / (D.h - D.l)
    fri = D.index.dayofweek == 4
    nxt_c = D.c.shift(-1)
    for th in [0.1, 0.15, 0.2, 0.25, 0.3]:
        sig = (ibs < th) & ~fri
        r = (nxt_c / D.c1555 - 1 - NIGHT - 2 * SPREAD).where(sig, 0.0).shift(1)
        p = report(f"{sym} IBS<{th} noFri", r)
        out[(sym, th)] = r
    # entry 15:55, exit next day 10:00? use next open instead
    sig = (ibs < 0.2) & ~fri
    r = (D.o.shift(-1) / D.c1555 - 1 - NIGHT - 2 * SPREAD).where(sig, 0.0).shift(1)
    report(f"{sym} IBS<0.2 noFri exit open", r)
b = out[("QQQ", 0.2)].fillna(0) + out[("SPY", 0.2)].fillna(0)
report("basket QQQ+SPY IBS0.2", b)
r = out[("QQQ", 0.2)].fillna(0)
nz = r[r != 0]
print("QQQ IBS trades", len(nz), "win", round((nz > 0).mean(), 3), "avg %", round(nz.mean() * 100, 3), "per yr", round(len(nz) / 10.9))
print(nz.groupby(nz.index.year).agg(['count', 'sum']).round(3))
