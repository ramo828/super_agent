# RAPOR 2.21.0

## Çalıştırılan doğrulamalar

- `python3 -m pytest -q`: 310 test geçti (19.21 sn).
- `python3 tests/run_tests.py`: 125/125 test geçti.
- `python3 -m compileall -q super_agent eval`: başarılı.
- `python3 -m json.tool super_agent/algo/katalog.json`: başarılı.
- `python3 -m eval.dev_runner`: 32 alan / 160 test katalog iskeleti raporladı.

## Gerçekleşenler

- `super_agent/algo/` atölye modülleri eklendi:
  triyaj, formalizasyon, aday üretimi, hakem, LIS/levenshtein oracle,
  seedli fuzz/differential yardımcıları, karmaşıklık tablosu, onarım stratejisi,
  AST benzerliği ve tasarım defteri.
- `/algo` ve `/algo gecmis` CLI komutları eklenildi.
- Benchmark plan ve sezgisel bölümleri daha ölçülebilir kontrollerle güncellendi.
- 32 alan x 5 test katalog iskeleti ve held-out secret tabanlı evaluator eklendi.
- `.gitattributes` ile kaynak arşiv dışlama kuralları ve 2.21.0 sürüm güncellemesi yapıldı.

## Held-out ve alan skorları

- Held-out çalıştırılması yapılmadı; `SUPER_AGENT_EVAL_SECRET` ortamda yoktu.
- 160 testin tamamının bağımsız oracle'la gerçekleşen 160 çalıştırması yazılmadı.
- Bu nedenle alan-tablosu başarı >=80 iddiası yapılmadı.
- Skorları geçerli saymak için önce dev/test oracle'larının tamamlanması, sonra ayrı secret ile
  held-out koşusu ve 3 koşu std hesaplanması gerekir.

## Bilinen kalan riskler

- Sağlayıcı soyutlaması, MCP/LSP/HTTP, provider abstraction ve bazı platform sandbox desteği
  henüz bu sürümde kapsamlı biçimde eklenmedi.
- Held-out skor, güçlü model karşılaştırması ve tamamlanmış 160-test yürütmesi doğrulanmamıştır.
