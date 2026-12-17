---
description: Test, commit, push, create PR, merge, and clean up after a feature is complete
argument-hint: "[spec name, e.g. 09-delete-expense]"
allowed-tools: Read, Grep, Glob, Agent, Bash(git status:*), Bash(git branch --show-current), Bash(git diff:*), Bash(git log:*), Bash(git rev-parse:*), Bash(git fetch origin main), Bash(git add:*), Bash(git commit:*), Bash(gh auth status), Bash(gh pr view:*), Bash(gh pr list:*)
---

Ship the current feature branch to main.

Spec name (optional): $ARGUMENTS

Replace `<branch>`, `<sha>`, `<number>` and `<spec>` with the real values in
every command. Shell variables do not carry over between commands.

**When a step says STOP:** do not run any later step. Report which step
failed, the exact error, and what state the commit, PR and branches are in.
Both branches must stay intact.

## Step 1 — Check it is safe to start
These are independent, so run them together:
```bash
git branch --show-current
git status --short -uall
gh auth status
git fetch origin main
```
- STOP if the branch is `main` or empty.
- STOP if `gh` is not signed in, and say:
  "GitHub CLI is not signed in. Run `! gh auth login`."

Find the spec in `.claude/specs/`: use the given name, otherwise match the
branch name. If no spec clearly matches, ask the user which one to use.

## Step 2 — Verify the feature
Launch the `verifier` subagent with the spec name and, if one exists, the path
of the check script written during implementation. It runs the pytest suite,
the script and the spec's grep checks. Wait for its report.

Skip this only if the verifier already reported in this conversation and no
file has changed since.

- STOP if any test fails or any Definition of done item is FAIL.
- Keep the result of every item (PASS or MANUAL) for the PR description.

Report: "✓ Verified — <N> tests passed, <X> PASS, <Z> MANUAL"

## Step 3 — Review the changes and write the commit message
```bash
git diff HEAD
git log origin/main..HEAD --oneline
```
`git diff` does not show untracked files, so also read every file marked `??`
in the `git status` output.

Sort the changed and untracked files into:
- **Feature files:** part of this feature, including its spec
- **Everything else:** unrelated work, exports, database copies, logs

STOP if a feature file contains a password, token or key. The demo login
(demo@spendly.com / demo123) is fine.

Generate a Conventional Commit message:
- feat: new feature
- fix: bug fix
- chore: config or tooling
- docs: documentation only

Rules:
- Lowercase
- No period at the end
- Under 72 characters
- Describes what the user can now do, not what the code does

Good: "feat: add delete expense button with confirmation dialog"
Bad: "feat: added DELETE route to app.py"

## Step 4 — Commit
Stage the feature files by name. Never use `git add .`, `git add -A` or
`git commit -a`.
```bash
git add <file> <file> ...
git diff --staged --stat
```
Check that the list holds only feature files, then:
```bash
git commit -m "<generated-message>"
git rev-parse HEAD
```
Store the last line as `<sha>`. If everything was already committed, skip the
commit and use the current HEAD. STOP if there are no commits ahead of
`origin/main`.

Report: "✓ Committed — <message>", and list any files left out.

## Step 5 — Push the feature branch
```bash
git push -u origin <branch>
```
STOP if the push fails. Never force-push.

Report: "✓ Pushed — <branch>"

## Step 6 — Create the PR
Check for an open PR first, and reuse it if there is one:
```bash
gh pr list --head <branch> --state open --json number,url
```
Otherwise create it, with the description passed on stdin:
```bash
gh pr create --base main --head <branch> --title "<title>" --body-file - <<'EOF'
<description>
EOF
```
Title: plain English feature name, no conventional commit prefix
Example: "Add delete expense functionality"

Description:
```markdown
## What this PR does
<one paragraph from the spec overview section>

## Changes
<bullet list of every file changed with one line description each>

## Definition of done
<copy the definition of done checklist from the spec. Tick [x] only the items
that passed in Step 2. Leave MANUAL items as [ ] and add "(needs a manual
check)", unless they were really checked in this conversation>

## How to test
1. Run python app.py
2. Log in as demo@spendly.com / demo123
3. <specific steps from the spec to verify this feature works>
```
STOP if PR creation fails.

Report: "✓ PR created — <PR URL>"

## Step 7 — Merge the PR
```bash
gh pr view <number> --json state,mergeable,mergeStateStatus,headRefOid,statusCheckRollup
```
If `mergeable` is UNKNOWN, GitHub is still working it out: check again after a
few seconds. STOP if:
- `mergeable` is CONFLICTING
- `headRefOid` is not `<sha>`
- a status check failed, or is still running

Then merge:
```bash
gh pr merge <number> --squash --match-head-commit <sha> --subject "<generated-message> (#<number>)"
```
Never use `--admin` or `--delete-branch`.

**Confirm the merge, even if the command looked successful:**
```bash
gh pr view <number> --json state,mergeCommit
```
STOP unless `state` is exactly `MERGED`. Nothing below may run before that.

Report: "✓ PR merged to main"

## Step 8 — Switch to main and pull
```bash
git checkout main
git pull --ff-only origin main
git log -1 --oneline
```
STOP if either command fails, or if the merge commit from Step 7 is not in
main.

Report: "✓ Switched to main — up to date"

## Step 9 — Delete the feature branch
```bash
git push origin --delete <branch>
```
Report: "✓ Remote branch deleted"

Before deleting the local branch, run `git rev-parse <branch>`. STOP if it is
not `<sha>`: the branch has commits that were not merged.
```bash
git branch -D <branch>
```
`-D` is needed because git does not see a squash-merged branch as merged.

Report: "✓ Local branch deleted"

## Final summary
Print this only if every step succeeded:
╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌
/ship-feature complete
✓ Verified — <N> tests passed
✓ Committed — <message>
✓ Pushed — <branch>
✓ PR created and merged — <PR URL>
✓ Switched to main
✓ Remote branch deleted
✓ Local branch deleted
Next: run /create-spec for the next feature
╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌

Below it, list any files left out of the commit and any MANUAL items still to
check.

## Rules
- Never commit directly to main
- Use `gh` for every GitHub step, not the GitHub MCP server
- Always use squash merge
- Never delete a branch until GitHub reports the PR as MERGED
- Never fix a failure by skipping a check, force-pushing or using `--admin`
