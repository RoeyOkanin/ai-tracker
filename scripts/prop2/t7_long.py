import numpy as np, pandas as pd
d = pd.read_csv("/home/claude/ai-tracker/data/prop2/daily_yf.csv.gz", parse_dates=["Date"])
sh = lambda x: x.mean() / x.std() * np.sqrt(252) if x.std() > 0 else np.nan
COST = 0.00025 + 0.0002
for sym in ["^NDX", "^GSPC", "^GDAXI", "^N225", "^FTSE", "GC=F", "SI=F", "CL=F", "6E=F", "6J=F", "ZN=F", "BTC-USD"]:
    x = d[d.sym == sym].set_index("Date").sort_index()
    x = x[(x.High > x.Low)]
    ibs = (x.Close - x.Low) / (x.High - x.Low)
    fri = x.index.dayofweek == 4
    out = []
    for th in [0.2, 0.25]:
        r = (x.Close.shift(-1) / x.Close - 1 - COST).where((ibs < th) & ~fri, 0.0).shift(1).dropna()
        per = [sh(r[(r.index >= a) & (r.index < b)]) for a, b in [("1999", "2008"), ("2008", "2016"), ("2016", "2022"), ("2022", "2027")]]
        out.append(f"th{th}: all {sh(r):.2f} | 99-07 {per[0]:.2f} 08-15 {per[1]:.2f} 16-21 {per[2]:.2f} 22-26 {per[3]:.2f}")
    # short side too
    r = (-(x.Close.shift(-1) / x.Close - 1) - COST).where((ibs > 0.8) & ~fri, 0.0).shift(1).dropna()
    out.append(f"short IBS>0.8 all {sh(r):.2f} 22-26 {sh(r[r.index>='2022']):.2f}")
    print(f"{sym:8s}", " || ".join(out))
