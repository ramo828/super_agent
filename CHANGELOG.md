# Changelog

## Unreleased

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
## 2.21.0

- Yeni algoritma atölyesi: triyaj, formalizasyon, farklı aday üretimi, hakem, oracle/fuzz,
  karmaşıklık telemetrisi, tasarım defteri ve `/algo` komutu.
- Held-out/development evaluation runner and 160-test area catalog scaffolding.
- Benchmark plan and heuristic sections now include structural/oracle checks instead of
  three trivial questions or keyword-only intent checks.
- Added clean source archive export metadata and 2.21.0 package version.
