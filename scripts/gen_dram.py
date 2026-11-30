#!/usr/bin/env python3
"""Generate the sky130 3T gain cell DRAM test cells/blocks.

Usage: python scripts/gen_dram.py [--rows R] [--cols C] [--cell pair|array] [--out DIR]
Writes DIR/<top>.gds (with npc added around poly contacts), DIR/<top>.spi (PDKMaster
netlist) and DIR/<top>.lvs.spi (netgen form).
"""
import argparse, subprocess, sys
from pathlib import Path
from pdkmaster.io.klayout import export2db, merge
from c4m.pdk import sky130
from pdkmaster.design import library as _lbry
from c4m.flexmem.dram3t import DRAM3TFactory

ap = argparse.ArgumentParser()
ap.add_argument("--rows", type=int, default=4)
ap.add_argument("--cols", type=int, default=8)
ap.add_argument("--cell", default="array", choices=("pair", "array", "block", "core"))
ap.add_argument("--out", type=Path, default=Path("out/dram"))
ap.add_argument("--lvt", default="r", choices=("", "r"),
                help="read stack devices drawn low Vt (DRAM3TFactory lvt)")
args = ap.parse_args()

lib = _lbry.Library(name="DRAM3T_lib", tech=sky130.tech)
fab = DRAM3TFactory(
    lib=lib, cktfab=sky130.cktfab, layoutfab=sky130.layoutfab,
    nmos=sky130.tech.primitives["nfet_01v8"],
    nmos_lvt=sky130.tech.primitives["nfet_01v8_lvt"], lvt=args.lvt,
)
if args.cell == "pair":
    top = fab.pair()
elif args.cell == "array":
    top = fab.array(rows=args.rows, columns=args.cols)
elif args.cell == "core":
    top = fab.block(rows=args.rows, columns=args.cols, core=True)
else:
    top = fab.block(rows=args.rows, columns=args.cols)
bb = top.layout.boundary
print(f"{top.name}: {bb.width:.3f} x {bb.height:.3f} um = {bb.width*bb.height:.1f} um^2")
for c in lib.cells:
    c.layout
merge(lib)
args.out.mkdir(parents=True, exist_ok=True)
ly = export2db(lib, gds_layers=sky130.gds_layers, merge=False, add_pin_label=True)

gds = args.out / f"{top.name}.raw.gds"
ly.write(str(gds))
spi = args.out / f"{top.name}.spi"
spi.write_text(sky130.netlistfab.export_library(lib, header=f"* {top.name}", incl_dummysubcircuits=True))
subprocess.run([sys.executable, str(Path(__file__).parent / "refnet.py"), str(spi),
                str(args.out / f"{top.name}.lvs.spi")], check=True)
if args.cell in ("block", "core"):
    subprocess.run([sys.executable, str(Path(__file__).parent / "macro_views.py"), str(gds), top.name,
                    str(args.out), str(args.rows), str(args.cols)], check=True)
else:
    subprocess.run([sys.executable, str(Path(__file__).parent / "macro_views.py"), str(gds), top.name,
                    str(args.out), "0", "0"], check=False)
print("done")
