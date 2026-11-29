import sys, pandas as pd
from load24 import load24; from intraday import session_frame, noise_band; from lib import report
sym = sys.argv[1]; tz = sys.argv[2]; o = int(sys.argv[3]); c = int(sys.argv[4]); cost = float(sys.argv[5])
b = load24(sym)
print(sym, b.index[0], b.index[-1], len(b), "price", b.c.iloc[-1])
x = session_frame(b, tz, o, c)
for fa, step in [(30, 30), (60, 30), (30, 60)]:
    for vw in [True, False]:
        r = noise_band(x, o, c, cost=cost, first_after=fa, step=step, vwap=vw, last_entry_before=30)
        report(f"{sym} noise fa{fa} st{step} vwap{int(vw)}", r)
