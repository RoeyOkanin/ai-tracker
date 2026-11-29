#!/bin/bash
# Targeted joint scenarios around the priority hand-over (IMOM entry -> IBS makes room -> IMOM widens): faults,
# restarts, lag and stale views at that exact moment. usage: ./scen2.sh [OUTDIR]   (run ./build2.sh first)
cd "$(dirname "$0")/build" || exit 1
OUT=${1:-scen2}; mkdir -p $OUT
B="ea=both bars=bars_cfd24.csv tstep=60 in.InpDollarsPerPoint=8 in.InpTargetPct=0 ib.InpTargetPct=0 in.InpLogCsv=false ib.InpLogCsv=false spread_bp=1.2 slip_bp=0.8 swap_long=-5.984 swap_short=2.196 swap3=3 risk_log=1"
run() {   # name day entry-time from to args...
  n=$1; d=$2; e=$3; f=$4; t=$5; shift 5
  ./driver2 $B from=$f to=$t log=$OUT/$n.log trades=$OUT/${n}_imom.csv trades_ibs=$OUT/${n}_ibs.csv timer1s=${d}T09:50:00,${d}T16:30:00 "$@" > $OUT/$n.out 2>&1
  r=$(grep -o "RISK max_excess=[0-9.]*[^l]*longest_s=[0-9]*" $OUT/$n.out); i=$(grep -o "INVARIANTS max_positions=[0-9]*" $OUT/$n.out | head -1)
  b=$(grep -o "daily_breach_ticks=[0-9]*" $OUT/$n.out); m=$(grep -c "stop widened" $OUT/$n.log); y=$(grep -c "\[IBS\] stop tightened\|\[IBS\] no room" $OUT/$n.log)
  bad=$(grep -h "^INVARIANTS\|^IBS_INVARIANTS" $OUT/$n.out | grep -o "[a-z_]*=[1-9][0-9]*" | grep -v "max_positions=1\|entries=" | tr '\n' ' ')
  p=$(awk -F, 'NR>1{s+=$8}END{printf "%.0f", s}' $OUT/${n}_imom.csv); q=$(awk -F, 'NR>1{s+=$8}END{printf "%.0f", s}' $OUT/${n}_ibs.csv)
  printf "%-22s %s | %s | widen=%s ibs_yield=%s | imom=%s ibs=%s | %s %s\n" $n "$r" "$b" $m $y $p $q "$i" "$bad"
}
for D in "2025-04-09 10:00:00 2025-04-07 2025-04-10" "2018-05-03 11:00:00 2018-05-01 2018-05-04" "2022-06-10 10:00:00 2022-06-08 2022-06-13"; do
  set -- $D; d=$1; e=$2; f=$3; t=$4; k=${d//-/}
  E=${d}T$e; E1=$(date -d "$d $e 1 sec" +%Y-%m-%dT%H:%M:%S); E5=$(date -d "$d $e 5 sec" +%Y-%m-%dT%H:%M:%S); E30=$(date -d "$d $e 30 sec" +%Y-%m-%dT%H:%M:%S); E300=$(date -d "$d $e 300 sec" +%Y-%m-%dT%H:%M:%S)
  run ${k}_base $d $e $f $t
  run ${k}_rs0 $d $e $f $t restart=$E
  run ${k}_rs1 $d $e $f $t restart=$E1
  run ${k}_rs0sync $d $e $f $t restart=$E sync=20
  run ${k}_rs1sync $d $e $f $t restart=$E1 sync=20
  for rc in 10006 10018 10016 10012 10031; do run ${k}_cl$rc $d $e $f $t fault=closes,$E,$E30,$rc; done
  run ${k}_cl10006long $d $e $f $t fault=closes,$E,$E300,10006
  run ${k}_view $d $e $f $t view=1
  run ${k}_snap $d $e $f $t view=1 snaponce=1
  run ${k}_lag3 $d $e $f $t tradelag=3
  run ${k}_lag15 $d $e $f $t tradelag=15 ballag=10
  run ${k}_ab $d $e $f $t order=ab
  run ${k}_ba $d $e $f $t order=ba
  run ${k}_dead5 $d $e $f $t eadead=$E1,$E5
  run ${k}_dead300 $d $e $f $t eadead=$E1,$E300
  run ${k}_disc $d $e $f $t disconnect=$E1,$E300
  run ${k}_algo $d $e $f $t algooff=$E1,$E300
  run ${k}_relogin $d $e $f $t relogin=$E1,$E30
  for l in 8 45 90; do run ${k}_late$l $d $e $f $t fault=late,$(date -d "$d $e 5 sec ago" +%Y-%m-%dT%H:%M:%S),$E30,10012,$l; done
  run ${k}_ghost $d $e $f $t fault=ghost,$(date -d "$d $e 5 sec ago" +%Y-%m-%dT%H:%M:%S),$E30,10012
  run ${k}_dense1 $d $e $f $t dense=1
done
