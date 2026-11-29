#!/usr/bin/env python3
"""Finish the DRAM macro GDS for sky130 and write the LibreLane views.

Usage: macro_views.py <in.gds> <top> <outdir> <rows> <cols>

GDS (PDKMaster export -> foundry layers):
  * difftap (65/20) split into diff (65/20) and tap (65/44) by implant/well, per cell
    (as c4m-pdk-sky130 scripts/conv_c4msky130_to_sky130.py)
  * npc (95/20) around poly contacts, clusters closer than 0.27 um as one box, per cell
  * pin shapes/labels of subcells removed, then flattened to one cell (no subcell names
    to clash with other Tiny Tapeout projects)
Views: <top>.lef (pins + OBS), <top>.lib (pins and capacitances, no arcs), <top>.v
(black box with USE_POWER_PINS).
"""
import sys
from pathlib import Path
import klayout.db as kdb

def finish(src, top_name, outdir):
    """foundry layers (diff/tap, npc), subcell pins removed, flattened; returns the gds path"""
    outdir = Path(outdir); outdir.mkdir(parents=True, exist_ok=True)
    ly = kdb.Layout(); ly.read(src)
    L = lambda l, d: ly.layer(l, d)
    nwell, diff, tap, nsdm, psdm = L(64, 20), L(65, 20), L(65, 44), L(93, 44), L(94, 20)
    licon, poly, npc = L(66, 44), L(66, 20), L(95, 20)
    PIN = {"li1": (67, 16), "met1": (68, 16), "met2": (69, 16), "met3": (70, 16), "poly": (66, 16)}
    DRAW = {"li1": (67, 20), "met1": (68, 20), "met2": (69, 20), "met3": (70, 20)}
    top = ly.cell(top_name)

    for cell in ly.each_cell():
        # difftap -> diff + tap
        nw = kdb.Region(cell.shapes(nwell))
        tap_cover = (kdb.Region(cell.shapes(nsdm)) & nw) + (kdb.Region(cell.shapes(psdm)) - nw)
        dt = kdb.Region(cell.shapes(diff))
        t = dt & tap_cover
        cell.shapes(diff).clear(); cell.shapes(diff).insert(dt - t)
        cell.shapes(tap).insert(t)
        # npc
        pc = kdb.Region(cell.shapes(licon)) & kdb.Region(cell.shapes(poly))
        if not pc.is_empty():
            grown = pc.sized(100).sized(134, 134, 5).merged()
            boxes = kdb.Region()
            for p in grown.each():
                boxes.insert(p.bbox().enlarged(-134, -134))
            cell.shapes(npc).insert(boxes.merged())
        # subcell pins
        if cell.cell_index() != top.cell_index():
            for ld in PIN.values():
                cell.shapes(L(*ld)).clear()
    top.flatten(-1, True)
    for c in [c for c in ly.each_cell() if c.cell_index() != top.cell_index()]:
        pass
    ly.cleanup()
    gds = outdir / f"{top_name}.gds"
    ly.write(str(gds))

    return gds

