#!/usr/bin/env python3
"""Retention of the 3T cell over PVT and mismatch, from DC leakage and node capacitance.

  retention_mc.py [--seeds 200] [-j N]

t = integral C(v)/I(v) dv (see sim/retention/retention_dc.py: a transient drowns fA
leakage in integration error). One cell per deck, layout diffusion areas, plus the
storage node wiring capacitance from the macro extraction (0.39 fF, out/pex_macro).

End points come from the sign-off transients (out/sim/signoff/pvt.jsonl, vth.jsonl):
  stored '1': from the written level sn1_min (corner, temp, 1.8 V) down to the read
              threshold sn_read1_min (same corner/temp at 1.62 V, read window of the temperature); hold
              with wbl = 0 V (the write bit line idles at the last written data: worst)
  stored '0': from the written level sn0_max up to the same threshold, wbl = vdd
Mismatch: *_mm corners, one seed per deck (per device, sky130 mismatch models).
Writes out/sim/signoff/retention.jsonl and prints a summary per corner/temp.
"""
import argparse, itertools, json, os, re, subprocess, sys, threading, concurrent.futures as cf
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "out/sim/signoff"
PDK = Path(os.environ.get("PDK_ROOT", ROOT / "pdk")) / "sky130A/libs.tech/ngspice/sky130.lib.spice"
P = "sky130_fd_pr__"
AD, PD = 0.42*0.29, 0.42 + 2*0.29
CW = 0.39                     # fF, storage node wiring (extraction)
VS = np.round(np.arange(1.20, -0.26, -0.02), 3)
LVT = {"r"}                   # cell devices (w, r, a) drawn as nfet_01v8_lvt (DRAM3TFactory lvt)

def model(dev):
    return f"{P}nfet_01v8_lvt" if dev in LVT else f"{P}nfet_01v8"

def deck(corner, temp, seed, wbl, vdd=1.8):
    loop = "\n".join(
        f"alter vsn dc = {v}\nop\nprint -i(vsn)\nac lin 1 1e6 1e6\n"
        f"print imag(-i(vsn))/(2*3.14159265*1e6)\necho PTV {v}" for v in VS)
    return f"""* 3T cell leakage/capacitance {corner} {temp} seed {seed} wbl {wbl}
.option seed={seed}
.lib {PDK} {corner}
.temp {temp}
.option gmin=1e-18 abstol=1e-20 reltol=1e-6
vwwl wwl 0 0
vwbl wbl 0 {wbl}
vsn sn 0 dc 1.0 ac 1
xw wbl wwl sn 0 {model('w')} w=0.42 l=0.15 ad={AD} pd={PD} as={AD} ps={PD}
xr x sn 0 0 {model('r')} w=0.42 l=0.15 ad={AD} pd={PD} as={AD} ps={PD}
xa rbl 0 x 0 {model('a')} w=0.42 l=0.15 ad={AD} pd={PD} as={AD} ps={PD}
vrbl rbl 0 {vdd}
cw sn 0 {CW}f
.control
{loop}
.endc
.end
"""

def leak(corner, temp, seed, wbl, tries=2):
    for k in range(tries):
        try:
            return _leak(corner, temp, seed, wbl)
        except (RuntimeError, subprocess.TimeoutExpired):
            if k == tries - 1:
                raise

def _leak(corner, temp, seed, wbl):
    work = OUT / "decks"; work.mkdir(parents=True, exist_ok=True)
    f = work / f"ret_{corner}_{temp}_{seed}_{wbl}_{os.getpid()}_{threading.get_ident()}.sp"
    f.write_text(deck(corner, temp, seed, wbl))
    r = subprocess.run(["ngspice", "-b", str(f)], capture_output=True, text=True, timeout=900)
    f.unlink()
    pts, vals = [], []
    for l in r.stdout.splitlines():
        m = re.match(r"^\S.*=\s*(\S+)\s*$", l)
        if m and "i(vsn)" in l:
            vals.append(float(m.group(1)))
        elif l.startswith("PTV "):
            if len(vals) == 2:
                pts.append((float(l.split()[1]), vals[0], vals[1]))
            vals = []
    if len(pts) != len(VS):
        raise RuntimeError(f"{corner} {temp} {seed}: {r.stdout[-400:]}")
    v, i, c = map(np.array, zip(*pts))
    return v, i, c          # i > 0: current out of the node (node falls)

