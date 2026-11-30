#!/usr/bin/env python3
"""Sign-off write/read transient of DRAM3TMacro_32x32 (ngspice), controller timing.

  macro_rw.py --net sch|pex|rcx --corner tt|ss|ff|sf|fs[_mm] --temp 27 --vdd 1.8
              [--period 20] [--rwin 4] [--wclk 4] [--seed N] [--bg write|ic]
              [--json out.json]

Stimulus follows src/tt_um_dram3t.v at clock period T:
  write: d (-> buf_1 -> wbl) set one clock ahead, wwl high for wclk clocks, d held after
  read:  pre high for 1 clock (einvp_1 precharges rbl), then rwl high for rwin+2 clocks,
         q (= ~rbl through inv_1) sampled at the clock edge that ends the window
Rows: background '1' in every row (worst case for reading a '0': 31 cells with the
storage device on hang on each rbl), row 5 = 0, rows 10/11 = checkerboard, row 20 and
row 31 (far from the bottom periphery) = 1, row 0 = 0. --bg ic sets the background
storage nodes with .ic (schematic only, shorter run); --bg write writes all 32 rows.

--net sch: the LVS netlist (core + sc_hd cells), storage nodes probed by name.
--net pex / rcx: magic C or R+C extraction of the macro GDS (scripts/pex.sh, rcx.sh),
rbl found as the input of the inv_1 driving q[c].
Mismatch: use a *_mm corner with --seed (per device, sky130 mismatch models).
Prints one JSON summary line (and writes it to --json).
"""
import argparse, json, os, re, subprocess, sys, tempfile
from pathlib import Path

ROWS, COLS = 32, 32
ROOT = Path(__file__).resolve().parents[2]
ap = argparse.ArgumentParser()
ap.add_argument("--net", default="sch", choices=("sch", "pex", "rcx"))
ap.add_argument("--corner", default="tt")
ap.add_argument("--temp", type=float, default=27)
ap.add_argument("--vdd", type=float, default=1.8)
ap.add_argument("--period", type=float, default=20.0, help="clock period, ns")
ap.add_argument("--rwin", type=int, default=4, help="TIMING register: rwl high rwin+2 clocks")
ap.add_argument("--seed", type=int, default=1)
ap.add_argument("--wclk", type=int, default=4, help="write pulse: wwl high for N clocks")
ap.add_argument("--bg", default=None, choices=("write", "ic"))
ap.add_argument("--json", default=None)
ap.add_argument("--sch", default=None, help="schematic netlist (default macros/DRAM3TMacro_32x32.spi)")
ap.add_argument("--lvt", default="", help="cell devices to simulate as nfet_01v8_lvt: any of w, a, r (schematic only)")
ap.add_argument("--keep", action="store_true")
ap.add_argument("--sweep", action="store_true",
                help="read threshold: row 20 storage nodes start at 32 levels (schematic)")
ap.add_argument("--sweep-lo", type=float, default=0.25)
ap.add_argument("--sweep-hi", type=float, default=0.95)
a = ap.parse_args()
bg = a.bg or ("ic" if a.net == "sch" else "write")
if bg == "ic" and a.net != "sch":
    sys.exit("--bg ic needs --net sch")

pdk = Path(os.environ.get("PDK_ROOT", ROOT / "pdk"))
lib = pdk / "sky130A/libs.tech/ngspice/sky130.lib.spice"
SCH = Path(a.sch) if a.sch else ROOT / "macros/DRAM3TMacro_32x32.spi"
PEX = {"pex": ROOT / "out/pex_macro/DRAM3TMacro_32x32.pex.spice",
       "rcx": ROOT / "out/rcx_macro/DRAM3TMacro_32x32.rcx_red.spice"}

T, tr, dly = a.period*1e-9, 0.3e-9, 1.0e-9   # edges 0.3 ns, clk-to-word-line 1 ns
V = a.vdd
ONES = (1 << COLS) - 1
CHK = 0xAAAAAAAA
data = {r: ONES for r in range(ROWS)}
data.update({5: 0, 10: CHK, 11: CHK ^ ONES, 0: 0})
read_rows = [5, 10, 11, 20, 31, 0]
write_rows = list(range(ROWS)) if bg == "write" else [0, 5, 10, 11, 20, 31]
if a.sweep:
    if a.net != "sch":
        sys.exit("--sweep needs --net sch")
    bg = "ic"
    write_rows = [0, 5, 31]
    read_rows = [20, 5]
    lv = [a.sweep_lo + (a.sweep_hi - a.sweep_lo)*c/(COLS - 1) for c in range(COLS)]

ev: dict[str, list] = {}
def hi(name, k0, k1):
    """name high from clock edge k0 to edge k1"""
    ev.setdefault(name, []).append((k0*T + dly, k1*T + dly))
