#!/bin/sh
# All sign-off simulations (several hours). Results and logs in
# out/sim/signoff; sim/signoff/report.py writes docs/signoff.md from them.
set -e
cd "$(dirname "$0")/../.."
export PDK_ROOT=$PWD/pdk
L=out/sim/signoff; mkdir -p $L
run() { echo "$(date '+%H:%M') $*"; python3 sim/signoff/run_signoff.py "$@" > $L/$1.log 2>&1; }
run pvt vth -j 5 --mem-gb 6
python3 sim/signoff/retention_mc.py --seeds 200 -j 12 > $L/retention.log 2>&1
run mc mcvth -j 10 --mem-gb 5
run mccold mc18 -j 4 --mem-gb 8
python3 sim/signoff/macro_rw.py --corner fs_mm --temp -40 --vdd 1.8 --rwin 10 --seed 10 \
    --json $L/fs_cold_rwin10.json > $L/fs_cold_rwin10.log 2>&1
run pex -j 3 --mem-gb 8
run rcx -j 3 --mem-gb 8
echo "$(date '+%H:%M') done"
