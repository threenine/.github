#!/usr/bin/env python3
"""Split a diff into per-file chunks, preserving each file's whole hunk set.

Usage: split-diff.py [DIFF_FILE] [OUT_DIR]
Defaults: /tmp/full.diff and /tmp/diff-chunks (what pr-review-bot.yml uses).

OUT_DIR is emptied first. Runners can be persistent, so a run that leaves the
chunks of an earlier, larger PR in place hands the agents that PR's diff too.
Read the chunks in the order index.txt lists, not by glob: index.txt names
exactly this run's chunks, and a glob sorts 10.diff before 2.diff.
"""
import os
import shutil
import sys

diff_path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/full.diff"
out_dir = sys.argv[2] if len(sys.argv) > 2 else "/tmp/diff-chunks"

files = {}
name = None
with open(diff_path) as fh:
    for line in fh:
        if line.startswith("diff --git "):
            name = line.split(" b/", 1)[-1].strip()
        if name is None:
            continue
        files.setdefault(name, []).append(line)

shutil.rmtree(out_dir, ignore_errors=True)
os.makedirs(out_dir)
i = 0
for fn, lines in files.items():
    with open(os.path.join(out_dir, f"{i}.diff"), "w") as f:
        f.writelines(lines)
    i += 1
with open(os.path.join(out_dir, "index.txt"), "w") as f:
    for idx in range(i):
        f.write(f"{idx}.diff\n")
print(f"{i} file chunks written to {out_dir}")
