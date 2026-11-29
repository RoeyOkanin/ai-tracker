"""Gold IBS with an EA-implementable day: range from 18:00 NY (prev day) to the 15:45 bar close (=15:55-ish), entry at that
close, exit next day same time. Dukascopy XAUUSD 15m BID (2019-04..2025-08, gaps)."""
import numpy as np, pandas as pd
from load24 import load24; from lib import V
sh = lambda s: s.mean() / s.std() * np.sqrt(252)
b = load24("XAUUSD").tz_convert("America/New_York")
m = b.index.hour * 60 + b.index.minute
tday = (b.index + pd.Timedelta(hours=6)).date   # 18:00 NY starts the next trading day
b = b.assign(td=tday, m=m)
for cut in [945, 900, 780]:   # 15:45 bar (ends 16:00), 15:00, 13:00
    x = b[(b.m < cut) | (b.m >= 1080)]
    g = x.groupby("td")
    D = pd.DataFrame(dict(h=g.h.max(), l=g.l.min(), c=g.c.last(), n=g.size()))
    D = D[D.n > 60]; D.index = pd.to_datetime(D.index)
    ibs = (D.c - D.l) / (D.h - D.l); fri = D.index.dayofweek == 4
    nxt = D.c.shift(-1); gap_ok = (D.index.to_series().shift(-1) - D.index.to_series()).dt.days <= 3
    for th in [0.2, 0.25, 0.3]:
        r = (nxt / D.c - 1 - 0.00045).where((ibs < th) & ~fri & gap_ok, 0.0).shift(1).dropna()
        yrs = (r.groupby(r.index.year).sum() * 100).round(1).to_dict()
        rv = r.reindex(V.index).dropna()
        print(f"cut {cut} th {th}: Sh {sh(r):.2f} trades {(r!=0).sum()} corr V {rv.corr(V.reindex(rv.index)):+.2f} yrs% {yrs}")
# compare with GC=F on same dates
d = pd.read_csv("/home/claude/ai-tracker/data/prop2/daily_yf.csv.gz", parse_dates=["Date"]); x = d[d.sym == "GC=F"].set_index("Date")
x = x[(x.index >= "2019-05-01") & (x.index <= "2025-08-01")]; ibs = (x.Close - x.Low) / (x.High - x.Low)
r = (x.Close.shift(-1) / x.Close - 1 - 0.00045).where((ibs < 0.25) & (x.index.dayofweek != 4), 0.0).shift(1).dropna()
print("GC=F same period th0.25 Sh", round(sh(r), 2))
