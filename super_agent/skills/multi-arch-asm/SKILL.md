---
name: multi-arch-asm
description: Explain and review educational or defensive assembly across common CPU architectures.
triggers:
  - assembly
  - asm
  - xtensa
  - cortex-m assembly
  - aarch64
  - arm32
  - x86 assembly
  - x64 assembly
  - riscv assembly
  - calling convention
tools:
  - dosya_oku
  - komut_calistir
success_criteria:
  - The selected architecture and execution mode are stated; uncertainty is explicit.
  - Register use, addressing, control flow, and relevant flag effects are explained accurately.
  - ABI and calling-convention details are scoped to the named target and toolchain.
  - Risky system-call or self-modifying-code patterns are identified without providing payloads.
anti_patterns:
  - Do not invent generic instructions without confirming architecture and mode.
  - Do not produce malware, exploit payloads, stealth, persistence, or propagation code.
  - Do not claim code assembles or runs without validating it with the matching toolchain.
cleanup_rules:
  - Keep temporary assembly and object files inside the active task root.
  - Remove temporary source, object, and disassembly files after reporting.
examples:
  - Input: Explain an Xtensa call prologue. Expected: state ISA/mode/ABI, explain registers and window behavior, and avoid payloads.
instructions: |
  First determine ISA, width/mode, ABI, assembler syntax, and target when relevant.
  Explain supplied assembly line by line, including registers, addressing modes,
  control flow, and flags where the ISA defines them. For benign educational or
  embedded requests, translate a small high-level operation into matching
  assembly; prefer arithmetic, data movement, and bounded loops over privileged
  operations. Cover Xtensa windowed registers and target-specific call/return
  behavior, Cortex-M/ARM Thumb mode, AArch64, System V AMD64, and the RISC-V
  integer calling convention only when relevant. Treat syscall details as
  architecture-specific context, not as instructions for harmful behavior.
  Warn on privileged or dangerous operations and self-modifying code. Refuse
  malware authoring, exploitation, evasion, persistence, and propagation; offer
  safe explanation, defensive review, or hardening instead. Validate snippets
  with an available assembler only when useful, and clean task-root intermediates.
  Workflow: 1) confirm scope and assumptions; 2) use only the selected tools; 3) verify every measurable success criterion; 4) publish only the requested result and remove task-owned temporary files.
---
