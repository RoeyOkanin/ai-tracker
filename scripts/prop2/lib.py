"""Shared helpers for the second-strategy research."""
import numpy as np, pandas as pd, pathlib
ROOT = pathlib.Path("/home/claude/prop/data/prop")
SP = pathlib.Path("/tmp/claude-0/-home-claude/4cdcab21-d489-53e8-90b9-8412fbdddb62/scratchpad")
V = pd.read_csv(SP / "v204_daily.csv", parse_dates=["date"]).set_index("date").pnl


def etf_daily(sym):
    df = pd.read_csv(ROOT / f"{sym}_5m.csv.gz")
    df["ts"] = pd.to_datetime(df.ts, utc=True).dt.tz_convert("America/New_York")
    df = df.set_index("ts")
    t = df.index.hour * 60 + df.index.minute
    r = df[(t >= 570) & (t < 960)]
    g = r.groupby(r.index.date)
    D = pd.DataFrame(dict(o=g.open.first(), h=g.high.max(), l=g.low.min(), c=g.close.last(),
                          c1555=g.apply(lambda x: x.close[(x.index.hour * 60 + x.index.minute) <= 955].iloc[-1])))
    D.index = pd.to_datetime(D.index)
    return D[g.size() > 50]


def report(name, pnl, risk_scale=True, split="2022-01-01"):
    """pnl: daily $ series (any scale). Scaled to the same daily sd as v2.04 for comparison."""
    p = pnl.reindex(V.index).fillna(0.0)
    if risk_scale and p.std() > 0:
        p = p * V.std() / p.std()
    sh = lambda x: x.mean() / x.std() * np.sqrt(252) if x.std() > 0 else np.nan
    ins, oos = p[p.index < split], p[p.index >= split]
    bad = V <= V.quantile(0.05)
    c = p.corr(V)
    comb = (p + V) / 2
    dd = lambda x: (x.cumsum() - x.cumsum().cummax()).min()
    yrs = p.groupby(p.index.year).sum()
    print(f"{name:34s} Sh {sh(p):5.2f} IS {sh(ins):5.2f} OOS {sh(oos):5.2f} | corr {c:+.2f} | on V worst5% "
          f"{p[bad].mean():+6.0f} (V {V[bad].mean():+.0f}) | V Sh {sh(V):.2f} 50/50 Sh {sh(comb):.2f} "
          f"DD {dd(V):.0f}->{dd(comb):.0f} | +yrs {int((yrs>0).sum())}/{len(yrs)}")
    return p
