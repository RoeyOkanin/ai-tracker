# Joint MT5 harness: IntradayMomentum v2.05 + IBSReversion v1.00 on one FTMO account

Runs the real `.mq5` source of both EAs (not a re-implementation) under g++ against simulated US100.cash bars on ONE
simulated account, so the two can be checked together before any real money: shared stop room, priority hand-over,
faults, restarts, FTMO limits. This is a copy of the harness of branch `claude/project-thread-97vlk0`
(`scripts/prop/mt5_harness`, PR #10 / #28: the v2.00-v2.04 bug hunts, whose README explains every driver option),
extended for two EAs.

Build: `./build2.sh` (fetches the older EA versions and the QQQ 5-min bars from `claude/project-thread-97vlk0` if
needed). Sources: `mt5/dev/IntradayMomentum_v2.05.mq5`, `mt5/dev/IBSReversion_v1.mq5`.

- `driver2.cpp`: both EAs on one account. `ea=both|imom|ibs`, `in.X=` / `ib.X=` inputs, `order=alt|ab|ba` (which EA
  sees each event first), `reinit_ib=`, `risk_log=1`, `dense=N` (a tick every N seconds between the bar's points),
  `swap_long= swap_short= swap3=` (overnight swap, % per year, MT5 "by interest", 3 days on weekday swap3), plus all
  options of `driver.cpp` (faults, restarts, VPS down, disconnects, Algo off, re-logins, trade state reaching the
  terminal late, stale views, late / ghost executions).
  Every run prints `INVARIANTS` (IntradayMomentum), `IBS_INVARIANTS` and `RISK`: what all open positions can still lose
  down to their stops, against the room to FTMO day start - 4.75% and floor + 0.25%, at every event.
- `mql_shim.h`: MQL5 runtime and simulated broker (hedging account, server stops, deal history, terminal global
  variables, swap at server midnight).
- `ibs_expect.py`: independent Python re-implementation of IBSReversion alone, for a trade-by-trade comparison.
- `regress.sh v204 v205`: every bug-hunt scenario of v2.00-v2.04 on both versions: v2.05 alone must trade exactly like
  v2.04.
- `scen2.sh`: faults, restarts, lag and stale views at the exact moment of the priority hand-over (3 days).
- `mc2.py`: challenge Monte Carlo with both EAs (116 monthly starts 2016-04..2025-11, phase 1 then phase 2; every FTMO
  breach is re-run with 1-second ticks, because 5-tick bars can jump past the EA guard and the FTMO limit in one tick).
- `mcf2.py`: funded-account Monte Carlo (same starts, 12 months from 100K, target off, buffer scaling on).
- `fuzz2.py N SEED`: random joint fault scenarios checked against the invariants (breaches confirmed with 1-second ticks).
- `cal_check2.cpp`: DayType of both EAs (real code) for 2016-2035.

Results (29.11.2026, 2016-03..2026-11, IntradayMomentum $8/pt, IBS 70K notional, 4% max stop, costs 1.2 bp spread +
0.8 bp exit slippage, swap -5.984%/yr long / +2.196%/yr short, triple on Wednesday):
- IntradayMomentum alone $21.8K/yr (max drawdown $14.0K); IBS alone $6.1K/yr (swap -$760/yr); both on one account
  $27.0K/yr, max drawdown $13.9K. Both together earn less than IntradayMomentum alone only in 2021 and 2022.
- Combined stop risk never above the room (0 events in 10.7 years, with swap, on 5-tick bars and on 1-second ticks).
- 1-second ticks over all 10.7 years with swap: 0 FTMO breaches, worst day -$4,539 (limit -$5,000).
- v2.05 alone == v2.04 (37/37 scenarios identical); IBS alone == Python model (450/450 trades identical).
- `scen2.sh`: 81 hand-over scenarios, combined risk never above the room.
- Fuzz: 1,100 random fault scenarios in 4 rounds (the last 600 on the final code), no bug of the joint set-up left. One
  flag in round 4 is v2.04's own behaviour: an entry that times out and is filled 30 minutes later at another price keeps
  the stop computed for the old price (risk over the room until the exit; the EA's 4.5% equity guard still acts). Real
  late fills come seconds after the request, at about the request price. To fix in the funded version.
- IBS alone 2025 (to compare with the MT5 Strategy Tester): 33 trades, +$11.9K net, swap -$500.

Challenge Monte Carlo (`mc2.py`, 116 monthly starts, phase 1 10% then phase 2 5%). Every FTMO breach seen on 5-tick bars
(25 in all) was gone with 1-second ticks, so no run dies on an FTMO limit. "Dead" = a run that ends near the floor
(below 91K the EAs cannot open a trade any more, so the account is lost in practice):
- IntradayMomentum alone $10: passes within 12 months 74% (within 6 months 45%, median 162 days), dead 18%.
- IntradayMomentum alone $8: 74% (38%, 193 days), dead 10%.
- Both, IntradayMomentum $8: 75% (47%, 160 days), dead 16% (without swap 77% / 15%).
- Both, IntradayMomentum $10: 72%, dead 26%.
The outcome depends on the path: each set-up dies in different years, so these differences are within the noise. IBS
does not make the challenge safer; its value is the extra income on a funded account.
Funded-account Monte Carlo (`mcf2.py`, 12 months from 100K, buffer scaling on, no target, 116 starts): no account lost
in any set-up (lowest equity 91.3K). IntradayMomentum alone $8: mean +$21.2K a year (median +$22.3K, 11 losing years
of 116); both with IBS 70K: +$26.0K (+$26.8K, 14 losing); both with IBS 35K: +$24.3K (+$25.6K, 8 losing).
