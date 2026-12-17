#!/usr/bin/env python3
"""Tick checklist boxes in the linked issue when the ticket-checker found
every item DONE.

Reads the kept ticket-checker report (lines like
`- [x] <item text> — DONE (evidence)` / `- [ ] ... — NOT DONE` /
`- [~] ... — PARTIAL`). If any item is PARTIAL or NOT DONE, does nothing.
Otherwise for each DONE item, finds the matching `- [ ]` line in the issue
body (fuzzy: normalised text contained either direction) and flips it.
"""
import json, os, re, subprocess, sys


def norm(t: str) -> str:
    t = re.sub(r"[*_`#]", "", t)
    return re.sub(r"\s+", " ", t).strip().lower()


def main() -> int:
    repo = os.environ["REPO"]
    issue = os.environ["ISSUE_REF"]
    kept = f"/tmp/kept-ticket-checker.md"
    if not issue or not os.path.exists(kept):
        print("no linked issue / no ticket report; nothing to tick")
        return 0

    verdicts = []  # (verdict, item_text)
    for ln in open(kept):
        m = re.match(r"^\s*-\s*\[([x ~])\]\s+(.+?)\s+—\s+(DONE|PARTIAL|NOT DONE)\b", ln)
        if m:
            verdicts.append((m.group(3), m.group(2)))
    if not verdicts:
        print("no checklist verdicts in ticket report; nothing to tick")
        return 0
    not_done = [v for v in verdicts if v[0] != "DONE"]
    if not_done:
        print(f"{len(not_done)} item(s) not DONE; leaving boxes unticked")
        for v, t in not_done[:10]:
            print(f"  {v}: {t[:90]}")
        return 0

    body = subprocess.run(
        ["gh", "issue", "view", issue, "--repo", repo, "--json", "body", "--jq", ".body"],
        capture_output=True, text=True, check=True,
    ).stdout
    lines = body.split("\n")
    changed = 0
    pending: dict[int, list[str]] = {}
    for idx, ln in enumerate(lines):
        if ln.strip().startswith("- [ ] "):
            pending[idx] = norm(ln.strip()[6:])
    if not pending:
        print("no open checkboxes in the issue body; nothing to tick")
        return 0
    for _v, item in verdicts:
        nitem = norm(item)
        best = None
        for idx, nline in pending.items():
            if not nline:
                continue
            if nitem and (nitem[:60] in nline or nline[:60] in nitem):
                best = idx
                break
        if best is not None:
            lines[best] = lines[best].replace("- [ ] ", "- [x] ", 1)
            del pending[best]
            changed += 1
    if not changed:
        print("no matching open checkbox lines found; nothing to tick")
        return 0
    new_body = "\n".join(lines)
    tmp = "/tmp/issue-body.md"
    open(tmp, "w").write(new_body)
    subprocess.run(
        ["gh", "issue", "edit", issue, "--repo", repo, "--body-file", tmp],
        check=True, capture_output=True, text=True,
    )
    print(f"ticked {changed} checklist item(s) in issue #{issue} (all {len(verdicts)} DONE)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
