![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg)

# 3T gain cell DRAM for Tiny Tapeout (sky130)

A 1 kbit (32x32) all-NMOS 3T gain cell DRAM in one tile, with refresh, a register
interface and a retention test engine. [docs/info.md](docs/info.md) describes the design
and registers, [docs/signoff.md](docs/signoff.md) the PVT, Monte Carlo and post-layout
simulations.

## Building

Next to this file: [c4m-flexmem](https://github.com/gregdavill/c4m-flexmem) (branch
`sky130-dram`), [c4m-pdk-sky130](https://gitlab.com/Chips4Makers/c4m-pdk-sky130),
[tt-support-tools](https://github.com/TinyTapeout/tt-support-tools) as `tt/` with its
Python environment in `.ttvenv/`, and sky130A (open_pdks 8afc834) installed with volare in
`pdk/`.

    nix-shell                               # tools and the PDKMaster Python environment
    scripts/make_macro.sh                   # DRAM macro, DRC, LVS -> macros/
    (cd test && make)                       # cocotb tests, RTL
    scripts/tt.sh --harden --no-docker      # LibreLane
    scripts/tt.sh --create-tt-submission && scripts/precheck.sh
    sim/signoff/all.sh && python3 sim/signoff/report.py
