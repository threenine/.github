import re, sys
diffs = set(diffs.split("\n")) if (diffs := __import__('os').environ.get('DIFFS','')) else set()
text = open(sys.argv[1]).read()
lines = text.split("\n")
out, keep, inblock, seen = [], False, False, False
for ln in lines:
    if ln.startswith("```"):
        inblock = not inblock
        if keep: out.append(ln)
        continue
    if inblock:
        if keep: out.append(ln)
        continue
    m = re.match(r'^\s*[-*]\s+(.*)$', ln)
    if m:
        if keep and seen: out.append("")
        keep = False
        fm = re.search(r'[A-Za-z0-9_.\/-]+\.[A-Za-z0-9]+', m.group(1))
        if fm:
            f = fm.group(0).strip('`*')
            if f in diffs: keep, seen = True, True
        if keep: out.append(ln)
        continue
    if keep and ln.strip(): out.append(ln)
print("\n".join(out))
