#!/bin/sh
# Capacitance extraction of a GDS cell with magic: pex.sh <gds> <top> <outdir>
set -e
gds=$(realpath "$1"); top=$2; out=$3; mkdir -p "$out"; out=$(realpath "$out")
cd "$out"
cat > pex.tcl <<TCL
gds read $gds
load $top
flatten ${top}_flat
load ${top}_flat
extract do local
extract all
ext2spice cthresh 0
ext2spice -o $top.pex.spice ${top}_flat
quit -noprompt
TCL
magic -dnull -noconsole -rcfile $PDK_ROOT/sky130A/libs.tech/magic/sky130A.magicrc pex.tcl > magic_pex.log 2>&1
sed -i.bak "s/ \*\*[A-Za-z]*$//; s/^.subckt ${top}_flat/.subckt $top/; s/^.ends ${top}_flat/.ends $top/" $top.pex.spice
echo "extracted: $(grep -c '^X' $top.pex.spice) devices, $(grep -c '^C' $top.pex.spice) capacitors"
