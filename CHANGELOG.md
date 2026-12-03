# Changelog

## 2.24.0

- Add a shared CLI renderer with grouped help, startup shortcuts, typo suggestions, consistent colored panels, numbered/defaulted choices, status/progress, elapsed time, and final result cards; preserve a plain-text non-TTY fallback.
- Show bounded, redacted thinking-status panels for thinking-capable models without forwarding private reasoning or tool arguments to the UI.
- Route approval, model, conflict, and device-change selection through one numbered-choice API; keep security-sensitive choices deny-by-default.
- Enforce complete skill playbooks and selected-skill success criteria; failed or empty criteria prevent task success and remain available as bounded failure notes.
- Add focused CLI/skill/task-contract regressions and keep artifact, dataset, and GitHub cleanup contracts intact.
- Add environment controls `SUPER_AGENT_SHOW_THINKING`, `SUPER_AGENT_THINKING_MAX_CHARS`, `SUPER_AGENT_OLLAMA_THINKING`, and `SUPER_AGENT_CLI_RENK`.

## 2.23.0

- Add resumable public-JSON dataset tools with capacity-aware batches, atomic checkpoints, offset/page resume, schema validation, deduplication, adaptive batch reduction, and final-only CSV/JSONL publication.
- Make dataset success depend on verified record count, target-or-source exhaustion, schema preservation, and removal of the job state; checkpoint progress into the active run.
- Add public GitHub search, repository metadata, bounded shallow clone, branch listing, commit log, ref comparison, file reads, and clone-local literal code search. Clones remain task-root-owned; repository code is never executed.
- Add explicit dataset/GitHub planning and resume metadata, scoped network approval reuse within the selected job/repository, and run-root cleanup for clone workflows.
- Add ten domain SKILL.md playbooks for datasets, GitHub, embedded ESP, TinyML, LVGL, Flutter/Dart, Python automation, education, Git workflow, and defensive IoT review.
- Add JSONL artifact validation and focused regression tests for dataset batching/resume/cleanup and GitHub tool boundaries.

## Unreleased

- Add five static binary-analysis playbooks for multi-architecture assembly, disassembly/debugging, defensive malware triage, binary vulnerability review, and embedded firmware reverse engineering; block malware-authoring requests in deterministic planning.
- Add explicit approval details for write/network/command targets and block tool-result text from creating fallback tool calls.
- Require Pydantic request/response schemas in FastAPI + SQLite/SQLAlchemy CRUD output and verify that ORM classes are not used as request bodies.
- Add Azerbaijan, Germany, and GDPR primary-source fallback packs with a no-unverified-article legal guard.
- Perform a deep source and dynamic tool-registration audit; remove confirmed unused imports/local variables without deleting dynamically registered modules.
- Move Ollama chat to streamed NDJSON responses with a total request budget, bounded exponential backoff/jitter, elapsed progress callbacks, and response cancellation on Ctrl-C/deadline.
- Remove scenario-specific probability and one-off legal routing from executor/planner prompts; keep Turkey distance-sale behavior in the opt-in `domain_packs` module.
- Route document reads, PDF/CSV writes, browser screenshots, reverse-engineering inputs, and recursive directory copies through centralized path protections.
- Hide host runtime sockets from sandboxed commands in addition to isolating host HOME, TMP, and network access.
- Replace the sandbox's read-only host-root bind with a minimal runtime view; run debugger targets inside it; redact common cloud/JWT and high-entropy credentials; require scoped, audited human approval for supported network inspection commands.
- Add pinned runtime dependencies, a hash-verified lock file, source/wheel packaging metadata, and Linux CI checks.
- Add regression coverage for the reported command payloads, sensitive paths, symlink traversal, credential redaction, network scope enforcement, and legacy text encoding/newline preservation.

## 2.22.0

- Enforce artifact success criteria across artifact validation, cleanup, and final-path-only delivery; retry failed generation once with an explicit strategy change.
- Create artifact tasks in run-owned temporary roots, publish only validated outputs, retry cleanup, and mark cleanup failures as task failures.
- Add deterministic planner contracts for final artifacts, success criteria, cleanup, fallbacks, and assumptions; direct arithmetic requests stay on the calculation path.
- Add progressive SKILL.md playbooks for visual assets, coding, web research, data analysis, documents, safe refactoring, and task cleanup; persist bounded skill failure notes.
- Default permissions to `workspace-auto`: safe workspace writes and owned task-root actions proceed without prompts; external/system/network/destructive actions retain a human approval gate.
- Persist bounded task progress and pinned goal/criteria/artifact/blocker context between execution steps; reflect once on artifact-validation failure.
- Validate DOCX/XLSX package structure and include packaged skills in wheel metadata.

## 2.21.0

- Yeni algoritma atölyesi: triyaj, formalizasyon, farklı aday üretimi, hakem, oracle/fuzz,
  karmaşıklık telemetrisi, tasarım defteri ve `/algo` komutu.
- Held-out/development evaluation runner and 160-test area catalog scaffolding.
- Benchmark plan and heuristic sections now include structural/oracle checks instead of
  three trivial questions or keyword-only intent checks.
- Added clean source archive export metadata and 2.21.0 package version.
