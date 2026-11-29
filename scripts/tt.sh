#!/bin/sh
# Run tt-support-tools inside the LibreLane 3.0.14 nix environment: scripts/tt.sh <tt_tool args>
cd "$(dirname "$0")/.."
exec nix develop github:librelane/librelane/3.0.14 --command bash -c \
  "source .ttvenv/bin/activate && export DYLD_FALLBACK_LIBRARY_PATH=/nix/store/pka9lgzj5wdghwx6kh4qyjpkqy8m8qfy-cairo-1.18.6/lib && export PDK_ROOT=$PWD/pdk PDK=sky130A && python tt/tt_tool.py $*"
