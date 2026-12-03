---
name: lvgl-ui
description: Design and implement memory-aware LVGL interfaces for embedded displays.
triggers:
  - lvgl
  - lvgl 8
  - lvgl 9
  - tft_espi
  - squareline
  - embedded ui
tools:
  - mevcut_dosyalari_listele
  - dosya_oku
  - dosya_yaz
  - komut_calistir
success_criteria:
  - LVGL major version, board, display driver, resolution, and color depth are identified.
  - Widget APIs and event callbacks match the selected LVGL version.
  - Display buffers and image assets are considered against available RAM/flash.
  - Build or API compatibility is checked where the project toolchain is available.
anti_patterns:
  - Do not mix LVGL 8 and 9 APIs or guess display-driver configuration.
  - Do not allocate full-screen buffers without checking memory constraints.
  - Do not add a competing UI framework to an existing project.
cleanup_rules:
  - Keep generated UI assets in the project asset directory and remove temporary previews.
  - Do not overwrite SquareLine or board configuration without inspecting it first.
examples:
  - Input: Add an LVGL 9 status widget. Expected: verify board/driver version and memory constraints, implement, build-check, and clean intermediates.
instructions: |
  Read the existing project and establish LVGL 8/9, display controller/driver,
  board, resolution, color depth, and buffer strategy. Reuse its theme and
  initialization patterns. Implement the smallest cohesive widget/screen change,
  check memory implications, then compile or run the available static checks.
  Workflow: 1) confirm scope and assumptions; 2) use only the selected tools; 3) verify every measurable success criterion; 4) publish only the requested result and remove task-owned temporary files.
---
