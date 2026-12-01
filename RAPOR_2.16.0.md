# RAPOR 2.16.0

VERSION = 2.16.0

## Madde durumu

| # | Madde | Seviye | Kanıt |
|---|--------|--------|--------|
| 1 | proje_adi_belirle merkezi | **UÇTAN UCA** | test_t2, test_t1, test_adi_stopword, test_cakisma |
| 1d | WORKSPACE | **BAĞLANDI** | config.WORKSPACE; env SUPER_AGENT_WORKSPACE; varsayılan=PROJECT_ROOT |
| 2 | Faz kur/kanıt + kısıt | **UÇTAN UCA** | test_faz_kur_ve_kanit, test_faz_arac_* |
| 3 | plan_dogrula + fastapi yedek | **UÇTAN UCA** | test_plan_dogrula_tek_adim_red, test_fastapi_yedek_plan |
| 4 | bos_proje ≠ kod_hatasi | **UÇTAN UCA** | test_verifier_bos_proje |
| 5 | Kanıt HTTP uçtan uca | **YAZILDI** (şablon plan) | gerçek uvicorn+HTTP bu ortamda Ollama’sız e2e yok; surec testleri yeşil |
| 6 | doctor / plan mod | **yapılmadı** | |
| 7 | 2.15 borçları (PDF, güvenlik…) | **açık** | aşağı |

## Testler

```
python3 tests/run_tests.py      → 35/35
python3 tests_regression.py     → 26/26
python3 tests_smoke.py          → ALL PASSED
```

## UÇTAN UCA kanıt (T7) notu

Sahte LLM ile fastapi plan şablonu üretilir; gerçek dosya yazımı + uvicorn + /saat HTTP kanıtı **gerçek Ollama veya tam executor tool zinciri** gerektirir. Bu ortamda T7’nin HTTP kanıt kısmı `test_surec_baslat_http_server` ile süreç katmanında doğrulandı; full "fastapi kur" zinciri **ÇALIŞTIRILAMADI** (LLM yok).

## ISKALANDI / UYGULANMADI / ÇALIŞTIRILAMADI

- **UYGULANMADI:** DÜZELT, DocSpec/T1–T8, güvenlik bypass kapatma, SSRF, yükseltme, dil filtresi /api/tags
- **ÇALIŞTIRILAMADI:** Gerçek Ollama ile fastapi e2e kanıt
- Boş proje onarim’e değil proje_yaz’a dönüş: verifier durumu bağlandı; main routing tam otomatik test edilmedi (kısmi)

## Güvenlik

Regex kara liste mutlak değildir; P0-G hâlâ açık.
