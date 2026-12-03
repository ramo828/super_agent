---
name: security-iot-basic
description: Perform a bounded defensive review of IoT firmware and configuration.
triggers:
  - iot security review
  - firmware security
  - hardcoded secret review
  - embedded security
  - security audit esp
tools:
  - kod_ara
  - dosya_oku
  - mevcut_dosyalari_listele
  - git_durum_ve_diff
success_criteria:
  - Each finding cites a file and concrete evidence from the reviewed scope.
  - Findings focus on defensive issues such as embedded credentials, exposed services, and weak authentication.
  - Severity distinguishes confirmed evidence from configuration-dependent risk.
  - Recommendations are mitigations and do not include exploit payloads or weaponization.
anti_patterns:
  - Do not probe third-party devices, networks, or repositories without authorization.
  - Do not produce exploit chains, malware, credential theft, or weaponized proof of concept.
  - Do not label a suspected issue as confirmed without evidence.
cleanup_rules:
  - Keep review read-only and do not modify firmware or device state.
  - Do not copy secrets into reports; redact values and report file/line evidence.
examples:
  - Input: Review an ESP32 config for secrets. Expected: cite static file evidence, redact values, state confidence, and recommend defensive fixes.
instructions: |
  Review only the user-provided or explicitly authorized IoT source/configuration.
  Search for hard-coded secrets, unauthenticated service setup, unsafe defaults,
  and risky debug exposure. Read surrounding code before classifying a result.
  Report file/line evidence, impact, confidence, and a defensive fix; redact
  secret values. Keep the review static and non-invasive.
  Workflow: 1) confirm scope and assumptions; 2) use only the selected tools; 3) verify every measurable success criterion; 4) publish only the requested result and remove task-owned temporary files.
---
