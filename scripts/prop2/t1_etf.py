import numpy as np, pandas as pd
from lib import etf_daily, report
NIGHT = 0.00025  # CFD financing per night
SPREAD = 0.0001
for sym in ["QQQ", "SPY", "IWM", "DIA", "GLD"]:
    D = etf_daily(sym)
    ibs = (D.c1555 - D.l) / (D.h - D.l)
    ma200 = D.c.rolling(200).mean()
    nxt_c = D.c.shift(-1); nxt_o = D.o.shift(-1)
    # IBS: buy 15:55 if IBS<0.2, exit next close (P&L booked on exit day)
    sig = (ibs < 0.2)
    r = (nxt_c / D.c1555 - 1 - NIGHT - 2 * SPREAD).where(sig, 0.0).shift(1)
    report(f"{sym} IBS<0.2 next close", r)
    r = (nxt_c / D.c1555 - 1 - NIGHT - 2 * SPREAD).where(sig & (D.c > ma200), 0.0).shift(1)
    report(f"{sym} IBS<0.2 >MA200", r)
    # IBS long/short
    s2 = np.where(ibs < 0.2, 1, np.where(ibs > 0.8, -1, 0))
    r = pd.Series(s2 * (nxt_c / D.c1555 - 1) - (s2 != 0) * (NIGHT + 2 * SPREAD), D.index).shift(1)
    report(f"{sym} IBS L/S", r)
    # overnight long
    r = (nxt_o / D.c - 1 - NIGHT - 2 * SPREAD).shift(1)
    report(f"{sym} overnight long", r)
    # RSI2
    d = D.c.diff(); up = d.clip(lower=0).ewm(alpha=1/2).mean(); dn = (-d.clip(upper=0)).ewm(alpha=1/2).mean()
    rsi = 100 - 100 / (1 + up / dn)
    pos = pd.Series(0.0, D.index); inpos = False
    ma5 = D.c.rolling(5).mean()
    for i in range(len(D)):
        if inpos and D.c.iloc[i] > ma5.iloc[i]: inpos = False
        elif not inpos and rsi.iloc[i] < 10 and D.c.iloc[i] > ma200.iloc[i]: inpos = True
        pos.iloc[i] = float(inpos)
    ret = D.c.pct_change()
    r = pos.shift(1) * ret - pos.shift(1) * NIGHT - pos.diff().abs().shift(0) * SPREAD
    report(f"{sym} RSI2<10 >MA200 exit>MA5", r)
