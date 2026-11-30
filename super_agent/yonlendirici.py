"""Model yönlendirici (2.13.0): rol öncelikli; VRAM elenmez, ceza alır."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROLLER = {
    "planlayici", "arastirmaci", "ozetleyici", "yazar_uzun", "kodlayici",
    "elestirmen", "cevirmen", "vizyon",
}

# Rol → tercih edilen güç etiketleri (öncelik sırası)
ROL_GUCLER = {
    "kodlayici": ["kod"],
    "yazar_uzun": ["uzun_yazim", "ozet"],
    "ozetleyici": ["ozet", "uzun_yazim"],
    "planlayici": ["plan", "json"],
    "elestirmen": ["denetim", "muhakeme", "json", "plan"],
    "cevirmen": ["ceviri"],
    "vizyon": ["vizyon"],
    "arastirmaci": ["ozet", "json", "plan"],
}

_VARSAYILAN_KATALOG = [
    {"ad": "qwen2.5:7b", "saglayici": "ollama", "seviye": 0, "ctx": 8192, "arac_destegi": True,
     "diller": ["tr", "en"], "guclu_yonler": ["plan", "ozet", "json", "denetim"], "vram_gb": 5, "maliyet": 0,
     "olculen": {}},
    {"ad": "qwen2.5-coder:7b", "saglayici": "ollama", "seviye": 0, "ctx": 8192, "arac_destegi": True,
     "diller": ["tr", "en"], "guclu_yonler": ["kod"], "vram_gb": 5, "maliyet": 0, "olculen": {}},
    {"ad": "llama3.1:8b", "saglayici": "ollama", "seviye": 0, "ctx": 8192, "arac_destegi": True,
     "diller": ["en"], "guclu_yonler": ["uzun_yazim", "ozet"], "vram_gb": 6, "maliyet": 0, "olculen": {}},
]


def katalog_yukle(yol: str | Path | None = None) -> list[dict]:
    for aday in (
        Path(yol) if yol else None,
        Path("super_agent/modeller.json"),
        Path(__file__).parent / "modeller.json",
    ):
        if aday and aday.exists():
            try:
                return json.loads(aday.read_text(encoding="utf-8"))
            except Exception:
                pass
    return list(_VARSAYILAN_KATALOG)


def yonlendir(
    rol: str,
    gorev: dict | None = None,
    katalog: list[dict] | None = None,
    kurulu: set[str] | None = None,
    vram_gb: float = 4.0,
    sadece_yerel: bool = True,
) -> dict:
    """Rol eşleşmesi önce; VRAM aşımı ceza (eleme değil). Kurulu olmayan asla seçilmez."""
    gorev = gorev or {}
    katalog = katalog or katalog_yukle()
    rol = rol if rol in ROLLER else "planlayici"
    ihtiyac_ctx = int(gorev.get("ctx_ihtiyac") or 2048)
    arac = bool(gorev.get("arac") or rol in ("kodlayici", "planlayici"))
    vizyon = rol == "vizyon" or bool(gorev.get("vizyon"))
    tercih = ROL_GUCLER.get(rol, [])

    adaylar = []
    for m in katalog:
        if sadece_yerel and m.get("saglayici") not in (None, "ollama"):
            continue
        if kurulu is not None and m["ad"] not in kurulu:
            continue
        # sert filtreler (yeteneksizlik)
        if int(m.get("ctx") or 0) < ihtiyac_ctx:
            continue
        if arac and not m.get("arac_destegi", True):
            continue
        if vizyon and "vizyon" not in (m.get("guclu_yonler") or []):
            continue
        adaylar.append(dict(m))

    if not adaylar:
        # en azından kurulu yerel bir model
        for m in katalog:
            if kurulu is not None and m["ad"] not in kurulu:
                continue
            if sadece_yerel and m.get("saglayici") not in (None, "ollama"):
                continue
            adaylar.append(dict(m))
            break

    def skor(m):
        g = set(m.get("guclu_yonler") or [])
        s = 0.0
        # rol eşleşmesi — donanım cezasından ÖNCE / daha ağır
        for i, etiket in enumerate(tercih):
            if etiket in g:
                s += 100 - i * 10
                break
        # ölçülen kalite
        olc = m.get("olculen") or {}
        if isinstance(olc, dict) and olc.get("kalite_skoru"):
            s += float(olc["kalite_skoru"])
        # VRAM ceza (eleme değil)
        mv = float(m.get("vram_gb") or 0)
        if mv > vram_gb + 0.5:
            s -= 30 + (mv - vram_gb) * 5  # taşma cezası
            m["_uyari"] = f"vram_asimi({mv}G>{vram_gb}G, CPU offload olası)"
        # hız / maliyet
        s += float((olc or {}).get("tok_sn") or m.get("hiz_tok_sn") or 0) / 20
        s -= float(m.get("maliyet") or 0)
        return s

    adaylar.sort(key=skor, reverse=True)
    secilen = adaylar[0] if adaylar else {"ad": "qwen2.5:7b", "saglayici": "ollama"}
    return {
        "model": secilen["ad"],
        "saglayici": secilen.get("saglayici", "ollama"),
        "rol": rol,
        "aday": len(adaylar),
        "gerekce": secilen.get("_uyari"),
        "seviye": secilen.get("seviye", 0),
    }


def yukselt_aday(
    mevcut_model: str,
    katalog: list[dict] | None = None,
    kurulu: set[str] | None = None,
    profil: str = "yerel_buyuk_izinli",
    min_seviye: int = 1,
) -> dict | None:
    """Bir üst seviye model öner. profil: sadece_yerel | yerel_buyuk_izinli | bulut_izinli."""
    katalog = katalog or katalog_yukle()
    seviye_map = {m["ad"]: int(m.get("seviye") or 0) for m in katalog}
    cur = seviye_map.get(mevcut_model, 0)
    hedef = max(cur + 1, min_seviye)
    adaylar = []
    for m in katalog:
        sev = int(m.get("seviye") or 0)
        if sev < hedef:
            continue
        if kurulu is not None and m["ad"] not in kurulu and m.get("saglayici") == "ollama":
            continue
        if profil == "sadece_yerel" and m.get("saglayici") not in (None, "ollama"):
            continue
        if profil == "yerel_buyuk_izinli" and sev >= 2 and m.get("saglayici") not in (None, "ollama"):
            continue
        adaylar.append(m)
    if not adaylar:
        return None
    adaylar.sort(key=lambda m: (int(m.get("seviye") or 0), -float((m.get("olculen") or {}).get("tok_sn") or 0)))
    m = adaylar[0]
    return {"model": m["ad"], "saglayici": m.get("saglayici", "ollama"), "seviye": m.get("seviye", 0),
            "onceki": mevcut_model, "neden": "eskalasyon"}
