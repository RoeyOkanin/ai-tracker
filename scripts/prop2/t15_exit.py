import numpy as np, pandas as pd
from lib import ROOT, V, report
from dsim import evaluate
df = pd.read_csv(ROOT / "QQQ_5m.csv.gz"); df["ts"] = pd.to_datetime(df.ts, utc=True).dt.tz_convert("America/New_York"); df = df.set_index("ts")
m = df.index.hour * 60 + df.index.minute
r = df[(m >= 570) & (m < 960)].copy(); r["m"] = r.index.hour * 60 + r.index.minute; r["d"] = r.index.date
g = r.groupby("d")
def px_at(mm):  # close of bar starting at mm
    return r[r.m == mm].groupby("d").close.last()
D = pd.DataFrame(dict(h=g.high.max(), l=g.low.min(), o=g.open.first(), c=g.close.last(), n=g.size()))
D = D[D.n > 50]
# range up to 15:55 bar start (= decision at 15:55 bar close is 16:00); use bars through 15:50 bar (ends 15:55)
sub = r[r.m <= 950]; gs = sub.groupby("d")
D["h1"], D["l1"], D["c1"] = gs.high.max(), gs.low.min(), gs.close.last()
for e, nm in [(955, "entry 16:00 (15:55 bar close)"), (950, "entry 15:55")]:
    pe = px_at(e)
    ibs = (D.c1 - D.l1) / (D.h1 - D.l1)
    for xm, xn in [(570, "exit 09:35"), (595, "exit 10:00"), (950, "exit 15:55")]:
        px = px_at(xm).shift(-1).reindex(D.index)
        idx = pd.to_datetime(D.index); fri = pd.Series(idx.dayofweek == 4, D.index)
        for th in [0.2, 0.25]:
            sig = (ibs < th) & ~fri
            ret = (px / pe.reindex(D.index) - 1 - 0.00045).where(sig, 0.0).shift(1)
            ret.index = pd.to_datetime(ret.index)
            ret = ret.reindex(V.index).fillna(0)
            p = report(f"{nm[:11]} {xn} th{th}", ret)
            if th == 0.25 and e == 955:
                print("     V*0.8+100K", evaluate(V * 0.8 + ret * 1e5))
