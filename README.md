# Super Agent 2.21.0

## 2.21.0 Algorithm Workshop

- `/algo <problem>` forces the oracle-backed algorithm workshop.
- `/algo gecmis` lists the local design journal.
- `python3 -m eval.dev_runner` runs the local development evaluation catalog.
- Held-out evaluation requires `SUPER_AGENT_EVAL_SECRET`: `python3 -m eval.heldout`. 2.20.0

```bash
python -m super_agent
SUPER_AGENT_WORKSPACE=~/super_agent_projects python -m super_agent
python -m pip install ".[all]"
python -m pip install ".[test]"
python -m pip install -r requirements.lock
pip-compile --strip-extras --generate-hashes --output-file=requirements.lock requirements.txt
python3 tests/run_tests.py
```

## 2.20
- `SUPER_AGENT_PERMISSION_MODE` varsayılanı `ask` değeridir; etkileşimsiz çalıştırmada onay isteyen eylemler reddedilir. `read-only` tüm değişiklikleri engeller, `auto-edit` yalnızca workspace içi dosya yazımına izin verir, `workspace-auto` yalnızca run-owned geçici görev alanına yazma ve sandbox'lı yerel doğrulama komutlarını açar, `full-auto` ise sandbox içindeki komutları ve sınırlandırılmış kamu web araçlarını açar. Ağ/sistem/yıkıcı işlemler `workspace-auto` ile açılmaz. Görev alanı dışındaki yazmalar ve harici veriden sonra doğan eylemler onay kapısında kalır.
- Harici web/HTTP/indirme/araştırma/tarayıcı çıktısı güvenilmeyen veri olarak işaretlenir. Bu çıktıdan sonra dosya, komut, sistem veya yeni ağ eylemleri taze insan onayı ister; oturum/kalıcı izin listesi ve `full-auto` bunu atlayamaz. Etkileşimsiz kullanımda eylem reddedilir. Metin tabanlı araç çağrısı ayrıştırması herhangi bir araç sonucu geldikten sonra kapanır; sonraki araçlar yalnızca Ollama'nın yapılandırılmış `tool_calls` alanından kabul edilir.
- Ollama isteklerinin yeniden denemeleri tek bir toplam zaman aşımı bütçesini paylaşır (`SUPER_AGENT_TIMEOUT`, varsayılan 360 saniye); Executor çağrıları kalan adım süresinden daha uzun beklemez.
- Komut, arka plan süreci ve debugger altında çalıştırılan kod Linux'ta `bubblewrap` (`bwrap`) gerektirir. Sandbox yoksa yürütme kapalı kalır; tüm host kökü bağlanmaz, yalnızca salt-okunur sistem runtime dizinleri görünür, host `/etc`, `/var`, `/home`, `/root`, `/tmp` ve `/run` izole edilir; ağ namespace'i kapalıdır. Debugger hedefleri `SUPER_AGENT_WORKSPACE` içinde olmalıdır. Sır içeren ortam değişkenleri aktarılmaz, agent kaynak kodu salt-okunur bağlanır ve workspace içindeki bilinen `.env`/anahtar/kimlik bilgisi yolları hem dosya yolu denetiminde reddedilir hem alt süreçlere maskelenir. Tanınmayan sır biçimleri için bu tam DLP garantisi değildir. `SUPER_AGENT_WORKSPACE` çalışma alanını açıkça belirler.
- `nmap` ve `tcpdump` komutları için `~/.super_agent/network_scope.json` içindeki `{"targets":["192.0.2.0/24","host.example","wlan0"]}` allowlist'i kullanılır (`SUPER_AGENT_NETWORK_SCOPE_FILE` ile başka dosya seçilebilir; `SUPER_AGENT_NETWORK_SCOPE` virgülle ayrılmış geçici override sağlar). Kapsam dışı hedefler engellenir ve kapsam içi her çalıştırma yine `ask` modunda tek seferlik insan onayı ister. Karar ve onaylar `~/.super_agent/security_audit.jsonl` dosyasına yazılır. `full-auto` bu araçları çalıştıramaz; kapsamı güvenilir biçimde doğrulanmayan `airodump-ng`, `aireplay-ng`, `airmon-ng` ve dinamik tersine çalıştırma kapalıdır.
- Belge çıkarımı, Markdown/PDF, CSV, tarayıcı ekran görüntüsü, tersine mühendislik ve dizin kopyalama araçları merkezi yol denetimini kullanır; bilinen sır yolları okunamaz, kopyalama alt yolları denetlenir ve symlink içeren klasörler kopyalanmaz.
- Web/indirme taşıması DNS yanıtlarını doğrular, her yönlendirmeyi yeniden kontrol eder, özel/yerel IP'leri reddeder ve yanıt boyutu/toplam süreyi sınırlar. Farklı origin'e yönlendirmede kimlik doğrulama başlıkları ve gövde aktarılmaz.
- `SUPER_AGENT_NO_LEARN=1` oturum sırasında öğrenme ve bilgi tabanına yazmayı kapatır. Öğrenme kayıtlarında yaygın token/anahtar, yüksek entropili opak diziler, GitHub tokenı, JWT, özel anahtar, AWS anahtarı ve e-posta desenleri redakte edilir. `/unut` tüm öğrenilmiş bilgi tabanı notlarını, `/unut <kaynak>` ilgili kaynağın notlarını siler; bu, oturum transkriptlerini silmez.
- Oturum JSON/JSONL kayıtları ve bilgi tabanı yazımları da aynı desen tabanlı sır redaksiyonundan geçer. Harici doküman ve kod örneği belleği 10.000 parça/20 milyon karakter ile sınırlıdır; bakım düşük kullanım/önemli ve eski parçaları önce budar. Bu sınırlar entropy tabanlı tam DLP garantisi değildir.
- Dosya değiştiren veya komut çalıştıran başarısız plan adımları, geri alma kanıtı olmadığı için otomatik aynen tekrarlanmaz. Sadece salt-okunur araştırma adımları kontrollü olarak yeniden denenebilir. Bilinmeyen araç adları izin sınıflandırmasında varsayılan olarak sistem eylemidir ve izin kapısına takılır.
- Runtime `sessions/`, `runs/` ve workspace dizinleri config import edilirken değil CLI başlatılırken oluşturulur. `SUPER_AGENT_YUKSELTME`, `SUPER_AGENT_BUTCE_USD` ve `SUPER_AGENT_DENEME_BUTCESI` config anahtarları kaldırıldı; sağlayıcı/bütçe entegrasyonu mevcut değil.
- Skill Manager now includes `agent-customization`, `create-hook`, `init`, `chronicle`, `create-instructions`, `migrate-customizations`, `create-agent`, `create-prompt`, `create-canvas`, `create-skill`, `troubleshoot`, `record-video`, plus `public-data-research`, `authorized-file-download`, and `authorized-site-link-audit`. `/skills` lists skills and `/skills ara <query>` searches; the agent also has `skills_listesi` and `skill_ekle` tools. Skills are plain declarative instructions, not executable scripts. Hook/canvas/video skills check host support and must report when a host API or recorder is unavailable rather than claim success.
- `izinli_dosya_indir` requires a user-provided or explicitly permitted public HTTPS URL and `izinli=true`. It only accepts PDF, PNG/JPEG/GIF/WebP, MP3/WAV/OGG/FLAC/M4A/AAC, TXT, and CSV; it verifies MIME/signature, limits each file to 50 MiB, blocks private-network destinations/unsafe redirects, saves only within the workspace, never executes the file, and requires `ustune_yaz=true` to overwrite.
- `site_url_listesi` is a same-origin public-link inventory for a user-authorized HTTPS site (`yetkili=true`). It respects robots.txt, makes no form submissions or authentication attempts, waits at least 0.5 seconds between pages, and is limited to 100 pages, 500 links, 1 MiB per HTML page, and 5 minutes. It is not a general-purpose high-volume crawler.
- Bulk collection/export of names, phone numbers, emails, home addresses, or other identifying records is not supported. Use official/open licensed, non-personal or appropriately anonymized datasets; include license/source evidence and do not bypass site terms, authentication, paywalls, anti-bot controls, or DRM.
- Skill validation tests exercise five representative routing prompts for each of the 15 new skills, five cross-skill prompts, and registered-tool/safety constraints. These are deterministic integration/routing checks, not a model-quality or task-success accuracy score. Host-specific operations still require the corresponding VS Code extension/API.

