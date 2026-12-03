---
name: refactor-safe
description: Refactor existing code while preserving public behavior and user changes.
triggers:
  - refactor
  - restructure code
  - cleanup code
  - refactoring
  - yeniden düzenle
tools:
  - mevcut_dosyalari_listele
  - git_durum_ve_diff
  - dosya_oku
  - kod_ara
  - dosya_yaz
  - komut_calistir
success_criteria:
  - Existing behavior is captured by focused tests or explicit invariants.
  - The diff is minimal and preserves unrequested user changes.
  - Relevant tests pass and the final diff is reviewed.
  - Temporary refactor helpers are removed.
anti_patterns:
  - Do not mix feature work with unrelated formatting or cleanup.
  - Do not rewrite files wholesale when a narrow edit is sufficient.
  - Do not remove tests or suppress failures to make validation pass.
cleanup_rules:
  - Preserve all pre-existing worktree modifications.
  - Remove only temporary files created for this refactor.
examples:
  - Input: Extract duplicate parser logic. Expected: inspect callers/tests, preserve behavior with a minimal diff, run focused tests, and preserve user files.
instructions: |
  Inspect git status and relevant callers/tests before touching files. Identify
  behavioral invariants, edit the smallest surface, and keep public interfaces
  stable unless explicitly requested. Run focused tests and review the resulting
  diff for accidental changes. Never revert unrelated user work.
  Workflow: 1) confirm scope and assumptions; 2) use only the selected tools; 3) verify every measurable success criterion; 4) publish only the requested result and remove task-owned temporary files.
---
