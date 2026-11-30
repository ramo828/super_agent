"""Araştırma hattı: alt soru üretimi, not şeması (2.12.0)."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any


def alt_soru_uret_sezgisel(konu: str, hedef_bolumler: list[str] | None = None, adet: int = 12) -> list[dict]:
    """Kullanıcı cümlesini doğrudan arama yapmaz; İngilizce alt sorular üretir."""
    konu = (konu or "topic").strip()
    taban = [
        f"current stable {konu} version and release date",
        f"{konu} official documentation overview",
        f"{konu} core concepts explained",
        f"{konu} best practices {datetime.now().year}",
        f"{konu} common pitfalls and anti-patterns",
        f"{konu} tooling and ecosystem",
        f"{konu} performance considerations",
        f"{konu} security considerations",
        f"{konu} testing strategies",
        f"{konu} real-world production examples",
        f"{konu} comparison with alternatives",
        f"{konu} migration and compatibility notes",
        f"{konu} concurrency and async patterns",
        f"{konu} packaging and distribution",
        f"{konu} error handling patterns",
        f"{konu} configuration and environment",
    ]
    if hedef_bolumler:
        for b in hedef_bolumler[:8]:
            taban.append(f"{konu} {b} explained with examples")
    sonuc = []
    for i, q in enumerate(taban[:max(8, min(adet, 20))]):
        sonuc.append({
            "id": f"q{i+1}",
            "alt_soru": q,
            "sorgular": [q, f"site:docs {q}", f"{konu} official {q.split(konu)[-1].strip()}"],
        })
    return sonuc


def not_olustur(alt_soru: str, bulgu: str, kanit: str, url: str, sayfa_tarihi: str | None = None) -> dict:
    return {
        "alt_soru": alt_soru,
        "bulgu": bulgu,
        "kanit_alintisi": " ".join((kanit or "").split()[:25]),
        "url": url,
        "erisim_tarihi": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "sayfa_tarihi": sayfa_tarihi,
        "eski_olabilir": False,
    }


def tazelik_etiketle(not_: dict, ay_esik: int = 12) -> dict:
    """12 aydan eski kaynaklara etiket."""
    t = not_.get("sayfa_tarihi") or ""
    m = re.match(r"(\d{4})", t)
    if m:
        yas = datetime.now().year - int(m.group(1))
        if yas * 12 >= ay_esik:
            not_["eski_olabilir"] = True
    return not_