## 2.18
- `python -m super_agent --clean` önce temizlenecek öğeleri gösterir; `--clean --yes` oturum transkriptlerini, aktif-proje işaretçisini, `runs/` çıktısını ve proje içindeki `__pycache__` klasörlerini temizler. `knowledge.db`, doğrulanmış eğitim örnekleri, benchmark kayıtları, proje hafızası, strateji skorları, hatırlatıcılar ve donanım profili korunur. Temizleyici proje kökü dışına çıkmaz.
- `/egitim ekle soru || doğrulanmış yanıt || kaynak || ONAYLI` ile yalnızca doğruladığınız örnekleri ekleyin. `python -m super_agent --pretrain-export` bunları `sessions/finetune.jsonl` dosyasına, `--pretrain-export PATH` ise verdiğiniz yola JSONL `messages` biçiminde aktarır. Bu veri dışa aktarımıdır; gerçek ön eğitim/fine-tuning yapmaz ve Ollama model ağırlıklarını değiştirmez. Model eğitimi için dışa aktarılan veri, uyumlu bir SFT eğitim hattına ayrıca verilmelidir.
- OS, mimari, mantıksal CPU sayısı, RAM, GPU/VRAM ve kurulu Python/Ruby/Perl/Bash gibi çalışma zamanları `sessions/hardware_profile.json` içinde tutulur ve planlayıcı ortam bilgisinde kullanılır. Boş RAM/VRAM her görevde güncel ölçülür; saklanan profil bu anlık değerlerin yerine geçmez.
- Python, Ruby, Perl ve Bash proje dilleri olarak tanınır; kurulu çalışma zamanları listelenir, Ruby/Bash güvenli sözdizimi kontrolleriyle doğrulanır. Perl için çalışma zamanı kontrol edilir; otomatik `perl -c` atlanır, çünkü derleme blokları kod çalıştırabilir. Açıkça istenen dil kurulu değilse sessizce başka dile geçilmez. Yerel yardımcı betikler yalnızca görev gerektiriyorsa üretilir; ağ, paket kurulumu ve sistem değişikliği onay kapılarını geçersiz kılamaz.
- Aynı dil için hem kullan hem kullanma gibi açık çelişkilerde CLI seçim sorar; seçim boş bırakılırsa görev çalıştırılmaz.

