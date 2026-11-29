"""Daily $ P&L of EA v2.04 logic at $10/pt (cap 1, x1.5 below MA50, no 12:00/14:00 entries,
skip day after a win > 167 pts x $/pt, 5-pt cost). Uses goal70/sim.py (branch 97vlk0)."""
import sys, pandas as pd
sys.path.insert(0, "/home/claude/prop/scripts/prop/goal70")
from sim import build, build_mult, regime_series
Dd = regime_series(); below50 = Dd.below50.to_dict()
days = build_mult(build("b12_14", cap=1.0), {d: (1.5 if v else 1.0) for d, v in below50.items()})
X = 10.0; rows = []; prev = 0.0
for d, trs in days:
    skip = prev > 167 * X
    pnl = 0.0 if skip else sum(t[0] for t in trs) * X
    rows.append((d, pnl, 0 if skip else len(trs))); prev = pnl
s = pd.DataFrame(rows, columns=["date", "pnl", "n"]).set_index("date")
s.to_csv(sys.argv[1])
y = s.pnl.groupby(pd.to_datetime(s.index).year).sum()
print(y.round(0).to_dict()); print("avg/yr", round(s.pnl.sum() / (len(s) / 252)), "days", len(s), "sd", round(s.pnl.std()))
