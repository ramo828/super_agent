# Super Agent 2.9.6

Yerel Ollama modelleriyle çalışan, planlayan → uygulayan → doğrulayan → onaran CLI kodlama ajanı.

```bash
python -m super_agent          # başlat
python3 tests_smoke.py         # eski smoke testleri
python3 tests_regression.py    # 2.9.0 regresyon + uçtan uca (sahte LLM, Ollama gerekmez)
```

## 2.9.6
- Pixel art: **PyQt/PySide yazımı reddedilir**; Pillow zorunlu
- `pip install` / `python` → otomatik **proje `.venv`**
- Verifier: Pillow kodu varken PNG yoksa **başarısız** (erken "geçti" yok)

## 2.9.5
- **Pixel art yığın kilidi:** `256x256 kedi pixelart` → daima `python` (LLM `c++/qt` uydurması elenir)
- Planner: pixel art için ASLA C++/Qt/QML planı

## 2.9.4
- **İkili koruma:** `.png/.jpg/...` dosyaya `dosya_yaz`/`metin_degistir` metin yazamaz
- **Literal tool adı yasağı:** `klasor_olustur`, `dosya_yaz` klasör/dosya adı olamaz
- **py_compile kapısı:** her `.py` yazımından sonra; fail → basarili=false
- **Pekiştirmeli skor:** `learner.odul_ceza` (+/-); araç sonuçlarından otomatik

## 2.9.3
- **Donanım-farkında model seçimi** (`model_secici.py`): 4 GB VRAM varsayılan; 7B plan/exec
- Ağır model (12B/gemma) yalnızca `SUPER_AGENT_ESKALASYON=1` ve 2+ başarısız denemede
- İş bitince hafif modele dönüş (self-healing `finally`)
- Pixel art plan kuralı: Pillow + PNG boyut assert

## 2.9.2
- Proje adı: açık ad yoksa konudan slug (`pixel_art_64`); **`proje_yaz` faz adı klasör olamaz**
- Executor faz adını `guvenli_proje_adi` ile değiştirir; tools yasak listesinde faz adları
- Stub yasak: pixel art / çizim isteklerinde yalnızca print/emoji kabul edilmez (prompt)

## 2.9.1
- Final rapor: hata varken `Tamamlanamadı — kalan engel` (yanlış `Bitti` kaldırıldı)
- `ortam.cmake_ortam_cakismasi`: Anaconda PATH ↔ sistem Qt CMAKE çakışma uyarısı
- Verifier sonuçlarına `ortam_ozet` + çakışma uyarıları eklendi

## 2.9.0 (büyük kararlılık sürümü) — ayrıntı: RAPOR_2.9.0.md
**Döngü kök nedenleri giderildi**
- Doğrulayıcıda çıkış kodu 0 → 1 dönüşüyordu: hiçbir doğrulama geçemiyor, 12 tur boşa dönüyordu.
- Ortam eksikliği (kurulu olmayan Qt/cmake/paket) artık kod hatasından ayrılır; döngü yerine kurulum komutu raporlanır.
- Hata düzeltme artık gerçek hata + dosya içeriğiyle çalışan `onarim.py` motorundan geçer (eskiden hata metni modele ulaşmıyordu).
- Araç çağrısı ayrıştırıcı parantez dengeli (kod içindeki `}}` yüzünden çağrılar kayboluyordu).
- `_proje_adi("... adinda ...")` "nda" döndürüyordu; düzeltildi.

**Dinamik anlama**: `anlayici.py` isteği LLM (JSON modu) ile çözer, çıktıyı doğrular, LLM yoksa sezgisele düşer.
Sabit C++/Qt/Rust şablonları kalktı; plan ortam (kurulu Qt5/Qt6), kısıtlar ve gerçek dosyalarla kurulur.
Aktif proje diskte tutulur (`/proje <ad>` ile değiştirilir).

**Güvenlik**: sudo/su/paket kurulumu/pkill engelli; her kabuk parçası ayrı denetlenir; stdin kapalı, zaman aşımında süreç grubu öldürülür;
agent kendi `super_agent/` ve `sessions/` dizinine yazamaz (`SUPER_AGENT_ALLOW_SELF_EDIT=1` ile açılır).

**Bellek kirlenmesi**: görev cümleleri ("buton olsun") kalıcı tercih sayılmıyor; doğrulanmamış planlar "işe yarayan yöntem" olarak saklanmıyor.
Eski kirli kayıtları temizlemek için bir kez: `/temizle yontem ders` (isteğe bağlı: `bilgi`).

Yeni komutlar: `/proje [ad]`, `/temizle <tür...>`.
Yeni ortam değişkenleri: `SUPER_AGENT_MAX_FIX_LOOPS` (6), `SUPER_AGENT_AYNI_HATA_LIMITI` (3), `SUPER_AGENT_NUM_CTX` (8192),
`SUPER_AGENT_NUM_PREDICT` (4096), `SUPER_AGENT_DINAMIK_ANLAMA` (1), `SUPER_AGENT_ALLOW_SUDO` (0), `SUPER_AGENT_DEBUG`.

## Önceki sürümler
- 2.8.4: araca özel alias tablosu; adım başarı kriteri; registry şema/coercion; `cikti[-N:]` düzeltmesi
- 2.8.3: executor for-döngüsü onarımı, proje adı, klasör doğrulama
# super_agent
