---
name: git-workflow
description: Prepare safe branch, commit, and pull-request workflows without destructive defaults.
triggers:
  - git branch
  - commit message
  - pull request
  - pr summary
  - git workflow
  - force push
tools:
  - git_durum_ve_diff
  - dosya_oku
  - komut_calistir
success_criteria:
  - Current branch, worktree state, and intended base are checked before proposing changes.
  - Commit or PR summary reflects the actual diff and does not include unrelated files.
  - Destructive actions, history rewrites, and remote pushes require explicit user approval.
  - Force push is never the default and no secrets are included in output.
anti_patterns:
  - Do not reset, clean, amend, force-push, or overwrite user changes without explicit approval.
  - Do not stage or commit unrelated files.
  - Do not claim a push or PR exists without confirming the remote result.
cleanup_rules:
  - Preserve the user's worktree and leave temporary git inspection files removed.
  - Do not create a commit or remote branch unless the user explicitly asked.
examples:
  - Input: Prepare a commit plan. Expected: inspect status/diff, propose a scoped message, keep force-push disabled, and gate destructive steps.
instructions: |
  Inspect status, branch, and diff first. Keep the action plan limited to requested
  files and explain the intended base. Draft concise commit/PR text from verified
  changes. Treat push, force push, branch deletion, reset, clean, and history
  rewrite as approval-gated actions; force push stays disabled by default.
  Workflow: 1) confirm scope and assumptions; 2) use only the selected tools; 3) verify every measurable success criterion; 4) publish only the requested result and remove task-owned temporary files.
---
