#!/usr/bin/env python3
"""Split /tmp/full.diff into per-file chunks, preserving each file's whole hunk set."""
import os
files = {}
name = None
for line in open("/tmp/full.diff"):
    if line.startswith("diff --git "):
        name = line.split(" b/", 1)[-1].strip()
    if name is None:
        continue
    files.setdefault(name, []).append(line)
os.makedirs("/tmp/diff-chunks", exist_ok=True)
i = 0
for fn, lines in files.items():
    with open(f"/tmp/diff-chunks/{i}.diff", "w") as f:
        f.writelines(lines)
    i += 1
with open("/tmp/diff-chunks/index.txt", "w") as f:
    for idx in range(i):
        f.write(f"{idx}.diff\n")
print(f"{i} file chunks written")
