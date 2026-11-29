import numpy as np, pandas as pd
exec(open("t8_basket.py").read().split("report(\"QQQ IBS\"")[0])
X = (q + g) * 8e4; Vb = V * 0.8; C = Vb + X
for nm, s in [("V*0.8", Vb), ("IBS basket 80K", X), ("combined", C)]:
    yr = s.groupby(s.index.year).sum()
    dd = (s.cumsum() - s.cumsum().cummax()).min()
    print(f"{nm:16s} $/yr {s.sum()/10.9:8,.0f} worst day {s.min():7,.0f} 1%day {s.quantile(.01):7,.0f} maxDD {dd:8,.0f} worst yr {yr.min():8,.0f}")
    print("   ", yr.round(-2).astype(int).to_dict())
both = (Vb < 0) & (X < 0)
print("days both lose", both.sum(), "of", ((Vb != 0) & (X != 0)).sum(), "overlap days")
print("IBS trades/yr", round(((q != 0).sum() + (g != 0).sum()) / 10.9))
