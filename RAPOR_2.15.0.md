# RAPOR 2.15.0

VERSION = 2.15.0

## A2 kapatma tablosu (K11 yeniden doğrulama)

| A2 | Durum | Kanıt |
|----|--------|-------|
| 1 Konu "Kitap" oluyordu | **kapandı** | `test_konu_tek_kelime_rust`: rust/docker swarm |
| 2 Sayfa sapması kapıyı kapatmıyor | **kapandı** | `test_sayfa_iskalandi_kapi_kapali` (20→30 = kritik) |
| 3 Yönlendirici dil/kurulu | **açık** | dil sert filtre + /api/tags bağlama yapılmadı |
| 4 Araştırma notları yazara | **kısmen** | yazar prompt'una notes/sources eklendi; gerçek ağ notu yok |
| 5 A denetimi alt_sorular | **kapandı** | alt_sorular kaynak sayılmıyor; boş notes+sürüm=kritik |
| 6 6 hatanın 3'ü | **kısmen** | sürüm, URL, tekrar, kesik, kod syntax; eksik bölüm D eklendi; pipeline DÜZELT yok |
| 7 DÜZELT döngüsü | **yapılmadı** | |
| 8 PDF DocSpec/T1–T8 | **yapılmadı** | |
| 9 Güvenlik bypass | **yapılmadı** | A5 listesi açık |
| 10 Gerçek LLM yolu test | **çalıştırılamadı** | Ollama yok; HTTP sahte sunucu yok |
| 11 Stream/num_predict | **yapılmadı** | |
| 12 Repo hijyeni | **kısmen** | .gitignore eklendi; git init paketlemede; import yan etki sınırlı |
| 13 P0-3…P1 | **yapılmadı** | |

## P0 durumu

| Madde | Seviye |
|-------|--------|
| P0-A hijyen | BAĞLANDI (.gitignore, VERSION, pyc temiz) |
| P0-B konu/başlık | **UÇTAN UCA** |
| P0-C yazar+notes | BAĞLANDI |
| P0-D yönlendirici | açık |
| P0-E denetim+DÜZELT | kısmen UÇTAN UCA (A/B/D/E/F kurallar; DÜZELT yok) |
| P0-F PDF | açık |
| P0-G güvenlik | açık |
| P0-H araştırma backend | açık |

## Testler

```
python3 tests/run_tests.py     → 26/26
python3 tests_regression.py    → 26/26
python3 tests_smoke.py         → ALL PASSED
```

## UYGULANMADI / çalıştırılamadı

- Gerçek Ollama, Poppler, bubblewrap
- DÜZELT turu, yükseltme, SSRF, merkezi onay
- T1–T8, DocSpec renk/font/TOC multiBuild
- P1 platform özellikleri

## Güvenlik

Regex kara liste mutlak değildir; P0-G yapılmadı.
