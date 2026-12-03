---
name: edu-content
description: Produce structured, age-appropriate lessons, quizzes, and multilingual course packs.
triggers:
  - course pack
  - lesson plan
  - quiz
  - eğitim içeriği
  - ders içeriği
  - multilingual course
  - çok dilli
tools:
  - dosya_yaz
  - dosya_oku
  - mevcut_dosyalari_listele
success_criteria:
  - Audience, learning objectives, level, language, and requested format are clear.
  - Lesson, examples, exercises, and answer key align with the objectives.
  - Requested AZ/TR/EN/RU language sections are complete and terminology is consistent.
  - Requested document artifact exists and is checked for readable structure.
anti_patterns:
  - Do not fabricate citations, standards, or assessment results.
  - Do not mix languages unintentionally or make unsupported age/ability assumptions.
  - Do not deliver a lesson outline when a complete course pack was requested.
cleanup_rules:
  - Keep only requested lesson files and remove draft/intermediate exports.
  - Retain source material only when the user provided or authorized it.
examples:
  - Input: Create an AZ/TR quiz pack. Expected: keep language consistent, include an answer key, validate the format, and remove intermediates.
instructions: |
  Identify learner level, duration, objectives, language set, and deliverable
  format. Organize content into teachable sections with examples, practice, and
  answer keys where requested. Keep translations semantically aligned, not merely
  literal. Verify the file structure and deliver the requested artifact(s).
  Workflow: 1) confirm scope and assumptions; 2) use only the selected tools; 3) verify every measurable success criterion; 4) publish only the requested result and remove task-owned temporary files.
---
