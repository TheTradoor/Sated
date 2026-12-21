# Working on Sated

Treat “Lanjutkan development Sated dari progress terakhir” as a resume request.
Use GitHub as the shared record across sessions. Never rely on chat history alone.

## Start or resume

1. Inspect the working tree. Preserve local edits. Fetch the latest upstream main
   and read its HANDOFF.md, then inspect the latest commits and open PRs
   (including drafts), their branch handoffs and CI. Check linked issues.
   If access is limited, say which state you could verify.
2. Follow the user's current priorities first. Otherwise resume the matching
   unfinished branch or take the first actionable Next item. Check for overlapping
   work before starting a branch. A draft is in progress until merged.
3. Read relevant docs and tests. For benchmarks freeze inputs and compare equivalent
   workloads. Keep safety checks, proofs and regression coverage. Report failures
   and unmeasured results honestly. Write repository content in English.

## Before finishing or switching sessions

- Update the root HANDOFF.md in every PR and at each development checkpoint.
  Replace the current snapshot, keeping the five headings in order. Record the
  branch or PR and starting revision, concrete changes, commands with outcomes,
  blockers or remaining risks, and an executable next step with acceptance criteria.
  Mark unrun tests explicitly. Link evidence and keep secrets out of the repo.
- Reconcile with the newest main and active branches before merging. Preserve
  unresolved work and links. Use git log -p --first-parent -- HANDOFF.md for history.
- Run python3 .github/check_handoff.py origin/main HEAD after committing.
  Push the checkpoint to the working branch when authorized. For incomplete work
  use a draft PR when authorized. Include HANDOFF.md in any offline patch.
  If write access is missing, report the unpublished checkpoint explicitly.
- Verify the remote commit and checks. Report the PR or commit URL, actual test
  status and next step. Never call local work synced or pending CI green.
  Merge only when authorized and all applicable checks pass.

## Maintain the Sated website

Every merged milestone includes a review of the developer-facing pages at
https://sated-language.bollish-eth.chatgpt.site. Update affected features,
targets, examples, setup commands, editor tooling, guarantees, limitations and
benchmarks. Internal changes can leave accurate pages as they are. Website
updates and deployments are authorized as part of development. Preserve the
existing audience and access settings.

Test the exact published commands. For benchmark tables, verify each value
against the commit and CI run named on that page, retain workload, units and
measurement boundaries, and report ties, losses and regressions as well as wins.
Build and check the site, deploy it and verify the affected page and evidence
links. Record the live URL, source revision and deployment outcome in HANDOFF.md.
When site access is unavailable, finish the repository work and record the
affected page, required edit and evidence link for the account with access.
