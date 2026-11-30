"""DocSpec: PDF/belge biçim spesifikasyonu (2.12.0)."""
from __future__ import annotations

import re
from typing import Any

from .brief import tr_normalize

SAYFA_BOYUTLARI = {
    "A3": (297, 420), "A4": (210, 297), "A5": (148, 210),
    "B5": (176, 250), "Letter": (216, 279),
}

VARSAYILAN_TEMA = {
    "ana": "#1a365d", "ikincil": "#2b6cb0", "vurgu": "#c53030", "arka": "#ffffff",
}


def docspec_varsayilan() -> dict:
    return {
        "sayfa_boyutu": "A4",
        "yonelim": "portrait",
        "kenar_mm": {"ust": 20, "alt": 20, "sol": 20, "sag": 20},
        "yazi_tipi": {"aile": "DejaVuSans", "boyut": 11, "satir_araligi": 1.35},
        "baslik_fontlari": {"h1": 18, "h2": 14, "h3": 12},
        "renk_temasi": dict(VARSAYILAN_TEMA),
        "kapak": True,
        "icindekiler": True,
        "icindekiler_derinlik": 2,
        "sayfa_numarasi": "alt_orta",
        "ust_bilgi": True,
        "numarali_basliklar": True,
        "kaynakca": True,
    }


def dogal_dilden_docspec(metin: str, bicim_istegi: dict | None = None) -> dict:
    """Doğal dil + brief.bicim_istegi → DocSpec."""
    spec = docspec_varsayilan()
    if isinstance(bicim_istegi, dict):
        if bicim_istegi.get("sayfa_boyutu"):
            spec["sayfa_boyutu"] = str(bicim_istegi["sayfa_boyutu"]).upper()
        if bicim_istegi.get("renk_temasi") and isinstance(bicim_istegi["renk_temasi"], dict):
            spec["renk_temasi"].update(bicim_istegi["renk_temasi"])
        if bicim_istegi.get("kapak") is not None:
            spec["kapak"] = bool(bicim_istegi["kapak"])
        if bicim_istegi.get("icindekiler") is not None:
            spec["icindekiler"] = bool(bicim_istegi["icindekiler"])
        if bicim_istegi.get("yazi_tipi"):
            spec["yazi_tipi"]["aile"] = str(bicim_istegi["yazi_tipi"])

    n = tr_normalize(metin or "").lower()
    for ad in SAYFA_BOYUTLARI:
        if re.search(rf"\b{ad.lower()}\b", n):
            spec["sayfa_boyutu"] = ad
    if re.search(r"\bkucuk\s*boy|küçük\s*boy", n):
        spec["sayfa_boyutu"] = "A5"
    if re.search(r"\bbuyuk\s*punto|büyük\s*punto", n):
        spec["yazi_tipi"]["boyut"] = 13
    if re.search(r"\bmavi\b", n) and not (bicim_istegi or {}).get("renk_temasi"):
        spec["renk_temasi"] = {
            "ana": "#1a4f8b", "ikincil": "#4a90d9", "vurgu": "#0d2d52", "arka": "#ffffff",
        }
    if re.search(r"\btimes|serif\b", n):
        spec["yazi_tipi"]["aile"] = "DejaVuSerif"
    if re.search(r"\byatay|landscape\b", n):
        spec["yonelim"] = "landscape"
    return spec


def sayfa_kelime_butcesi(spec: dict, sayfa_sayisi: int, gorsel_yogunluk: float = 0.0) -> int:
    """A4 11pt ≈ 475 kelime/sayfa; görsel/kod düşer."""
    w, h = SAYFA_BOYUTLARI.get(spec.get("sayfa_boyutu", "A4"), (210, 297))
    alan_orani = (w * h) / (210 * 297)
    pt = float(spec.get("yazi_tipi", {}).get("boyut") or 11)
    kelime_sayfa = 475 * alan_orani * (11 / max(pt, 8))
    kelime_sayfa *= max(0.4, 1.0 - 0.25 * float(gorsel_yogunluk or 0))
    return int(kelime_sayfa * max(1, int(sayfa_sayisi or 1)))


def kontrast_uygun_mu(hex1: str, hex2: str, min_oran: float = 4.5) -> bool:
    def lum(h):
        h = h.lstrip("#")
        if len(h) != 6:
            return 0.5
        r, g, b = int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255
        def f(c):
            return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
        return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
    l1, l2 = lum(hex1), lum(hex2)
    oran = (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)
    return oran >= min_oran
