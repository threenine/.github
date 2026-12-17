#!/usr/bin/env python3
"""Render the human-facing PR review comment.

For each agent report (kept after the hallucination filter), emit a section.
For every finding bullet that cites `file:line`, append the ACTUAL changed
hunk from the PR diff (the real implementation code) in a fenced block —
not the model's paraphrase. Ticket-checker output is shown as a checklist.
"""
import re, sys, os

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
    review_dir = sys.argv[1]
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
        kept_path = f"/tmp/kept-{agent}.md"
        text = open(kept_path).read() if os.path.exists(kept_path) else open(os.path.join(review_dir, fn)).read()
        c = len(re.findall(r"(?i)critical", text))
        i = len(re.findall(r"(?i)important", text))
        s = len(re.findall(r"(?i)suggestion|nitpick|minor", text))
        total_c += c; total_i += i; total_s += s
        out.append(f"### {agent} — {c} critical, {i} important, {s} suggestions")
        out.append("")
        body = render(agent, text)
        if agent == "ticket-checker":
            if os.path.exists("/tmp/issuesummary.json") and os.path.getsize("/tmp/issuesummary.json") > 2:
                pass  # handled by workflow note; keep the audit but trim to verdicts only
            verdict_lines = [ln for ln in text.split("\n") if re.match(r"^\s*-\s*\[[x ~]\]", ln)]
            if verdict_lines:
                out.extend(verdict_lines)
            else:
                out.extend(body or ["(no linked issue found for this PR)"])
        else:
            out.extend(body[:30] or ["(no findings)"])  # keep comment small; checklist renders in full
        out.append("")
    scoreboard = f"**Findings: 🔴 {total_c} critical · 🟡 {total_i} important · 💡 {total_s} suggestions**"
    out.insert(3, scoreboard)
    out.insert(4, "")
    text = "\n".join(out)
    text = cap_preserving_checklist(text, budget=50000)
    print(text)
    with open("/tmp/summary-counts.json", "w") as fh:
        import json
        json.dump({"critical": total_c, "important": total_i, "suggestions": total_s}, fh)


if __name__ == "__main__":
    main()
