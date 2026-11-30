# RAPOR 2.14.0

VERSION = 2.14.0

## K1 seviye tablosu

| Madde | YAZILDI | BAĞLANDI | UÇTAN UCA | Kanıt |
|-------|---------|----------|-----------|-------|
| P0-0a LLM yok → BLOKE | evet | evet | **evet** | test_llm_yok_bloke_pdf_yok |
| P0-0a FakeLLM işaret + teslim yasağı | evet | evet | **evet** | test_fake_llm_isaretli_teslim_edilemez |
| P0-0b brief tek çağrı | evet | main→orkestre_et(brief=) | kısmen | kod incelemesi; 3× çağrı kaldırıldı |
| P0-0c resume brief ezilmez | evet | kitabi_calistir resume | **evet** | test_resume_brief_ezilmez (bayt-bayt) |
| P0-0c /devam çalıştırır | evet | main /devam → kitabi_calistir | bağlandı | test_baglanti main içeriği |
| P0-0d doğal sıra | evet | iskelet sırası PDF birleştirmede | bağlandı | orkestrator sira |
| P0-0e kapak başlığı | evet | _baslik_uret | **evet** | test_baslik_ham_istek_degil |
| P0-0f sayfa hedefi | kısmen | pypdf sayfa okuma + major bulgu | kısmen | reportlab/pypdf yoksa UYGULANMADI |
| P0-0g yönlendirici→llm | evet | _llm_fn_uret | bağlandı | LLMYok yoksa model secilir; gerçek Ollama **çalıştırılamadı** |
| P0-1 denetim F+E+A kısmi | evet | elestir düğümü | **evet** (F/E) | test_tekrar_kapisi_kapanir |
| P0-1 DÜZELT döngüsü | **yapılmadı** | - | - | |
| P0-1 A–G tam | kısmen | A/E/F | kısmen | B kod sandbox, C tutarlılık, G telif yok |
| P0-2 DocSpec+T1–T8 | **yapılmadı** | - | - | reportlab alanları hâlâ sınırlı |
| P0-3 yükseltme bağlı | **yapılmadı** | yukselt_aday ölü | - | |
| P0-4 araştırma backend | **yapılmadı** | - | - | about:blank not kaldırıldı |
| P0-5 onay+sandbox+bypass | **yapılmadı** | - | - | A5 bypass listesi açık |
| P1 maddeler | **yapılmadı** | - | - | |

## Çalıştırılan testler

```
python3 tests/run_tests.py     → 22/22 test geçti
python3 tests_regression.py    → 26/26 test geçti
python3 tests_smoke.py         → ALL SMOKE TESTS PASSED
```

## A1 bulgularına yanıt

1. Üretimde şablon başarı **kapatıldı** (K6): llm_fn=None → BLOKE, PDF yok.
2. test artık sahte başarıyı UÇTAN UCA saymıyor; FakeLLM teslim edilemez.
3. Sayfa sayısı: pypdf varsa ölçülür; tam kapı yeniden yazım yok.
4. Resume brief ezmiyor (test bayt-bayt).
5. /devam kitabi_calistir(resume=True).
6. Yönlendirici _llm_fn_uret içinde; gerçek Ollama bu ortamda yok.
7. YUKSELTME_* hâlâ kullanılmıyor (P0-3 yapılmadı).
8. brief main’de bir kez + orkestratöre geçirilir.
9. 4GB test kurulu kümesini elle veriyor (katalog türevi değil).

## UYGULANMADI / çalıştırılamadı

- Gerçek Ollama ile yazar çağrısı
- Poppler T3/T4/T7
- DÜZELT turu, tam A–G, yükseltme, SSRF, kara liste bypass kapatma
- Gerçek crontab, sertifika, yetenek, gitlog, süre, 2. terminal
- Repo .gitignore temizliği (kısmen bu zip’te __pycache__ çıkarılır)

## Güvenlik notu

Regex kara liste mutlak değildir (A5 listesi hâlâ geçerli). P0-5 yapılmadığı için onay hâlâ zamanlama odaklı.
