#!/usr/bin/env python3
"""Add the column periphery to the DRAM core and write the macro.

Usage: macro_assemble.py <core.gds> <core.lvs.spi> <rows> <cols> <outdir>

The core (DRAM3TCore_<r>x<c>, PDKMaster/flexmem, finished by macro_views.py: diff/tap
split, npc, flat) has the bit array, the word line contacts and pins (metal3, left and
right) and the substrate taps. This adds, from sky130_fd_sc_hd cells, per bit column:

    precharge  einvp_1  A = vss, TE = pre, Z = rbl     (rbl driven high while pre)
    sense      inv_1    A = rbl, Y = q                  (q = ~rbl: the stored bit)
    write      buf_1    A = d,   X = wbl

Odd columns get their periphery below the array, even columns above it (rotated 180
degrees), so each column has a slot of 2.76 um (6 sites) for its cells: row X (next to
the array, flipped: vss rail facing the array) einvp_1 + tapvpwrvgnd_1, row Y inv_1 +
buf_1 sharing the vpwr rail with row X. The tap columns of the array (1.38 um) get a
tap + fill_2 in both rows.

Pins: wwl[r], rwl[r] (metal3, from the core), d[c], q[c] (metal2, bottom edge for odd
columns, top edge for even ones), pre (metal3, bottom and top, joined in the right edge
column), vdd (metal3 rails), vss (metal3 rails, metal2 straps).
Writes <outdir>/DRAM3TMacro_<r>x<c>.gds and .spi (LVS netlist); the LEF/lib/v views
come from macro_views.write_views().
"""
import os
import sys
from pathlib import Path
import klayout.db as kdb

sys.path.insert(0, str(Path(__file__).parent))
import macro_views

core_gds, core_spi, ROWS, COLS, outdir = (
    sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), Path(sys.argv[5]))
outdir.mkdir(parents=True, exist_ok=True)
SC_GDS = Path(os.environ["PDK_ROOT"]) / "sky130A/libs.ref/sky130_fd_sc_hd/gds/sky130_fd_sc_hd.gds"
SC_SPI = Path(os.environ["PDK_ROOT"]) / "sky130A/libs.ref/sky130_fd_sc_hd/spice/sky130_fd_sc_hd.spice"

