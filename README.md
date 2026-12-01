# Super Agent 2.17.0

```bash
python -m super_agent
SUPER_AGENT_WORKSPACE=~/super_agent_projects python -m super_agent
python3 tests/run_tests.py
```

## 2.17
- Heavy local-model escalation is enabled only for installed models that fit the currently available RAM/VRAM; repeated validation errors trigger it before the retry limit.
- Heavy Gemma models use a bounded context (`SUPER_AGENT_ESCALATION_NUM_CTX`, default 6144) and disable long internal thinking by default. `SUPER_AGENT_OLLAMA_THINKING=1` opts in to slower internal thinking; private reasoning is still not printed.
- `/skills` lists built-in skills; `/skills ara <query>` searches; `/skills ekle ad | açıklama | tetikleyiciler | talimat` saves a local declarative skill. Skills never execute Python.
- `/egitim ekle soru || doğrulanmış yanıt || kaynak || ONAYLI` stores a user-verified training example; `/egitim disaaktar` writes `sessions/finetune.jsonl`. This exports data only and does not fine-tune Ollama weights.
- `/hatirlatici ekle YYYY-MM-DDTHH:MM | mesaj` stores a local one-time reminder; `/hatirlatici` lists and `/hatirlatici sil <id>` deletes. Reminders persist, notify while the CLI is running, and overdue reminders appear after restart. Recurring OS jobs remain approval-gated.
- Task progress shows elapsed time, phase/step, and verification status. Private model reasoning is not printed; visible plans and tool results are shown instead.
- Research planning creates English search questions first and keeps local-language queries as fallbacks. It does not automatically download models or tools.
- Image analysis is available through local vision models; image generation uses code-based SVG/library assets when available. No diffusion image-generation model is assumed or downloaded.

## 2.16
- `proje_adi_belirle`: açık ad / konu slug / yığın_özellik; "adi" stopword; çakışmada `_2`
- Faz: kur/api → proje_yaz; kanıt/çalıştır → test_ve_debug; faz→araç kısıtı (`faz_arac.py`)
- `plan_dogrula` + FastAPI yedek plan (venv, main.py, uvicorn, http kanıt)
- `bos_proje` verifier durumu (boş klasör ≠ kod_hatasi)
- WORKSPACE (`SUPER_AGENT_WORKSPACE`, varsayılan PROJECT_ROOT)

Sürüm: `config.VERSION`
