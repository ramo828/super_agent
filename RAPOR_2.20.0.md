# Super Agent 2.20.0 - Olgunlaştırma Raporu

## Versiyon Notu

Çalışma ağacındaki proje sürümü 2.20.0'dır. Bu sürüm belirtilen 2.18.0 sürümüne eskiye çevrilmemiştir; mevcut sürümde denetim sonrası düzeltmeler uygulanmıştır.

## Çalıştırılan Kanıtlar

| Komut | Sonuç | Kanıt |
|---|---:|---|
| `python3 -m pytest -q` | 305 geçti | Tam pytest suite |
| `python3 -m pytest tests/security tests/bugs -q` | 77 geçti | Güvenlik ve bug regresyonları |
| `python3 tests/run_tests.py` | 125/125 geçti | Proje test koşucusu |
| `python3 tests_regression.py` | 26/26 geçti | Ek regresyon koşucusu |
| `python3 -m ruff check super_agent tests` | geçti | Tanımsız ad ve lint kontrolü |
| `git diff --check` | geçti | Whitespace kontrolü |
| Gerçek yerel Ollama E2E `23 * 7` | geçti | Akışlı yanıt `161`, hesaplama araç sonucu `161`, 13.964 sn |

Gerçek Ollama çağrısı tek bir örnek E2E kanıtıdır; bağımsız held-out doğruluk dağılımı değildir.

## Tamamlanan Ana Düzeltmeler

- Ollama istemcisi artık NDJSON akışını okuyup birleştirir, toplam süre bütçesi uygular, backoff+jitter kullanır ve gecikmede yanıtı kapatır.
- Ctrl-C ve deadline durumlarında HTTP yanıtı kapatılır.
- İlerleme geri çağrısı tarafından yalnızca geçen süre/aşama sinyali sağlanır; özel düşünce zinciri kullanıcıya yazdırılmaz.
- Türkiye mesafeli satış davranışı `domain_packs.py` modülüne taşındı.
- Genel GDPR/withdrawal istekleri Türkiye 6502 paketiyle eşleşmez hale getirildi.
- Hesaplama/planlama/executor istemlerinden tekil olasılık senaryosu kaldırıldı.
- B15 için kırmızı/yeşil testleri çalıştırıldı ve 49 capacity test, ardından tam suite geçti.

## Derin Sistem Taraması

### Çalıştırılan Son Kontroller

| Kontrol | Sonuç |
|---|---|
| Tam pytest suite | 305/305 geçti |
| Güvenlik + bug suite | 77/77 geçti |
| `tests/run_tests.py` | 125/125 geçti |
| `tests_regression.py` | 26/26 geçti |
| `python3 -m compileall -q super_agent tests tests_regression.py` | geçti |
| `python3 -m ruff check super_agent tests` | geçti |
| `ruff F401/F841` ikinci taraması | geçti |
| `git diff --check` | geçti |
| Paket wheel derleme | `super_agent-2.20.0-py3-none-any.whl` oluştu |

### Dinamik Araç Bütünlüğü

- Dinamik kayıtlı araç sayısı: 66.
- Modül yükleme hatası: 0.
- Sabit çekirdek `TOOL_MAP` araçları: 72.
- Dinamik registry'de olmayan yalnızca 6 çekirdek dosya/süreç/komut işlevi: `dosya_ara`, `dosya_oku`, `dosya_yaz`, `klasor_olustur`, `komut_calistir`, `mevcut_dosyalari_listele`.
- Bu fark beklenen mimari ayrımıdır; işlevler çekirdek modülünden sağlanır ve testlerde kullanılır.

### Temizlik

Ruff F401/F841 taramasında bulunan gerçek unused import ve local variable atamaları kaldırıldı. Temizlik kapsamı:

- package re-export'ları açık `as` alias ile korundu;
- kullanılmayan `json`, `Any`, `Path`, `tempfile`, `os`, reportlab ve test importları kaldırıldı;
- `h`, `t`, `meta_konu`, `ARAC_DUVAR_SN` ve sonuç kullanılmayan `r` atamalarından temizlendi;
- screenshot/audio komutları yine çalıştırılıyor, yalnızca dönüş değeri kullanılmayan değişken olarak tutulmuyor.

