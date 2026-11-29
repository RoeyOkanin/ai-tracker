"""Daily-level prop simulator (same yardstick for v2.04 alone and v2.04 + second strategy).
Challenge: +10% then +5%, 5% daily (approx. by realized daily P&L x 1.3 for intraday excursions),
10% static max loss, start every 5th day. Funded: 1 year, withdraw 80% of profit above 105K monthly,
breach = equity <= 90K."""
import numpy as np, pandas as pd
A = 100_000.0


def challenge(p, start, horizon=252):
    bal, phase, t0, days = A, 1, start, 0
    tgt = {1: 0.10, 2: 0.05}
    for i in range(start, min(len(p), start + 504)):
        x = p[i]
        if x <= -0.05 * A or bal + x <= 0.90 * A:
            return ("fail", i - start)
        bal += x; days += 1
        if bal >= A * (1 + tgt[phase]) and days >= 4:
            if phase == 2:
                return ("pass", i - start)
            phase, bal, days = 2, A, 0
    return ("open", None)


def funded(p, start, horizon=252, buffer=True):
    bal, paid = A, 0.0
    for i in range(start, min(len(p), start + horizon)):
        m = min(1.0, max(0.25, (bal - 0.90 * A) / (0.10 * A))) if buffer else 1.0
        bal += p[i] * m
        if bal <= 0.90 * A:
            return paid, True
        if (i - start) % 21 == 20 and bal > 1.05 * A:
            w = bal - 1.05 * A; paid += 0.8 * w; bal -= w
    return paid, False


def evaluate(pnl, step=5, fk=0.8):
    p = pnl.values; n = len(p)
    res = [challenge(p, s) for s in range(0, n - 252, step)]
    p12 = np.mean([r[0] == "pass" and r[1] <= 252 for r in res]) * 100
    fail = np.mean([r[0] == "fail" for r in res]) * 100
    med = np.median([r[1] for r in res if r[0] == "pass"]) if any(r[0] == "pass" for r in res) else np.nan
    f = [funded(p * fk, s) for s in range(0, n - 252, step)]
    return dict(pass12=round(p12, 1), fail=round(fail, 1), med=med,
                funded_yr=round(np.mean([x[0] for x in f])), breach=round(np.mean([x[1] for x in f]) * 100, 1))
