#!/bin/sh
# TT-precheck-equivalent DRC: drc.sh <gds> <top> <outdir>
# KLayout sky130A_mr.drc (feol, beol, offgrid) + magic drc(full). Prints violation counts.
set -e
gds=$(realpath "$1"); top=$2; out=$3; mkdir -p "$out"; out=$(realpath "$out")
here=$(cd "$(dirname "$0")/.." && pwd); deck=$here/tools/precheck
for chk in feol beol offgrid; do
  klayout -b -r "$deck/sky130A_mr.drc" -rd input="$gds" -rd top_cell="$top" -rd $chk=true -rd thr=4 \
    -rd report="$out/klayout_$chk.xml" > "$out/klayout_$chk.log" 2>&1 &
done
( cd "$out" && magic -dnull -noconsole -rcfile "$PDK_ROOT/sky130A/libs.tech/magic/sky130A.magicrc" \
    "$deck/magic_drc.tcl" "$gds" "$top" "$PDK_ROOT" magic_drc.txt magic_drc.mag \
    > magic.log 2>&1 ) &
wait
for chk in feol beol offgrid; do
  n=$(grep -c '<item>' "$out/klayout_$chk.xml" || true); echo "klayout $chk: $n"
done
echo "magic: $(grep COUNT "$out/magic_drc.txt")"
