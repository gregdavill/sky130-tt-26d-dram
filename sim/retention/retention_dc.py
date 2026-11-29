"""3T all-NMOS gain cell retention from DC leakage and storage-node capacitance.

Transient simulation of fA leakage on a ~1 fF node is dominated by integration error,
so retention is computed instead as t(V) = integral C(v)/I(v) dv from the written '1'
level down to V, with I(v) the DC leakage out of the storage node (write device to a
0 V write bit line, write device and read device junctions, gmin 1e-18) and C(v) the
node capacitance from an AC analysis at each v. Hold state: WWL = 0, RWL = 0, RBL
precharged to 1.8 V.
"""
import itertools, os, re, subprocess, sys, concurrent.futures as cf
from pathlib import Path
import numpy as np
PDK = Path(os.environ["PDK_ROOT"]) / "sky130A/libs.tech/ngspice/sky130.lib.spice"
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
P = "sky130_fd_pr__"
AD, PD = 0.42 * 0.29, 0.42 + 2 * 0.29     # storage-node diffusion of the write device
V1 = 1.10                                  # '1' written through the NMOS (WWL 1.8 V)
VS = np.round(np.arange(V1, 0.0, -0.02), 3)
def deck(L, corner, temp, cx, wbl):
    loop = "\n".join(
        f"alter vsn dc = {v}\nop\nprint -i(vsn)\nac lin 1 1e6 1e6\nprint imag(-i(vsn))/(2*3.14159265*1e6)\necho PTV {v}"
        for v in VS)
    return f"""* leak/cap
.lib {PDK} {corner}
.temp {temp}
.option gmin=1e-18 abstol=1e-20 reltol=1e-6
vwwl wwl 0 0
vwbl wbl 0 {wbl}
vsn sn 0 dc 1.1 ac 1
xw wbl wwl sn 0 {P}nfet_01v8 w=0.42 l={L} nf=1 ad={AD} pd={PD} as={AD} ps={PD}
xr x sn 0 0 {P}nfet_01v8 w=0.42 l=0.15 nf=1 ad={AD} pd={PD} as={AD} ps={PD}
xa rbl 0 x 0 {P}nfet_01v8 w=0.42 l=0.15 nf=1 ad={AD} pd={PD} as={AD} ps={PD}
vrbl rbl 0 1.8
cx sn 0 {cx}f
.control
{loop}
.endc
.end
"""
def run(key):
    f = out / ("ret_" + "_".join(str(k).replace(".", "p") for k in key) + ".sp")
    f.write_text(deck(*key))
    r = subprocess.run(["ngspice", "-b", str(f)], capture_output=True, text=True, timeout=900)
    pts, vals = [], []
    for l in r.stdout.splitlines():
        m = re.match(r"^\S.*=\s*(\S+)\s*$", l)
        if m and ("i(vsn)" in l):
            vals.append(float(m.group(1)))
        elif l.startswith("PTV "):
            if len(vals) == 2:
                pts.append((float(l.split()[1]), vals[0], vals[1]))
            vals = []
    if not pts:
        return key, None, r.stdout[-600:]
    v, i, c = map(np.array, zip(*pts))
    # discharge from V1 downwards: dt = C dv / I  (I > 0 means current leaving the node)
    dv = -np.diff(v)
    imid, cmid = (i[:-1] + i[1:]) / 2, (c[:-1] + c[1:]) / 2
    t = np.concatenate(([0], np.cumsum(cmid * dv / np.maximum(imid, 1e-30))))
    return key, (v, i, c, t), None
keys = list(itertools.product((0.15, 0.3, 0.5, 1.0), ("tt", "ff", "ss"), (27, 85), (0, 1), (0.0,)))
with cf.ThreadPoolExecutor(14) as ex:
    res = sorted(ex.map(run, keys), key=lambda r: r[0])
def t_at(v, t, vt):  # time to fall to vt
    return float(np.interp(-vt, -v, t))
print("all-NMOS 3T, stored '1' written at 1.10 V, WBL 0 V (worst case), WWL 0 V")
print(f"{'L':>5} {'corner':6} {'T':>3} {'cx':>3} | {'C@1.1V':>7} {'I@1.1V':>9} | t(->0.8V)  t(->0.6V)  t(->0.5V)")
for key, d, err in res:
    L, c_, T, cx, _ = key
    if d is None:
        print(key, "FAILED", err); continue
    v, i, c, t = d
    fmt = lambda s: f"{s*1e3:9.2f} ms" if s < 10 else f"{s:9.1f} s "
    print(f"{L:5} {c_:6} {T:3} {cx:3} | {c[0]*1e15:5.2f}fF {i[0]*1e15:7.2f}fA | "
          f"{fmt(t_at(v,t,0.8))} {fmt(t_at(v,t,0.6))} {fmt(t_at(v,t,0.5))}")
np.save(out / "retention_dc.npy", np.array([(k, d) for k, d, _ in res], dtype=object), allow_pickle=True)
