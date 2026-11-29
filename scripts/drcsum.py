"""Summarise KLayout DRC reports: drcsum.py <dir> -> rule counts per check."""
import collections, re, sys
from pathlib import Path
for f in sorted(Path(sys.argv[1]).glob("klayout_*.xml")):
    x = f.read_text()
    items = re.findall(r"<item>.*?<category>'?(.*?)'?</category>.*?<cell>(.*?)</cell>", x, re.S)
    print(f"{f.stem}: {len(items)}")
    for (cat, cell), n in collections.Counter(items).most_common(30):
        print(f"   {n:5}  {cat:40} {cell}")
