"""Gain-cell storage-node retention sweep (sky130, ngspice).

Hold state only: write device off at its hold gate level, write bit line at the opposite
data level (worst case), storage node = gate of the read nfet_01v8 (+ optional extra cap).
Reports the time for the stored level to move by 0.3 V and the level after 1/10/100 ms.
"""
import itertools, os, re, subprocess, sys, concurrent.futures as cf
from pathlib import Path
PDK = Path(os.environ["PDK_ROOT"]) / "sky130A/libs.tech/ngspice/sky130.lib.spice"
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
P = "sky130_fd_pr__"
# name: (model, W, L, is_p, hold gate level, data '1' level written, data '0' level written)
WRITE = {
    # all-NMOS 3T: 1.8 V write device, WWL 1.8 V -> stored '1' ~1.1 V
    "n18_L015": ("nfet_01v8", 0.42, 0.15, False, 0.0, 1.10, 0.0),
    "n18_L030": ("nfet_01v8", 0.42, 0.30, False, 0.0, 1.10, 0.0),
    "n18_L050": ("nfet_01v8", 0.42, 0.50, False, 0.0, 1.10, 0.0),
    "n18_L100": ("nfet_01v8", 0.42, 1.00, False, 0.0, 1.10, 0.0),
}
# storage-node diffusion of the write device (sky130 minimum contacted-less shared
# diffusion: W x 0.29 um, perimeter excluding the gate edge) and the read gate
SN_AD, SN_PD = 0.42 * 0.29, 0.42 + 2 * 0.29
def deck(w, data, corner, temp, cx):
    m, W, L, isp, hold, v1, v0 = WRITE[w]
    vsn = v1 if data else v0
    vbl = 0.0 if data else 1.8          # opposite level on the write bit line
    bulk = "vdd" if isp else "0"
    return f"""* retention {w} data={data} {corner} {temp}C cx={cx}f
.lib {PDK} {corner}
.temp {temp}
.option method=gear reltol=1e-3 abstol=1e-19 vntol=1e-6 gmin=1e-18 klu
vdd vdd 0 1.8
vwwl wwl 0 {hold}
vwbl wbl 0 {vbl}
xw wbl wwl sn {bulk} {P}{m} w={W} l={L} nf=1 ad={SN_AD} pd={SN_PD} as={SN_AD} ps={SN_PD}
* read device (3T storage transistor), drain at precharged RBL level via off access device
xr x sn 0 0 {P}nfet_01v8 w=0.42 l=0.15 nf=1 ad={SN_AD} pd={SN_PD} as={SN_AD} ps={SN_PD}
xa rbl 0 x 0 {P}nfet_01v8 w=0.42 l=0.15 nf=1
vrbl rbl 0 1.8
cx sn 0 {cx}f
.ic v(sn)={vsn} v(x)=0
.tran 1m 2 uic
.control
run
let d = abs(v(sn)-{vsn})
meas tran t03 when d=0.3 cross=1
meas tran v1m find v(sn) at=1m
meas tran v10m find v(sn) at=10m
meas tran v100m find v(sn) at=100m
meas tran v1s find v(sn) at=1
.endc
.end
"""
def run(key):
    stem = out / "_".join(map(str, key))
    log = stem.with_suffix(".log")
    if not log.exists():
        stem.with_suffix(".sp").write_text(deck(*key))
        try:
            r = subprocess.run(["ngspice", "-b", str(stem.with_suffix(".sp"))],
                               capture_output=True, text=True, timeout=900)
            log.write_text(r.stdout + r.stderr)
        except subprocess.TimeoutExpired:
            return key, {"timeout": True}
    txt = log.read_text()
    res = {}
    for k in ("t03", "v1m", "v10m", "v100m", "v1s"):
        mm = re.search(rf"^{k}\s*=\s*(\S+)", txt, re.M)
        res[k] = float(mm.group(1)) if mm else None
    return key, res
keys = list(itertools.product(WRITE, (1, 0), ("tt", "ff"), (27, 85), (0, 1)))
with cf.ThreadPoolExecutor(14) as ex:
    rows = sorted(ex.map(run, keys))
print(f"{'write dev':14} d corner T  cx | t(dV=0.3V)    V@1ms  V@10ms V@100ms  V@1s")
for (w, d, c, t, cx), r in rows:
    if r.get("timeout"):
        print(f"{w:14} {d} {c:6} {t:3} {cx:2} | TIMEOUT"); continue
    t03 = f"{r['t03']*1e3:9.3f} ms" if r["t03"] else "    >2000 ms"
    f = lambda v: f"{v:6.3f}" if v is not None else "   -  "
    print(f"{w:14} {d} {c:6} {t:3} {cx:2} | {t03}  {f(r['v1m'])} {f(r['v10m'])} {f(r['v100m'])} {f(r['v1s'])}")
