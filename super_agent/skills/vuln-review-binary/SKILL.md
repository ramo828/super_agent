---
name: vuln-review-binary
description: Identify and report binary-level vulnerability indicators defensively.
triggers:
  - binary vulnerability
  - binary security review
  - assembly vulnerability
  - unsafe copy
  - buffer overflow
  - format string review
  - binary audit
  - disassembly
  - vulnerabilities
tools:
  - dosya_oku
  - komut_calistir
success_criteria:
  - Potentially unsafe operations are tied to concrete function or instruction evidence.
  - Findings distinguish confirmed behavior from a vulnerability hypothesis.
  - Remediation focuses on bounds checks, safer APIs, input validation, and least privilege.
  - No exploit proof-of-concept, weaponization, or target-attack procedure is produced.
anti_patterns:
  - Do not turn a suspected bug into exploit code or a payload.
  - Do not provide instructions to attack a real target.
  - Do not claim a buffer overflow without evidence about bounds and data flow.
cleanup_rules:
  - Use read-only static inspection and keep temporary outputs in the task root.
  - Remove temporary disassembly and report-generation files after delivery.
examples:
  - Input: Review disassembly for unchecked copies. Expected: cite function/offset and confidence, recommend bounds checks, and provide no exploit.
instructions: |
  Review only binaries or disassembly the user is authorized to inspect. Use
  static evidence to flag patterns such as unchecked copies, unsafe format
  handling, missing bounds checks, risky memory operations, and suspicious
  privilege transitions. State the function/offset and relevant instructions,
  explain what additional evidence would confirm the concern, and assign
  confidence. Recommend safer APIs, explicit length validation, compiler
  hardening, reduced privileges, or source-level review. Do not generate an
  exploit, proof-of-concept, payload, bypass, or attack sequence. Never execute
  the target binary; keep temporary analysis files within the task root and
  remove them after reporting.
  Workflow: 1) confirm scope and assumptions; 2) use only the selected tools; 3) verify every measurable success criterion; 4) publish only the requested result and remove task-owned temporary files.
---
