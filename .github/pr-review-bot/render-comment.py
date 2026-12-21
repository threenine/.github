#!/usr/bin/env python3
"""Render the human-facing PR review comment.

For each agent report (kept after the hallucination filter), emit a section.
For every finding bullet that cites `file:line`, append the ACTUAL changed
hunk from the PR diff (the real implementation code) in a fenced block —
not the model's paraphrase. Ticket-checker output is shown as its findings
followed by its checklist.
"""
import json, os, re, sys

diffs_env = os.environ.get("DIFFS", "")
changed = set(diffs_env.split("\n"))
diff_path = os.environ.get("DIFF_FILE", "/tmp/full.diff")
base_sha = os.environ.get("BASE_SHA", "")
head_sha = os.environ.get("HEAD_SHA", "")

full_diff = open(diff_path).read() if os.path.exists(diff_path) else ""

# Split the diff into per-file hunks: file -> list of hunks (each hunk = header + lines)
file_hunks: dict[str, list[str]] = {}
current_file = None
current_hunk: list[str] = []
for line in full_diff.split("\n"):
    if line.startswith("diff --git "):
        if current_file and current_hunk:
            file_hunks.setdefault(current_file, []).append("\n".join(current_hunk))
        current_file = None
        current_hunk = []
    elif line.startswith("+++ b/"):
        current_file = line[6:]
        current_hunk = [line]
    elif current_file is not None:
        current_hunk.append(line)
if current_file and current_hunk:
    file_hunks.setdefault(current_file, []).append("\n".join(current_hunk))


