#!/usr/bin/env python3
"""Tick checkboxes in the linked issue for the items the ticket-checker marks DONE.

Reads the kept ticket-checker report. Each verdict line must carry the EXACT
original issue checkbox text between the box and the verdict separator:
`- [x] <exact issue text> — DONE (evidence)`. We find that exact text in the
issue body and flip the matching open `- [ ]` box. PARTIAL / NOT DONE /
UNVERIFIABLE items are left unticked.

TICKET_REPORT names the report to read. Pass this run's own report: the default
/tmp/kept-ticket-checker.md (kept for pr-review-bot.yml) is a fixed path that a
persistent runner keeps between runs, so it can hold another PR's verdicts.
"""
import os, re, subprocess, sys, tempfile


def main() -> int:
    repo = os.environ["REPO"]
    issue = os.environ["ISSUE_REF"]
    kept = os.environ.get("TICKET_REPORT") or "/tmp/kept-ticket-checker.md"
    if not issue or not os.path.exists(kept):
        print("no linked issue / no ticket report; nothing to tick")
        return 0

    verdicts = []  # (verdict, exact_issue_text)
    for ln in open(kept):
        m = re.match(r"^\s*-\s*\[[x ~]\]\s+(.+?)\s+—\s+(DONE|PARTIAL|NOT DONE|UNVERIFIABLE)\b", ln)
        if m:
            verdicts.append((m.group(2), m.group(1).strip()))
    if not verdicts:
        print("no checklist verdicts in ticket report; nothing to tick")
        return 0
    done_texts = [t for v, t in verdicts if v == "DONE"]
    skipped = [(v, t) for v, t in verdicts if v != "DONE"]
    if skipped:
        print(f"{len(skipped)} item(s) not DONE (left unticked):")
        for v, t in skipped[:12]:
            print(f"  {v}: {t[:90]}")
    if not done_texts:
        print("no DONE items; nothing to tick")
        return 0

    body = subprocess.run(
        ["gh", "issue", "view", issue, "--repo", repo, "--json", "body", "--jq", ".body"],
        capture_output=True, text=True, check=True,
    ).stdout
    lines = body.split("\n")
    pending = {i: l.strip()[6:] for i, l in enumerate(lines) if l.strip().startswith("- [ ] ")}
    if not pending:
        print("no open checkboxes in the issue body; nothing to tick")
        return 0
    changed = 0
    for item in done_texts:
        ni = item.strip()
        hit = None
        for idx, raw in pending.items():
            if ni and (ni in raw or raw.startswith(ni[:60])):
                hit = idx
                break
        if hit is not None:
            lines[hit] = lines[hit].replace("- [ ] ", "- [x] ", 1)
            print(f"  tick: '{ni[:70]}' -> issue line {hit}")
            del pending[hit]
            changed += 1
        else:
            print(f"  no-match (left unticked): '{ni[:70]}' — ticket output must quote the issue text exactly")
    if not changed:
        print("no matching open checkbox lines; nothing to tick")
        return 0
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as fh:
        fh.write("\n".join(lines))
        body_file = fh.name
    try:
        subprocess.run(
            ["gh", "issue", "edit", issue, "--repo", repo, "--body-file", body_file],
            check=True, capture_output=True, text=True,
        )
    finally:
        os.unlink(body_file)
    print(f"ticked {changed} box(es) in issue #{issue}; {len(skipped)} left unticked")
    return 0


if __name__ == "__main__":
    sys.exit(main())
