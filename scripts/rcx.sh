#!/bin/sh
# R+C extraction of a GDS cell with magic (extresist): rcx.sh <gds> <top> <outdir>
set -e
gds=$(realpath "$1"); top=$2; out=$3; mkdir -p "$out"; out=$(realpath "$out")
cd "$out"
cat > rcx.tcl <<TCL
gds read $gds
load $top
flatten ${top}_flat
load ${top}_flat
select top cell
extract do local
extract do resistance
extract all
ext2sim labels on
ext2sim
extresist tolerance 10
extresist all
ext2spice cthresh 0
ext2spice extresist on
ext2spice -o $top.rcx.spice ${top}_flat
quit -noprompt
TCL
magic -dnull -noconsole -rcfile $PDK_ROOT/sky130A/libs.tech/magic/sky130A.magicrc rcx.tcl > magic_rcx.log 2>&1
sed -i.bak "s/ \*\*[A-Za-z]*$//" $top.rcx.spice
echo "extracted: $(grep -c '^X' $top.rcx.spice) devices, $(grep -c '^C' $top.rcx.spice) capacitors, $(grep -c '^R' $top.rcx.spice) resistors"
