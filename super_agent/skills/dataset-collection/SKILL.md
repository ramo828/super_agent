---
name: dataset-collection
description: Collect, validate, resume, and deliver bounded public JSON datasets.
triggers:
  - dataset
  - data set
  - veri seti
  - toplu veri
  - scrape records
  - csv dataset
  - jsonl
tools:
  - dataset_baslat
  - dataset_batch_cek
  - dataset_append
  - dataset_durum
  - dataset_bitir
success_criteria:
  - The requested target is reached or the source is confirmed exhausted.
  - Every output record matches the declared schema.
  - Job id, cursor, and durable progress support resuming interrupted collection.
  - Duplicate keys are removed when a dedupe key is provided.
  - Intermediate chunks and resumable state are removed after finalization.
  - The user receives only the validated final dataset path and concise status.
anti_patterns:
  - Do not fetch an unbounded page or follow a source-provided next URL.
  - Do not place API credentials in URLs or collect personal data in bulk.
  - Do not silently skip malformed records or report the target as reached when it is not.
cleanup_rules:
  - Keep manifests, dedupe indexes, and chunks under the owned dataset job directory.
  - Call dataset_bitir only after the target is reached or the source is exhausted.
examples:
  - Input: target=250, capacity=50. Expected: collect five batches, checkpoint the cursor, resume the same job after interruption, validate the final file, and clean chunks.
instructions: |
  Declare a concrete schema, output format, target, capacity, and stable job_id
  before collection. For public JSON APIs use HTTPS offset/page pagination only.
  Each request size is min(remaining target, model capacity, current batch size).
  Commit each validated batch atomically and retain cursor/progress so the same
  job_id can resume. If an API limit is hit, reduce batch size and retry the same
  cursor; do not skip records. Use a schema field for deduplication when supplied.
  Check progress after each batch, then finalize, validate the target-or-exhausted
  condition, and remove temporary state. Deliver the final file, not scripts or
  partial files.
  Workflow: 1) confirm scope and assumptions; 2) use only the selected tools; 3) verify every measurable success criterion; 4) publish only the requested result and remove task-owned temporary files.
---