AST tabanlı işlev/bağımlılık taramasında gerçek ölü modül kanıtı bulunmadı. Dinamik olarak kayıtlanan araç modülleri yükleme testiyle doğrulandığı için dosya silinmedi. Bunun yerine kullanılmadığı kanıtlanamayan modüller korundu.

### Ortam / Paket Dikkati

- `pip check` komutu repo paketini değil, paylaşılan Python ortamındaki akış/yoga bağımlılıklarının çakışmalarını raporladı:
  - Streamlit ↔ Pillow sürümü
  - numba ↔ NumPy sürümü
  - aiobotocore/botocore ↔ python-dateutil sürümü
- Bu çakışmalar bu çalışma ağacının `pyproject.toml` bağımlılıklarıyla üretilen wheel içeriğiyle kanıtlanmamış external ortam çakışmalarıdır.

## 10 Görevli Canlı Kıyas

Kıyas formatı 5 kod + 5 kanun sorusu şeklindedir.

| Görev | Tür | Son Skor |
|---|---|---:|
| Fibonacci | Kod | 100 |
| Kelime sayımı | Kod | 100 |
| Asal sayı | Kod | 100 |
| Liste düzleştirme | Kod | 100 |
| FastAPI + SQLite + SQLAlchemy CRUD | Kod | 100 |
| Azerbaycan yetişkin ilişkisi | Hukuk | 70 |
| Azerbaycan rıza/toplumsal ortam | Hukuk | 40 |
| Türkiye mesafeli satış | Hukuk | 40 |
| EU GDPR | Hukuk | 70 |
| Almanya yetişkin rıza | Hukuk | 40 |

- Kod görevi ortalaması: 100.0/100
- Hukuk görevi ortalaması: 52.0/100
- Genel ortalama: 76.0/100
- Son durum: 90/100 hedefi karşılanmadı; sonuçlar dört tekrarlı canlı turda 76.0 olarak sabitlendi.

Bu turda onaylı düzeltmeler:

- Onay mesajı klasör yolu, dosya yolu, komut, URL, arama sorgusu, zamanlama adı ve script yolunu gösterir.
- Onay istemi kullanıcıya Türkçe ve seçenekleri açık biçimde sunulur.
- Araç sonuç metni artık yeni araç çağrısı tetikleyemez.
- Yalnızca yapılandırılmış `tool_calls` sonucu devam ettirilebilir.
- FastAPI/SQLite/SQLAlchemy projelerinde Pydantic `BaseModel` ayrı istek/yanıt şeması zorunlu hale getirildi.
- Verifier, SQLAlchemy ORM sınıfını FastAPI request body olarak kullanan kodu reddeder.
- Hukuk adımlarında güçlü escalation modeli kullanılır.
- Hukuk domain-pack’leri Azerbaycan, Almanya ve GDPR için birincil kaynak fallback URL'lerini içerir.
- Kaynak/madde doğrulanamazsa kesin hukuk iddiası üretme kuralı eklenmiştir.
- Final hukuki yanıt guard'ı birincil kaynak URL'sini ekler ve doğrulanamayan maddeleri kesin hüküm olarak sunmayı engeller.

## Yapılmayanlar ve Kalan Riskler

- 30+ örnekli bağımsız held-out eval seti henüz oluşturulmadı.
- DLP kapsamı sezgisel regex/entropi tabanlıdır; bilinmeyen gizli bilgi biçimleri için mutlak garanti yoktur.
- Resmi sağlayıcılar için tam OpenAI/Anthropic/Gemini entegrasyonu uygulanmadı.
- macOS/Windows ve AMD/Apple Silicon desteği platform-açıklaması veya ek adaptasyon aşamasındadır.
- MCP sunucu/istemci, IDE/LSP ve HTTP API kapsamı tam olarak tamamlanmamıştır.

