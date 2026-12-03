# RAPOR 2.22.0

## Uygulananlar

- Artifact görevleri ölçülebilir çıktı, format/boyut doğrulaması, yalnızca son yolların teslimi ve task-root temizliğiyle tamamlanır.
- Başarısız artifact doğrulamasında farklı üretim yaklaşımıyla bir kez recovery denenir; cleanup başarısızlığı görevin başarılı sayılmasını engeller.
- Planner sözleşmesi nihai artifact, success criteria, cleanup planı, alternatif yollar ve varsayımları taşır; doğrudan aritmetik istekleri proje oluşturmaz.
- Yedi `SKILL.md` playbook'u eklendi; katalog ve seçilen skill ayrıntıları ayrıldı, sınırlı başarısızlık notları kaydedilir.
- `workspace-auto` varsayılanı güvenli workspace yazımlarını onaysız yapar; dış, ağ, sistem ve yıkıcı eylemler insan onayında kalır.
- Task progress, pinned hedef/kriterler, tamamlanan adımlar, artifact'lar ve blockers ile sınırlı tutulur.

## Doğrulama

- Hedefli artifact, task lifecycle, planner, skill ve izin testleri: 18 geçti.
- İnsan onayı/ağ kapsamı regresyon testleri: 5 geçti.
- `compileall` ve `git diff --check`: başarılı.
- Wheel derlemesi başarılı; 7 `SKILL.md` kaynağının pakete dahil olduğu doğrulandı.
- 64×64 PNG entegrasyon testi ilk hatalı boyutta reflection/recovery yaptı; son PNG yayımlandı, generator/task-root temizlendi ve yalnız artifact yolu döndürüldü.

## Kapsam notu

- Runtime'da güvenli sub-agent spawn API'si bulunmadığından yeni bir paralel sub-agent sistemi eklenmedi. Uzun görevler için bounded progress, pinned context ve önceki sonuçları kısaltma uygulandı.
- Skill talimatları başarısızlıklardan otomatik değiştirilmez; yalnızca sınırlı, denetlenebilir failure notes biriktirilir.
