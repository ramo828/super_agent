# Super Agent 2.24.0 Report

## Scope

- Added the shared terminal UI for startup, grouped help, safe numbered choices, command suggestions, progress/status, thinking-status panels, and final results.
- Connected thinking-capable model calls to a bounded, redacted UI status. Private reasoning text and tool arguments are not forwarded for display.
- Routed approval and model/skill/device selections through the shared menu while preserving safe defaults.
- Strengthened SKILL.md validation and runtime success-criteria enforcement. A selected skill with failed or empty criteria prevents task success and records a bounded failure note.
- Updated release metadata and user-facing documentation to version 2.24.0.

## Verification

- `pytest -q`: 369 passed.
- `python -m ruff check super_agent tests`: passed.
- `git diff --check`: passed.
- Built `super_agent-2.24.0-py3-none-any.whl`; verified metadata version `2.24.0` and all 22 packaged SKILL.md files.

## Manual smoke checklist

- In a TTY, run the CLI and check the banner, shortcut strip, grouped `/help`, and numbered menu default.
- Set `SUPER_AGENT_SHOW_THINKING=1` with a thinking-capable model; confirm only the safe progress panel appears, never private reasoning or secrets.
- Run a dataset/GitHub task and check status progress and task-root cleanup.
- Request a 64x64 PNG artifact and confirm only the validated artifact path is delivered after temporary generation files are removed.
- Repeat a menu/help interaction with stdin redirected to confirm the plain-text fallback uses safe defaults.
