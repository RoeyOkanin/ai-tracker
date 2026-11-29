import pandas as pd, numpy as np
from lib import ROOT, report
from intraday import session_frame, noise_band
df = pd.read_csv(ROOT / "QQQ_5m.csv.gz"); df["ts"] = pd.to_datetime(df.ts, utc=True); df = df.set_index("ts")
b = df.rename(columns=dict(open="o", high="h", low="l", close="c", volume="v")).resample("15min").agg(
    {"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}).dropna()
x = session_frame(b, "America/New_York", 570, 960)
r = noise_band(x, 570, 960, cost=0.0002, first_after=30, last_entry_before=30)
report("QQQ noise 15m (sanity vs V)", r)
