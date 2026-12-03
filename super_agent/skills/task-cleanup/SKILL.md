---
name: task-cleanup
description: Remove only temporary resources owned by the current task.
triggers:
  - cleanup task
  - clean temporary files
  - remove temp files
  - task cleanup
  - geçici dosyaları temizle
tools:
  - mevcut_dosyalari_listele
  - dosya_sil
success_criteria:
  - Only resources created and owned by the current task are considered.
  - Required final artifacts remain present and readable after cleanup.
  - The owned task root and temporary generator files are removed.
  - Cleanup failures are reported and prevent false success.
anti_patterns:
  - Never recursively delete an unverified path or workspace directory.
  - Never remove pre-existing user files or unrelated project data.
  - Never report cleanup success while owned temporary files remain.
cleanup_rules:
  - Confirm task ownership marker and resolved path before cleanup.
  - Retry a failed owned-root cleanup once, then mark the task failed with the error.
examples:
  - Input: Finish an artifact-generation task. Expected: retain validated deliverables, remove owned temporary files, and verify cleanup.
instructions: |
  Prefer the task-root cleanup API, which verifies the ownership marker and path.
  Preserve published artifacts and all pre-existing files. Retry an owned-root
  cleanup once. If cleanup still fails, report the exact failure and ensure the
  overall task is not marked complete.
  Workflow: 1) confirm scope and assumptions; 2) use only the selected tools; 3) verify every measurable success criterion; 4) publish only the requested result and remove task-owned temporary files.
---
