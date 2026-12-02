from __future__ import annotations


def strategy_for_failure(kind: str, repeated_signature_count: int = 0) -> dict:
    kind = (kind or "").lower()
    if kind in ("misunderstanding", "wrong_example", "yanlis_anlama"):
        action = "Aşama 1'e dön; formalizasyonu ve el örneklerini yeniden yaz"
        phase = 1
    elif kind in ("oracle", "wrong_answer", "dogru_cevap"):
        action = "Minimal karşı örneği iz; invariantı kontrol et; yaklaşımı gerekçeyle değiştir"
        phase = 5
    elif kind in ("tle", "tle/mle", "mle"):
        action = "Aşama 3'e dön; hakemin yedek listesinden farklı aileli adayı seç"
        phase = 3
    elif kind in ("exception", "overflow", "istisna", "tasma"):
        action = "Kenar durumlar listesine ekle; kalıcı fuzz kümesine ekle"
        phase = 5
    else:
        action = "En dar hata kanıtını bul ve yalnızca kök nedeni düzelt"
        phase = 8
    if repeated_signature_count >= 2:
        action = "ZORUNLU yaklaşım değişikliği: " + action
    return {"phase": phase, "action": action, "repeat_count": repeated_signature_count}
