"""Post-layout write/read check of the 4x8 macro (extracted C netlist), ngspice.

Writes 0xAA, 0x55, 0xFF, 0x00 into rows 0..3, then reads every row: rbl precharged by
a PMOS (one 20 ns phase), rwl high for 40 ns, rbl sampled at the end of it. A read is
inverting: rbl low <=> bit 1. 5 fF extra on every rbl stands for routing and the
standard cell pins. corner/temp from the command line.
"""
import os, re, subprocess, sys
from pathlib import Path
corner = sys.argv[1] if len(sys.argv) > 1 else "tt"
temp = sys.argv[2] if len(sys.argv) > 2 else "27"
ROWS = int(sys.argv[3]) if len(sys.argv) > 3 else 4
COLS = int(sys.argv[4]) if len(sys.argv) > 4 else 8
TOP = f"DRAM3TBlock_{ROWS}x{COLS}"
root = Path(__file__).resolve().parents[2]
pex = root / f"out/dram/pex_{ROWS}x{COLS}/{TOP}.pex.spice"
lib = Path(os.environ["PDK_ROOT"]) / "sky130A/libs.tech/ngspice/sky130.lib.spice"
out = root / "out/sim/func"; out.mkdir(parents=True, exist_ok=True)
T = 20e-9; tr = 0.2e-9
M = (1 << COLS) - 1
data = [0xAAAAAAAA & M, 0x55555555 & M, M, 0]
rows_t = [0, 1, ROWS - 2, ROWS - 1]           # rows written/read (data[i] -> rows_t[i])
# schedule (in phases): write row r: phases 2r..2r+1 wwl high; reads start at phase 10
events = {f"wwl[{r}]": [] for r in range(ROWS)}
events.update({f"rwl[{r}]": [] for r in range(ROWS)})
events.update({f"wbl[{c}]": [] for c in range(COLS)})
events["pre_n"] = []
def pulse(name, t0, t1):
    events[name].append((t0, t1))
for r, d in enumerate(data):
    t0 = (1 + 3*r)*T
    pulse(f"wwl[{rows_t[r]}]", t0, t0 + 2*T)
    for c in range(COLS):
        if (d >> c) & 1:
            pulse(f"wbl[{c}]", t0 - T/2, t0 + 2*T + T/2)
samples = []
for r in range(4):
    t0 = (14 + 4*r)*T
    events["pre_n"].append((t0, t0 + T))       # low pulse (inverted below)
    pulse(f"rwl[{rows_t[r]}]", t0 + T, t0 + 3*T)
    samples.append((r, t0 + 3*T - 0.5e-9))
tend = (14 + 16 + 1)*T
def pwl(evs, invert=False):
    lo, hi = (1.8, 0.0) if invert else (0.0, 1.8)
    pts = [(0, lo)]
    merged = []
    for t0, t1 in sorted(evs):
        if merged and t0 <= merged[-1][1] + 2*tr:
            merged[-1] = (merged[-1][0], max(merged[-1][1], t1))
        else:
            merged.append((t0, t1))
    for t0, t1 in merged:
        pts += [(t0, lo), (t0 + tr, hi), (t1, hi), (t1 + tr, lo)]
    return "PWL(" + " ".join(f"{t:.4g} {v}" for t, v in pts) + ")"
src = []
for name, evs in events.items():
    if not evs and name != "pre_n":
        src.append(f"v{name.replace('[','_').replace(']','')} {name} 0 0")
        continue
    if name == "pre_n":
        src.append(f"vpre pre_n 0 {pwl(evs, invert=True)}")
    else:
        node = name
        src.append(f"v{name.replace('[','_').replace(']','')} {node} 0 {pwl(evs)}")
pre = "\n".join(
    f"xp{c} rbl[{c}] pre_n vdd vdd sky130_fd_pr__pfet_01v8 w=1.0 l=0.15\ncx{c} rbl[{c}] 0 5f"
    for c in range(COLS))
meas = "\n".join(f"meas tran r{r}c{c} find v(rbl[{c}]) at={t:.4g}"
                 for r, t in samples for c in range(COLS))
deck = f"""* {TOP} post-layout write/read, {corner} {temp}C
.lib {lib} {corner}
.temp {temp}
.option method=gear klu
.include {pex}
vvdd vdd 0 1.8
vvss vss 0 0
{chr(10).join(src)}
{pre}
.tran 0.1n {tend:.4g}
.control
run
{meas}
.endc
.end
"""
f = out / f"rw_{ROWS}x{COLS}_{corner}_{temp}.sp"
f.write_text(deck)
r = subprocess.run(["ngspice", "-b", str(f)], capture_output=True, text=True)
vals = {k: float(v) for k, v in re.findall(r"^(r\dc\d+)\s*=\s*(\S+)", r.stdout, re.M)}
if len(vals) != 4*COLS:
    print(r.stdout[-2000:], r.stderr[-2000:]); sys.exit(1)
ok = True
print(f"{TOP} {corner} {temp}C  rbl at the end of the read (V); bit 1 expects low")
for row, d in enumerate(data):
    vs = [vals[f"r{row}c{c}"] for c in range(COLS)]
    got = sum((1 << c) for c in range(COLS) if vs[c] < 0.9)
    worst1 = max([vs[c] for c in range(COLS) if (d >> c) & 1], default=None)
    worst0 = min([vs[c] for c in range(COLS) if not (d >> c) & 1], default=None)
    flag = "ok" if got == d else "FAIL"
    ok &= got == d
    print(f"  row {rows_t[row]}: wrote 0x{d:0{COLS//4}X} read 0x{got:0{COLS//4}X} {flag}  "
          f"worst '1' rbl {worst1 if worst1 is None else f'{worst1:.3f}'}  "
          f"worst '0' rbl {worst0 if worst0 is None else f'{worst0:.3f}'}")
sys.exit(0 if ok else 1)