# ---- geometry shared with c4m.flexmem.dram3t (um)
BW, BH = 1.38, 1.525          # bit cell
XA, XB = 0.345, 1.035         # wbl / rbl metal2 in a bit column
TAP_EVERY = 8
def col_x(c): return c*BW + (c//TAP_EVERY)*BW
WA, HA = col_x(COLS - 1) + BW, ROWS*BH
EDGE = 2.5                    # core edge columns
X_TAP_EDGE = 1.9              # vss metal2 strap of the edge columns (from the array edge)
X_PRE_STRAP = 1.2             # pre metal2 strap in the right edge column
X_VDD_STRAP = 0.5             # vdd metal2 strap in the right edge column
SH = 2.72                     # sc_hd row height
SLOT = 2.76
Y_XTOP = -0.8                 # row X top (vss rail), bottom side
Y_VDD = Y_XTOP - SH           # shared vpwr rail
Y_YBOT = Y_XTOP - 2*SH        # row Y bottom (vss rail)
Y_EDGE = Y_YBOT - 0.66        # macro bottom edge
Y_PRE = Y_XTOP - 1.36         # pre metal3 line (at the TE contact)
NAME = f"DRAM3TMacro_{ROWS}x{COLS}"

ly = kdb.Layout()
ly.dbu = 0.001
ly.read(core_gds)
core = ly.cell(f"DRAM3TCore_{ROWS}x{COLS}")
top = ly.create_cell(NAME)
top.insert(kdb.CellInstArray(core.cell_index(), kdb.Trans()))

sc = kdb.Layout(); sc.read(str(SC_GDS))
cells = {}
for n in ("einvp_1", "inv_1", "buf_1", "tapvpwrvgnd_1", "fill_2"):
    full = f"sky130_fd_sc_hd__{n}"
    c = ly.create_cell(full)
    c.copy_tree(sc.cell(full))
    # no pin shapes or labels of the cells in the macro: after flattening their names
    # (A, Y, VPWR, ...) would join the nets of all cells
    for li_ in ly.layer_indexes():
        info = ly.get_info(li_)
        shapes = c.shapes(li_)
        if info.datatype == 16:
            shapes.clear()
        else:
            for sh in [sh for sh in shapes.each() if sh.is_text()]:
                shapes.erase(sh)
    cells[n] = c

L = {n: ly.layer(*ld) for n, ld in {
    "li": (67, 20), "mcon": (67, 44), "m1": (68, 20), "via": (68, 44), "m2": (69, 20),
    "via2": (69, 44), "m3": (70, 20), "m2pin": (69, 16), "m3pin": (70, 16),
}.items()}

def box(cell, layer, l, b, r, t):
    cell.shapes(L[layer]).insert(kdb.DBox(l, b, r, t))
def mcon(cell, x, y):            # on li; metal1 pad 0.06 along x, 0.03 along y
    box(cell, "mcon", x - 0.085, y - 0.085, x + 0.085, y + 0.085)
    box(cell, "m1", x - 0.145, y - 0.115, x + 0.145, y + 0.115)
def via(cell, x, y, m1_horiz=True):   # metal1/metal2 pads; metal2 vertical (track)
    box(cell, "via", x - 0.075, y - 0.075, x + 0.075, y + 0.075)
    if m1_horiz:
        box(cell, "m1", x - 0.16, y - 0.13, x + 0.16, y + 0.13)
    else:
        box(cell, "m1", x - 0.13, y - 0.16, x + 0.13, y + 0.16)
    box(cell, "m2", x - 0.13, y - 0.16, x + 0.13, y + 0.16)
def via2(cell, x, y):            # metal2 pad (vertical), metal3 pad
    box(cell, "via2", x - 0.1, y - 0.1, x + 0.1, y + 0.1)
    box(cell, "m2", x - 0.14, y - 0.185, x + 0.14, y + 0.185)
    box(cell, "m3", x - 0.165, y - 0.165, x + 0.165, y + 0.165)
def pin(cell, layer, name, l, b, r, t):
    box(cell, layer, l, b, r, t)
    box(cell, layer + "pin", l, b, r, t)
    cell.shapes(L[layer + "pin"]).insert(kdb.DText(name, kdb.DTrans(kdb.DVector((l + r)/2, (b + t)/2))))

# ---- slot cells (local u from 0, y global for the bottom side; the array at y >= 0)
def make_slot(name, u_wbl, u_rbl):
    s = ly.create_cell(name)
    # row X: flipped (M0): local (u, v) -> (u, Y_XTOP - v)
    s.insert(kdb.CellInstArray(cells["einvp_1"].cell_index(), kdb.DTrans(kdb.DTrans.M0, kdb.DVector(0, Y_XTOP)).to_itype(ly.dbu)))
    s.insert(kdb.CellInstArray(cells["tapvpwrvgnd_1"].cell_index(), kdb.DTrans(kdb.DTrans.M0, kdb.DVector(2.30, Y_XTOP)).to_itype(ly.dbu)))
    # row Y: local (u, v) -> (u, Y_YBOT + v)
    s.insert(kdb.CellInstArray(cells["buf_1"].cell_index(), kdb.DTrans(kdb.DVector(0, Y_YBOT)).to_itype(ly.dbu)))
    s.insert(kdb.CellInstArray(cells["inv_1"].cell_index(), kdb.DTrans(kdb.DVector(1.38, Y_YBOT)).to_itype(ly.dbu)))
    X = lambda v: Y_XTOP - v
    Y = lambda v: Y_YBOT + v
    # TE -> pre: mcon, via, metal2 stub, via2 onto the pre metal3 line
    mcon(s, 0.315, X(1.36)); via(s, 0.315, X(1.36)); via2(s, 0.315, X(1.36))
    # A tied to vss: metal1 strap to the row X vss rail
    mcon(s, 2.095, X(1.70))
    box(s, "m1", 1.98, X(1.70) - 0.145, 2.21, Y_XTOP)
    # Z -> rbl
    yz = X(2.21)
    mcon(s, 1.92, yz)
    box(s, "m1", min(1.775, u_rbl - 0.16), yz - 0.115, max(2.065, u_rbl + 0.16), yz + 0.115)
    via(s, u_rbl, yz)
    # buf X -> wbl
    yw = Y(2.0)
    mcon(s, 1.16, yw)
    box(s, "m1", min(1.015, u_wbl - 0.16), yw - 0.115, max(1.305, u_wbl + 0.16), yw + 0.115)
    via(s, u_wbl, yw)
    # inv A <- rbl
    ya = Y(1.195)
    mcon(s, 1.865, ya)
    box(s, "m1", min(1.72, u_rbl - 0.16), ya - 0.115, max(2.01, u_rbl + 0.16), ya + 0.115)
    via(s, u_rbl, ya)
    # bit lines from the array edge (y = 0) to their last via
    box(s, "m2", u_wbl - 0.13, yw - 0.16, u_wbl + 0.13, 0.0)
    box(s, "m2", u_rbl - 0.13, ya - 0.16, u_rbl + 0.13, 0.0)
    # inv Y -> q, buf A <- d: metal2 to the macro edge (pins drawn by the caller)
    yq = Y(0.55)
    mcon(s, 2.265, yq); via(s, 2.265, yq)
    box(s, "m2", 2.265 - 0.13, Y_EDGE, 2.265 + 0.13, yq + 0.16)
    yd = Y(1.17)
    mcon(s, 0.275, yd); via(s, 0.275, yd)
    box(s, "m2", 0.275 - 0.13, Y_EDGE, 0.275 + 0.13, yd + 0.16)
    return s

# bottom slot serves the odd column of the pair: its wbl/rbl are at 1.38 + XA/XB.
# top slot (placed rotated 180 degrees) serves the even column at XA/XB, i.e. at
# local 2.76 - XA / 2.76 - XB
slot_b = make_slot("dram_slot_b", 1.38 + XA, 1.38 + XB)
slot_t = make_slot("dram_slot_t", SLOT - XA, SLOT - XB)
U_D, U_Q = 0.275, 2.265           # local u of the d and q metal2 tracks

tapcol = ly.create_cell("dram_tapcol")
for (cn, x0) in (("tapvpwrvgnd_1", 0.0), ("fill_2", 0.46)):
    tapcol.insert(kdb.CellInstArray(cells[cn].cell_index(), kdb.DTrans(kdb.DTrans.M0, kdb.DVector(x0, Y_XTOP)).to_itype(ly.dbu)))
    tapcol.insert(kdb.CellInstArray(cells[cn].cell_index(), kdb.DTrans(kdb.DVector(x0, Y_YBOT)).to_itype(ly.dbu)))
# rails to metal3: vss (row X top, row Y bottom) and vdd (shared) at the tap column centre
for y in (Y_XTOP, Y_VDD, Y_YBOT):
    via(tapcol, 0.69, y, m1_horiz=True); via2(tapcol, 0.69, y)

R180 = kdb.DTrans.R180
def place(cell, x, top_side):
    if top_side:   # rotate 180 degrees about the slot: (u, y) -> (x + w - u, HA - y)
        w = SLOT if cell in (slot_b, slot_t) else BW
        tr = kdb.DTrans(R180, kdb.DVector(x + w, HA))
    else:
        tr = kdb.DTrans(kdb.DVector(x, 0))
    top.insert(kdb.CellInstArray(cell.cell_index(), tr.to_itype(ly.dbu)))

def pin_y(top_side, y):
    return HA - y if top_side else y

for k in range(COLS//2):
    x0 = col_x(2*k)
    place(slot_b, x0, False)          # column 2k+1
    place(slot_t, x0, True)           # column 2k
    for c, top_side in ((2*k + 1, False), (2*k, True)):
        for u, nm in ((U_D, "d"), (U_Q, "q")):
            x = x0 + (SLOT - u if top_side else u)
            y0, y1 = sorted((pin_y(top_side, Y_EDGE), pin_y(top_side, Y_EDGE + 0.5)))
            pin(top, "m2", f"{nm}[{c}]", x - 0.13, y0, x + 0.13, y1)
for g in range(1, COLS//TAP_EVERY):
    xt = col_x(g*TAP_EVERY) - BW
    place(tapcol, xt, False)
    place(tapcol, xt, True)

# ---- global rails, straps, pre, pins
XL, XR = -EDGE, WA + EDGE
for top_side in (False, True):
    py = lambda y: pin_y(top_side, y)
    # vss metal1 rails out to the edge metal2 straps, straps down to the periphery
    for y in (Y_XTOP, Y_YBOT):
        yy = py(y)
        box(top, "m1", -X_TAP_EDGE - 0.16, yy - 0.24, WA + X_TAP_EDGE + 0.16, yy + 0.24)
        for xs in (-X_TAP_EDGE, WA + X_TAP_EDGE):
            via(top, xs, yy); via2(top, xs, yy)
    for xs in (-X_TAP_EDGE, WA + X_TAP_EDGE):
        y0, y1 = sorted((py(Y_YBOT - 0.2), py(0.0)))
        box(top, "m2", xs - 0.14, y0, xs + 0.14, y1)
    # metal3 rails over the full width (pins): vss, vdd, vss; pre line
    for y, nm, hh in ((Y_XTOP, "vss", 0.24), (Y_VDD, "vdd", 0.24), (Y_YBOT, "vss", 0.24)):
        yy = py(y)
        pin(top, "m3", nm, XL, yy - hh, XR, yy + hh)
    yy = py(Y_PRE)
    pin(top, "m3", "pre", 0.0, yy - 0.15, WA + X_PRE_STRAP + 0.165, yy + 0.15)
    via2(top, WA + X_PRE_STRAP, yy)
# pre: metal2 strap joining the bottom and top pre lines in the right edge column
box(top, "m2", WA + X_PRE_STRAP - 0.14, Y_PRE - 0.185, WA + X_PRE_STRAP + 0.14, HA - Y_PRE + 0.185)
# vdd: metal2 strap joining the bottom and top vdd rails (one vdd net inside the macro,
# not only through the PDN), in the right edge column (free since the word line
# contacts are all on the left)
for yy in (Y_VDD, HA - Y_VDD):
    via2(top, WA + X_VDD_STRAP, yy)
box(top, "m2", WA + X_VDD_STRAP - 0.14, Y_VDD - 0.185, WA + X_VDD_STRAP + 0.14, HA - Y_VDD + 0.185)

# n implant between the array (ends 0.25 below its edge) and row X (vss side, n implant
# from 0.19 below its top): the 0.36 um gap would violate nsdm spacing (0.38)
nsdm = ly.layer(93, 44)
for y0, y1 in ((Y_XTOP + 0.19, -0.25), (HA + 0.25, HA - Y_XTOP - 0.19)):
    top.shapes(nsdm).insert(kdb.DBox(0.0, y0, WA, y1))

bb = kdb.DBox(XL, Y_EDGE, XR, HA - Y_EDGE)
prb = ly.layer(235, 4)
top.shapes(prb).clear()
core.shapes(prb).clear()
top.shapes(prb).insert(bb)
top.flatten(-1, True)
ly.cleanup()
gds = outdir / f"{NAME}.gds"
ly.write(str(gds))

# ---- LVS netlist: core + sc_hd cells
core_txt = Path(core_spi).read_text()
lines = [f"* {NAME}: DRAM core + sky130_fd_sc_hd column periphery",
         f".include {SC_SPI}", core_txt, ""]
ports = ([f"wwl[{r}]" for r in range(ROWS)] + [f"rwl[{r}]" for r in range(ROWS)]
         + [f"d[{c}]" for c in range(COLS)] + [f"q[{c}]" for c in range(COLS)] + ["pre", "vdd", "vss"])
lines.append(f".subckt {NAME} " + " ".join(ports))
core_ports = None
for ln in core_txt.splitlines():
    if ln.startswith(f".subckt DRAM3TCore_{ROWS}x{COLS} "):
        core_ports = ln.split()[2:]
lines.append(f"Xcore {' '.join(core_ports)} DRAM3TCore_{ROWS}x{COLS}")
for c in range(COLS):
    lines.append(f"Xpre{c} vss pre vss vss vdd vdd rbl[{c}] sky130_fd_sc_hd__einvp_1")
    lines.append(f"Xsen{c} rbl[{c}] vss vss vdd vdd q[{c}] sky130_fd_sc_hd__inv_1")
    lines.append(f"Xwr{c} d[{c}] vss vss vdd vdd wbl[{c}] sky130_fd_sc_hd__buf_1")
lines += [f".ends {NAME}", ""]
(outdir / f"{NAME}.spi").write_text("\n".join(lines))

macro_views.write_views(str(gds), NAME, outdir, ROWS, COLS, kind="macro")
print(f"{NAME}: {bb.width():.2f} x {bb.height():.2f} um = {bb.width()*bb.height():.0f} um^2")
