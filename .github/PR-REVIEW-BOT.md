# PR review bot

Automated pull-request reviews powered by the `/review-pr` command from the
[`pr-review-toolkit`](https://github.com/anthropics/claude-plugins-official)
plugin (official marketplace `anthropics/claude-plugins-official`).

When a PR is **opened**, **reopened**, or **marked ready for review**, the bot:

1. reviews the diff between the PR's base and head (`base...head` — a clean
   CI checkout has an empty working-tree diff, so the range is used instead);
2. posts the **full review as a comment on the PR**;
3. posts a **Slack summary** with the critical / important / suggestion counts
   and a link to the PR.

It does **not** run on every push (`synchronize`), to keep AI cost down, and it
skips draft PRs.

## How it works

- The shared logic lives in the reusable workflow
  [`.github/workflows/pr-review-bot.yml`](./workflows/pr-review-bot.yml) in
  this repository (`threenine/.github`).
- The review itself is produced by Claude running `/review-pr`. Claude only
  writes `review.md` and `summary.json`; plain workflow steps then post the PR
  comment and the Slack message to fixed destinations, so a malicious diff
  cannot redirect the output.

## Opt a repository in

Create `.github/workflows/pr-review-bot.yml` in the repository:

```yaml
name: PR review bot

on:
  pull_request:
    types: [opened, reopened, ready_for_review]

permissions:
  contents: read

jobs:
  review:
    uses: threenine/.github/.github/workflows/pr-review-bot.yml@main
    secrets: inherit
```

## Secrets (required, per repository)

The `threenine` organisation is on the GitHub **Free** plan, so
organisation-level secrets are **not** available to private repositories.
Set these as **repository-level secrets** in each opted-in repo
(Settings → Secrets and variables → Actions):

| Secret | Purpose |
| --- | --- |
| `ANTHROPIC_API_KEY` | API key for the Claude Code CLI running `/review-pr` |
| `SLACK_WEBHOOK_URL` | Slack **incoming webhook** URL for the channel that receives summaries |

Create the webhook in Slack: *Channel → Integrations → Add apps → Incoming
WebHooks* (or via a Slack app), then paste the URL as the secret value.

## Optional inputs

The caller can override the reusable workflow's inputs:

```yaml
jobs:
  review:
    uses: threenine/.github/.github/workflows/pr-review-bot.yml@main
    secrets: inherit
    with:
      review_aspects: "errors code"   # default "all" (six agents)
      model: "claude-haiku-4-5"        # cheaper model first; raise for quality
```

## Cost control

- Runs only on `opened` / `reopened` / `ready_for_review`, never on push.
- Defaults to a cheaper model for CI; start with fewer aspects on the first
  test if a large PR is too expensive.

## First-run checklist

- [ ] Confirm the marketplace URL and plugin name install cleanly
      (`claude plugin marketplace add anthropics/claude-plugins-official`,
      `claude plugin install pr-review-toolkit@claude-plugins-official`) —
      verify the exact plugin name on the first test run.
- [ ] Test on one low-risk repo (`threenine/blog`) with a test PR; check the
      review comment and the Slack message.
- [ ] Then roll out to the other repos one at a time, adding the caller
      workflow and both repo-level secrets to each.
