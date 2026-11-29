import numpy as np, pandas as pd
from lib import V, report, etf_daily
from dsim import evaluate
d = pd.read_csv("/home/claude/ai-tracker/data/prop2/daily_yf.csv.gz", parse_dates=["Date"])
def ibs_r(sym, th=0.25, cost=0.00045):
    x = d[d.sym == sym].set_index("Date").sort_index(); x = x[x.High > x.Low]
    ibs = (x.Close - x.Low) / (x.High - x.Low); fri = x.index.dayofweek == 4
    return (x.Close.shift(-1) / x.Close - 1 - cost).where((ibs < th) & ~fri, 0.0).shift(1).reindex(V.index).fillna(0)
D = etf_daily("QQQ"); ib = (D.c1555 - D.l) / (D.h - D.l); fri = D.index.dayofweek == 4
q = (D.c.shift(-1) / D.c1555 - 1 - 0.00045).where((ib < 0.25) & ~fri, 0.0).shift(1).reindex(V.index).fillna(0)
g = ibs_r("GC=F"); s = ibs_r("SI=F")
report("QQQ IBS", q); report("Gold IBS", g); report("Silver IBS", s)
print("corr q-g", round(q.corr(g), 2))
report("QQQ+Gold IBS", q + g)
for nm, x in [("q100", q * 1e5), ("q100+g100", q * 1e5 + g * 1e5), ("q80+g80", (q + g) * 8e4)]:
    print(nm, "V*0.8+", evaluate(V * 0.8 + x))
