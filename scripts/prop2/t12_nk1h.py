import pandas as pd, numpy as np
from load24 import load24; from intraday import session_frame, noise_band; from lib import V
sh = lambda s: s.mean() / s.std() * np.sqrt(252)
def yf1h(name):
    d = pd.read_csv(f"/home/claude/ai-tracker/data/prop2/yf1h_{name}.csv.gz")
    d["ts"] = pd.to_datetime(d.Datetime, utc=True); d = d.set_index("ts")
    return d.rename(columns=dict(Open="o", High="h", Low="l", Close="c", Volume="v"))[["o", "h", "l", "c", "v"]]
# 1) Dukascopy resampled to 1h, 2016-22: does 1h keep the edge?
b = load24("JPNIDXJPY").resample("60min").agg({"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}).dropna()
x = session_frame(b, "Asia/Tokyo", 540, 900)
for fa in [60, 120]:
    r = noise_band(x, 540, 900, cost=0.00015, first_after=fa, step=60, vwap=False, last_entry_before=60, bar=60)
    print("duka 1h fa", fa, "Sh", round(sh(r), 2), "days", len(r), (r.groupby(r.index.year).sum()*100).round(1).to_dict())
# 2) yfinance ^N225 1h 2023-11..2026-11 (cash index)
y = yf1h("N225"); x = session_frame(y, "Asia/Tokyo", 540, 930)
for fa in [60, 120]:
    r = noise_band(x, 540, 930, cost=0.00015, first_after=fa, step=60, vwap=False, last_entry_before=60, bar=60)
    rv = r.reindex(V.index).dropna()
    print("yf N225 1h fa", fa, "Sh", round(sh(r), 2), "days", len(r), (r.groupby(r.index.year).sum()*100).round(1).to_dict(), "corr V", round(rv.corr(V.reindex(rv.index)), 3))
