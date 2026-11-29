"""Randomised fault scenarios for BOTH EAs on one account (driver2: IntradayMomentum v2.05 + IBSReversion v1.00),
checked against invariants. usage: python3 fuzz2.py N [SEED] [OUTDIR]   (run ./build2.sh first)
Each scenario is a 10-25 day window with random restarts (with or without a login delay), re-logins, equity reading 0,
disconnects, Algo Trading off, VPS downtime, rejected / partly filled / ghost / late orders (closes, opens, stop
changes), input changes on either EA, trade state reaching the terminal late, stale views, event order between the two
EAs, near-target and near-floor balances. Flags: runtime error, two positions of one EA, a position open outside its
window while the terminal is healthy, IBS held past its exit, entries at a wrong time or day or after the guard or the
target, FTMO breaches (confirmed with 1-second ticks), request storms, wrong size or stop, positions without a stop, and
the combined risk (all stops together vs the room to the FTMO limits) over the room for more than 120 s while the EAs
could act, or by more than FTMO's 0.25% buffer at any time."""
import sys, random, subprocess, datetime as dt, re, os, json, concurrent.futures as cf
H = os.path.dirname(os.path.abspath(__file__)) + "/build/"
N = int(sys.argv[1])
seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
out = sys.argv[3] if len(sys.argv) > 3 else H + "fuzz2"
os.makedirs(out, exist_ok=True)
R = random.Random(seed)

def rtime(d0, days):
    """random NY instant, biased to IMOM checkpoints and exit, IBS 16:05 entry / 16:10 exit, the open, the FTMO day change"""
    d = d0 + dt.timedelta(days=R.randrange(days))
    k = R.random()
    if k < 0.25:   m = R.choice(range(600, 931, 30)) * 60 + R.randint(-150, 150)          # IMOM checkpoint
    elif k < 0.33: m = 959 * 60 + R.randint(-300, 400)                                     # IMOM 15:59 exit
    elif k < 0.50: m = 965 * 60 + R.randint(-200, 1000)                                    # IBS 16:05 entry / roll, 16:10 exit
    elif k < 0.57: m = 565 * 60 + R.randint(-400, 1500)                                    # 09:25 (IBS widen limit), open
    elif k < 0.66: m = 18 * 3600 + R.randint(-300, 600)                                    # FTMO day change, CFD reopen
    elif k < 0.71: m = 13 * 3600 + R.randint(-1800, 1200)                                  # early-close time
    elif k < 0.75: m = 17 * 3600 + R.randint(-600, 600)                                    # CFD daily close
    else:          m = R.randint(0, 86399)
    return dt.datetime.combine(d, dt.time()) + dt.timedelta(seconds=m)
f = lambda t: t.strftime("%Y-%m-%dT%H:%M:%S")

