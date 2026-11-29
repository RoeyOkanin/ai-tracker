"""Independent re-implementation of IBSReversion v1.00 (alone on the account) on the harness bar file, tick by tick
like driver2 (5 ticks per bar: previous close or open, open, low/high, high/low, close), for a trade-by-trade
comparison with the real EA code: python3 ibs_expect.py bars.csv from to out.csv [spread_bp=] [slip_bp=]
Covers: IBS of the 09:30-15:55 bars, entry 16:05 (session day followed by a session day), size, stop
(min of 4% and the room to FTMO day start - 4.75% / floor + 0.25%, less the swap reserve until the first rollover,
widened back at a new FTMO day), sell at 16:05 and
buy again at the next tick on a repeated signal, exit 16:10 on the next session day, server stop hits, equity guard. Not covered: faults, restarts, missing bars at
16:05 / 16:10 (reported, those days are skipped by the comparison)."""
import sys, math, datetime as dt
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from nyse_cal import day_type

bars_path, d0, d1, out = sys.argv[1:5]
kw = dict(a.split("=", 1) for a in sys.argv[5:])
SPREAD, SPREAD_BP = float(kw.get("spread", 0)), float(kw.get("spread_bp", 0))
SLIP, SLIP_BP = float(kw.get("slip", 0)), float(kw.get("slip_bp", 0))
NOTIONAL, IBS_MAX, MAXSTOP, MINSTOP = 70000.0, 0.25, 4.0, 1.0
RESERVE = float(kw.get("reserve", 0.10))      # InpSwapReservePct: room kept for the swap until the first rollover (server midnight)
INIT, GUARD = 100000.0, 4.5
FLOOR = INIT * 0.9

def us_dst(utc):
    y = utc.year
    def nth_sun(m, n):
        d = dt.datetime(y, m, 1); first = 1 + (6 - d.weekday()) % 7
        return first + 7 * (n - 1)
    st = dt.datetime(y, 3, nth_sun(3, 2), 7); en = dt.datetime(y, 11, nth_sun(11, 1), 6)
    return st <= utc < en

def eu_dst(utc):
    y = utc.year
    def last_sun(m):
        d = dt.datetime(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)
        return d.day - (d.weekday() + 1) % 7
    return dt.datetime(y, 3, last_sun(3), 1) <= utc < dt.datetime(y, 10, last_sun(10), 1)

def prague_key(srv):                          # srv: server time as naive datetime (= NY wall clock + 7h)
    u = srv - dt.timedelta(hours=2)
    if us_dst(u): u = srv - dt.timedelta(hours=3)
    p = u + dt.timedelta(hours=2 if eu_dst(u) else 1)
    return p.year * 10000 + p.month * 100 + p.day

def key_of(d): return d.year * 10000 + d.month * 100 + d.day

rows = []
for ln in open(bars_path):
    t, o, h, l, c, v = ln.split(",")
    rows.append((int(t), float(o), float(h), float(l), float(c)))
E = dt.datetime(1970, 1, 1)
t_from = int((dt.datetime.fromisoformat(d0) - E).total_seconds()) + 7 * 3600
t_to = int((dt.datetime.fromisoformat(d1) - E).total_seconds()) + 7 * 3600 + 86400

# per NY day: RTH stats (slots 0..77) and whether the 16:05 / 16:10 bars exist
stats = {}
for t, o, h, l, c in rows:
    ny = E + dt.timedelta(seconds=t - 7 * 3600)
    m = ny.hour * 60 + ny.minute
    k = key_of(ny)
    s = stats.setdefault(k, dict(hi=None, lo=None, cl=None, n=0, first=False, last=False, b1605=False, b1610=False))
    if 570 <= m < 960:
        s["hi"] = h if s["n"] == 0 or h > s["hi"] else s["hi"]
        s["lo"] = l if s["n"] == 0 or l < s["lo"] else s["lo"]
        s["n"] += 1
        if m == 570: s["first"] = True
        if m == 955: s["last"] = True; s["cl"] = c
    if m == 965: s["b1605"] = True
    if m == 970: s["b1610"] = True

def ibs_of(k):
    s = stats.get(k)
    if not s or not s["first"] or not s["last"] or s["n"] < 70 or not (s["hi"] > s["lo"]) or s["cl"] <= 0: return None
    return (s["cl"] - s["lo"]) / (s["hi"] - s["lo"])

