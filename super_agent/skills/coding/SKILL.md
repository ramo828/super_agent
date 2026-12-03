---
name: coding
description: Make minimal, verified changes to an existing codebase.
triggers:
  - code
  - coding
  - bug
  - test
  - implement
  - kod yaz
tools:
  - mevcut_dosyalari_listele
  - dosya_oku
  - kod_ara
  - dosya_yaz
  - komut_calistir
  - proje_tani_ve_test_et
success_criteria:
  - The change is limited to the requested behavior and follows local patterns.
  - A focused test or build verifies the changed behavior.
  - Existing user changes and unrelated behavior are preserved.
  - Temporary scripts and environments are removed.
anti_patterns:
  - Do not replace investigation with speculative edits.
  - Do not broaden scope or hide failed tests.
  - Do not create a new project for a direct code question.
cleanup_rules:
  - Keep any temporary test helpers outside tracked source files and remove them after validation.
  - Do not delete user files or pre-existing workspace data.
examples:
  - Input: Fix a parser test. Expected: inspect related files, make a minimal patch, run the focused test, and report it.
instructions: |
  Inspect the relevant implementation and tests before editing. Search for existing
  helpers and call sites. Make a surgical patch, add only focused regression tests,
  and run the narrowest applicable test command. Report actual verification results
  and any remaining blockers; do not claim success when a test fails.
  Workflow: 1) confirm scope and assumptions; 2) use only the selected tools; 3) verify every measurable success criterion; 4) publish only the requested result and remove task-owned temporary files.
---