def scenario(i):
    special = [(11, 18), (12, 15), (6, 26), (3, 5), (10, 22), (12, 26), (1, 10), (4, 1), (3, 26), (10, 25)]
    y = R.randint(2016, 2026)
    if R.random() < 0.45:
        mo, da = R.choice(special); d0 = dt.date(y, mo, da)
    else:
        d0 = dt.date(y, 1, 1) + dt.timedelta(days=R.randrange(365))
    d0 = max(dt.date(2016, 6, 1), min(dt.date(2026, 10, 20), d0))
    days = R.randint(10, 25)
    a = ["ea=both", "bars=bars_cfd24.csv", f"from={d0}", f"to={d0 + dt.timedelta(days=days)}", "tstep=60", "in.InpLogCsv=false", "ib.InpLogCsv=false",
         f"view={R.choice([1, 1, 1, 0])}", f"order={R.choice(['alt', 'alt', 'ab', 'ba'])}", "in.InpDollarsPerPoint=8"]
    if "view=1" in a and R.random() < 0.3: a.append("snaponce=1")
    if R.random() < 0.4: a.append("dense=10")
    if R.random() < 0.7: a += ["spread_bp=1.2", "slip_bp=0.8"]
    if R.random() < 0.8: a += ["swap_long=-5.984", "swap_short=2.196", f"swap3={R.choice([3, 3, 5])}"]   # overnight swap, triple Wed or Fri
    k = R.random()
    if k < 0.20:   tg = 0; a += ["in.InpBufferScaling=true", "ib.InpBufferScaling=true", f"balance={R.choice([100000, 93000, 91200, 104000])}"]
    elif k < 0.45: tg = R.choice([10, 10, 5]); a += [f"balance={R.choice([109300, 108000, 104600, 100000])}"]
    elif k < 0.60: tg = R.choice([1.5, 3])
    elif k < 0.70: tg = 10; a += [f"balance={R.choice([91000, 92500, 95400])}"]
    else:          tg = 0
    a += [f"in.InpTargetPct={tg}", f"ib.InpTargetPct={tg}"]
    if R.random() < 0.08: a.append("volmax=5")
    if R.random() < 0.08: a.append("leverage=3")
    if R.random() < 0.15: a.append(f"ib.InpMaxStopPct={R.choice([2, 3])}")
    if R.random() < 0.10: a.append(f"in.InpDailyGuardPct={R.choice([1.2, 2.5])}"); a.append(a[-1].replace("in.", "ib."))
    lag = 0
    if R.random() < 0.35:
        lag = R.choice([1, 2, 3, 5, 15]); a.append(f"tradelag={lag}")
        if R.random() < 0.4: a.append(f"ballag={R.choice([1, 3, 10])}")
    ev = []
    sync = R.choice([0, 5, 5, 5, 20, 60])
    if sync: a.append(f"sync={sync}")
    for _ in range(R.choice([0, 0, 1, 2, 3, 5])):
        t = rtime(d0, days); a.append("restart=" + f(t)); ev.append(t)
    for key, n, durs in (("relogin", R.choice([0, 0, 0, 1, 2, 4]), [2, 5, 10, 30, 120]),
                         ("eqzero", R.choice([0, 0, 0, 0, 1, 2]), [1, 3, 10, 60]),
                         ("disconnect", R.choice([0, 0, 1, 2, 4]), [20, 120, 600, 2700, 10800]),
                         ("algooff", R.choice([0, 0, 0, 1, 2]), [20, 120, 600, 2700, 10800]),
                         ("eadead", R.choice([0, 0, 0, 1, 2]), [60, 600, 7200, 72000])):
        for _ in range(n):
            t = rtime(d0, days); a.append(f"{key}={f(t)},{f(t + dt.timedelta(seconds=R.choice(durs)))}"); ev.append(t)
    for _ in range(R.choice([0, 0, 1, 2, 3])):
        t = rtime(d0, days); kind = R.choice(["closes", "closes", "opens", "both", "partial", "ghost", "late", "late"])
        # a late execution needs an order the server received: timeout (10012) only. 10031 (no connection) never leaves
        # the terminal (round 2 of the joint hunt: "10031, executed 31 minutes later" made IBS retry 90 times)
        rc = 0 if kind == "partial" else 10012 if kind == "late" else R.choice([10012, 10012, 10031]) if kind == "ghost" else R.choice([10004, 10006, 10006, 10018, 10021, 10012, 10016, 10019])
        dur = R.choice([30, 120, 600, 2400, 7200, 86400]) if kind in ("ghost", "late") else R.choice([30, 120, 600, 2400])
        a.append(f"fault={kind},{f(t)},{f(t + dt.timedelta(seconds=dur))},{rc}" + (f",{R.choice([2, 8, 15, 30, 45, 90, 400, 1900])}" if kind == "late" else "")); ev.append(t)
    if R.random() < 0.10:
        t = rtime(d0, days); a.append("reinit=" + f(t) + ";" + R.choice(["InpDollarsPerPoint=6", "InpTrendMA=0", "InpDollarsPerPoint=12", "InpSkipAfterWinPts=0"])); ev.append(t)
    if R.random() < 0.10:
        t = rtime(d0, days); a.append("reinit_ib=" + f(t) + ";" + R.choice(["InpNotional=50000", "InpIbsMax=0.3", "InpMaxStopPct=3", "InpExitHHMM=1615"])); ev.append(t)
    if R.random() < 0.10:
        a += ["restart_daily=" + R.choice(["0929", "1604", "1606", "1609"]), "hole_daily=0929," + R.choice(["0945", "1010"]) + ",1200"]
    for t in ev:                                   # 1-second timer around every event, like EventSetTimer(1)
        a.append(f"timer1s={f(t - dt.timedelta(seconds=120))},{f(t + dt.timedelta(seconds=900))}")
    return a

