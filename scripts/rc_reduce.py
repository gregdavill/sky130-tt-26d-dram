#!/usr/bin/env python3
"""Reduce a magic extresist netlist: short resistors below R_MIN (merge their nodes,
keeping port names), drop zero capacitors. rc_reduce.py <in.spice> <out.spice> [R_MIN]"""
import re, sys
src, dst = sys.argv[1], sys.argv[2]
RMIN = float(sys.argv[3]) if len(sys.argv) > 3 else 5.0
lines = open(src).read().splitlines()
par = {}
def find(n):
    while par.get(n, n) != n:
        par[n] = par.get(par[n], par[n]); n = par[n]
    return n
def base(n):            # port / named net: no .tN/.nN suffix and not an a_ name
    return not re.search(r"\.[tn]\d+$", n)
def union(a, b):
    ra, rb = find(a), find(b)
    if ra == rb: return
    if base(rb) and not base(ra): ra, rb = rb, ra
    par[rb] = ra; par.setdefault(ra, ra)
nshort = 0
for l in lines:
    if l.startswith("R"):
        f = l.split()
        if float(f[3]) < RMIN:
            union(f[1], f[2]); nshort += 1
out, nc = [], 0
for l in lines:
    f = l.split()
    if l.startswith("R"):
        if float(f[3]) < RMIN: continue
        a, b = find(f[1]), find(f[2])
        if a == b: continue
        out.append(f"{f[0]} {a} {b} {f[3]}")
    elif l.startswith("C"):
        if f[3] in ("0", "0f"): nc += 1; continue
        a, b = find(f[1]), find(f[2])
        if a == b: continue
        out.append(f"{f[0]} {a} {b} {f[3]}")
    elif l.startswith("X"):
        out.append(" ".join([f[0]] + [find(n) for n in f[1:5]] + f[5:]))
    else:
        out.append(l)
open(dst, "w").write("\n".join(out) + "\n")
print(f"shorted {nshort} resistors < {RMIN} ohm, dropped {nc} zero capacitors")