def write_views(gds, top_name, outdir, rows, cols, kind="block"):
    """LEF (pins from the top level pin shapes and labels, OBS), Liberty (pins only),
    Verilog black box. kind "block": array only (wwl/rwl/wbl/rbl/vss); "macro": with the
    column periphery (wwl/rwl/d/q/pre/vdd/vss)."""
    outdir = Path(outdir)
    ly = kdb.Layout(); ly.read(str(gds))
    L = lambda l, d: ly.layer(l, d)
    PIN = {"li1": (67, 16), "met1": (68, 16), "met2": (69, 16), "met3": (70, 16), "poly": (66, 16)}
    DRAW = {"li1": (67, 20), "met1": (68, 20), "met2": (69, 20), "met3": (70, 20)}
    top = ly.cell(top_name)
    dbu = ly.dbu
    prb = kdb.Region(top.shapes(L(235, 4)))
    bb = prb.bbox() if not prb.is_empty() else top.bbox()
    def um(v): return f"{v*dbu:.3f}"
    pins: dict[str, list[tuple[str, kdb.Box]]] = {}
    for lname, ld in PIN.items():
        li_ = L(*ld)
        shapes = [s for s in top.shapes(li_).each() if s.is_box() or s.is_polygon()]
        texts = [s.text for s in top.shapes(li_).each() if s.is_text()]
        for s in shapes:
            box = s.bbox()
            names = {tx.string for tx in texts if box.contains(tx.trans.disp.to_p())}
            if len(names) != 1:
                raise SystemExit(f"pin shape {box} on {lname} has labels {names}")
            pins.setdefault(names.pop(), []).append((lname, box))
    def pin_dir(n):
        if n == "vss": return ("INOUT", "GROUND")
        if n == "vdd": return ("INOUT", "POWER")
        if n.startswith("rbl"): return ("INOUT", "SIGNAL")
        if n.startswith("q["): return ("OUTPUT", "SIGNAL")
        return ("INPUT", "SIGNAL")
    lef = [
        "VERSION 5.7 ;", 'BUSBITCHARS "[]" ;', 'DIVIDERCHAR "/" ;',
        f"MACRO {top_name}", "  CLASS BLOCK ;", f"  FOREIGN {top_name} {um(bb.left)} {um(bb.bottom)} ;",
        f"  ORIGIN {um(-bb.left)} {um(-bb.bottom)} ;", f"  SIZE {um(bb.width())} BY {um(bb.height())} ;",
        "  SYMMETRY X Y ;",
    ]
    def sortkey(n):
        import re
        m = re.match(r"(\w+)\[(\d+)\]", n)
        return (m.group(1), int(m.group(2))) if m else (n, -1)
    for name in sorted(pins, key=sortkey):
        d, use = pin_dir(name)
        lef += [f"  PIN {name}", f"    DIRECTION {d} ;", f"    USE {use} ;"]
        if use in ("GROUND", "POWER"):
            lef.append("    SHAPE ABUTMENT ;")
        lef.append("    PORT")
        for lname, box in pins[name]:
            lef += [f"      LAYER {lname} ;",
                    f"        RECT {um(box.left)} {um(box.bottom)} {um(box.right)} {um(box.top)} ;"]
        lef += ["    END", f"  END {name}"]
    lef.append("  OBS")
    # li1/met1 (and the device layers below): the whole macro
    for lname in ("li1", "met1"):
        lef += [f"    LAYER {lname} ;", f"      RECT {um(bb.left)} {um(bb.bottom)} {um(bb.right)} {um(bb.top)} ;"]
    # met2/met3: drawn metal that is not a pin, grown by the minimum spacing
    SPACE = {"met2": 140, "met3": 300}
    for lname in ("met2", "met3"):
        drawn = kdb.Region(top.shapes(L(*DRAW[lname]))).merged()
        pinr = kdb.Region([b for n in pins for ln, b in pins[n] if ln == lname])
        obs = (drawn - pinr).merged()
        if obs.is_empty():
            continue
        lef.append(f"    LAYER {lname} ;")
        for p in obs.decompose_trapezoids_to_region().each():
            b = p.bbox()
            lef.append(f"      RECT {um(b.left)} {um(b.bottom)} {um(b.right)} {um(b.top)} ;")
    lef += ["  END", f"END {top_name}", "END LIBRARY", ""]
    (outdir / f"{top_name}.lef").write_text("\n".join(lef))

    # ---- Liberty: pins only (no arcs: the sequencer times every access in clock cycles)
    lib = [f"library ({top_name}) {{",
           '  delay_model : table_lookup ;', '  time_unit : "1ns" ;', '  voltage_unit : "1V" ;',
           '  current_unit : "1mA" ;', '  capacitive_load_unit (1, pf) ;', '  pulling_resistance_unit : "1kohm" ;',
           '  leakage_power_unit : "1nW" ;', '  nom_process : 1 ; nom_temperature : 25 ; nom_voltage : 1.8 ;',
           '  default_max_transition : 1.5 ;',
           '  input_threshold_pct_rise : 50 ; input_threshold_pct_fall : 50 ;',
           '  output_threshold_pct_rise : 50 ; output_threshold_pct_fall : 50 ;',
           '  slew_lower_threshold_pct_rise : 20 ; slew_lower_threshold_pct_fall : 20 ;',
           '  slew_upper_threshold_pct_rise : 80 ; slew_upper_threshold_pct_fall : 80 ;',
           '  operating_conditions (tt_025C_1v80) { process : 1 ; temperature : 25 ; voltage : 1.8 ; }',
           '  default_operating_conditions : tt_025C_1v80 ;',
           '  voltage_map (vss, 0.0) ;',
           '  voltage_map (vdd, 1.8) ;',
           f"  type (bus{rows}) {{ base_type : array ; data_type : bit ; bit_width : {rows} ; bit_from : {rows-1} ; bit_to : 0 ; downto : true ; }}",
           f"  type (bus{cols}) {{ base_type : array ; data_type : bit ; bit_width : {cols} ; bit_from : {cols-1} ; bit_to : 0 ; downto : true ; }}",
           f"  cell ({top_name}) {{", "    area : %.3f ;" % (bb.width()*bb.height()*dbu*dbu),
           "    dont_touch : true ; dont_use : true ;",
           "    pg_pin (vss) { pg_type : primary_ground ; voltage_name : vss ; }"]
    if kind == "macro":
        lib.append("    pg_pin (vdd) { pg_type : primary_power ; voltage_name : vdd ; }")
    # capacitances (pF): word line = cols gates + poly; bit lines = rows junctions + metal2;
    # macro: d/pre are standard cell inputs, q a standard cell output
    C_WL, C_WBL, C_RBL = 0.002 + cols*0.0008, 0.002 + rows*0.0006, 0.002 + rows*0.0006
    if kind == "macro":
        pins_lib = (("wwl", rows, "input", C_WL), ("rwl", rows, "input", C_WL),
                    ("d", cols, "input", 0.0025), ("q", cols, "output", None))
    else:
        pins_lib = (("wwl", rows, "input", C_WL), ("rwl", rows, "input", C_WL),
                    ("wbl", cols, "input", C_WBL), ("rbl", cols, "inout", C_RBL))
    rel = "      related_ground_pin : vss ;" + (" related_power_pin : vdd ;" if kind == "macro" else "")
    for name, width, d, c in pins_lib:
        lib += [f"    bus ({name}) {{", f"      bus_type : bus{width} ;", f"      direction : {d} ;", rel]
        if c is not None:
            lib.append(f"      capacitance : {c:.4f} ;")
        if d == "inout":
            lib.append("      three_state : \"0\" ;")
        lib.append("    }")
    if kind == "macro":
        lib += ["    pin (pre) {", "      direction : input ;", "      capacitance : 0.0800 ;", rel, "    }"]
    lib += ["  }", "}", ""]
    (outdir / f"{top_name}.lib").write_text("\n".join(lib))

    # ---- Verilog black box
    if kind == "macro":
        ports = f"""`ifdef USE_POWER_PINS
    inout vdd,
    inout vss,
`endif
    input  [{rows-1}:0] wwl,
    input  [{rows-1}:0] rwl,
    input  [{cols-1}:0] d,
    output [{cols-1}:0] q,
    input  pre"""
    else:
        ports = f"""`ifdef USE_POWER_PINS
    inout vss,
`endif
    input  [{rows-1}:0] wwl,
    input  [{rows-1}:0] rwl,
    input  [{cols-1}:0] wbl,
    inout  [{cols-1}:0] rbl"""
    (outdir / f"{top_name}.v").write_text(
        f"// {top_name}: 3T gain cell DRAM macro, {rows} rows x {cols} bits (black box)\n"
        f"(* blackbox *)\nmodule {top_name} (\n{ports}\n);\nendmodule\n")
    print(f"wrote {gds}, .lef ({len(pins)} pins), .lib, .v; {um(bb.width())} x {um(bb.height())} um")


if __name__ == "__main__":
    src, top_name, outdir, rows, cols = sys.argv[1], sys.argv[2], Path(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5])
    gds = finish(src, top_name, outdir)
    write_views(gds, top_name, outdir, rows, cols)
