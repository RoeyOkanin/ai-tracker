import numpy as np, pandas as pd
from lib import ROOT, V, report
from dsim import evaluate
df = pd.read_csv(ROOT / "QQQ_5m.csv.gz"); df["ts"] = pd.to_datetime(df.ts, utc=True).dt.tz_convert("America/New_York"); df = df.set_index("ts")
df["m"] = df.index.hour * 60 + df.index.minute; df["d"] = df.index.date
rth = df[(df.m >= 570) & (df.m < 960)]; g = rth.groupby("d")
D = pd.DataFrame(dict(h=g.high.max(), l=g.low.min(), c=g.close.last(), n=g.size())); D = D[D.n > 50]
ibs = (D.c - D.l) / (D.h - D.l)
def px_last_before(mm):  # last close of bars starting < mm on each date (extended hours included)
    x = df[df.m < mm]; return x.groupby("d").close.last()
idx = pd.to_datetime(D.index); fri = pd.Series(idx.dayofweek == 4, D.index)
for em in [960, 965, 970, 975, 990]:
    pe = px_last_before(em).reindex(D.index)
    for xm in [960, 970]:
        px = px_last_before(xm).reindex(D.index).shift(-1)
        ret = (px / pe - 1 - 0.00045).where((ibs < 0.25) & ~fri, 0.0).shift(1); ret.index = pd.to_datetime(ret.index)
        ret = ret.reindex(V.index).fillna(0)
        report(f"entry {em//60}:{em%60:02d} exit {xm//60}:{xm%60:02d}", ret)
print("---- combo, entry 16:05 exit 16:10")
pe = px_last_before(965).reindex(D.index); px = px_last_before(970).reindex(D.index).shift(-1)
m = V.index >= "2022-01-01"
for cm in [1, 2]:
    ret = (px / pe - 1 - 0.00045 * cm).where((ibs < 0.25) & ~fri, 0.0).shift(1); ret.index = pd.to_datetime(ret.index); ret = ret.reindex(V.index).fillna(0)
    for N in [7e4, 1e5]:
        C = V * 0.8 + ret * N
        print(f"cost x{cm} N {N/1e3:.0f}K", evaluate(C), "| 2022+", evaluate(C[m], step=3), "| $/yr", round(C.sum() / 10.9), "worst yr", round(C.groupby(C.index.year).sum().min()))
print("V10", evaluate(V), "2022+", evaluate(V[m], step=3))
