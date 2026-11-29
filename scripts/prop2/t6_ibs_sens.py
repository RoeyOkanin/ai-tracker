import numpy as np, pandas as pd
from lib import etf_daily, V, report
from dsim import evaluate
D = etf_daily("QQQ"); ibs = (D.c1555 - D.l) / (D.h - D.l); fri = D.index.dayofweek == 4
def ibs_r(th=0.25, night=0.00025, spread=0.0001, nofri=True):
    sig = (ibs < th) & (~fri if nofri else True)
    return (D.c.shift(-1) / D.c1555 - 1 - night - 2 * spread).where(sig, 0.0).shift(1).reindex(V.index).fillna(0)
print("V*0.8 alone", evaluate(V * 0.8))
for nm, r in [("base", ibs_r()), ("2x cost", ibs_r(night=0.0005, spread=0.0002)), ("th0.2", ibs_r(0.2)), ("th0.3", ibs_r(0.3))]:
    report("IBS " + nm, r)
    print("   V*0.8+IBS100K", evaluate(V * 0.8 + r * 1e5))
# last 3 years only
r = ibs_r(); m = V.index >= "2023-01-01"
print("2023+ V*0.8", evaluate(V[m] * 0.8, step=3), "\n2023+ combo", evaluate(V[m] * 0.8 + r[m] * 1e5, step=3))
