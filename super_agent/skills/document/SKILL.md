---
name: document
description: Create requested Markdown, PDF, DOCX, CSV, or other documents.
triggers:
  - document
  - markdown file
  - pdf
  - docx
  - report file
  - belge oluştur
tools:
  - belge_olustur
  - pdf_olustur
  - csv_yaz
  - dosya_yaz
  - komut_calistir
success_criteria:
  - The requested document exists and validates as the requested format.
  - Required headings, content, and metadata are present.
  - Only final deliverable paths are returned.
  - Temporary drafts, scripts, and task root are removed.
anti_patterns:
  - Do not provide prose alone when the user asked to save a file.
  - Do not claim a PDF or DOCX is valid based only on its extension.
  - Do not overwrite unrelated existing documents.
cleanup_rules:
  - Build drafts and helper scripts only inside the task root.
  - Validate the published document before removing the task root.
examples:
  - Input: Convert supplied notes to Markdown. Expected: write and validate the document, deliver its path, and remove temporary generators.
instructions: |
  Determine the exact requested file format and content. Generate the document in
  the run-owned task root, validate its structure/signature, and publish the final
  file. Keep helper code and drafts temporary. Respond with only final path(s) for
  file-only requests; explain validation errors instead of fabricating delivery.
  Workflow: 1) confirm scope and assumptions; 2) use only the selected tools; 3) verify every measurable success criterion; 4) publish only the requested result and remove task-owned temporary files.
---
