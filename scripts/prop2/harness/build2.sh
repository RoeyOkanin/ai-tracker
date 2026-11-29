#!/bin/bash
# Joint harness: IntradayMomentum v2.05 + IBSReversion v1.00 on ONE simulated account (driver2), plus driver with
# v2.00-v2.05 for the regression "v2.05 alone trades exactly like v2.04" (./regress.sh v204 v205).
# The older EA versions and the QQQ 5-min bars come from branch claude/project-thread-97vlk0 (PR #10 / #28):
#   git fetch origin claude/project-thread-97vlk0
# IMOM_SRC / IBS_SRC override the EA sources (default: mt5/dev/ of this checkout).
set -e
cd "$(dirname "$0")"
ROOT=$(git rev-parse --show-toplevel)
mkdir -p build
IMOM_SRC=${IMOM_SRC:-$ROOT/mt5/dev/IntradayMomentum_v2.05.mq5}
IBS_SRC=${IBS_SRC:-$ROOT/mt5/dev/IBSReversion_v1.mq5}
git cat-file -e 819cd0e 2>/dev/null || git fetch origin claude/project-thread-97vlk0
for c in 86af481:v200 7c1fcc6:v201 e86a59d:v202 38f436a:v203 819cd0e:v204; do
  git show ${c%%:*}:mt5/IntradayMomentum.mq5 > build/${c##*:}.mq5
done
cp "$IMOM_SRC" build/v205.mq5
cp "$IBS_SRC" build/ibs.mq5
for v in v200 v201 v202 v203 v204 v205; do python3 prep_mq5.py build/$v.mq5 build/ea_$v.h EA_$v; done
python3 prep_mq5.py build/ibs.mq5 build/ea_ibs.h EA_ibs
W="-std=c++17 -O2 -Wall -Wno-unused-parameter -Wno-unused-variable -Wno-sign-compare -Ibuild"
g++ $W -o build/driver.new driver.cpp && mv build/driver.new build/driver
g++ $W -o build/driver2.new driver2.cpp && mv build/driver2.new build/driver2
g++ $W -Wno-format -DA_V204 -o build/driver2_204.new driver2.cpp && mv build/driver2_204.new build/driver2_204
g++ $W -o build/cal_check2 cal_check2.cpp
[ -f build/QQQ_5m.csv.gz ] || [ -f "$ROOT/data/prop/QQQ_5m.csv.gz" ] || git show 819cd0e:data/prop/QQQ_5m.csv.gz > build/QQQ_5m.csv.gz
[ -f build/bars_cfd.csv ] || python3 export_bars.py cfd build/bars_cfd.csv
[ -f build/bars_cfd24.csv ] || python3 export_bars.py cfd24 build/bars_cfd24.csv
echo "built: build/driver build/driver2 build/driver2_204 build/cal_check2"
