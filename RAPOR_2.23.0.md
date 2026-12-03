# RAPOR 2.23.0

## Tamamlananlar

- Dataset iş akışı `target`, kapasite, cursor/offset, schema, hata listesi ve job ID bilgisini workspace içindeki sahipli bir job klasöründe saklar. Her batch atomik chunk olarak kaydedilir; kesinti sonrası aynı `job_id` ile devam edilebilir.
- Batch boyutu `min(kalan hedef, model kapasitesi, güvenli batch limiti)` ile seçilir. HTTP limit/zaman aşımında aynı cursor korunur ve batch küçültülür. Offset veya sayfa numarası kullanılır; API'den gelen keyfi `next` adresleri izlenmez.
- Kayıtlar schema'ya göre doğrulanır; istenirse SQLite anahtarıyla tekrarlar ayıklanır. Kişisel tanımlayıcı alan adları ve kimlik bilgisi taşıyan URL sorguları reddedilir.
- Dataset job'ları ve final çıktıları 128 MiB ile sınırlandırılır; limit aşımı job durumunu koruyarak durur. GitHub clone öncesi repository metadata'sındaki boyut doğrulanır ve 250 MB üzeri depolar reddedilir.
- `dataset_bitir`, hedefe ulaşıldığını veya kaynağın tükendiğini doğrular, CSV/JSONL üretir, artifact metadata'sını kontrol eder ve job/chunk/dedupe durumunu siler. JSONL ve CSV dosyaları artifact katmanında da sayım/alan doğrulamasından geçer.
- GitHub akışı yalnızca public `owner/repo` ile sınırlıdır. API ile repo bilgisi, branch listesi, commit geçmişi, ref karşılaştırması ve dosya okuma yapılır. Klon derinliği 1-50 ile sınırlıdır; snapshot aktif task-root dışında oluşturulamaz. Literal kod araması sadece eşleşen dosya yollarını döndürür; eşleşen kod satırlarını dışarı aktarmaz.
- Clone ortamında global/system Git config, terminal credential prompt'u, submodule, LFS smudge ve hook çalıştırma kapatılmıştır. Repo kodu çalıştırılmaz; clone görevi sonunda task-root temizlenir.
- Planner'a `resume_from`, dataset batch tahmini ve GitHub metadata → clone gerekirse → branch/commit → ilgili dosya/ref incelemesi sırası eklendi.
- Onay kapısı, dataset işi ve repository için ilk açık ağ yetkisini aldıktan sonra yalnızca aynı job/repository kapsamındaki sonraki public okumaları workspace-auto modunda yeniden sormaz. Dış kaynak verisinden doğan riskli eylemler için taze onay kuralı korunur.
- İstenen on SKILL.md eklendi: `dataset-collection`, `github-research`, `embedded-esp`, `tinyml-tflite`, `lvgl-ui`, `flutter-dart`, `python-automation`, `edu-content`, `git-workflow`, `security-iot-basic`.
- Savunmacı statik analiz için beş ek playbook eklendi: `multi-arch-asm`, `disasm-debug`, `malware-triage`, `vuln-review-binary` ve `embedded-firmware-re`. Planner assembly/disassembly/triage niyetini ayırır; malware yazımı isteklerini araçsız reddeder ve güvenli analiz alternatifleri sunar.

## Doğrulama Checklist'i

- [x] `target=250`, kapasite 50: beş batch çağrısıyla 250 kayıt.
- [x] Kesinti sonrası aynı job ID ile cursor ve küçültülmüş batch boyutundan devam.
- [x] Dedupe, schema hatası, JSONL sayısı/alanı ve final-only çıktı denetimi.
- [x] Dataset job/final çıktı boyut sınırı ve clone öncesi repo boyutu sınırı.
- [x] Başarılı dataset tamamlanınca ara job durumu ve task-root temizliği.
- [x] Public GitHub API ve shallow-clone akışı için izole testler; repo kodunun çalıştırılmadığı kontrolü.
- [x] Clone içi kod araması dosya yolu döndürür ve kaynak içeriğini ifşa etmez.
- [x] GitHub görevi task-root temizliği ve planner `resume_from`/20-commit planı.
- [x] Canlı `ramo828/super_agent` public reposu shallow clone edildi; `main` branch'i ve 9 erişilebilir commit doğrulandı. Task-root test sonunda silindi.
- [x] Xtensa/ARM assembly ve disassembly skill yönlendirmesi, statik malware triage sınırları ve worm yazma isteği için ret planı doğrulandı.

## Testler

`pytest -q tests/test_skill_suite.py tests/test_task_contracts.py` → **124 passed**.

`pytest -q` → **362 passed**.

`python3 -m build --wheel --no-isolation` → `super_agent-2.23.0-py3-none-any.whl`; wheel içinde mevcut yedi, dataset/GitHub/domain on ve savunmacı analiz beş olmak üzere **22 SKILL.md** doğrulandı.

## Sınırlar

- Dataset API'si public HTTPS JSON, düz `offset` veya `page` parametreleri ve belirlenmiş schema ile sınırlıdır; arbitrary pagination URL'si, API secret veya private endpoint desteği yoktur.
- GitHub kod araması yalnızca seçilmiş, task-root içindeki shallow clone üzerinde literal aramadır. Private repo, push, PR açma veya kod yürütme desteği içermez.
- `security-iot-basic` sadece kanıta dayalı savunma incelemesi içindir; exploit veya weaponize içeriği üretmez.
