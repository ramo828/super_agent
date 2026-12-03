---
name: disasm-debug
description: Statically disassemble and explain user-provided machine code or firmware.
triggers:
  - disassembly
  - disassemble
  - disasm
  - hex dump
  - bytecode analysis
  - machine code
  - gdb
  - lldb
  - elf analysis
  - binary debugging
tools:
  - dosya_oku
  - komut_calistir
success_criteria:
  - Architecture, endianness, input format, and entry or offset assumptions are stated.
  - Requested disassembly is bounded and distinguishes decoded facts from assumptions.
  - The behavior summary is supported by control-flow and instruction evidence.
  - Unknown or incomplete bytes are labeled uncertain rather than guessed.
anti_patterns:
  - Do not execute an untrusted binary or firmware image to analyze it.
  - Do not provide exploit steps, payloads, malware authoring, evasion, or persistence.
  - Do not infer function boundaries or behavior as certain without evidence.
cleanup_rules:
  - Keep temporary dumps and disassembler output inside the active task root.
  - Delete temporary copies and intermediate output after the analysis.
examples:
  - Input: Disassemble a 20-byte x64 dump. Expected: state mode and offset assumptions, show bounded instructions, summarize behavior, and mark uncertain bytes.
instructions: |
  Identify whether the input is ELF, PE, firmware, bytecode, or raw bytes. Ask
  for or explicitly state ISA, bitness, endianness, base address, and entry/offset
  when the bytes alone cannot identify them. Prefer static tools such as
  objdump, readelf, llvm-objdump, or an installed Capstone CLI; check availability
  before use. Bound output to the requested instruction range (normally 10-20
  lines), annotate registers and control flow, and summarize likely behavior.
  Use function prologues, epilogues, relocations, and jump tables as evidence,
  not proof. For debugger questions, explain safe breakpoint/register/memory
  inspection on user-owned benign programs; never run unknown samples. Mark
  speculation and confidence explicitly. Refuse requests to create or weaponize
  malware and redirect to static analysis, detection, or remediation. Clean
  task-root dumps and generated outputs when finished.
  Workflow: 1) confirm scope and assumptions; 2) use only the selected tools; 3) verify every measurable success criterion; 4) publish only the requested result and remove task-owned temporary files.
---
