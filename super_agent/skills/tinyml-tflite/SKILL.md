---
name: tinyml-tflite
description: Prepare and validate TensorFlow Lite Micro inference for constrained devices.
triggers:
  - tinyml
  - tensorflow lite micro
  - tflite micro
  - quantization
  - quantize model
  - esp inference
tools:
  - mevcut_dosyalari_listele
  - dosya_oku
  - dosya_yaz
  - komut_calistir
success_criteria:
  - Model format, input/output tensor shapes, and target MCU constraints are stated.
  - Quantization type and representative-data assumptions are documented.
  - Model byte size, tensor arena estimate, and operator requirements are checked when available.
  - Inference sample or deployment steps match the selected TFLite Micro runtime.
anti_patterns:
  - Do not claim quantization accuracy or memory fit without a measurement or source evidence.
  - Do not silently replace the user model or upload it to an external service.
  - Do not omit unsupported operators or tensor-arena limits.
cleanup_rules:
  - Keep temporary conversion outputs under the task root and delete them after delivery.
  - Preserve source models unless the user explicitly requests their removal.
examples:
  - Input: Quantize a TFLite Micro model for ESP32. Expected: confirm target/arena constraints, validate size and inference, and remove temporary conversion files.
instructions: |
  Confirm model format, input/output tensor metadata, MCU, RAM/flash budget, and
  runtime version. Prefer local model inspection and conversion. Measure the
  resulting model size and estimate tensor arena/operators; distinguish measured
  numbers from estimates. Provide a small inference example or a reproducible
  deployment plan and verify the chosen runtime supports every operator.
  Workflow: 1) confirm scope and assumptions; 2) use only the selected tools; 3) verify every measurable success criterion; 4) publish only the requested result and remove task-owned temporary files.
---
