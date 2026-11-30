# Super Agent 2.8.4 → 2.9.0 İnceleme ve Düzeltme Raporu

Kapsam: tüm çekirdek modüller satır satır okundu (planner, executor, main, verifier, workflow, tools, registry, llm, memory,
session, learner, knowledge, belgeler, araclar/*), hatalar sandbox'ta yeniden üretildi, düzeltmeler regresyon testleriyle kanıtlandı
(`tests_regression.py`, 12 test; `tests_smoke.py` hâlâ geçiyor). Gerçek Ollama modelleriyle çalıştırma yapılmadı: LLM davranışı
sahte (scriptli) modelle simüle edildi; bu yüzden model kalitesi kaynaklı sorunlar sizin ortamınızda ayrıca denenmelidir.

## A. Döngünün gerçek nedenleri (log'daki davranışı üreten hatalar)
| # | Hata | Kanıt | Etki | Düzeltme |
|---|------|-------|------|----------|
| 1 | `verifier._run`: `int(cikis_kodu or 1)` → çıkış kodu 0, 1 oluyordu | `_run("true")` → basarili=False; temiz Python projesi bile "başarısız" | Doğrulama HİÇBİR ZAMAN geçemez; self-healing her seferinde 12 tur döner (`py_compile` boş çıktıyla "hata" basılması bundandı) | None kontrolü; testli |
| 2 | Ortam eksikliği kod hatası sayılıyordu (Qt başlıkları/cmake yok) | `fatal error: QGuiApplication: No such file` 12 kez | Model kodu boşuna yeniden yazıp duruyor, daha büyük modele yükseliyor | `ortam.py` sınıflandırıcı; ortam eksikse döngü yok, dağıtıma uygun kurulum komutu raporlanır |
| 3 | Düzeltme turunda hata metni modele hiç ulaşmıyordu | yedek adım `istek[:160]` → sadece "ÖNCEKİ İSTEK: merhaba…" | Model körlemesine tüm dosyayı yeniden yazıyor | `onarim.py`: hata + dosya içeriği + ortam → JSON yama; güvenli uygulama |
| 4 | `metinden_tool_yakala` regex'i kod içindeki `}}`/iç içe `{}` ile çalışmıyordu | C++/QML/JSON içeren 3/3 örnek 0 çağrı | Araç çağrısı ham JSON metni olarak "özet" sayılıp adım BAŞARILI işaretleniyordu (log'daki `✓ {"name": "metin_degistir"…`) | Parantez dengeli ayrıştırma (`raw_decode`), `parameters`/`args` anahtarları, ayrıştırılamayan çağrı başarı sayılmaz |
| 5 | `_proje_adi`: "hello_world **adinda**" → `"nda"` | Yeniden üretildi | Doğrulayıcı yanlış klasör/eski `main.py` buluyor | `anlayici.proje_adi_cikar` (ek tanıma, durak kelimeler, 1-2 kelimelik ad) |
| 6 | Executor prompt'unda Python-only örnekler (`hello/main.py`, `python3 -m py_compile`) | Adım 1'de C++ isteğine `main.py` yazıldı | Yanlış dil/dosya, sonraki adımlar kopyala/taşı saçmalığına dönüşüyor | Dinamik, yığına özel prompt; testle `main.py` geçmiyor |
| 7 | Plan temizliği yok: aynı klasörden aynı klasöre "kopyala" adımları, 8 adım | Log adım 5-7 | Gereksiz araç çağrıları, olmayan `dosya_kopyala` | `plan_temizle` (tekrar, kopyala/taşı, PDF sızıntısı, str öğe); `dosya_kopyala` eklendi |
| 8 | Adım başarı kriteri gevşek: araç çağırmadan "Özür dilerim…/Hazırım" → ✓ | Log adım 6, 5/12-7/12 | Hiçbir iş yapılmadan başarı | Dosya/komut adımı araç çağırmak ZORUNDA; özür/ret kalıbı başarısız; model 2 kez uyarılır |
| 9 | `hata_imzasi` rastgele `/tmp/sa_cxx_xxx` yolunu içeriyordu | Her turda imza farklı | "Aynı hata tekrarı" tespiti hiç çalışmadı | Yol/komut normalize; aynı hata 3× → durdur |
| 10 | Yükseltme modeli kontrolsüz: kurulu değilse 404 çöküşü; yükseltme kalıcı (global cfg) | `cfg.PLANNER_MODEL = ...` | Sonraki isteklerde model değişmiş kalıyor | `model_var_mi` ile kontrol; `finally` ile eski modele dönüş |

## B. Güvenlik ve sağlamlık
| Hata | Düzeltme |
|------|----------|
| `sudo apt-get install…`, `sudo kill -9`, `sudo killall` çalıştırılabiliyordu (log'da parola istemi) | sudo/su/pkexec/doas, paket yöneticisi kurulumu, pkill/killall engelli (`guvenlik.py`) |
| İzinli önek (`adb `, `ffmpeg `) tüm kara listeyi atlatıyordu (`ffmpeg x; rm -rf /`) | Her kabuk parçası (`; && \|\| \| satır`, `bash -c`) ayrı denetlenir |
| `rm -rf /tmp/x` yanlış engellenirken `rm -fr ~`, `rm -rf $HOME` geçiyordu | Hedef çözümlemeli rm denetimi |
| stdin açık → GUI/etkileşimli komut (`qmlscene`) kilitliyordu; zaman aşımında alt süreçler kalıyordu | stdin=DEVNULL, süreç grubu SIGKILL, çıkış kodu 124 + ipucu |
| `cmd \| tail` hatayı maskeliyordu | `bash -o pipefail` |
| `dosya_yaz/oku/ara` yol denetimsizdi; agent kendi kaynağına/hafızasına yazabilirdi | Ortak `yol_guvenli`; `super_agent/` ve `sessions/` yazma korumalı |
| `metin_degistir` birden çok eşleşmede sessizce ilkini değiştiriyordu | Belirsizse hata; boş/aynı metin reddi |
| `dosya_tasi` hedefin üzerine sessizce yazıyordu | `ustune_yaz` gerekli |
| Araç çıktısı kırpılınca derleyici hatası (sonda) kayboluyordu | Baş + SON korunur |
| `dosya_yaz` yer tutucu ("...geri kalan kod") ve araç-JSON içeriğini kabul ediyordu | Reddedilir; dengesiz `{}` uyarısı |
| Registry: bilinmeyen parametre sessizce atılıyordu; `list[str]` şeması "string" çıkıyordu | Uyarı olarak döner; doğru JSON şema tipi |
| Araç seçimi alt-dize eşleşmesiydi (`ara` ⊂ `arayüz`, `parametre`) | Kelime-öneki eşleşmesi; internet serbestse web araçları verilir |
| Alias tablosu: `kod_ara`→`desen` (imzada `sorgu`), `dosya_tasi.yol` yanlış hedef | Düzeltildi |
| Executor: limit aşılınca aynı turdaki çağrılar sessizce atılıyordu; LLM hatası tüm akışı çökertiyordu | Tüm çağrılar çalışır; hata adım başarısızlığı olarak döner |
| `llm`: HTTP hata gövdesi gösterilmiyordu; araç desteklemeyen modelde (gemma vb.) 400 çöküşü; `_model`/`thinking` alanları geri gönderiliyordu | Hata gövdesi, yeniden deneme, metin-protokolü yedeği, alan temizliği |
| `num_ctx=6144`, `num_predict=2048`: sistem prompt'u kırpılıyor, kod yarım kalıyor olabilir (gemma'nın "ilk adımı belirt" demesiyle uyumlu) | 8192/4096 + içeriğe göre otomatik büyütme (16384'e kadar), `_kesildi` bayrağı |

## C. Doğrulayıcı (verifier)
- C++ yalnızca kök dizindeki `*.cpp`'yi görüyordu (`src/` düzeni görünmezdi) → özyinelemeli, gürültü dizinleri (build, venv…) hariç.
- Qt kullanan ama CMakeLists.txt olmayan proje artık "eksik proje" hatası (eskiden Qt bayraksız `g++ -c` ile sahte hata).
- QML parantez denetimi string/yorumları sayıyordu; kök tür/uzunluk "hata" idi → string/yorum atlayan sayım, kök tür uyarıya düştü.
- `qmllint` PATH'te değilse (Qt6'da sık) atlanıyordu → yaygın Qt bin dizinlerinde aranır.
- Python için `py_compile` (yan etkili, pycache) → `ast.parse`; pytest "test yok" (kod 5) hata sayılmıyordu.
- Proje kökü seçimi: aktif proje önce; sezgiselde en son değişen proje öncelikli.

## D. Dinamik anlama (statik kalıplardan çıkış)
- `anlayici.gorev_coz`: LLM (JSON modu, T=0) → proje adı, fazlar, yığın, özellikler, kısıtlar, internet izni. Çıktı doğrulanır:
  açık kullanıcı adı LLM'in uydurmasına tercih edilir; PDF/araştırma/test gibi yan etkili fazlar sözcük kanıtı olmadan eklenmez.
- `workflow`: olumsuzluk ("pdf oluşturma", "test etme"), koşullu internet ("bilmediğin bir şey olursa ara" faz değil, araç izni),
  Türkçe ek toleransı ("uygulaması yaz"), zayıf kelimeyle sahte `duzenle` fazı engeli.
- Planlayıcı: yığın şablonu yok; prompt = spec + kurulu Qt5/Qt6/derleyici özeti + gerçek dosya listesi. Şablon yalnızca LLM hiç yanıt vermezse son çare.
- İnternet: serbestse executor'a web araçları verilir; onarımda hata 2. turda tekrarlıyorsa `web_ara` ipuçları prompt'a eklenir.
- Aktif proje kalıcı: "rengini değiştir" gibi sonraki istekler doğru klasöre gider.

## E. Bellek kirlenmesi (aynı hataların kalıcı olmasının nedeni)
- `TERCIH_RE` "olsun/kullan/önemli" içeriyordu: "arayüzde bir buton olsun" kalıcı kullanıcı tercihi oluyordu → yalnızca açık kalıcı ifadeler.
- `tum_ok` yalnızca adım sonuçlarına bakıyordu; doğrulama başarısızken bile plan "işe yarayan yöntem" olarak saklanıyordu → yalnızca doğrulanmışlar.
- Agent'ın `ogren` aracı önem 2.0 yazıyordu (junk "main.py yaz") → 1.0.
- `/temizle <tür...>` komutu eklendi. **Eski DB'nizi bir kez temizleyin:** `/temizle yontem ders`.
- `son_oturum_id` yeni `aktif_proje.json` dosyasını oturum sanabilirdi → yalnızca 8 hex adlı dosyalar; oturum kaydı atomik.

## F. Tespit edilen, dokunulmayan / bilinen sınırlar
- Gerçek model çıktı kalitesi (qwen2.5:7b'nin plan/JSON uyumu) bu ortamda ölçülemedi; JSON modu + doğrulama bunu hafifletir ama garanti etmez.
- `web_ara` DuckDuckGo HTML'ine bağlı (kırılgan); `indir` yerel/iç ağ adreslerini engellemiyor (SSRF); `dokuman_tara` robots.txt okurken zaman aşımı yok.
- GUI uygulamasının gerçekten açılıp popup gösterdiği otomatik doğrulanmaz (yalnızca derleme/sözdizimi); headless test eklenebilir.
- `debug_adb_vision`, `reverse_eng`, `tarayici`, `pdf_arac` yalnızca statik incelendi (tanımsız isim yok; kullanılmayan import temizlendi).

## G. Doğrulama
`tests_regression.py` 12/12: çıkış kodu, proje adı, kod içeren araç çağrısı ayrıştırma, alias, komut güvenliği, hata imzası, workflow,
ortam sınıflandırma, bellek kirlenmesi, executor ret/dil önyargısı ve iki uçtan uca senaryo (Qt yokken: tek doğrulama turu + kurulum
komutu, kod yazma döngüsü yok; düz C++ sözdizimi hatası: bir yama turunda "doğrulandı").