def signal_day(k):
    d = dt.date(k // 10000, k // 100 % 100, k % 100)
    return day_type(k) == 1 and day_type(key_of(d + dt.timedelta(days=1))) == 1

def prev_session(k):
    d = dt.date(k // 10000, k // 100 % 100, k % 100) - dt.timedelta(days=1)
    while day_type(key_of(d)) == 0: d -= dt.timedelta(days=1)
    return key_of(d)

bal = INIT; anchor = INIT; pday = None
pos = None                    # dict(px, vol, sl, sl0, t, okey, check)
trades = []; irregular = []
decided = set(); guard_day = None
spr = lambda mid: SPREAD + mid * SPREAD_BP / 1e4
slp = lambda mid: SLIP + mid * SLIP_BP / 1e4
ceil2 = lambda x: math.floor(math.ceil(x / 0.01 - 1e-6) * 0.01 * 100 + 0.5) / 100
nd2 = lambda x: math.floor(x * 100 + 0.5) / 100      # NormalizeDouble(x, 2) for x > 0

def close(t, px, why):
    global pos, bal
    pr = (px - pos["px"]) * pos["vol"]
    bal += pr
    trades.append((pos["t"], t, pos["px"], px, pos["vol"], pr, why, pos["sl0"]))
    pos = None

prev_t = None; prev_c = None
for i, (t, o, h, l, c) in enumerate(rows):
    if t < t_from - 86400 * 3: prev_t, prev_c = t, c; continue
    if t >= t_to: break
    contiguous = prev_t is not None and prev_t + 300 == t
    up = c >= o
    ticks = [(0, prev_c if contiguous else o), (1, o), (75, l if up else h), (150, h if up else l), (290, c)]
    prev_t, prev_c = t, c
    if t < t_from: continue
    for off, mid in ticks:
        ts = t + off
        srv = E + dt.timedelta(seconds=ts)
        ny = srv - dt.timedelta(hours=7)
        k = key_of(ny); mn = ny.hour * 60 + ny.minute
        pk = prague_key(srv)
        if pk != pday:                                     # FTMO day start = balance at 00:00 Prague
            pday = pk; anchor = bal
            if pos: pos["check"] = True                    # the EA re-checks the stop against the new day at once
        bid = mid - spr(mid) / 2; ask = mid + spr(mid) / 2
        # server stop (checked before the EA sees the tick)
        if pos and bid <= pos["sl"]:
            close(ts, bid, "sl")
        # EA heartbeat
        eq = bal + ((bid - pos["px"]) * pos["vol"] if pos else 0)
        if eq <= anchor - GUARD / 100 * INIT or eq <= FLOOR + 0.005 * INIT:
            guard_day = k
            if pos: close(ts, bid - slp(mid), "ea close")
        if pos:
            ok_ = pos["okey"]; dtp = day_type(k); due = False
            if ok_ != k:
                if dtp == 1 and mn >= 970: due = True
                if dtp != 1: due = True
                if ok_ < k and prev_session(k) != ok_: due = True
            if due:
                close(ts, bid - slp(mid), "ea close")
                continue
        if pos and pos.get("check"):                       # CheckOwnStop: after entry, extension, new FTMO day
            pos["check"] = False
            room = min(eq - (anchor - (GUARD + 0.25) / 100 * INIT), eq - (FLOOR + 0.0025 * INIT))
            if pos["t"] >= ts - ts % 86400: room -= RESERVE / 100 * pos["vol"] * pos["px"]
            target = ceil2(max(pos["px"] * (1 - MAXSTOP / 100), bid - room / pos["vol"]))
            if (target - pos["sl"]) * pos["vol"] > 1.0 or (pos["sl"] > target + 0.0005 * bid and (mn < 565 or mn >= 965)):
                pos["sl"] = target
        if k in decided or mn < 965: continue
        if mn > 980: decided.add(k); continue
        if not signal_day(k) or guard_day == k: decided.add(k); continue
        s = stats.get(k, {})
        if not s.get("b1605") or not s.get("b1610"):
            irregular.append(k); decided.add(k); continue
        x = ibs_of(k)
        if x is None: irregular.append(k); decided.add(k); continue
        if pos:                                            # position from the previous session
            if pos["okey"] >= k: decided.add(k); continue
            if x >= IBS_MAX: decided.add(k); continue      # no new signal: sold at 16:10
            close(ts, bid - slp(mid), "ea close")          # signal again: sold now, bought again at the next tick
            continue
        decided.add(k)
        if x >= IBS_MAX: continue
        lots = math.floor(NOTIONAL / ask / 0.01 + 1e-9) * 0.01
        lots = round(min(lots, 100.0), 2)
        if lots < 0.01: continue
        room = min(bal - (anchor - (GUARD + 0.25) / 100 * INIT), bal - (FLOOR + 0.0025 * INIT)) - RESERVE / 100 * lots * ask
        dist = min(ask * MAXSTOP / 100, room / lots)
        if dist < ask * MINSTOP / 100: continue
        sl = nd2(ask - dist)
        pos = dict(px=ask, vol=lots, sl=sl, sl0=sl, t=ts, okey=k, check=True)

with open(out, "w") as f:
    f.write("entry_srv,exit_srv,entry_px,exit_px,vol,profit,exit_why,sl\n")
    for a in trades:
        f.write("%d,%d,%.2f,%.2f,%.2f,%.2f,%s,%.2f\n" % a)
print("trades", len(trades), "net %.2f" % sum(a[5] for a in trades), "final balance %.2f" % bal,
      "open" if pos else "flat", "| days without the 16:05/16:10 bars or full session data:", len(set(irregular)))
if irregular: print("irregular days:", sorted(set(irregular))[:40])
