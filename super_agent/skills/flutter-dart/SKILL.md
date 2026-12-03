---
name: flutter-dart
description: Make minimal, validated Flutter and Dart application changes.
triggers:
  - flutter
  - dart
  - flutter screen
  - flutter widget
  - dart package
  - flutter build
tools:
  - mevcut_dosyalari_listele
  - dosya_oku
  - dosya_yaz
  - komut_calistir
success_criteria:
  - Existing Flutter/Dart structure, SDK constraint, and state-management pattern are preserved.
  - Requested UI or behavior is implemented in the appropriate project files.
  - Relevant formatter, analyzer, or focused test is run when the SDK is installed.
  - Temporary generated files are removed and no secret is hard-coded.
anti_patterns:
  - Do not rewrite project scaffolding for a focused feature.
  - Do not add packages without checking existing dependencies and SDK compatibility.
  - Do not claim analyzer or build success without running it.
cleanup_rules:
  - Keep only requested source changes and validated deliverables.
  - Remove temporary code and generated test data after verification.
examples:
  - Input: Add a settings page. Expected: follow existing state conventions, implement the screen, run available checks, and clean temporary files.
instructions: |
  Inspect pubspec.yaml, current routing/state patterns, SDK constraints, and
  relevant widget/tests before editing. Make a minimal diff, run dart format and
  the narrowest applicable analyzer/test, and report any unavailable SDK or
  platform limitation explicitly. Never commit credentials or tokens.
  Workflow: 1) confirm scope and assumptions; 2) use only the selected tools; 3) verify every measurable success criterion; 4) publish only the requested result and remove task-owned temporary files.
---
