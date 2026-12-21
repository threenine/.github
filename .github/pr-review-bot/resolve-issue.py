#!/usr/bin/env python3
"""Find the issue a pull request closes, for the ticket-checker to grade against.

Usage: resolve-issue.py --repo OWNER/REPO --pr N [--body-file FILE]

Prints two lines for $GITHUB_OUTPUT:
    issue_repo=OWNER/REPO
    issue_ref=N
Both values are empty when no issue resolves. The reasons go to stderr.

Only closing references count, in this order:
  1. a closing keyword in the PR body (Fixes / Closes / Resolves and their
     other forms) followed by `#N`, `owner/repo#N` or an issue URL;
  2. GitHub's own closingIssuesReferences for the PR, which also holds issues
     linked from the PR's sidebar.
References to the PR's own repository come before those to other ones. A
reference keeps its repository: `owner/repo#N` is never read as `#N` here.
Each candidate must be an issue (not a pull request) that the token can read;
the first such one wins.

Plain mentions (`#N` with no keyword) are not used. They name related work as
often as the work being done, and the old fallback that took the first `#N`
graded porwr#507 against porwr#42 because its body mentioned
`threenine/.github#42`. With no closing reference there is no linked issue,
and the ticket-checker is skipped.
"""
import argparse
import json
import re
import subprocess
import sys

KEYWORD = r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b:?\s+"
NAME = r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"
REF = (
    rf"(?:https?://github\.com/(?P<url_repo>{NAME})/issues/(?P<url_n>\d+)\b"
    rf"|(?P<repo>{NAME})?#(?P<n>\d+)\b)"
)
CLOSING = re.compile(KEYWORD + REF, re.I)


def log(msg: str) -> None:
    print(msg, file=sys.stderr)


def strip_non_prose(body: str) -> str:
    """Drop the parts of a body GitHub does not read references from."""
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)  # PR-template comments
    body = re.sub(r"^\s*(```|~~~).*?^\s*\1", "", body, flags=re.S | re.M)  # fenced code
    body = re.sub(r"`[^`\n]*`", "", body)  # inline code
    return body


def body_references(body: str, repo: str) -> list[tuple[str, int]]:
    refs = []
    for m in CLOSING.finditer(strip_non_prose(body)):
        if m.group("url_n"):
            refs.append((m.group("url_repo"), int(m.group("url_n"))))
        else:
            refs.append((m.group("repo") or repo, int(m.group("n"))))
    return refs


def gh(*args: str) -> str | None:
    r = subprocess.run(["gh", *args], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def graphql_references(repo: str, pr: int) -> list[tuple[str, int]]:
    owner, name = repo.split("/", 1)
    out = gh(
        "api", "graphql",
        "-f", "query=query($owner:String!,$repo:String!,$n:Int!){repository(owner:$owner,name:$repo)"
              "{pullRequest(number:$n){closingIssuesReferences(first:10){nodes{number repository{nameWithOwner}}}}}}",
        "-F", f"owner={owner}", "-F", f"repo={name}", "-F", f"n={pr}",
    )
    if out is None:
        log("closingIssuesReferences: query failed; ignored")
        return []
    try:
        nodes = json.loads(out)["data"]["repository"]["pullRequest"]["closingIssuesReferences"]["nodes"]
    except (KeyError, TypeError, json.JSONDecodeError):
        return []
    return [(n["repository"]["nameWithOwner"], int(n["number"])) for n in nodes]


def is_readable_issue(repo: str, n: int) -> bool:
    out = gh("api", f"repos/{repo}/issues/{n}")
    if out is None:
        log(f"  {repo}#{n}: cannot read it with this token; skipped")
        return False
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        return False
    if data.get("pull_request"):
        log(f"  {repo}#{n}: a pull request, not an issue; skipped")
        return False
    return True


def resolve(repo: str, pr: int, body: str, use_graphql: bool = True) -> tuple[str, int] | None:
    candidates = body_references(body, repo)
    log(f"closing references in the body: {[f'{r}#{n}' for r, n in candidates] or 'none'}")
    if use_graphql:
        linked = graphql_references(repo, pr)
        log(f"closingIssuesReferences: {[f'{r}#{n}' for r, n in linked] or 'none'}")
        candidates += linked
    seen, ordered = set(), []
    for r, n in candidates:
        key = (r.lower(), n)
        if key not in seen:
            seen.add(key)
            ordered.append((r, n))
    # The PR's own repository first; other repositories only if none resolves.
    ordered.sort(key=lambda c: c[0].lower() != repo.lower())
    for r, n in ordered:
        if r.lower() == repo.lower():
            r = repo
        if is_readable_issue(r, n):
            return r, n
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--pr", type=int, required=True)
    ap.add_argument("--body-file")
    ap.add_argument("--no-graphql", action="store_true", help="body references only (for tests)")
    a = ap.parse_args()
    if a.body_file:
        with open(a.body_file) as fh:
            body = fh.read()
    else:
        out = gh("pr", "view", str(a.pr), "--repo", a.repo, "--json", "body")
        body = (json.loads(out).get("body") or "") if out else ""
    found = resolve(a.repo, a.pr, body, use_graphql=not a.no_graphql)
    if found:
        log(f"linked issue: {found[0]}#{found[1]}")
        print(f"issue_repo={found[0]}\nissue_ref={found[1]}")
    else:
        log("no linked issue: no closing reference to a readable issue")
        print("issue_repo=\nissue_ref=")
    return 0


if __name__ == "__main__":
    sys.exit(main())
