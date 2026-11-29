"""Split the storage-node leakage of a 3T NMOS-write cell into paths (DC, SN forced)."""
import os, subprocess, sys
PDK = os.environ["PDK_ROOT"] + "/sky130A/libs.tech/ngspice/sky130.lib.spice"
P = "sky130_fd_pr__"
def deck(wm, L, vsn, temp, corner="tt", gmin=1e-12):
    return f"""* leak
.lib {PDK} {corner}
.temp {temp}
.option gmin={gmin}
vwwl wwl 0 0
vwbl wbl 0 0
vsn sn 0 {vsn}
* write device, terminals on separate sources to see each current
vwd wd sn 0
vwb wb 0 0
xw wbl wwl wd wb {P}{wm} w=0.42 l={L} nf=1 ad=0.1218 pd=1.0 as=0.1218 ps=1.0
* read device: gate via a meter, source/drain/bulk at 0
vrg rg sn 0
xr 0 rg 0 0 {P}nfet_01v8 w=0.42 l=0.15 nf=1
.control
op
echo "RES write_drain(sn->dev)=$&i(vwd) write_bulk=$&i(vwb) wbl=$&i(vwbl) read_gate=$&i(vrg)"
.endc
.end
"""
for wm, L in (("nfet_01v8", 0.15), ("nfet_01v8", 0.3), ("nfet_01v8", 0.5), ("nfet_01v8", 1.0)):
    for T, g in ((27, 1e-18), (85, 1e-18)):
        f = f"out/sim/leak/{wm}_{L}_{T}_{g}.sp".replace("0.", "0p")
        open(f, "w").write(deck(wm, L, 1.1, T, gmin=g))
        r = subprocess.run(["ngspice", "-b", f], capture_output=True, text=True)
        line = [l for l in r.stdout.splitlines() if l.startswith("RES")]
        print(f"{wm:16} L={L:<4} T={T:3} gmin={g:.0e} {line[0][4:] if line else r.stdout[-400:]}")