## 2.19
- Android araçları cihaz seri numarasıyla çalışır; birden fazla cihaz bağlıysa otomatik hedef seçilmez. `adb_tanilama` sistem/batarya/depolama/paket/Wi-Fi/bellek için salt-okunur işlemler sunar. ADB logcat, ekran görüntüsü ve UI ağacı tanılamaları desteklenir; agente döndürülen log/UI metnindeki belirgin token, e-posta, telefon ve ağ kimlikleri maskelenir. UI dokunuşu/metin/uygulama başlatma ve APK yükleme canlı terminal onayı olmadan çalışmaz. Ham ekran/XML dosyaları yalnızca workspace'e yazılır.
- Fastboot yalnızca sürüm/cihaz envanteri verir. `flash`, `erase`, `unlock`, `reboot`, keyfi adb shell veya kilit/kimlik doğrulama aşma özellikleri yoktur.
- `/arastirma motorlar` yapılandırılabilir arama motorlarını gösterir. DuckDuckGo varsayılan kullanılabilir kaynaktır; Google Custom Search, Bing Web Search ve Yandex Cloud Search yalnızca resmi API kimlik bilgileri ayarlanmışsa etkinleşir: `SUPER_AGENT_GOOGLE_API_KEY` + `SUPER_AGENT_GOOGLE_CSE_ID`, `SUPER_AGENT_BING_API_KEY`, `SUPER_AGENT_YANDEX_API_KEY` + `SUPER_AGENT_YANDEX_FOLDER_ID`. `--engines auto` veya `all` o makinede yapılandırılmış tüm sağlayıcıları dener. Sağlayıcı engelleri/anahtar gereksinimleri aşılmaz.
- `/arastirma derin <konu> [--minutes 20] [--engines auto] [--level "15 yaşındaki çocuk"] [--output rapor.md]` İngilizce sorularla başlar, gerektiğinde yerel dilde takip eder, motorlar arasında URL tekrarını önler, her toplama turundan sonra kanıtları analiz ederek yeni takip soruları çıkarır, sayfaları/model girdisini parçalara ayırır ve analiz parçalarını terminale ve `rapor.md.partial` dosyasına geldikçe yazar. Tam rapor bitince `.partial` dosyası atomik olarak son dosyayla değiştirilir. Kaynak metni `sessions/research/` altında kalıcı saklanır. `/arastirma oku <ifade>` arşivde yerel arama yapar; sonraki görevlerde eşleşen kaynak alıntıları bağlama eklenir. Agent ayrıca aynı araştırmacıyı `derin_arastirma_yurut` aracıyla çağırabilir.
- Derin araştırma varsayılanı 20 dakikadır; açıkça istenirse üst sınır 300 dakika (5 saat) seçilebilir. Süre bir maksimumdur; yeni kaynak kalmadığında veya veri/sayfa bütçesi dolduğunda erken durur ve 5 saat boyunca sonuç bulacağını garanti etmez. Toplam corpus 10 MiB, sayfa başına 1 MiB ve çalışma başına 30 kaynakla sınırlıdır. Yalnızca açık kamu HTTP(S) metin/HTML kaynakları okunur. `--clean` bu klasörlere dokunmaz.
- Toplu kişisel telefon numarası toplama, listeleme veya CSV'ye aktarma desteklenmez. İzinli/sağlanan veriyle anonimleştirilmiş toplam istatistikler kullanılabilir. Form gönderimi, cihaz değişikliği ve diğer dış etkili işlemler izin/onay kapılarını aşamaz.

