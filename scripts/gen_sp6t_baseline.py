"""Baseline check that the upstream flexmem SP6T generator runs for sky130."""
import sys, time
from pathlib import Path
from pdkmaster.io.klayout import export2db, merge
from c4m.pdk import sky130
out = Path(sys.argv[1] if len(sys.argv) > 1 else "out/baseline"); out.mkdir(parents=True, exist_ok=True)
name = "SP6T_Block_128x8"
lib = sky130.Library(name=name + "_lib") if hasattr(sky130, "Library") else None
t = time.time()
from pdkmaster.design import library as _lbry
if lib is None:
    lib = _lbry.Library(name=name + "_lib", tech=sky130.tech)
fab = sky130.SPSRAMFactory(lib=lib)
block = fab.block(words=128, word_size=8, we_size=1, cell_name="_Block_128x8")
bb = block.layout.boundary
print(f"size {bb.width:.2f} x {bb.height:.2f} um  ({time.time()-t:.1f}s)")
for c in lib.cells: c.layout
merge(lib)
ly = export2db(lib, gds_layers=sky130.gds_layers, merge=False, add_pin_label=True)
ly.write(str(out / f"{name}.gds"))
(out / f"{name}.spi").write_text(sky130.netlistfab.export_library(lib, header=f"* {name}", incl_dummysubcircuits=True))
print("ok", block.name)
