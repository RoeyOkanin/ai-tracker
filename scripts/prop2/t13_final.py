import numpy as np, pandas as pd
from lib import V, etf_daily, report
from dsim import evaluate
d = pd.read_csv("/home/claude/ai-tracker/data/prop2/daily_yf.csv.gz", parse_dates=["Date"])
def gold(th=0.25, cost=0.00045):
    x = d[d.sym == "GC=F"].set_index("Date").sort_index(); x = x[x.High > x.Low]
    ibs = (x.Close - x.Low) / (x.High - x.Low); fri = x.index.dayofweek == 4
    return (x.Close.shift(-1) / x.Close - 1 - cost).where((ibs < th) & ~fri, 0.0).shift(1).reindex(V.index).fillna(0)
D = etf_daily("QQQ"); ib = (D.c1555 - D.l) / (D.h - D.l); fri = D.index.dayofweek == 4
def qqq(th=0.25, cost=0.00045):
    return (D.c.shift(-1) / D.c1555 - 1 - cost).where((ib < th) & ~fri, 0.0).shift(1).reindex(V.index).fillna(0)
sh = lambda s: s.mean() / s.std() * np.sqrt(252)
print("V $10 alone      ", evaluate(V))
print("V $8 alone       ", evaluate(V * 0.8))
rows = []
for cm in [1, 2]:
    q, g = qqq(cost=0.00045 * cm), gold(cost=0.00045 * cm)
    for vk, N in [(0.8, 6e4), (0.8, 7e4), (0.8, 8e4), (0.7, 1e5), (1.0, 5e4)]:
        C = V * vk + (q + g) * N
        e = evaluate(C)
        print(f"cost x{cm} V*{vk} + IBS {N/1e3:.0f}K each: worst day {C.min():7,.0f} | {e} | OOS22+ Sh {sh(C[C.index>='2022']):.2f} vs V {sh(V[V.index>='2022']):.2f}")
print("---- 2022+ only (start every 3rd day)")
m = V.index >= "2022-01-01"
q, g = qqq(), gold(); q2, g2 = qqq(cost=0.0009), gold(cost=0.0009)
print("V $10      ", evaluate(V[m], step=3)); print("V $8       ", evaluate(V[m] * 0.8, step=3))
print("V8+IBS70K  ", evaluate((V * 0.8 + (q + g) * 7e4)[m], step=3))
print("V8+IBS70K 2xcost", evaluate((V * 0.8 + (q2 + g2) * 7e4)[m], step=3))
y = ((q + g) * 7e4); print("IBS70K $/yr by year", y.groupby(y.index.year).sum().round(-2).astype(int).to_dict())
