from __future__ import annotations


def referee_candidates(candidates: list[dict], constraints: dict | None = None) -> dict:
    """Deterministically score candidate cards; an LLM judge may replace/augment this."""
    constraints = constraints or {}
    ranked = []
    for index, candidate in enumerate(candidates):
        family = str(candidate.get("family", "")).lower()
        risk = {"düşük": 90, "dusuk": 90, "orta": 70, "yüksek": 40, "yuksek": 40}.get(
            str(candidate.get("uygulama_riski", "orta")).lower(), 70
        )
        complexity_penalty = 10 if family in ("kaba kuvvet",) and constraints else 0
        score = max(0, risk - complexity_penalty - index)
        ranked.append((score, candidate))
    ranked.sort(key=lambda item: (-item[0], str(item[1].get("id", ""))))
    return {
        "secilen": ranked[0][1] if ranked else None,
        "secim_gerekcesi": "Kısıtlara göre uygulanabilirlik ve karar riski birlikte puanlandı",
        "yedek_sira": [item[1] for item in ranked[1:]],
    }
