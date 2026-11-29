#!/bin/sh
# Run the Tiny Tapeout precheck on tt_submission/ (after scripts/tt.sh --create-tt-submission)
cd "$(dirname "$0")/.."
root=$PWD
exec nix develop github:librelane/librelane/3.0.14 --command bash -c \
  "source .ttvenv/bin/activate && export PDK_ROOT=$root/pdk PDK=sky130A && cd tt/precheck && python precheck.py --gds $root/tt_submission/tt_um_dram3t.gds"
