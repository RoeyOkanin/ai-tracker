"""Adverse excursions, to size the two server-side stops so that together they fit inside FTMO's daily room."""
import sys, numpy as np, pandas as pd
sys.path.insert(0, "/home/claude/prop/scripts/prop/goal70")
from sim import build, build_mult, regime_series
from lib import ROOT
Dd = regime_series(); below50 = Dd.below50.to_dict()
days = build_mult(build("b12_14", cap=1.0), {d: (1.5 if v else 1.0) for d, v in below50.items()})
X = 8.0
mae = np.array([-t[1] * X for d, trs in days for t in trs])   # t[1] = mae_u (negative = adverse), $ per $1/pt
print("v2.04 @ $8: trades", len(mae))
for th in [1000, 1500, 2000, 2500, 3000, 3500, 4500]:
    print(f"   MAE > ${th}: {np.mean(mae > th) * 100:.2f}%  ({int(np.sum(mae > th))} trades)")
# IBS: entry 16:05 (last close before 16:05), exit next session 16:10, MAE = lowest low in between vs entry
df = pd.read_csv(ROOT / "QQQ_5m.csv.gz"); df["ts"] = pd.to_datetime(df.ts, utc=True).dt.tz_convert("America/New_York"); df = df.set_index("ts")
df["m"] = df.index.hour * 60 + df.index.minute; df["d"] = df.index.date
rth = df[(df.m >= 570) & (df.m < 960)]; g = rth.groupby("d")
D = pd.DataFrame(dict(h=g.high.max(), l=g.low.min(), c=g.close.last(), n=g.size())); D = D[D.n > 50]
ibs = (D.c - D.l) / (D.h - D.l)
days_ = list(D.index)
res = []
for i, d in enumerate(days_[:-1]):
    if ibs[d] >= 0.25 or pd.Timestamp(d).dayofweek == 4: continue
    nd = days_[i + 1]
    a = df[(df.d == d) & (df.m < 965)]
    if not len(a): continue
    entry = a.close.iloc[-1]
    hold = pd.concat([df[(df.d == d) & (df.m >= 965)], df[(df.d == nd) & (df.m < 970)]])
    if not len(hold): continue
    lo = hold.low.min(); ex = hold.close.iloc[-1]
    res.append((d, entry, lo / entry - 1, ex / entry - 1))
R = pd.DataFrame(res, columns=["d", "entry", "mae", "ret"])
print("IBS trades", len(R))
for th in [0.01, 0.015, 0.02, 0.025, 0.03, 0.04]:
    hit = R.mae < -th
    # P&L if a stop at -th had been hit (exit at -th) vs actual
    alt = np.where(hit, -th, R.ret)
    print(f"   MAE < -{th*100:.1f}%: {hit.mean()*100:.2f}% ({hit.sum()})  sum ret actual {R.ret.sum()*100:.1f}%  with stop {alt.sum()*100:.1f}%")