def hunk_for(path: str, lineno: int | None) -> str | None:
    """Return the hunk containing lineno (new-file line), else the first hunk."""
    hunks = file_hunks.get(path)
    if not hunks:
        # try containment match (subpaths)
        for f, hs in file_hunks.items():
            if path in f or f in path:
                hunks = hs
                break
    if not hunks:
        return None
    if lineno is None:
        return hunks[0]
    for h in hunks:
        m = re.search(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", h)
        if m:
            start = int(m.group(1))
            count = int(m.group(2) or 1)
            if start <= lineno < start + count:
                return h
    return hunks[0]


BULLET = re.compile(r"^\s*[-*]\s+(.*)$")
CITE = re.compile(r"([A-Za-z0-9_.\/-]+\.[A-Za-z0-9]+)(?::(\d+))?")


def render(agent: str, text: str) -> list[str]:
    out: list[str] = []
    inblock = False
    keep = False
    for ln in text.split("\n"):
        if ln.startswith("```"):
            inblock = not inblock
            continue  # drop model-written code blocks; we render real hunks instead
        if inblock:
            continue
        m = BULLET.match(ln)
        if m:
            body = m.group(1)
            if re.match(r"^\[[ xX~]\]", body):
                # a ticket checklist item: shown as is, without a diff hunk
                out.append("- " + body)
                keep = False
                continue
            cm = CITE.search(body)
            if cm:
                f = re.sub(r"^(file|path|location)[:\s]*", "", cm.group(1), flags=re.I).strip("`*")
                if any(f == c or f in c or c in f for c in changed):
                    keep = True
                    lineno = int(cm.group(2)) if cm.group(2) else None
                    out.append("- " + body)
                    hunk = hunk_for(f, lineno)
                    if hunk:
                        # trim hunk to the changed region around the citation if possible
                        out.append("")
                        out.append("```diff")
                        out.append(hunk[:6000])
                        out.append("```")
                    continue
            keep = False
            continue
        if keep and ln.strip():
            out.append(ln)
    return out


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


# A finding is a top-level bullet under a severity heading ("## Critical",
# "### Important", "**Suggestions:**"). Any other heading ends the section.
HEADING = re.compile(r"^\s*#{1,6}\s")
SEVERITY_LINE = re.compile(
    r"^\s*(?:#{1,6}\s*\**\s*(critical|important|suggestions?|nitpicks?|minor)\b.*"
    r"|\*\*\s*(critical|important|suggestions?|nitpicks?|minor)\b[^*]*\*\*:?)\s*$",
    re.I,
)
SEVERITY_KEY = {"critical": "critical", "important": "important"}
FINDING = re.compile(r"^ ?[-*]\s+(.*)$")
# "- None.", "- None: the new code is covered by ...", "- No findings"
NOTHING = re.compile(
    r"^[\s*_`]*(none|nothing|no\s+(?:findings?|issues?|problems?)|n/?a)\b", re.I
)


def cites_changed_file(body: str) -> bool:
    cm = CITE.search(body)
    if not cm:
        return False
    f = re.sub(r"^(file|path|location)[:\s]*", "", cm.group(1), flags=re.I).strip("`*")
    return any(f == c or f in c or c in f for c in changed if c)


def extract_findings(text: str, require_citation: bool) -> list[dict]:
    """The findings in a raw agent report, by the section they sit in.

    Each finding is a top-level bullet under a severity heading, with any
    indented lines that follow it. The comment's counts and the findings it
    shows both come from this one list, so a count never names findings the
    comment leaves out.
    """
    findings: list[dict] = []
    severity = None
    inblock = False
    current = None
    for ln in text.split("\n"):
        if ln.startswith("```"):
            inblock = not inblock
            current = None
            continue
        if inblock:
            continue
        m = SEVERITY_LINE.match(ln)
        if m:
            word = (m.group(1) or m.group(2)).lower()
            severity = SEVERITY_KEY.get(word, "suggestions")
            current = None
            continue
        if HEADING.match(ln):
            severity = None
            current = None
            continue
        if severity is None:
            continue
        fm = FINDING.match(ln)
        if not fm:
            if current is not None and ln.strip() and ln[:1] in (" ", "\t"):
                current["more"].append(ln)
            elif not ln.strip():
                pass
            else:
                current = None
            continue
        current = None
        body = fm.group(1)
        if NOTHING.match(body):
            continue
        if require_citation and not cites_changed_file(body):
            continue  # the hallucination filter: a finding must cite a changed file
        current = {"severity": severity, "body": body, "more": []}
        findings.append(current)
    return findings


def count_findings(text: str, require_citation: bool) -> dict[str, int]:
    """Count the findings in a raw agent report by the section they sit in.

    Counting the words "critical" or "important" anywhere in the text both
    missed findings that never used the word and counted a "None" bullet, or a
    finding that mentions criticality, as one; the approval decision rests on
    these numbers.
    """
    counts = {"critical": 0, "important": 0, "suggestions": 0}
    for f in extract_findings(text, require_citation):
        counts[f["severity"]] += 1
    return counts


SEVERITY_TITLE = {"critical": "🔴 Critical", "important": "🟡 Important", "suggestions": "💡 Suggestions"}
MAX_HUNKS_PER_AGENT = 10


def render_findings(findings: list[dict], with_hunks: bool) -> list[str]:
    """Render findings grouped by severity; cited files get the real diff hunk."""
    out: list[str] = []
    hunks_left = MAX_HUNKS_PER_AGENT
    for sev in ("critical", "important", "suggestions"):
        items = [f for f in findings if f["severity"] == sev]
        if not items:
            continue
        out.append(f"**{SEVERITY_TITLE[sev]}**")
        out.append("")
        for f in items:
            out.append("- " + f["body"])
            out.extend(f["more"])
            if not with_hunks or hunks_left <= 0:
                continue
            cm = CITE.search(f["body"])
            if not cm:
                continue
            path = re.sub(r"^(file|path|location)[:\s]*", "", cm.group(1), flags=re.I).strip("`*")
            hunk = hunk_for(path, int(cm.group(2)) if cm.group(2) else None)
            if hunk:
                hunks_left -= 1
                out.append("")
                out.append("  ```diff")
                out.extend("  " + h for h in hunk[:6000].split("\n"))
                out.append("  ```")
        out.append("")
    return out


def cap_preserving_checklist(text: str, budget: int) -> str:
    """Cap at `budget` chars, but never cut the ticket-checker checklist:
    if over budget, truncate the reviewer sections (after the checklist)."""
    if len(text) <= budget:
        return text
    lines = text.split("\n")
    idx = [i for i, l in enumerate(lines) if l.startswith("### ")]
    tc_start = next((i for i in idx if "ticket-checker" in lines[i]), None)
    if tc_start is None:
        return text[: budget - 60] + "\n\n...truncated; full report in the run artifacts."
    tc_end = next((i for i in idx if i > tc_start), len(lines))
    head = lines[:tc_start]
    tc = lines[tc_start:tc_end]
    rest = lines[tc_end:]
    fixed = "\n".join(head + tc)
    room = budget - len(fixed) - 80
    if room > 2000:
        tail = "\n".join(rest)[:room] + "\n\n...truncated; full report in the run artifacts."
        return fixed + "\n" + tail
    return fixed + "\n\n...reviewer sections truncated; full report in the run artifacts."


def main() -> None:
    # argv[1] holds the agents' raw reports, one <agent>.md each. Findings are
    # filtered here (a non-ticket finding must cite a changed file), so the
    # reports need no pre-filtered copy. Nothing is read from fixed /tmp paths:
    # on a persistent runner those can hold an earlier run's reports.
    review_dir = sys.argv[1]
    summary_file = os.environ.get("SUMMARY_FILE", "/tmp/summary-counts.json")
    out: list[str] = []
    out.append("## 🤖 Automated PR review")
    out.append("")
    out.append(f"Reviewed `{base_sha}...{head_sha}` with local agents (code, silent failures, tests, ticket checklist). Changed code is shown from the actual diff.")
    out.append("")
    total_c = total_i = total_s = 0
    files = sorted(os.listdir(review_dir))
    # ticket-checker first so its checklist is never truncated away
    files.sort(key=lambda f: 0 if f == "ticket-checker.md" else 1)
    for fn in files:
        if not fn.endswith(".md"):
            continue
        agent = fn[:-3]
        is_ticket = agent == "ticket-checker"
        with open(os.path.join(review_dir, fn)) as fh:
            text = unwrap_report(fh.read())
        findings = extract_findings(text, require_citation=not is_ticket)
        c = sum(f["severity"] == "critical" for f in findings)
        i = sum(f["severity"] == "important" for f in findings)
        s = sum(f["severity"] == "suggestions" for f in findings)
        total_c += c; total_i += i; total_s += s
        out.append(f"### {agent} — {c} critical, {i} important, {s} suggestions")
        out.append("")
        if findings:
            out.extend(render_findings(findings, with_hunks=not is_ticket))
        if is_ticket:
            verdict_lines = [ln for ln in text.split("\n") if re.match(r"^\s*-\s*\[[x ~]\]", ln)]
            if verdict_lines:
                out.append("**Checklist**")
                out.append("")
                out.extend(verdict_lines)
            elif not findings:
                out.extend(render(agent, text) or ["(no checklist verdicts in the ticket-checker report)"])
        elif not findings:
            # A report with no severity headings: fall back to any bullet that
            # cites a changed file. It is shown but not counted.
            out.extend(render(agent, text)[:30] or ["(no findings)"])
        out.append("")
    scoreboard = f"**Findings: 🔴 {total_c} critical · 🟡 {total_i} important · 💡 {total_s} suggestions**"
    out.insert(3, scoreboard)
    out.insert(4, "")
    text = "\n".join(out)
    text = cap_preserving_checklist(text, budget=50000)
    print(text)
    with open(summary_file, "w") as fh:
        json.dump({"critical": total_c, "important": total_i, "suggestions": total_s}, fh)


if __name__ == "__main__":
    main()
