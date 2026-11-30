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
run mc mcvth mchot mc18 -j 8 --mem-gb 5
run pex -j 3 --mem-gb 8
run rcx -j 3 --mem-gb 8
echo "$(date '+%H:%M') done"
