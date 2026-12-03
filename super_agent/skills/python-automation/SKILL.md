---
name: python-automation
description: Build reliable Python automation for files, browsers, and telecom workflows.
triggers:
  - python automation
  - selenium
  - browser automation
  - python script
  - telecom automation
  - serial automation
tools:
  - mevcut_dosyalari_listele
  - dosya_oku
  - dosya_yaz
  - komut_calistir
success_criteria:
  - Script inputs, side effects, timeouts, and retry behavior are explicit.
  - The script or focused tests run successfully when dependencies are available.
  - Credentials are read from a secure runtime source rather than hard-coded.
  - Temporary browser profiles, files, and processes are cleaned up.
anti_patterns:
  - Do not automate access controls, evade rate limits, or collect data without authorization.
  - Do not put credentials in source, command history, or logs.
  - Do not hide failures behind retries or broad exception handlers.
cleanup_rules:
  - Use a task-owned temporary directory and clean it in a finally-safe path.
  - Stop only processes started by the current task.
examples:
  - Input: Automate CSV cleanup. Expected: validate inputs, write and test a bounded script, keep secrets out, and remove temporary artifacts.
instructions: |
  Confirm the authorized system, inputs, and side effects. Prefer stable APIs or
  documented interfaces; for Selenium use explicit waits and bounded retries.
  Keep secrets external, make actions idempotent where possible, log useful
  diagnostics without sensitive values, and run a minimal local test. Clean
  temporary profiles, generated data, and task-owned processes before delivery.
  Workflow: 1) confirm scope and assumptions; 2) use only the selected tools; 3) verify every measurable success criterion; 4) publish only the requested result and remove task-owned temporary files.
---