k = 1
d_sched = []                     # (edge, word) for d
write_at = {}
for r in write_rows:
    d_sched.append((k, data[r]))
    hi(f"wwl[{r}]", k + 1, k + 1 + a.wclk)
    write_at[r] = k + 1 + a.wclk
    k += a.wclk + 3
k += 2
samples = []
for r in read_rows:
    hi("pre", k, k + 1)
    hi(f"rwl[{r}]", k + 1, k + 1 + a.rwin + 2)
    samples.append((r, (k + 1)*T + dly, (k + 1 + a.rwin + 2)*T))   # rwl rise, sense edge
    k += a.rwin + 5
tend = (k + 1)*T

def pwl(intervals):
    merged = []
    for t0, t1 in sorted(intervals):
        if merged and t0 <= merged[-1][1] + 2*tr:
            merged[-1] = (merged[-1][0], max(merged[-1][1], t1))
        else:
            merged.append((t0, t1))
    pts = [(0.0, 0.0)]
    for t0, t1 in merged:
        pts += [(t0, 0.0), (t0 + tr, V), (t1, V), (t1 + tr, 0.0)]
    return "PWL(" + " ".join(f"{t:.5g} {v:.4g}" for t, v in pts) + ")"
def d_pwl(c):
    pts, cur = [(0.0, 0.0)], 0.0
    for e, w in d_sched:
        v = V if (w >> c) & 1 else 0.0
        if v != cur:
            t = e*T + dly
            pts += [(t, cur), (t + tr, v)]
            cur = v
    return "PWL(" + " ".join(f"{t:.5g} {v:.4g}" for t, v in pts) + ")"

src = [f"vvdd vdd 0 {V}", "vvss vss 0 0"]
for r in range(ROWS):
    for wl in ("wwl", "rwl"):
        n = f"{wl}[{r}]"
        src.append(f"v{wl}{r} {n} 0 {pwl(ev[n]) if n in ev else 0}")
src.append(f"vpre pre 0 {pwl(ev['pre'])}")
for c in range(COLS):
    src.append(f"vd{c} d[{c}] 0 {d_pwl(c)}")
# q loads: the controller's flop D pin + a little wire
src += [f"cq{c} q[{c}] 0 3f" for c in range(COLS)]

def sn(r, c):
    return f"xm.xcore.xarray.xp{r//2}x{c}.sn{r%2}"

if a.net == "sch":
    txt = SCH.read_text()
    if a.lvt:
        # cell devices Xw0/Xa0/Xr0 (and row 1) of DRAM3TPair as low Vt NMOS
        txt = re.sub(rf"^(X[{a.lvt.replace(',', '')}][01] .*) sky130_fd_pr__nfet_01v8 ",
                     r"\1 sky130_fd_pr__nfet_01v8_lvt ", txt, flags=re.M)
        sch = ROOT / f"out/sim/lvt/DRAM3TMacro_32x32_lvt_{a.lvt.replace(',', '')}.spi"
        sch.parent.mkdir(parents=True, exist_ok=True)
        sch.write_text(txt)
    else:
        sch = SCH
    m = re.search(r"^\.subckt DRAM3TMacro_32x32 (.*?)\n(?!\+)", txt, re.M | re.S)
    ports = m.group(1).replace("\n+", " ").split()
    inst = [f".include {sch}", f"xm {' '.join(ports)} DRAM3TMacro_32x32"]
    rbl = {c: f"xm.rbl[{c}]" for c in range(COLS)}
else:
    p = PEX[a.net]
    if not p.exists():
        sys.exit(f"missing {p}: run scripts/pex.sh (pex) or scripts/rcx.sh (rcx)")
    body = p.read_text()
    inst = [f".include {p}"]
    # rbl = gate of the nfet whose drain/source is q[c] (inv_1 of column c)
    rbl = {}
    for line in body.splitlines():
        f = line.split()
        if len(f) >= 6 and f[0][0] in "Xx" and f[5] == "sky130_fd_pr__nfet_01v8":
            ds = {re.sub(r"\.[tn]\d+$", "", f[1]), re.sub(r"\.[tn]\d+$", "", f[3])}
            for c in range(COLS):
                if f"q[{c}]" in ds:
                    rbl[c] = f[2]
    if len(rbl) != COLS:
        sys.exit(f"found rbl for {len(rbl)} columns only")

ic = []
if bg == "ic":
    for r in range(ROWS):
        if r not in write_rows:
            ic += [f"v({sn(r, c)})={lv[c] if a.sweep and r == 20 else V}" for c in range(COLS)]
meas = []
for i, (r, t_rise, t_s) in enumerate(samples):
    for c in range(COLS):
        meas.append(f"meas tran b{i}c{c} find v({rbl[c]}) at={t_s - 0.3e-9:.6g}")
        meas.append(f"meas tran q{i}c{c} find v(q[{c}]) at={t_s - 0.3e-9:.6g}")
        if (data[r] >> c) & 1 and not a.sweep:   # read delay: rwl rise -> q above V/2
            meas.append(f"meas tran t{i}c{c} when v(q[{c}])={V/2} rise=last from={t_rise:.6g} to={t_s:.6g}")
