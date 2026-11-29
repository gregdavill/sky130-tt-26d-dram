"""Convert a PDKMaster sky130 netlist to the form magic extracts for netgen LVS.

M<name> d g s b sky130_fd_pr__<dev>__model l=1.5e-07 w=4.2e-07
  -> X<name> d g s b sky130_fd_pr__<dev> l=0.15 w=0.42
Usage: refnet.py in.spi out.spi
"""
import re, sys
def um(m):
    return f"{m.group(1)}={float(m.group(2))*1e6:.4g}"
out = []
for line in open(sys.argv[1]):
    m = re.match(r"^M(\S+)\s+(.*?)\s+sky130_fd_pr__(\S+?)__model\b(.*)$", line)
    if m:
        params = re.sub(r"\b([lw])=(\S+)", um, m.group(4))
        line = f"X{m.group(1)} {m.group(2)} sky130_fd_pr__{m.group(3)}{params}\n"
    out.append(line)
open(sys.argv[2], "w").writelines(out)
