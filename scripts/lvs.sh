#!/bin/sh
# Sky130 LVS: lvs.sh <gds> <top> <ref.spi> <outdir>
# magic extracts the GDS (ext2spice lvs mode), netgen compares with the reference netlist
# using the open_pdks sky130A setup. Prints the netgen verdict.
set -e
gds=$(realpath "$1"); top=$2; ref=$(realpath "$3"); out=$4; mkdir -p "$out"; out=$(realpath "$out")
tech=$PDK_ROOT/sky130A/libs.tech
cd "$out"
cat > extract.tcl <<TCL
gds read $gds
load $top
extract do local
extract all
ext2spice lvs
ext2spice -o $top.ext.spice
quit -noprompt
TCL
magic -dnull -noconsole -rcfile $tech/magic/sky130A.magicrc extract.tcl > magic_extract.log 2>&1
netgen -batch lvs "$out/$top.ext.spice $top" "$ref $top" $tech/netgen/sky130A_setup.tcl \
  $out/lvs.report -json > netgen.log 2>&1 || true
# netgen compares subcells first (a subcell can fail on its own, e.g. untapped vss, and
# is then flattened); the verdict is the top cell's, the last "Final result" line
if grep "Final result" lvs.report | tail -1 | grep -q "Circuits match uniquely"; then
  echo "LVS: match ($(grep 'Number of devices' lvs.report | tail -1 | sed 's/ *|.*//'))"
else
  echo "LVS: MISMATCH, see $out/lvs.report"; tail -30 lvs.report; exit 1
fi
