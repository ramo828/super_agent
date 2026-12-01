# Super Agent 2.16.0

```bash
python -m super_agent
SUPER_AGENT_WORKSPACE=~/super_agent_projects python -m super_agent
python3 tests/run_tests.py
```

## 2.16
- `proje_adi_belirle`: açık ad / konu slug / yığın_özellik; "adi" stopword; çakışmada `_2`
- Faz: kur/api → proje_yaz; kanıt/çalıştır → test_ve_debug; faz→araç kısıtı (`faz_arac.py`)
- `plan_dogrula` + FastAPI yedek plan (venv, main.py, uvicorn, http kanıt)
- `bos_proje` verifier durumu (boş klasör ≠ kod_hatasi)
- WORKSPACE (`SUPER_AGENT_WORKSPACE`, varsayılan PROJECT_ROOT)

Sürüm: `config.VERSION`
