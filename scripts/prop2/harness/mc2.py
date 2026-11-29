"""Challenge Monte Carlo for BOTH EAs on one account with the REAL code (driver2): monthly starts 2016-04..2025-11,
phase 1 (10%) then phase 2 (5%), FTMO limits, costs as mc.py; FTMO breaches confirmed with 1-second ticks. usage:
  python3 mc2.py NAME [ea=both|imom] [in.X=..] [ib.Y=..] ...   -> build/mc2_NAME.json + summary line
Both EAs get the phase target (in.InpTargetPct / ib.InpTargetPct); IntradayMomentum $/pt default 8 (in.InpDollarsPerPoint)."""
import subprocess, sys, datetime as dt, re, concurrent.futures as cf, json, os
H = os.path.dirname(os.path.abspath(__file__)) + "/build/"
name = sys.argv[1]
extra = sys.argv[2:]
ea = next((a.split("=", 1)[1] for a in extra if a.startswith("ea=")), "both")
extra = [a for a in extra if not a.startswith("ea=")]
if not any(a.startswith("in.InpDollarsPerPoint=") for a in extra): extra.append("in.InpDollarsPerPoint=8")
END = dt.date(2026, 11, 19)
JOBS = int(os.environ.get("JOBS", "4"))
def run(start, pct, days=365, dense=False):
    to = min(END, start + dt.timedelta(days=days))
    cmd = [H + "driver2", f"ea={ea}", f"bars={H}bars_cfd24.csv", f"from={start}", f"to={to}", "tstep=60", "quiet=1",
           "spread_bp=1.2", "slip_bp=0.8", "stop_on_ftmo=1", f"in.InpTargetPct={pct}", f"ib.InpTargetPct={pct}",
           "in.InpLogCsv=false", "ib.InpLogCsv=false"] + extra + (["dense=1"] if dense else [])
    pr = subprocess.run(cmd, capture_output=True, text=True)
    out = pr.stdout
    m = re.search(r"RESULT (\S+) (\S+ \S+|-) balance=([\d.]+) days=(\d+)", out)
    if not m:
        print("DRIVER ERROR", start, pct, "rc", pr.returncode, pr.stderr[-500:], out[-500:], " ".join(cmd), flush=True)
        return dict(res="ERROR", date=None, bal=0, full_window=False, maxreq=0, risk=None)
    req = re.search(r"max/day all=(\d+)", out)
    rk = re.search(r"RISK max_excess=([\d.]+)", out)
    res, when = m.group(1), m.group(2)
    d = dt.datetime.strptime(when, "%Y.%m.%d %H:%M").date() if when != "-" else None
    full = (to - start).days >= days
    # 5-tick bars jump up to a minute of price at once and can carry the equity past the EA guard and the FTMO limit
    # in one tick: every breach is re-run with 1-second ticks (dense=1) and that result counts (as in fuzz2.py)
    if res.startswith("FAIL") and not dense and not any(a.startswith("dense=") for a in extra): return run(start, pct, days, dense=True)
    return dict(res=res, date=d, bal=float(m.group(3)), full_window=full, maxreq=int(req.group(1)), risk=float(rk.group(1)) if rk else 0.0)
def one(start):
    p1 = run(start, 10)
    r = dict(start=str(start), p1=p1["res"], p1_date=str(p1["date"]), p1_full=p1["full_window"], p1_bal=p1["bal"], maxreq=p1["maxreq"], risk=p1["risk"])
    if p1["res"] == "PASS":
        s2 = p1["date"] + dt.timedelta(days=1)
        p2 = run(s2, 5)
        r.update(p2=p2["res"], p2_date=str(p2["date"]), p2_full=p2["full_window"], p2_bal=p2["bal"], maxreq=max(r["maxreq"], p2["maxreq"]),
                 risk=max(r["risk"] or 0, p2["risk"] or 0))
    return r
starts = []
for y in range(2016, 2026):
    for mo in range(1, 13):
        d = dt.date(y, mo, 1)
        if d < dt.date(2016, 4, 1) or d > dt.date(2025, 11, 1): continue
        while d.weekday() >= 5: d += dt.timedelta(days=1)
        starts.append(d)
with cf.ThreadPoolExecutor(JOBS) as ex:
    rows = list(ex.map(one, starts))
json.dump(rows, open(H + f"mc2_{name}.json", "w"), indent=0)
n = len(rows)
def days(a, b): return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days
passed = [r for r in rows if r.get("p2") == "PASS"]
p12 = sum(1 for r in passed if days(r["start"], r["p2_date"]) <= 365)
fail = sum(1 for r in rows if r["p1"].startswith("FAIL") or str(r.get("p2", "")).startswith("FAIL"))
# a phase that ran out of time below 91K is lost: next to the 90K floor the EAs cannot open a trade any more
# (stop room < their smallest stop), so the account sits there for good. Counted as dead, like an FTMO breach.
stuck = sum(1 for r in rows if (r["p1"] == "TIMEOUT" and r.get("p1_bal", 1e9) < 91000) or (r.get("p2") == "TIMEOUT" and r.get("p2_bal", 1e9) < 91000))
med = sorted(days(r["start"], r["p2_date"]) for r in passed)
print(f"{name}: starts={n} pass_both={len(passed)} ({100*len(passed)/n:.0f}%) pass_within_12m={p12} ({100*p12/n:.0f}%) fail={fail} ({100*fail/n:.0f}%) "
      f"stuck_near_floor={stuck} dead={fail + stuck} ({100*(fail + stuck)/n:.0f}%) median_days={med[len(med)//2] if med else '-'} max_req/day={max(r['maxreq'] for r in rows)} max_risk_excess={max((r['risk'] or 0) for r in rows):.2f}")
