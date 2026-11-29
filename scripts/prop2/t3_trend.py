import numpy as np, pandas as pd
from lib import etf_daily, report
NIGHT, SPREAD = 0.00025, 0.0002
for sym in ["GLD", "USO", "QQQ", "SPY", "IWM"]:
    D = etf_daily(sym); ret = D.c.pct_change()
    vol = ret.rolling(20).std()
    for f, s in [(20, 100), (50, 200), (10, 50)]:
        pos = np.sign(D.c.rolling(f).mean() - D.c.rolling(s).mean())
        w = (pos * 0.01 / vol).clip(-3, 3)
        r = w.shift(1) * ret - w.shift(1).abs() * NIGHT - w.diff().abs() * SPREAD
        report(f"{sym} MA{f}/{s} L/S voltgt", r)
    for lb in [63, 126, 252]:
        pos = np.sign(D.c / D.c.shift(lb) - 1)
        w = (pos * 0.01 / vol).clip(-3, 3)
        r = w.shift(1) * ret - w.shift(1).abs() * NIGHT - w.diff().abs() * SPREAD
        report(f"{sym} TSMOM{lb} voltgt", r)
