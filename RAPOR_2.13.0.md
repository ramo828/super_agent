# RAPOR 2.13.0

VERSION = 2.13.0 (config.VERSION)

## K1 üç seviye raporu

| ADIM | YAZILDI | BAĞLANDI | UÇTAN UCA | Not |
|------|---------|----------|-----------|-----|
| 0 Orkestratör | evet | evet (main.super_agent → orkestre_et) | **evet** | test_super_agent_kitap_giris, test_uctan_uca_kitap_run_store_pdf |
| 1 Yönlendirici 4GB + eskalasyon yardımcısı | evet | kısmen (log + kitabi_calistir) | kısmen | 4GB rol tablosu test_yonlendirici_4gb_rol; kapasite sınaması / bulut sağlayıcı **yapılmadı** |
| 2 Araştırma hattı | kısmen | evet (düğüm) | kısmen | alt_soru+not; çoklu arama API/web **yok**; ağsız uyarı manuscript'e yazılır |
| 3 Kitap kalite hattı | kısmen | evet | kısmen | yaz→draft→elestir(kapı)→manuscript→pdf; enjekte 6 hata setinin tamamı / git commit **yok** |
| 4 PDF test kapısı T1–T8 | kısmen | evet (belge_olustur) | kısmen | temel üretim; pdftotext/pdffonts/raster **çalıştırılamadı** (araç yok) |
| 5 Sertifika şablonları | **yapılmadı** | - | - | |
| 6 Yetenek çözümleyici | **yapılmadı** | - | - | |
| 7 Git sürüm | **yapılmadı** | - | - | |
| 8 Süre göstergesi | **yapılmadı** | - | - | |
| 9 İkinci terminal | **yapılmadı** | - | - | |
| 10 Zamanlama+CSV+onay bağlama | kısmen | evet (TOOL_MAP) | kısmen | araç kayıtlı; gerçek crontab yazımı yok |
| 11 test_baglanti + entegrasyon | evet | - | **evet** | 20/20 tests/run_tests |

## Bulgu A düzeltmesi
VRAM filtresi eleme → ceza. 4 GB varsayılanında `kodlayici` → `qwen2.5-coder:7b` (test kanıtlı).

## Bulgu B
İçerik kalitesi eskalasyonu: yalnızca `yukselt_aday()` yardımcısı yazıldı; self-healing dışı otomatik yükseltme döngüsü **bağlanmadı**.

## Çalıştırılan test çıktısı (özet)
```
python3 tests/run_tests.py     → 20/20 test geçti
python3 tests_regression.py    → 26/26 test geçti
python3 tests_smoke.py         → ALL SMOKE TESTS PASSED
```

## Çalıştırılamayan
- Gerçek Ollama ile 20 sayfalık kitap
- Gerçek ağ araştırması / görsel
- pdftotext, pdffonts, pdftoppm ile T3–T7
- Gerçek crontab / ikinci terminal penceresi
- Bulut API sağlayıcı (anahtar yok; kasıtlı)

## Güvenlik
guvenlik.py, surec_*, sudo engeli bozulmadı. Onay sınıfları zamanlama aracında çağrılıyor.
Regex kara liste mutlak güvenlik değildir (önceki raporlarla aynı).

## 2.12 ölü kod durumu
brief/graph/RunStore artık `super_agent()` → `orkestre_et` → `kitabi_calistir` yoluyla canlıdır.
