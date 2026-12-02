from __future__ import annotations

import re


LENSES = (
    ("sadeleştir ve özel durumu çöz", "kaba kuvvet"),
    ("bilinen probleme indir", "veri yapısı"),
    ("kısıtı gevşet, çöz, geri sıkılaştır", "açgözlü"),
    ("durum uzayını tanımla", "dinamik programlama"),
    ("geriye doğru çalış", "dinamik programlama"),
)


def candidate_production(problem: str, *, minimum: int = 3) -> list[dict]:
    """Produce at least three structurally distinct candidate cards."""
    text = (problem or "").lower()
    candidates = []
    families = [
        ("kaba kuvvet", "tum adaylari acikca numarala ve dogrula"),
        ("veri yapısı", "sirali veri icin heap/deque/fenwick/segment agaci kullan"),
        ("dinamik programlama", "durum tanimla ve tekrarli alt yapiyi sakla"),
        ("açgözlü", "yerel en iyi secimi degismez ve kanitla"),
        ("matematiksel formül", "kapali form veya sayi teorisi indirgemesi kullan"),
    ]
    if re.search(r"graf|node|şehir|dukkan|labirent|nokta", text):
        families.extend([
            ("graf-BFS", "konum/durum uzayini BFS ile gez"),
            ("graf-en-kisa-yol", "Dijkstra veya uygun en-kisa-yol algoritmasi kullan"),
        ])
    for index in range(max(minimum, 3)):
        lens, family_hint = LENSES[index % len(LENSES)]
        family = family_hint
        if not any(family == item[0] for item in families):
            family = families[index % len(families)][0]
        candidates.append({
            "id": f"C{index + 1}",
            "lens": lens,
            "family": family,
            "sozde_kod": "Girdi/çıkışı doğrula; uygun veri yapısını kur; yinelemeli/geçiş adımlarını uygula; sonucu doğrula",
            "degismez": "Her yinelemeden sonra seçilmiş alt durumun doğru sonucu içerdiğini sağlayan invariant tanımla",
            "karmaşıklık": {"zaman": "probleme göre belirlenir", "bellek": "probleme göre belirlenir"},
            "ne_zaman_yanar": "Kısıtlar veya özellikler seçilen yaklaşımın degismezini ihlal ederse",
            "dogruluk_gerekcesi": "Ayrık durumları tükenmeyen geçişlerle ve invariant yardımıyla kanıtla",
            "uygulama_riski": "orta",
        })
    return candidates[:max(minimum, 3)]
