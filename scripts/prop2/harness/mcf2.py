"""Funded-account proxy Monte Carlo (real code via driver2): monthly starts 2016-04..2025-11, 100K, target off,
buffer scaling on, FTMO limits (breaches confirmed with 1-second ticks), 12 months (or until the data ends). Dead = FTMO breach, or stuck near the floor
(final balance < 91K: the EAs can no longer open a trade). usage: python3 mcf2.py NAME [ea=both|imom] [args...]"""
import subprocess, sys, datetime as dt, re, concurrent.futures as cf, json, os
B = os.path.dirname(os.path.abspath(__file__)) + "/build/"
name = sys.argv[1]; extra = sys.argv[2:]
ea = next((a.split("=", 1)[1] for a in extra if a.startswith("ea=")), "both")
extra = [a for a in extra if not a.startswith("ea=")]
END = dt.date(2026, 11, 19); DAYS = int(os.environ.get("DAYS", "365"))
def run(start, dense=False):
    to = min(END, start + dt.timedelta(days=DAYS))
    cmd = [B + "driver2", f"ea={ea}", f"bars={B}bars_cfd24.csv", f"from={start}", f"to={to}", "tstep=60", "quiet=1",
           "spread_bp=1.2", "slip_bp=0.8", "stop_on_ftmo=1", "in.InpTargetPct=0", "ib.InpTargetPct=0",
           "in.InpLogCsv=false", "ib.InpLogCsv=false", "in.InpDollarsPerPoint=8", "in.InpBufferScaling=true",
           "ib.InpBufferScaling=true"] + extra + (["dense=1"] if dense else [])
    out = subprocess.run(cmd, capture_output=True, text=True).stdout
    m = re.search(r"RESULT (\S+) (\S+ \S+|-) balance=([\d.]+) days=(\d+)", out)
    me = re.search(r"minEq=([\d.]+)", out); rk = re.search(r"RISK max_excess=([\d.]+)", out)
    if not m: return dict(start=str(start), res="ERROR", bal=0, mineq=0, full=False, risk=None)
    # a breach on 5-tick bars is re-run with 1-second ticks (dense=1) and that result counts (as in fuzz2.py / mc2.py)
    if m.group(1).startswith("FAIL") and not dense and not any(a.startswith("dense=") for a in extra): return run(start, dense=True)
    return dict(start=str(start), res=m.group(1), bal=float(m.group(3)), mineq=float(me.group(1)) if me else 0,
                full=(to - start).days >= DAYS, risk=float(rk.group(1)) if rk else 0.0)
starts = []
for y in range(2016, 2026):
    for mo in range(1, 13):
        d = dt.date(y, mo, 1)
        if d < dt.date(2016, 4, 1) or d > dt.date(2025, 11, 1): continue
        while d.weekday() >= 5: d += dt.timedelta(days=1)
        starts.append(d)
with cf.ThreadPoolExecutor(int(os.environ.get("JOBS", "4"))) as ex: rows = list(ex.map(run, starts))
json.dump(rows, open(B + f"mcf_{name}.json", "w"), indent=0)
full = [r for r in rows if r["full"]]
dead = [r for r in full if r["res"].startswith("FAIL") or r["bal"] < 91000]
pnl = sorted(r["bal"] - 100000 for r in full)
print(f"{name}: full_years={len(full)} dead={len(dead)} ({100*len(dead)/len(full):.0f}%) [{' '.join(r['start'][:7] for r in dead)}] "
      f"mean_pnl={sum(pnl)/len(pnl):.0f} median={pnl[len(pnl)//2]:.0f} p10={pnl[len(pnl)//10]:.0f} "
      f"worst_minEq={min(r['mineq'] for r in full):.0f} errors={sum(r['res']=='ERROR' for r in rows)} max_risk_excess={max((r['risk'] or 0) for r in rows):.2f}")