if a.net == "sch" and not a.sweep:
    for r in (5, 20, 31, 0):
        t = write_at[r]*T + dly + 3*tr + 2e-9   # after wwl has fallen
        for c in range(COLS):
            meas.append(f"meas tran s{r}c{c} find v({sn(r, c)}) at={t:.6g}")

# save only the probed nodes (the full netlist's vectors exhaust memory in parallel runs)
probes = {f"v(q[{c}])" for c in range(COLS)} | {f"v({rbl[c]})" for c in range(COLS)}
probes |= set(re.findall(r"v\([^)]*\)", "\n".join(meas)))
save = "save " + " ".join(sorted(probes))
deck = f"""* DRAM3TMacro_32x32 {a.net} {a.corner} {a.temp}C {V}V T={a.period}ns rwin={a.rwin} seed={a.seed}
.option seed={a.seed}
.lib {lib} {a.corner}
.temp {a.temp}
.option method=gear klu
{chr(10).join(inst)}
{chr(10).join(src)}
{'.ic ' + ' '.join(ic) if ic else ''}
.tran 0.2n {tend:.6g}
.control
set num_threads=1
{save}
run
{chr(10).join(meas)}
.endc
.end
"""
work = ROOT / "out/sim/signoff/decks"; work.mkdir(parents=True, exist_ok=True)
tag = f"{a.net}_{a.corner}_{a.temp:g}C_{V:g}V_T{a.period:g}_w{a.rwin}_wr{a.wclk}_s{a.seed}{'_lvt' + a.lvt.replace(',', '') if a.lvt else ''}"
f = work / f"rw_{tag}.sp"
f.write_text(deck)
res = subprocess.run(["ngspice", "-b", str(f)], capture_output=True, text=True)
vals = {}
for key, v in re.findall(r"^(\w+)\s*=\s*([-+0-9.eE]+)", res.stdout, re.M):
    try:
        vals[key] = float(v)
    except ValueError:
        pass
if not a.keep:
    f.unlink()
nbits = len(samples)*COLS
if sum(1 for k in vals if k[0] == "q") != nbits:
    print(res.stdout[-3000:], res.stderr[-3000:], file=sys.stderr)
    sys.exit(f"{tag}: simulation failed")

if a.sweep:
    q20 = [vals[f"q0c{c}"] > V/2 for c in range(COLS)]
    # lowest level from which every higher level also reads '1'
    vth = None
    for c in range(COLS - 1, -1, -1):
        if not q20[c]:
            break
        vth = lv[c]
    zeros_ok = all(vals[f"q1c{c}"] < V/2 for c in range(COLS))
    out = dict(net=a.net, lvt=a.lvt, corner=a.corner, temp=a.temp, vdd=V, period_ns=a.period, rwin=a.rwin,
               seed=a.seed, window_ns=(a.rwin + 2)*a.period, sn_read1_min=vth,
               step=(a.sweep_hi - a.sweep_lo)/(COLS - 1), zero_row_ok=zeros_ok)
    line = json.dumps(out); print(line)
    if a.json: Path(a.json).write_text(line + "\n")
    sys.exit(0)
errors, w1, w0, tdel = 0, [], [], []
for i, (r, t_rise, t_s) in enumerate(samples):
    for c in range(COLS):
        exp = (data[r] >> c) & 1
        got = vals[f"q{i}c{c}"] > V/2
        errors += got != exp
        (w1 if exp else w0).append(vals[f"b{i}c{c}"])
        if exp and f"t{i}c{c}" in vals:
            tdel.append(vals[f"t{i}c{c}"] - t_rise)
out = dict(net=a.net, lvt=a.lvt, corner=a.corner, temp=a.temp, vdd=V, period_ns=a.period, rwin=a.rwin,
           seed=a.seed, wclk=a.wclk, bits=nbits, errors=errors,
           rbl1_max=max(w1), rbl0_min=min(w0),           # '1' should be low, '0' high
           read_delay_ns_max=max(tdel)*1e9 if tdel else None,
           window_ns=(a.rwin + 2)*a.period)
if a.net == "sch":
    s1 = [vals[f"s{r}c{c}"] for r in (20, 31) for c in range(COLS)]
    s0 = [vals[f"s{r}c{c}"] for r in (5, 0) for c in range(COLS)]
    out.update(sn1_min=min(s1), sn1_max=max(s1), sn0_max=max(s0), sn0_min=min(s0))
line = json.dumps(out)
print(line)
if a.json:
    Path(a.json).write_text(line + "\n")
sys.exit(0 if errors == 0 else 2)