def t_between(v, i, c, v0, v1):
    """time for the node to move from v0 to v1 (falling if v1 < v0); inf if the
    leakage reverses (equilibrium) on the way"""
    order = np.argsort(v); v, i, c = v[order], i[order], c[order]
    lo, hi = sorted((v0, v1))
    g = np.linspace(lo, hi, 400)
    ig, cg = np.interp(g, v, i), np.interp(g, v, c)
    rate = ig if v1 < v0 else -ig          # must be > 0 to move the right way
    if np.any(rate <= 0):
        return float("inf")
    return float(np.trapezoid(cg/rate, g))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=200)
    ap.add_argument("--fresh", action="store_true", help="discard earlier results")
    ap.add_argument("-j", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    a = ap.parse_args()
    pvt = [json.loads(l) for l in open(OUT / "pvt.jsonl")]
    vth = [json.loads(l) for l in open(OUT / "vth.jsonl")]
    def pick(rows, corner, temp, vdd, key):
        for r in rows:
            if r.get("corner") == corner and r.get("temp") == temp and abs(r.get("vdd", 0) - vdd) < 1e-6:
                return r.get(key)
    cases = []
    for corner, temp in itertools.product(("tt", "ss", "ff", "sf", "fs"), (-40, 27, 85)):
        v1 = pick(pvt, corner, temp, 1.8, "sn1_min")
        v0 = pick(pvt, corner, temp, 1.8, "sn0_max")
        vt = pick(vth, corner, temp, 1.62, "sn_read1_min")
        if None in (v1, v0, vt):
            print(f"skip {corner} {temp}: missing end points", file=sys.stderr); continue
        cases.append((corner, temp, v1, v0, vt))
    done = set()
    if (OUT / "retention.jsonl").exists() and not a.fresh:      # resume
        for l in open(OUT / "retention.jsonl"):
            r = json.loads(l); done.add((r["corner"], r["temp"], r["seed"]))
    elif (OUT / "retention.jsonl").exists():
        (OUT / "retention.jsonl").unlink()
    todo = [(c, s) for c in cases for s in [0] + list(range(1, a.seeds + 1))
            if (c[0], c[1], s) not in done]
    print(f"{len(todo)} decks to run ({len(done)} done)", flush=True)
    def job(cs):
        try:
            return _job(cs)
        except Exception as e:
            (corner, temp, *_), seed = cs
            return dict(corner=corner, temp=temp, seed=seed, failed=True, msg=str(e)[-200:])
    def _job(cs):
        (corner, temp, v1, v0, vt), seed = cs
        cn = corner if seed == 0 else corner + "_mm"
        v, i, c = leak(cn, temp, max(seed, 1), 0.0)
        t1 = t_between(v, i, c, v1, vt)
        v_, i_, c_ = leak(cn, temp, max(seed, 1), 1.8)
        t0 = t_between(v_, i_, c_, v0, vt)
        return dict(corner=corner, temp=temp, seed=seed, v1=v1, v0=v0, vth=vt,
                    t1_s=t1, t0_s=t0, c_fF=float(np.interp(v1, v[::-1], c[::-1])*1e15),
                    i1_fA=float(np.interp(v1, v[::-1], i[::-1])*1e15))
    with cf.ThreadPoolExecutor(a.j) as ex, open(OUT / "retention.jsonl", "a") as f:
        for res in ex.map(job, todo):
            f.write(json.dumps(res) + "\n"); f.flush()
    rows = [r for r in map(json.loads, open(OUT / "retention.jsonl")) if not r.get("failed")]
    nfail = sum(1 for r in map(json.loads, open(OUT / "retention.jsonl")) if r.get("failed"))
    print(f"{nfail} decks failed (see retention.jsonl)")
    print(f"{'corner':6} {'T':>4} {'V1':>6} {'Vth':>6} | {'t1 nominal':>11} {'t1 min (MC)':>11} "
          f"{'t1 p1':>9} {'t1 median':>9} | {'t0 min (MC)':>11}")
    fmt = lambda s: "inf" if s == float("inf") else (f"{s*1e6:8.1f}us" if s < 1e-3 else
                                                    f"{s*1e3:8.2f}ms" if s < 1 else f"{s:8.2f}s ")
    for corner, temp, v1, v0, vt in cases:
        rs = [r for r in rows if r["corner"] == corner and r["temp"] == temp]
        nom = ([r["t1_s"] for r in rs if r["seed"] == 0] or [float("nan")])[0]
        mc = np.array([r["t1_s"] for r in rs if r["seed"] > 0])
        mc0 = np.array([r["t0_s"] for r in rs if r["seed"] > 0])
        print(f"{corner:6} {temp:4} {v1:6.3f} {vt:6.3f} | {fmt(nom):>11} {fmt(mc.min()):>11} "
              f"{fmt(np.percentile(mc, 1)):>9} {fmt(np.median(mc)):>9} | {fmt(mc0.min()):>11}")

if __name__ == "__main__":
    main()
