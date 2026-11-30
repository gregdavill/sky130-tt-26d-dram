#!/usr/bin/env python3
"""Run the sign-off simulation sets in parallel; results as JSON lines.

  run_signoff.py <set> [<set> ...] [-j N]

Sets at 50 MHz with the read window of the temperature (TIMING by temperature, RWIN:
rwl high rwin+2 clocks: 60 ns at 85 C, 120 ns at 27 C, 240 ns at -40 C; wwl 4 clocks);
one schematic run peaks at ~3.5 GB, so -j defaults to 5:
  pvt     schematic write/read, corners tt ss ff sf fs x -40/27/85 C x 1.62/1.80/1.98 V
  vth     schematic read threshold sweep, same grid
  pex     extracted C netlist, all rows written, corners x temps at 1.8 V + supply extremes
  rcx     extracted R+C netlist, same grid as pex
  mc      schematic Monte Carlo (mismatch, *_mm corners), 1.62 V, -40/85 C, 20 seeds
  mcvth   read threshold Monte Carlo, same grid, 10 seeds
  mchot   mismatch at 85 C 1.98 V (most '0' bit line leakage), 20 seeds
  mc18    ss/fs mismatch at -40 C 1.8 V
Output: out/sim/signoff/<set>.jsonl (one line per run, appended as runs finish)
"""
import argparse, itertools, json, os, re, subprocess, sys, threading, time, concurrent.futures as cf
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "out/sim/signoff"; OUT.mkdir(parents=True, exist_ok=True)
CORNERS = ("tt", "ss", "ff", "sf", "fs")
TEMPS = (-40, 27, 85)
VDDS = (1.62, 1.8, 1.98)
SEEDS = range(1, 21)
RWIN = {-40: 10, 27: 4, 85: 1}     # TIMING by temperature (docs/info.md)
MEM_GB = 6.0

def jobs(name):
    if name in ("pvt", "vth"):
        for c, t, v in itertools.product(CORNERS, TEMPS, VDDS):
            yield dict(net="sch", corner=c, temp=t, vdd=v, sweep=name == "vth")
    elif name in ("pex", "rcx"):
        grid = [(c, t, 1.8) for c, t in itertools.product(CORNERS, TEMPS)]
        grid += [("ss", 85, 1.62), ("ss", -40, 1.62), ("ff", -40, 1.98), ("ff", 85, 1.98)]
        for c, t, v in grid:
            yield dict(net=name, corner=c, temp=t, vdd=v, sweep=False)
    elif name in ("mc", "mcvth"):
        seeds = SEEDS if name == "mc" else range(1, 11)
        for c, t, s in itertools.product(CORNERS, (-40, 85), seeds):
            yield dict(net="sch", corner=c + "_mm", temp=t, vdd=1.62, seed=s, sweep=name == "mcvth")
    elif name == "mchot":    # most '0' bit line leakage: hot, high supply, mismatch
        for c, s in itertools.product(CORNERS, SEEDS):
            yield dict(net="sch", corner=c + "_mm", temp=85, vdd=1.98, seed=s, sweep=False)
    elif name == "mc18":     # the cold slow corners at the nominal supply
        for c, s in itertools.product(("ss", "fs"), SEEDS):
            yield dict(net="sch", corner=c + "_mm", temp=-40, vdd=1.8, seed=s, sweep=False)
    else:
        sys.exit(f"unknown set {name}")

def avail_gb():
    """free + inactive + speculative + purgeable pages (macOS vm_stat), GB"""
    try:
        out = subprocess.run(["vm_stat"], capture_output=True, text=True).stdout
        page = int(re.search(r"page size of (\d+)", out).group(1))
        n = sum(int(re.search(rf"{k}:\s+(\d+)", out).group(1))
                for k in ("Pages free", "Pages inactive", "Pages speculative", "Pages purgeable"))
        return n*page/2**30
    except Exception:
        return 99.0

_gate = threading.Lock()
def wait_memory():
    """launch only with MEM_GB available; one launch at a time, then let it grow"""
    with _gate:
        while avail_gb() < MEM_GB:
            time.sleep(10)
        time.sleep(20)          # the new ngspice reaches most of its peak in ~20 s

def run(name, j):
    wait_memory()
    cmd = [sys.executable, str(ROOT / "sim/signoff/macro_rw.py"), "--net", j["net"],
           "--corner", j["corner"], "--temp", str(j["temp"]), "--vdd", str(j["vdd"]),
           "--rwin", str(RWIN[int(j["temp"])]), "--wclk", "4", "--seed", str(j.get("seed", 1))]
    if j["sweep"]:
        cmd.append("--sweep")
    if "period" in j:
        cmd += ["--period", str(j["period"])]
    r = subprocess.run(cmd, capture_output=True, text=True)
    line = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""
    try:
        res = json.loads(line)
    except json.JSONDecodeError:
        res = dict(j, failed=True, msg=(r.stderr or r.stdout)[-300:])
    with open(OUT / f"{name}.jsonl", "a") as f:
        f.write(json.dumps(res) + "\n")
    return name, res

if __name__ == "__main__":
    global_ns = globals()
    ap = argparse.ArgumentParser()
    ap.add_argument("sets", nargs="+")
    ap.add_argument("-j", type=int, default=5)
    ap.add_argument("--fresh", action="store_true", help="discard earlier results")
    ap.add_argument("--mem-gb", type=float, default=6.0, help="memory to keep available before a launch")
    a = ap.parse_args()
    global_ns["MEM_GB"] = a.mem_gb
    def key(n, j):
        return (n, j["net"], j["corner"], float(j["temp"]), round(float(j["vdd"]), 3), int(j.get("seed", 1)))
    done = set()
    for n in a.sets:
        f = OUT / f"{n}.jsonl"
        if a.fresh:
            f.unlink(missing_ok=True)
        elif f.exists():                          # resume: keep finished runs
            for l in open(f):
                r = json.loads(l)
                if not r.get("failed"):
                    done.add(key(n, r))
    todo = [(n, j) for n in a.sets for j in jobs(n) if key(n, j) not in done]
    print(f"{len(done)} runs already done", flush=True)
    print(f"{len(todo)} runs on {a.j} workers", flush=True)
    with cf.ThreadPoolExecutor(a.j) as ex:
        for i, fut in enumerate(cf.as_completed([ex.submit(run, n, j) for n, j in todo]), 1):
            n, res = fut.result()
            bad = res.get("failed") or res.get("errors", 0)
            if bad or i % 20 == 0:
                print(f"[{i}/{len(todo)}] {n} {json.dumps(res)[:200]}", flush=True)
    print("done", flush=True)
