"""CSV yazma ve yapısal çıkarım yardımcıları (2.12.0)."""
from __future__ import annotations

import csv
import re
import unicodedata
from pathlib import Path

from .guvenlik import yol_guvenli


def _norm_isim(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"\b(dr|prof|mr|mrs|ms)\.?\s+", "", s, flags=re.I)
    return re.sub(r"\s+", " ", s).strip().lower()


def kanit_eslesiyor_mu(kanit: str, kaynak: str) -> bool:
    """Halüsinasyon koruması: kanıt alıntısı kaynak parçada (normalize) geçmeli."""
    if not kanit or not kaynak:
        return False
    def n(x):
        x = unicodedata.normalize("NFKD", x).lower()
        x = "".join(c for c in x if not unicodedata.combining(c))
        return re.sub(r"\s+", " ", x).strip()
    return n(kanit) in n(kaynak)


def satir_dogrula(satir: dict, kaynak_parca: str, zorunlu: list[str] | None = None) -> tuple[bool, str]:
    zorunlu = zorunlu or ["isim"]
    for z in zorunlu:
        if not satir.get(z):
            return False, f"eksik alan: {z}"
    kanit = satir.get("kanit_alintisi") or ""
    if kanit and not kanit_eslesiyor_mu(kanit, kaynak_parca):
        return False, "kanit kaynakta yok"
    return True, "ok"


def csv_yaz(yol: str | Path, satirlar: list[dict], kolonlar: list[str] | None = None,
            ayrac: str = ",", kodlama: str = "utf-8-sig") -> dict:
    try:
        yol = yol_guvenli(yol, yazma=True)
    except PermissionError as exc:
        return {"basarili": False, "hata": str(exc)}
    yol.parent.mkdir(parents=True, exist_ok=True)
    if not satirlar and not kolonlar:
        return {"basarili": False, "hata": "boş veri"}
    kolonlar = kolonlar or list(satirlar[0].keys())
    with open(yol, "w", encoding=kodlama, newline="") as f:
        w = csv.DictWriter(f, fieldnames=kolonlar, delimiter=ayrac, extrasaction="ignore",
                           quoting=csv.QUOTE_MINIMAL)
        w.writeheader()
        for s in satirlar:
            w.writerow({k: s.get(k, "") for k in kolonlar})
    return {"basarili": True, "dosya": str(yol), "satir": len(satirlar), "kolonlar": kolonlar}


def birlestir_satirlar(satirlar: list[dict], anahtar: str = "isim") -> list[dict]:
    """İsim normalizasyonu + yakın tekrar birleştirme."""
    buckets: dict[str, dict] = {}
    for s in satirlar:
        k = _norm_isim(str(s.get(anahtar) or ""))
        if not k:
            continue
        if k not in buckets:
            buckets[k] = dict(s)
        else:
            for field, val in s.items():
                if val and not buckets[k].get(field):
                    buckets[k][field] = val
    return list(buckets.values())
