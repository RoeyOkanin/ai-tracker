"""Generic Concretum-style noise-band intraday momentum on 15-min bars of a 24h instrument,
restricted to a local session [open, close). Returns daily return series (fraction of price,
vol-targeted like v2.04: size = min(cap, 1.2%/sd14), cost per trade in fraction)."""
import numpy as np, pandas as pd


def session_frame(b, tz, open_hm, close_hm):
    x = b.tz_convert(tz)
    m = x.index.hour * 60 + x.index.minute
    x = x[(m >= open_hm) & (m < close_hm)].copy()
    x["date"] = x.index.date
    x["m"] = x.index.hour * 60 + x.index.minute
    return x


def noise_band(x, open_hm, close_hm, lookback=14, step=30, cost=0.0001, vt=0.012, cap=1.0, first_after=30,
               last_entry_before=60, vwap=True, mult=1.0, bar=15):
    days = sorted(x.date.unique()); g = {d: v for d, v in x.groupby("date")}
    nbar = (close_hm - open_hm) // bar
    mv, rows, prev_close, dret = {}, {}, None, []
    for d in days:
        v = g[d]
        if len(v) < nbar * 0.8:
            continue
        mv[d] = pd.Series(np.abs(v.c.values / v.o.values[0] - 1), index=v.m.values).groupby(level=0).last()
        rows[d] = v
    dd = sorted(rows); out = {}
    closes = pd.Series({d: rows[d].c.values[-1] for d in dd})
    rets = closes.pct_change(); sd = rets.rolling(14).std().shift(1)
    for i, d in enumerate(dd):
        if i < lookback + 1:
            continue
        v = rows[d]; pc = closes.iloc[i - 1]
        sig = pd.concat([mv[dd[j]] for j in range(i - lookback, i)], axis=1).mean(axis=1) * mult
        o = v.o.values[0]; ub0, lb0 = max(o, pc), min(o, pc)
        cl = v.c.values; vol = np.maximum(v.v.values, 1e-9); mm = v.m.values
        pv = np.cumsum(cl * vol) / np.cumsum(vol)
        size = min(cap, vt / sd.iloc[i]) if np.isfinite(sd.iloc[i]) and sd.iloc[i] > 0 else 0
        pos, entry, pnl, n = 0, 0.0, 0.0, 0
        for k in range(len(v)):
            s = sig.get(mm[k], np.nan)
            end_m = mm[k] + bar
            if np.isnan(s):
                continue
            ub, lb = ub0 * (1 + s), lb0 * (1 - s)
            last = end_m >= close_hm
            if pos and ((end_m - open_hm) % step == 0 or last):
                stop = (max(ub, pv[k]) if vwap else ub) if pos == 1 else (min(lb, pv[k]) if vwap else lb)
                if last or (pos == 1 and cl[k] < stop) or (pos == -1 and cl[k] > stop):
                    pnl += pos * (cl[k] / entry - 1) - cost; pos = 0
            if (not pos and not last and (end_m - open_hm) % step == 0 and end_m - open_hm >= first_after
                    and close_hm - end_m >= last_entry_before):
                if cl[k] > ub: pos, entry, n = 1, cl[k], n + 1
                elif cl[k] < lb: pos, entry, n = -1, cl[k], n + 1
        if pos:
            pnl += pos * (cl[-1] / entry - 1) - cost
        out[pd.Timestamp(d)] = pnl * size
    return pd.Series(out)
