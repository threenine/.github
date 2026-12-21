# PR review bot

Automated pull-request reviews powered by the six reviewer agents from the
`pr-review-toolkit` plugin (vendored verbatim in
[.github/pr-review-bot/agents/](./pr-review-bot/agents), originally from the
official marketplace `anthropics/claude-plugins-official`), driven by a local
**Ollama** model — no Anthropic key needed.

When a PR is **opened**, **reopened**, or **marked ready for review**, the bot:

1. reviews the diff between the PR's base and head (`base...head` — a clean
   CI checkout has an empty working-tree diff, so the range is used instead);
2. posts the **full review as a comment on the PR**;
3. posts a **Slack summary** with the critical / important / suggestion counts
   and a link to the PR.

It does **not** run on every push (`synchronize`), to keep model cost down, and
it skips draft PRs.

## How it works

- The shared logic lives in the reusable workflow
  [`.github/workflows/pr-review-bot.yml`](./workflows/pr-review-bot.yml) in
  this repository (`threenine/.github`).
- On the runner, the Ollama CLI pulls the configured model from a reachable
  Ollama host and each agent prompt is run with the PR diff **inlined**
  (`ollama run` cannot execute `git diff` itself) over the range
  `base...head`. Agents only write files under `review-out/`; plain
  workflow steps then aggregate `review.md` / `summary.json` and post the PR
  comment and the Slack message to fixed destinations, so a malicious diff
  cannot redirect the output.
- The PR comment shows, next to each finding, the **actual changed diff hunk**
  for the cited `file:line` (rendered by `render-comment.py`), not a model
  paraphrase. Raw agent reports stay in the run artifact.
- If the PR body links an issue (`#123` / "closes #123"), the `ticket-checker`
  agent checks each checklist/plan item in that issue against the diff and
  marks it DONE / PARTIAL / NOT DONE.

## Infrastructure requirements

- The runner must have the **Ollama CLI** installed, along with `python3`,
  `gh`, `jq`, `git` and `curl`. The workflow installs nothing at run time and
  fails with a clear message when `ollama` is not on the PATH.
- The runner must be able to reach an **Ollama host**
  (`http://<host>:11434`) that can serve the review model. Options:
  - a **self-hosted runner** on the same machine/network as Ollama
    (recommended — zero API cost), or
  - a cloud Ollama endpoint if one is exposed securely.
- The model you name must be pullable on that host, e.g. `ollama pull gemma4` or `ollama pull qwen4`.
- If `auto_approve: "true"` is set, a run with **0 critical, 0 important and 0 failed agents** approves the PR (needs the job's `pull-requests: write`; the approve is done by the workflow from `summary.json`, never by the agents). `summary.json` carries `agents_failed`: if Ollama / a model / the diff step errors, no approval is granted — infrastructure failure is treated as "not clean", not as "no findings".

## Opt a repository in

Create `.github/workflows/pr-review-bot.yml` in the repository, pointing at a
runner that can reach Ollama:

```yaml
name: PR review bot

on:
  pull_request:
    types: [opened, reopened, ready_for_review]

permissions:
  contents: read

jobs:
  review:
    uses: threenine/.github/.github/workflows/pr-review-bot.yml@<commit-sha>
    secrets: inherit
    with:
      scripts_ref: "<commit-sha>"   # the same commit as after the @ above
      ollama_host: "http://localhost:11434"
      model: "gemma4"
      runner_labels: '["self-hosted","linux","ollama"]'   # runner that can reach the Ollama host
```

Replace both `<commit-sha>` placeholders with one full 40-character commit
SHA of `threenine/.github`. The workflow, the actions it uses and the reviewer
agents and scripts then all come from that commit; to update, change both
values together. `scripts_ref` accepts only a full commit SHA, not a branch
or tag name.

(`runner_labels` is a JSON array of runner labels. The default is
`["ubuntu-latest"]`; whichever runner you name must have the Ollama CLI
installed and be able to reach `ollama_host`.)

## Secrets (required, per repository)

The `threenine` organisation is on the GitHub **Free** plan, so
organisation-level secrets are **not** available to private repositories.
Set these as **repository-level secrets** in each opted-in repo
(Settings → Secrets and variables → Actions):

| Secret | Purpose |
| --- | --- |
| `SLACK_WEBHOOK_URL` | Slack **incoming webhook** URL for the channel that receives summaries |

Create the webhook in Slack: *Channel → Integrations → Add apps → Incoming
WebHooks*, then paste the URL as the secret value.

## Inputs

| Input | Required | Default | Meaning |
| --- | --- | --- | --- |
| `scripts_ref` | yes | — | Full 40-character commit SHA of `threenine/.github` for the reviewer agents and scripts; the same commit the workflow is pinned at |
| `ollama_host` | yes | — | Ollama base URL reachable from the runner |
| `model` | yes | — | Ollama model to run the agents with (e.g. `gemma4`, `qwen4`) |
| `review_aspects` | no | `code-reviewer silent-failure-hunter pr-test-analyzer ticket-checker` | Space-separated agent files; `all` runs everything. `ticket-checker` verifies the linked issue's checklist items against the diff |
| `auto_approve` | no | `false` | `true` = approve only when the review is clean AND every agent produced a report (`agents_failed: 0` blocks approval on infrastructure failure) |
| `runner_labels` | no | `["ubuntu-latest"]` | JSON array of runner labels, e.g. `["self-hosted","linux","ollama"]` |

## Cost control

- Runs only on `opened` / `reopened` / `ready_for_review`, never on push.
- Runs on local Ollama, so marginal cost is ~zero; still, start with a
  smaller local model and/or fewer aspects if a huge PR is slow.

## First-run checklist

- [ ] Confirm the runner has the Ollama CLI on its PATH (`ollama --version`).
- [ ] Confirm the Ollama host is reachable from the caller's runner and the
      model pulls (`ollama pull <model>`).
- [ ] Test on one low-risk repo (`threenine/blog`) with a test PR; check the
      review comment and the Slack message.
- [ ] Then roll out to the other repos one at a time, adding the caller
      workflow and the repo-level `SLACK_WEBHOOK_URL` secret to each.
