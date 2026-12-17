import re, sys
diffs = set(diffs.split("\n")) if (diffs := __import__('os').environ.get('DIFFS','')) else set()
def unwrap_report(text: str) -> str:
    """Drop a fence some models wrap the whole report in (```markdown ... ```).

    Left in, it shifts every later fence, so findings read as code and are lost.
    """
    lines = text.strip("\n").split("\n")
    if (
        len(lines) >= 2
        and re.match(r"^```\s*(markdown|md)?\s*$", lines[0], re.I)
        and lines[-1].strip() == "```"
    ):
        return "\n".join(lines[1:-1])
    return text


text = unwrap_report(open(sys.argv[1]).read())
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
        body = m.group(1)
        fm = re.search(r'[A-Za-z0-9_.\/-]+\.[A-Za-z0-9]+(?=:?[0-9]*)', body)
        if fm:
            f = fm.group(0).strip('`*')
            # strip a leading "file:"/"path:" prefix some models emit
            f = re.sub(r'^(file|path|location)[:\s]*', '', f, flags=re.I).strip('`*')
            cands = {f}
            for d in diffs:
                if f in d or d in f: cands.add(d)
            if cands & diffs: keep, seen = True, True
        if keep: out.append(ln)
        continue
    if keep and ln.strip(): out.append(ln)
print("\n".join(out))
