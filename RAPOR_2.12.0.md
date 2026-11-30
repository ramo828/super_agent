# RAPOR 2.12.0

Sürüm: config.VERSION = 2.12.0

## P0 hazırlık
| Madde | Durum |
|-------|--------|
| tests_smoke + tests_regression zip'te | yapıldı (yeniden eklendi) |
| VERSION tek kaynak | yapıldı |
| pdf_arac sessiz except → log | yapıldı |

## ADIM durumu

| ADIM | Durum | Not |
|------|--------|-----|
| 1 RunStore + resume | **yapıldı** | runs/<id>/, atomik yazım, --resume / /devam |
| 2 Brief LLM-önce | **yapıldı** | brief.py + sezgisel yedek; pahalı-faz silme kaldırılmadı anlayici'den tamamen (kısmi: brief bağımsız katman) |
| 3 DAG graph | **yapıldı** | graph.py şablonlar, döngü reddi, bağımsız devam |
| 4 Model yönlendirici | **yapıldı** | yonlendirici.py + modeller.json; /model-test ölçümü yapılmadı |
| 5 Araştırma hattı | **kısmen** | alt_soru sezgisel EN, not şeması, tazelik; web arka uç çoklu API / birincil domain DB yok |
| 6 Uzun belge hattı | **kısmen** | kelime bütçesi DocSpec'te; bölüm döngüsü/iskelet onayı/cargo check entegre edilmedi |
| 7 PDF motoru | **kısmen** | md_pdf belge_olustur: MD→PDF, inline kalın/kod, kapak, sayfa no; multiBuild TOC sınırlı; eski pdf_olustur korundu |
| 8 Görsel hattı | **yapılmadı** | yalnızca iskelet yok; Wikimedia/Openverse entegrasyonu yok |
| 9 URL→CSV | **yapıldı** (çekirdek) | csv_arac + kanıt reddi; web_getir bağlantılı düğüm şablonda |
| 10 Zamanlama | **yapıldı** (plan) | cron/launchd/schtasks üretimi; gerçek yazma onay kapısında kasıtlı yok |
| 11 Onay seviyeleri | **yapıldı** | onay.py eylem sınıfları |
| 12 Kalite kapıları | **kısmen** | graph kabul_kriteri alanı var; otomatik PDF/CSV kapı fonksiyonları minimal |
| 13 Testler | **yapıldı** | tests/test_2_12.py 12/12 + regression 26/26 + smoke |

## Çalıştırılan testler
```
python3 tests/run_tests.py     → 12/12 geçti
python3 tests_regression.py    → 26/26 geçti
python3 tests_smoke.py         → ALL SMOKE TESTS PASSED
```

## Çalıştırılamayan
- Gerçek Ollama qwen2.5 ile brief/graph uçtan uca
- Gerçek internet ile araştırma / görsel indirme
- reportlab kurulu değilse PDF gömülü font/TOC doğrulaması sınırlı (fallback txt)
- Gerçek crontab/launchd yazımı (bilinçli; onay kapısı)
- 30 bölümlü kitap kes-devam senaryosu (birim testte 3 düğümlü resume var)
- /model-test canlı ölçüm

## Güvenlik notu
Kabuk kara listesi `python3 -c` / `perl -e` ile mutlak güvenlik sağlamaz (2.11 raporu geçerli).
sudo engeli korunur. Zamanlama sistem kaydı onay olmadan yazılmaz.

## Geriye uyumluluk
Mevcut araç adları, surec_*, guvenlik, self-healing, CLI komutları korundu.
Eski faz zinciri `sablon_kod_projesi` olarak graph şablonunda.