def run(i_a):
    r = run1(i_a)
    if ("DAILY_BREACH" in r["flags"] or "MAX_BREACH" in r["flags"]) and "dense=1" not in i_a[1]:
        r2 = run1((i_a[0], [x for x in i_a[1] if not x.startswith("dense=")] + ["dense=1"]))
        for k in ("DAILY_BREACH", "MAX_BREACH"):
            if k in r["flags"] and k not in r2["flags"]:
                r["flags"] = [x for x in r["flags"] if x != k]; r["coarse_tick_breach"] = 1
    return r

def run1(i_a):
    i, a = i_a
    pr = subprocess.run([H + "driver2"] + a + ["quiet=1"], capture_output=True, text=True, cwd=H)
    o = pr.stdout
    g = lambda pat, d="-1": (re.search(pat, o) or [None, d])[1]
    inv = (re.search(r"^INVARIANTS.*$", o, re.M) or [""])[0]; ibs = (re.search(r"^IBS_INVARIANTS.*$", o, re.M) or [""])[0]
    risk = (re.search(r"^RISK.*$", o, re.M) or [""])[0]
    gi = lambda s, pat, d="-1": int((re.search(pat, s) or [None, d])[1])
    r = dict(i=i, rc=pr.returncode, args=" ".join(a),
             maxpos=gi(inv, r"max_positions=(\d+)"), stuck=gi(inv, r"stuck_outside_window_s=(\d+)"),
             bad_day=gi(inv, r"bad_entry_day=(\d+)"), bad_time=gi(inv, r"bad_entry_time=(\d+)"), bad_noentry=gi(inv, r"bad_no_entry=(\d+)"),
             after_guard=gi(inv, r"entry_after_guard=(\d+)"), after_target=gi(inv, r"entry_after_target=(\d+)"),
             bad_volume=gi(inv, r"bad_volume=(\d+)", "0"), bad_sl=gi(inv, r"bad_sl=(\d+)", "0"), two_s=gi(inv, r"two_positions_s=(\d+)", "0"),
             i_maxpos=gi(ibs, r"max_positions=(\d+)"), i_two_s=gi(ibs, r"two_positions_s=(\d+)", "0"), i_nonsess=gi(ibs, r"open_on_non_session_day_s=(\d+)", "0"),
             i_late=gi(ibs, r"held_past_exit_s=(\d+)", "0"), i_bad_day=gi(ibs, r"bad_entry_day=(\d+)", "0"), i_bad_time=gi(ibs, r"bad_entry_time=(\d+)", "0"),
             i_after_guard=gi(ibs, r"entry_after_guard=(\d+)", "0"), i_after_target=gi(ibs, r"entry_after_target=(\d+)", "0"),
             i_bad_volume=gi(ibs, r"bad_volume=(\d+)", "0"), i_bad_sl=gi(ibs, r"bad_sl=(\d+)", "0"),
             risk_max=float((re.search(r"max_excess=([\d.]+)", risk) or [None, "0"])[1]), risk_long=gi(risk, r"longest_s=(\d+)", "0"),
             nosl=gi(risk, r"positions_without_stop_events=(\d+)", "0"), risk_long_h=gi(risk, r"while_able_to_act_longest_s=(\d+)", "0"),
             breach=int(g(r"daily_breach_ticks=(\d+)")), maxbreach=int(g(r"max_breach=(\d+)")),
             srv=int(g(r"server=\d+ max/day all=\d+ \(\d+\) server=(\d+)")), openpos=int(g(r"open_positions=(\d+)")),
             deals=int(g(r"deals=(\d+)")), err=pr.stderr[-300:], first=re.findall(r"first[_a-z]*: [^\n]*", o)[:3])
    fl = []
    if r["rc"] != 0 or r["maxpos"] < 0 or r["i_maxpos"] < 0: fl.append("CRASH")
    args = " ".join(a)
    lag = max([int(x.split("=")[1]) for x in a if x.startswith("tradelag=")] + [0])
    late = "fault=late" in args or "fault=ghost" in args
    if r["maxpos"] > 1 and (r["two_s"] > lag + 20 or r["maxpos"] > 2): fl.append("TWO_POSITIONS")
    if r["i_maxpos"] > 1 and (r["i_two_s"] > lag + 20 or r["i_maxpos"] > 2): fl.append("IBS_TWO_POSITIONS")
    if r["bad_volume"] > 0: fl.append("BAD_VOLUME")
    if r["i_bad_volume"] > 0: fl.append("IBS_BAD_VOLUME")
    if r["bad_sl"] > 0 and not late: fl.append("BAD_SL")
    if r["i_bad_sl"] > 0 and not late: fl.append("IBS_BAD_SL")
    if r["stuck"] > 300: fl.append("STUCK")
    if r["i_nonsess"] > 300: fl.append("IBS_NONSESSION")
    if r["i_late"] > 300: fl.append("IBS_HELD_PAST_EXIT")
    for k in ("bad_day", "bad_time", "bad_noentry", "after_guard", "after_target", "i_bad_day", "i_bad_time", "i_after_guard", "i_after_target"):
        if r[k] > 0 and not (late and k not in ("bad_day", "i_bad_day")): fl.append(k.upper())
    if r["breach"] > 0: fl.append("DAILY_BREACH")
    if r["maxbreach"] > 0: fl.append("MAX_BREACH")
    if r["srv"] > 80: fl.append("REQUESTS")
    if r["nosl"] > 0: fl.append("NO_SL")
    # combined stop risk over the room for > 120 s while both EAs could act; or by more than FTMO's 0.25% buffer at any
    # time (round 3 of the joint hunt: swap charged on positions held by force over the rollover, EA down or
    # disconnected at the exit, moved the room by that swap, $45 / $100)
    if r["risk_long_h"] > 120 and not late: fl.append("RISK")
    if r["risk_max"] > 250: fl.append("RISK_BIG")
    r["flags"] = fl
    return r

sc = [(i, scenario(i)) for i in range(N)]
with cf.ThreadPoolExecutor(int(os.environ.get("JOBS", "4"))) as ex:
    rows = list(ex.map(run, sc))
json.dump(rows, open(f"{out}/fuzz2_{seed}.json", "w"), indent=0)
from collections import Counter
c = Counter(x for r in rows for x in r["flags"])
print(f"seed {seed}: {N} scenarios, {sum(r['deals'] for r in rows)} deals, flagged {sum(1 for r in rows if r['flags'])}: {dict(c)}"
      f" | breaches only with 5 ticks per bar (gone with 1-second ticks): {sum(r.get('coarse_tick_breach', 0) for r in rows)}")
for r in rows:
    if r["flags"]:
        print(r["i"], r["flags"], {k: r[k] for k in ("maxpos", "two_s", "i_maxpos", "i_two_s", "stuck", "i_nonsess", "i_late", "breach", "maxbreach", "srv", "risk_max", "risk_long", "risk_long_h", "nosl")}, r["first"], "\n   ", r["args"], r["err"])
