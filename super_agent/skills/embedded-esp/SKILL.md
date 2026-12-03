---
name: embedded-esp
description: Plan and implement ESP32, ESP32-S3, and ESP32-C6 firmware safely.
triggers:
  - esp32
  - esp32-s3
  - esp32-c6
  - esp-idf
  - platformio
  - arduino
  - partition table
tools:
  - mevcut_dosyalari_listele
  - dosya_oku
  - dosya_yaz
  - komut_calistir
success_criteria:
  - Board, chip target, framework, and toolchain version are explicit or marked as assumptions.
  - Flash size, partition layout, and relevant pin/peripheral constraints are checked.
  - A build or static configuration check is run when the local toolchain is available.
  - Flashing is never started without explicit user authorization and a named device/port.
anti_patterns:
  - Do not guess a board target or flash size when it changes the output.
  - Do not run erase, flash, or serial commands against an unspecified device.
  - Do not claim a build passed without a real build result.
cleanup_rules:
  - Keep generated build artifacts in the project build directory and remove temporary helpers.
  - Preserve existing project configuration and user data.
examples:
  - Input: Build an ESP32-C6 Arduino sensor sketch. Expected: confirm board/toolchain, compile if available, and ask before flashing.
instructions: |
  Identify ESP32 variant (including S3/C6), board, framework (ESP-IDF/Arduino/
  PlatformIO), flash size, partition table, and serial port before proposing
  commands. Use the existing project structure and minimal changes. Run a local
  build or configuration validation if tools exist. Present a flash plan as a
  separate step and require confirmation before any device write or erase.
  Workflow: 1) confirm scope and assumptions; 2) use only the selected tools; 3) verify every measurable success criterion; 4) publish only the requested result and remove task-owned temporary files.
---
