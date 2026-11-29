import numpy as np, pandas as pd
from lib import etf_daily, V
from dsim import evaluate
NIGHT, SPREAD = 0.00025, 0.0001
D = etf_daily("QQQ"); ibs = (D.c1555 - D.l) / (D.h - D.l); fri = D.index.dayofweek == 4
r = (D.c.shift(-1) / D.c1555 - 1 - NIGHT - 2 * SPREAD).where((ibs < 0.25) & ~fri, 0.0).shift(1)
r = r.reindex(V.index).fillna(0)
print("V alone", evaluate(V))
for N in [50e3, 100e3, 150e3, 200e3]:
    s2 = r * N
    print(f"IBS alone N={N/1e3:.0f}K $/yr {s2.sum()/10.9:,.0f}", evaluate(s2))
    print(f"  V+IBS N={N/1e3:.0f}K", evaluate(V + s2))
for k, N in [(0.8, 100e3), (0.8, 150e3), (0.7, 200e3)]:
    print(f"  V*{k}+IBS {N/1e3:.0f}K", evaluate(V * k + r * N))
