# Super Agent 2.10.0 — Değişiklik raporu

Tarih: 2026-11-30  
Önceki: 2.9.6

## Kullanıcı senaryosu (kök sorun)

> "python env kur, aktif et, fastapi kur, kodu çalıştır, request ile saat verisi geliyor mu bak"

Agent venv + fastapi kurduktan sonra `uvicorn main:app --reload` adımında `komut_calistir` içinde takılıyor (sonsuz/uzun süreç → timeout 124), HTTP doğrulama adımına geçemiyordu.

### Önce
- `komut_calistir("uvicorn ...")` senkron Popen + communicate(timeout) → 60sn sonra 124, kısmi çıktı
- Model aynı komutu tekrar deniyor → döngü
- `source .venv/bin/activate` sonraki araç çağrısına taşınmıyor; pip/python sistem yoluna düşebiliyordu
- Arka plan süreç kaydı yok; port çakışmasında yardım yok

### Sonra
- Sunucu kalıpları (`uvicorn`, `flask run`, `npm start`, `--reload`, `http.server`, …) algılanır → `surec_baslat kullan` hatası
- `surec_baslat(komut, cwd, hazir_port|hazir_regex)` → süreç_id; port açılınca veya regex log'da görünce hazır
- `http_istek_stdlib` ile endpoint doğrulama; `surec_durdur` ile temizlik
- atexit + adım bitişi süreç temizliği

## 1) Arka plan süreç araçları (`surec.py` + `araclar/surec_araclari.py`)

| Araç | Davranış |
|------|----------|
| surec_baslat | Popen, start_new_session, log dosyası, port/regex bekleme |
| surec_log | son N satır |
| surec_durum | çalışan süreç listesi |
| surec_durdur | killpg SIGTERM → SIGKILL |
| http_istek_stdlib | urllib, yeniden deneme, durum+gövde+süre |

Kanıt: `test_surec_baslat_http_server`, `test_e2e_venv_sunucu_istek_takilmadan` (stdlib `http.server`, gerçek port, gerçek HTTP 200).

## 2) komut_calistir

- `cwd` parametresi; varsayılan aktif proje klasörü
- Sunucu komutu → reddet + `onerilen_arac: surec_baslat`
- `.venv/bin/python|pip|uvicorn` rewrite (activate aynı komut içindeyse bozulmaz)
- Timeout 124: kısmi stdout/stderr + “tekrar deneme / surec_baslat” ipucu
- Executor: aynı imza 124 sonrası atlanır

## 3) Planner

- `except Exception: plan=None` kaldırıldı; hata + ham çıktı ilk 200 karakter stderr’e
- JSON normalizasyon: tek nesne, sayılı anahtarlar, adim/step, string listesi, iç içe plan/steps
- Başarısızsa json_modu=False satır satır bir deneme daha
- `_sezgisel_yedek_plan`: venv → bağımlılık → sunucu → istek → durdur → özet (tek büyük adım değil)

## 4) test_ve_debug / web doğrulama

- `web_proje_dogrula(kok)`: venv yoksa oluştur, requirements kur, surec_baslat, /openapi.json veya kök path’lere istek, surec_durdur
- Kullanıcı “çalıştır / istek at” demediyse derin doğrulama zorunlu değil (mevcut `derin` bayrağı)
- Node/go için genelleme: `_calistirma_notu` + projeden komut çıkarma mantığı (şablon sabit değil)

## 5) Executor

- `ADIM_DUVAR_SN=300`, araç imza + 124 tekrarı engeli
- Başarısız adımda `tum_surecleri_temizle`
- Sistem prompt: venv yolu kuralı, surec_baslat yönlendirmesi; sabit pixel/PyQt yolu kaldırıldı

## 6) Güvenlik (guvenlik.py)

Parçalama: `; && || |` + tek `&`  
Alt komut: `$(...)`, `` `...` ``, `<(...)`, heredoc gövdesi  
xargs / eval / find -exec|-delete / iç içe bash -c

| Girdi | Sonuç |
|-------|--------|
| `echo hi & rm -rf ~` | engel |
| `echo $(rm -rf ~)` | engel |
| `echo x \| xargs rm -rf ~` | engel |
| `sleep 1 & sudo ls` | engel |
| `echo $(pwd)` | serbest |
| `echo hi &` | serbest |
| `rm -rf build` | serbest |

Kanıt: `test_guvenlik_bypass_2_10`

## 7) Temizlik

- `_IKILI_UZANTI` / `_TOOL_ADLARI` çift tanım kaldırıldı
- `dosya_yaz` içindeki sabit `pixel_ctx` (cat/bear/ayi path eşlemesi) kaldırıldı
- Executor/verifier sabit pixel-art kuralları spec kısıtına bırakıldı

## 8) Testler (Ollama gerekmez)

Yeni: `test_surec_baslat_http_server`, `test_komut_calistir_sunucu_reddi_ve_cwd`, `test_planner_json_varyantlari`, `test_guvenlik_bypass_2_10`, `test_e2e_venv_sunucu_istek_takilmadan`

### Gerçekten çalıştırılan
- Regresyon testleri (sahte LLM + stdlib http.server)
- Güvenlik birim testleri
- Süreç başlat/durdur/port

### Çalıştırılamayan / varsayım yapılmayan
- Gerçek Ollama qwen2.5:7b uçtan uca FastAPI akışı (bu ortamda model yok)
- Gerçek FastAPI + openapi keşfi canlı LLM ile (birim olarak openapi path keşfi kodda var)
- 4GB VRAM fiziksel ölçüm (yapılandırma korunuyor: varsayılan 7B modeller)

## Sürüm tutarlılığı

- `config.VERSION = "2.10.0"`
- README, RAPOR, zip adı: `super_agent_v2_2.10.0.zip`
