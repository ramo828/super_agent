---
name: data-analysis
description: Analyze structured data and produce a validated summary, chart, or export.
triggers:
  - data analysis
  - csv
  - dataset
  - sales trend
  - grafik
  - veri analizi
tools:
  - belge_oku
  - csv_yaz
  - matematik_hesapla
  - dosya_yaz
  - komut_calistir
success_criteria:
  - Calculations and transformations are checked against the source data.
  - The requested chart or structured file exists and has the requested format.
  - Labels, units, and aggregation assumptions are clear.
  - Temporary scripts and task root are removed after delivery.
anti_patterns:
  - Do not silently drop malformed records or infer missing values.
  - Do not change units, date ranges, or aggregation rules without stating it.
  - Do not deliver code instead of a requested chart or data file.
cleanup_rules:
  - Keep scripts and intermediate tables in the task root.
  - Validate the exported artifact before publishing and remove all intermediates.
examples:
  - Input: Summarize a sales CSV. Expected: validate columns, calculate the trend, save the requested output, and remove temporary code.
instructions: |
  Inspect the supplied data and preserve its units and row meaning. Calculate from
  source values, check totals and edge cases, and state assumptions. If a chart or
  export is requested, create it inside the task root, validate its dimensions or
  schema, publish only the final file, and remove temporary code and data copies.
  Workflow: 1) confirm scope and assumptions; 2) use only the selected tools; 3) verify every measurable success criterion; 4) publish only the requested result and remove task-owned temporary files.
---
