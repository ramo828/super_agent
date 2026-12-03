---
name: visual-assets
description: Produce and validate requested PNG, SVG, icon, or other visual deliverables.
triggers:
  - png
  - pixel art
  - image generation
  - visual asset
  - icon
tools:
  - dosya_yaz
  - komut_calistir
  - resim_analiz_et
success_criteria:
  - The requested image file exists and passes format validation.
  - Requested raster dimensions exactly match the validated output.
  - Only validated final artifact paths are delivered.
  - Temporary generator files and task root are removed.
anti_patterns:
  - Do not deliver a generator script instead of the requested image.
  - Do not claim a library or rendering capability is installed without checking.
  - Do not install packages or use network assets without authorization.
cleanup_rules:
  - Keep all generator code and intermediate images inside the run-owned task root.
  - Publish the validated image, then remove the complete task root.
examples:
  - Input: Create a 64x64 smiley PNG. Expected: render and validate PNG dimensions, deliver only the image, and remove generator code/venv/task root.
instructions: |
  Interpret the request as an image deliverable, not a request for source code.
  Produce the file in the task root using an available local renderer or a small
  temporary generator. Validate the signature, format, and exact dimensions.
  If validation fails, change the generation method once and validate again.
  Deliver only the final artifact path; never leave generator code in the workspace.
  Workflow: 1) confirm scope and assumptions; 2) use only the selected tools; 3) verify every measurable success criterion; 4) publish only the requested result and remove task-owned temporary files.
---
