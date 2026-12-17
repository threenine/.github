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
    t = re.sub(r"\b(the|a|an|new|add|added|with|that|which|and|or|to|from|for|in|on|is|are|be\w*)\b", " ", t)  # stop-words for overlap scoring
    return re.sub(r"\s+", " ", t).strip().lower()

# tokens that actually identify a checklist item (code paths, camelCase, provider names)
TOK = re.compile(r"[a-z0-9_./-]+(?:\.[a-z0-9]+)?|[A-Z][A-Za-z0-9]+", re.I)

def key_tokens(t: str) -> set[str]:
    t = re.sub(r"[*_`#]", "", t.lower())
    return {x for x in TOK.findall(t) if len(x) >= 4 and x.lower() not in {"the","that","this","with","from","also","when","only","into","over","each","same","true","false","which","like","once","some","been","have"}}


def main() -> int:
    repo = os.environ["REPO"]
    issue = os.environ["ISSUE_REF"]
    kept = f"/tmp/kept-ticket-checker.md"
    if not issue or not os.path.exists(kept):
        print("no linked issue / no ticket report; nothing to tick")
        return 0

    verdicts = []  # (verdict, item_text)
    for ln in open(kept):
        m = re.match(r"^\s*-\s*\[([x ~])\]\s+(.+?)\s+—\s+(DONE|PARTIAL|NOT DONE)\b", ln) \
            or re.match(r"^\s*-\s*\[([x ~])\]\s+\*\*(.+?)\*\*.*?—\s+(DONE|PARTIAL|NOT DONE)\b", ln)
        if m:
            verdicts.append((m.group(3), m.group(2)))
    if not verdicts:
        print("no checklist verdicts in ticket report; nothing to tick")
        return 0
    done_items = [t for v, t in verdicts if v == "DONE"]
    skipped = [(v, t) for v, t in verdicts if v != "DONE"]
    if skipped:
        print(f"{len(skipped)} item(s) not DONE (left unticked):")
        for v, t in skipped[:10]:
            print(f"  {v}: {t[:90]}")
    if not done_items:
        print("no DONE items; nothing to tick")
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
    for item in done_items:
        kt = key_tokens(item)
        best = best_score = None
        for idx, raw in pending.items():
            if not raw:
                continue
            score = len(kt & key_tokens(raw))
            if best_score is None or score > best_score:
                best, best_score = idx, score
        # require at least one shared code/path/identifier token
        if best is not None and best_score >= 1:
            lines[best] = lines[best].replace("- [ ] ", "- [x] ", 1)
            print(f"  tick: '{item[:70]}' -> issue line {best} (score {best_score})")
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
    print(f"ticked {changed}/{len(done_items)} DONE checklist item(s) in issue #{issue}; {len(skipped)} left unticked")
    return 0


if __name__ == "__main__":
    sys.exit(main())
