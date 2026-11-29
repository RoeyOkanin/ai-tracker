"""Impact of sharing the stop budget (4.75% of 100K) between v2.05 and IBS, using trade-level MAE.
- v2.05 on IBS-hold days: its server stop = 4.75% room - IBS risk (IBS risk = 4% of 70K, more if IBS is in profit).
- IBS entries after a v2.04 loss the same FTMO day: stop = min(4%, (4750 + day pnl) / 70K) until the new FTMO day."""
import sys, numpy as np, pandas as pd
sys.path.insert(0, "/home/claude/prop/scripts/prop/goal70")
from sim import build, build_mult, regime_series
from lib import ROOT, V
Dd = regime_series(); below50 = Dd.below50.to_dict()
days = dict(build_mult(build("b12_14", cap=1.0), {d: (1.5 if v else 1.0) for d, v in below50.items()}))
X = 8.0; N = 70000.0; ROOM = 4750.0
df = pd.read_csv(ROOT / "QQQ_5m.csv.gz"); df["ts"] = pd.to_datetime(df.ts, utc=True).dt.tz_convert("America/New_York"); df = df.set_index("ts")
df["m"] = df.index.hour * 60 + df.index.minute; df["d"] = df.index.date
rth = df[(df.m >= 570) & (df.m < 960)]; g = rth.groupby("d")
D = pd.DataFrame(dict(h=g.high.max(), l=g.low.min(), c=g.close.last(), n=g.size())); D = D[D.n > 50]
ibs = (D.c - D.l) / (D.h - D.l)
dl = list(D.index)
v8 = (V * 0.8)
dv = {d.date(): v for d, v in v8.items()}
rows = []
dv_delta = 0.0; n_v_hit = 0; n_v_days = 0
for i, d in enumerate(dl[:-1]):
    if ibs[d] >= 0.25 or pd.Timestamp(d).dayofweek == 4: continue
    nd = dl[i + 1]
    a = df[(df.d == d) & (df.m < 965)]; entry = a.close.iloc[-1]
    hold1 = df[(df.d == d) & (df.m >= 965)]                    # entry day after 16:05 (same FTMO day until 18:00)
    hold2 = df[(df.d == nd) & (df.m < 970)]
    hold = pd.concat([hold1, hold2]); ex = hold.close.iloc[-1]
    # IBS stop on the entry day: room left after v2.04's P&L that day (FTMO day = 18:00 NY prev .. 18:00 NY)
    pl_v = dv.get(d, 0.0)
    stop1 = min(0.04, max(0.0, (ROOM + min(0.0, pl_v)) / N))
    lo1 = hold1.low.min() / entry - 1 if len(hold1) else 0
    lo2 = hold2.low.min() / entry - 1 if len(hold2) else 0
    ret = ex / entry - 1
    if stop1 < 0.01: r_alt = 0.0; why = "skip"                 # EA: no entry if the room allows < 1%
    elif lo1 < -stop1: r_alt = -stop1; why = "hit1"
    elif lo2 < -0.04: r_alt = -0.04; why = "hit2"
    else: r_alt = ret; why = ""
    rows.append((d, ret, r_alt, why, stop1))
    # v2.05 on the hold day nd: its stop = ROOM + ibs floating at its entry - ibs risk to stop  ~= ROOM - 0.04*N (independent of price)
    trs = days.get(nd, [])
    if trs:
        n_v_days += 1
        budget = ROOM - 0.04 * N + min(0.0, 0.0)
        for t in trs:
            pnl, mae = t[0] * X, -t[1] * X
            if mae > budget:
                n_v_hit += 1; dv_delta += (-budget) - pnl
R = pd.DataFrame(rows, columns=["d", "ret", "alt", "why", "stop1"])
print("IBS trades", len(R), "| entry-day stop < 4%:", int((R.stop1 < 0.04).sum()), "| skipped (room < 1%):", int((R.why == "skip").sum()),
      "| stop hit day 1:", int((R.why == "hit1").sum()), "| 4% stop hit later:", int((R.why == "hit2").sum()))
print(f"IBS total return: free {R.ret.sum()*100:.1f}%  with shared budget {R.alt.sum()*100:.1f}%  -> $ at 70K: {R.ret.sum()*N:,.0f} vs {R.alt.sum()*N:,.0f}")
print(f"v2.05 on IBS hold days: {n_v_days} days, stop hits {n_v_hit}, P&L change ${dv_delta:,.0f} over 10.9 y (stop budget ${ROOM - 0.04*N:,.0f})")
