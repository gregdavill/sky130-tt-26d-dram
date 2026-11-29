{ pkgs ? import (fetchTarball {
    # nixpkgs-26.05-darwin
    url = "https://github.com/NixOS/nixpkgs/archive/752cbac9446602fbb78bdd1c3597455a3dd38432.tar.gz";
    sha256 = "0h4w0f8nkmpmmpjky3blvc2r147s515pc0z4hisywln4ryryr29z";
  }) {} }:
# Sky130 3T gain cell DRAM for Tiny Tapeout, built with Chips4Makers PDKMaster /
# c4m-flexmem (local fork in ./c4m-flexmem, branch sky130-dram).
#
# Tools come from nix; the PDKMaster python stack goes into .venv, resolved from
# c4m-pdk-sky130/uv.lock.
# The sky130A PDK (models, KLayout/magic/netgen decks, sky130_fd_sc_hd) is installed by
# volare into ./pdk (PDK_ROOT).
let
  ngspice46 = pkgs.ngspice.overrideAttrs (_: rec {
    patches = [ ./nix/ngspice-darwin-avail-mem.patch ];
    version = "46";
    src = pkgs.fetchurl {
      url = "mirror://sourceforge/ngspice/ngspice-${version}.tar.gz";
      sha256 = "16y1ci6vpvcxx6szgch1ml68qv2nbbzxdp3nj9j0c2wly6d6kld0";
    };
  });
  opensta = import ./nix/opensta.nix { inherit pkgs; };
in
pkgs.mkShell {
  packages = with pkgs; [ python312 uv klayout git gnumake iverilog yosys
                          ngspice46 magic-vlsi netgen-vlsi opensta ];
  shellHook = ''
    export UV_PYTHON=${pkgs.python312}/bin/python3
    export UV_PROJECT_ENVIRONMENT=$PWD/.venv
    export PDK_ROOT=$PWD/pdk
    export PDK=sky130A
    if [ ! -d .venv ]; then
      uv sync --project c4m-pdk-sky130 --frozen --group dev --no-group fixeddeps
      uv pip install --python .venv/bin/python -e ./c4m-flexmem --no-deps
      uv pip install --python .venv/bin/python -e ./c4m-pdk-sky130 --no-deps
      uv pip install --python .venv/bin/python -r test/requirements.txt
    fi
    source .venv/bin/activate
    [ -d ${pkgs.klayout}/Applications ] && export PATH=${pkgs.klayout}/Applications/klayout.app/Contents/MacOS:$PATH
  '';
}