## 2.17
- Heavy local-model escalation is enabled only for installed models that fit the currently available RAM/VRAM; repeated validation errors trigger it before the retry limit.
- Heavy Gemma models use a bounded context (`SUPER_AGENT_ESCALATION_NUM_CTX`, default 6144) and disable long internal thinking by default. `SUPER_AGENT_OLLAMA_THINKING=1` opts in to slower internal thinking; private reasoning is still not printed.
- `/skills` lists built-in skills; `/skills ara <query>` searches; `/skills ekle ad | açıklama | tetikleyiciler | talimat` saves a local declarative skill. Skills never execute Python.
- `/egitim ekle soru || doğrulanmış yanıt || kaynak || ONAYLI` stores a user-verified training example; `/egitim disaaktar` writes `sessions/finetune.jsonl`. This exports data only and does not fine-tune Ollama weights.
- `/hatirlatici ekle YYYY-MM-DDTHH:MM | mesaj` stores a local one-time reminder; `/hatirlatici` lists and `/hatirlatici sil <id>` deletes. Reminders persist, notify while the CLI is running, and overdue reminders appear after restart. Recurring OS jobs remain approval-gated.
- Task progress shows elapsed time, phase/step, and verification status. Private model reasoning is not printed; visible plans and tool results are shown instead.
- Research planning creates English search questions first and keeps local-language queries as fallbacks. It does not automatically download models or tools.
- Image analysis is available through local vision models; image generation uses code-based SVG/library assets when available. No diffusion image-generation model is assumed or downloaded.

## 2.21
- Dosya çıktısı açıkça istenen görevler `TaskContract` ile ölçülebilir biçimde doğrulanır: dosyanın çalışma sırasında oluşturulması/güncellenmesi, uzantı, biçim imzası ve desteklenen PNG boyutları. İstenen dosya yalnızca helper kodu yazılarak tamamlanmış sayılmaz. Belirtilen yol workspace dışındaysa agent onu okumaz/yazmaz.
- Görsel/dosya görevlerinin yardımcı kodu `.super_agent_tasks/<run_id>/` altında tutulur. Komutlar bubblewrap içinde; workspace salt-okunur, yalnızca run-owned görev dizini yazılabilir olur. Doğrulanmış çıktı workspace içindeki `artifacts/` dizinine (veya istenen güvenli yola) yayımlanır; geçici dizin görev sonunda temizlenir. Süreç ani sonlanırsa yalnız geçerli ownership marker'ı olan, PID'si artık çalışmayan görev dizinleri `--clean --yes` kapsamına girer.
- Genel görevlerde `runs/<run_id>/task_state.json`, `progress.json`, `artifact_manifest.json` ve olay günlüğü ilerleme/sonuç kanıtını tutar. Kullanıcı metninin run store'a yazılan özetinde mevcut redaksiyon uygulanır. Bu kayıtlar `runs/` içinde kalıcıdır; genel temizleme komutu açıkça seçildiğinde kaldırılır.
- Oturum bağlamı `SUPER_AGENT_CONTEXT_CHARS_MAX` bütçesini aşınca eski turları kısa, güncelliği belirsiz özet halinde taşır ve son mesajlara öncelik verir. Bu deterministik compaction, gizli muhakemeyi üretmez/kaydetmez; büyük ham araç çıktıları için ayrıca dosya referansı kullanın.
- Skill JSON'ları `success_criteria`, `tools`, `excludes` ve `priority` alanlarını saklar. Seçilen skill'in kriterleri prompt'a eklenir; kayıtlı araç isimleri executor'a eklenir ve faz güvenlik filtrelerinden geçer. `/skills ekle` ve `skill_ekle` bu alanları alabilir. Skill talimatları yine yalnızca deklaratif metindir.
- DAG yürütücüsü node başlangıç/tamamlanma/bloklanma geçişlerini callback ile checkpoint edebilir; orchestrator her geçişte `graph.json` ve log yazar. Retry yalnız açıkça geçici olarak işaretlenen hatalarda yapılır; aynı hata imzası tekrar ederse node bloke olur.
- `python -m eval.dev_runner` yerel deterministik katalog/algoritma kontrolleridir, gerçek model görev başarı yüzdesi değildir. `python -m eval.heldout` de yalnız algoritma oracle testidir; agent kalite skorunu veya 90+ görev başarısını kanıtlamaz.

## 2.16
- `proje_adi_belirle`: açık ad / konu slug / yığın_özellik; "adi" stopword; çakışmada `_2`
- Faz: kur/api → proje_yaz; kanıt/çalıştır → test_ve_debug; faz→araç kısıtı (`faz_arac.py`)
- `plan_dogrula` + FastAPI yedek plan (venv, main.py, uvicorn, http kanıt)
- `bos_proje` verifier durumu (boş klasör ≠ kod_hatasi)
- WORKSPACE (`SUPER_AGENT_WORKSPACE`, varsayılan PROJECT_ROOT)

Sürüm: `config.VERSION`
