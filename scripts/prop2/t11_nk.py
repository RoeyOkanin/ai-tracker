import pandas as pd, numpy as np
from load24 import load24; from intraday import session_frame, noise_band; from lib import V, report
from dsim import evaluate
b = load24("JPNIDXJPY"); x = session_frame(b, "Asia/Tokyo", 540, 900)
r = noise_band(x, 540, 900, cost=0.00015, first_after=60, vwap=False, last_entry_before=30)
r.to_csv("/tmp/claude-0/-home-claude/4cdcab21-d489-53e8-90b9-8412fbdddb62/scratchpad/nk_noise.csv")
# Tokyo date d trades before NY date d -> align on same calendar date
m = (V.index >= "2016-06-01") & (V.index < "2022-02-01")
Vs = V[m]; rs = r.reindex(Vs.index).fillna(0)
print("days nk trades", (rs != 0).sum(), "of", len(rs), "corr", round(rs.corr(Vs), 3), "corr next-day", round(rs.shift(-1).corr(Vs), 3))
sh = lambda s: s.mean() / s.std() * np.sqrt(252)
print("Sh nk", round(sh(rs), 2), "V", round(sh(Vs), 2))
print("yrs", (rs.groupby(rs.index.year).sum() * 100).round(1).to_dict())
for N in [0, 1e5, 2e5, 3e5]:
    print(N, evaluate(Vs * 0.8 + rs * N, step=3))
