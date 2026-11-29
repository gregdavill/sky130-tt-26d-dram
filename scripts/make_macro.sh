#!/bin/sh
# Generate the DRAM macro (core + column periphery), check it (DRC, LVS) and install its
# views in macros/. usage: scripts/make_macro.sh [rows] [cols]
set -e
cd "$(dirname "$0")/.."
rows=${1:-32}; cols=${2:-32}; core=DRAM3TCore_${rows}x${cols}; top=DRAM3TMacro_${rows}x${cols}
python scripts/gen_dram.py --cell core --rows $rows --cols $cols --out out/core
python scripts/macro_assemble.py out/core/$core.gds out/core/$core.lvs.spi $rows $cols out/macro
scripts/drc.sh out/macro/$top.gds $top out/macro/drc
scripts/lvs.sh out/macro/$top.gds $top out/macro/$top.spi out/macro/lvs
mkdir -p macros
for e in gds lef lib v spi; do cp out/macro/$top.$e macros/; done
echo "installed macros/$top.*"
