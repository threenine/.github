#!/usr/bin/env python3
"""Number every top-level checkbox line in stdin: `- [ ] ...` -> `[7] - [ ] ...`"""
import re, sys
i = 0
for ln in sys.stdin:
    if re.match(r"^\s*-\s*\[[ x]\]\s+", ln):
        i += 1
        ln = ln.rstrip("\n")
        ln = re.sub(r"^(\s*)-\s*\[[ x]\]\s+", rf"\1[{i}] - [ ] ", ln)
        print(ln)
    else:
        print(ln.rstrip("\n"))
