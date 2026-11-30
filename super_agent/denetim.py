"""Yazı denetimi A–G (2.14). Deterministik kurallar önce; LLM yargı kanıt sayılmaz."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any


def _shingles(text: str, n: int = 5) -> set[str]:
    toks = re.findall(r"\w+", text.lower())
    return {" ".join(toks[i : i + n]) for i in range(max(0, len(toks) - n + 1))}


def tekrar_bulgulari(metin: str, dosya: str = "") -> list[dict]:
    """F: aynı cümle ≥3 veya yüksek shingle tekrarı."""
    bulgular = []
    cumleler = [c.strip() for c in re.split(r"[.!?]\s+", metin) if len(c.strip()) > 40]
    sayac: dict[str, int] = {}
    for c in cumleler:
        k = re.sub(r"\s+", " ", c.lower())
        sayac[k] = sayac.get(k, 0) + 1
    for k, n in sayac.items():
        if n >= 3:
            bulgular.append({
                "id": f"F-rep-{hash(k) % 9999}",
                "tur": "tekrar",
                "ciddiyet": "kritik",
                "yer": {"dosya": dosya},
                "kanit": k[:120],
                "oneri": "tekrarlayan paragrafı kaldır veya yeniden yaz",
                "adet": n,
            })
    # shingle oranı
    sh = list(_shingles(metin, 5))
    if len(sh) > 20:
        # basit: çok kısa unique shingle seti
        toks = re.findall(r"\w+", metin.lower())
        if len(toks) > 100 and len(sh) < len(toks) / 20:
            bulgular.append({
                "id": "F-shingle",
                "tur": "tekrar_yogun",
                "ciddiyet": "kritik",
                "yer": {"dosya": dosya},
                "kanit": f"unique_shingle={len(sh)} token={len(toks)}",
                "oneri": "içerik çeşitlendir",
            })
    return bulgular


def yer_tutucu_bulgulari(metin: str, dosya: str = "") -> list[dict]:
    bulgular = []
    for pat, ad in (
        (r"\bTODO\b", "TODO"),
        (r"\bLorem ipsum\b", "Lorem"),
        (r"\[buraya[^\]]*\]", "yer_tutucu"),
        (r"RunStore drafts altına yazılır", "sablon_imza"),
        (r"deterministik taslak", "sablon_imza"),
        (r"kalan kısım aynı", "yer_tutucu"),
    ):
        if re.search(pat, metin, re.I):
            bulgular.append({
                "id": f"E-{ad}",
                "tur": "yer_tutucu",
                "ciddiyet": "kritik",
                "yer": {"dosya": dosya},
                "kanit": ad,
                "oneri": "yer tutucuyu gerçek içerikle değiştir",
            })
    if len(metin.split()) < 30:
        bulgular.append({
            "id": "D-kisa",
            "tur": "cok_kisa",
            "ciddiyet": "major",
            "yer": {"dosya": dosya},
            "kanit": f"kelime={len(metin.split())}",
            "oneri": "bölümü genişlet",
        })
    # kesik son
    s = metin.strip()
    if s and len(s) > 80 and s[-1] not in ".!?:;\"'”»)" and not s.endswith("```"):
        # son satır çok kısa ve noktasız
        son = s.splitlines()[-1].strip() if s.splitlines() else s
        if len(son) > 20 and not re.search(r"[.!?]$", son):
            bulgular.append({
                "id": "E-kesik",
                "tur": "kesik_cikti",
                "ciddiyet": "kritik",
                "yer": {"dosya": dosya},
                "kanit": son[-80:],
                "oneri": "bölümü tamamla",
            })
    return bulgular


def kaynak_dayanak_bulgulari(metin: str, rs=None, dosya: str = "") -> list[dict]:
    """A: sayı/sürüm/URL notes ile eşleşmeli — notes yoksa kaynaksız major/kritik."""
    bulgular = []
    urls = re.findall(r"https?://[^\s\)\]]+", metin)
    surumler = re.findall(r"\bv?\d+\.\d+(\.\d+)?\b", metin)
    notes_text = ""
    if rs is not None:
        for p in rs.notlari_listele():
            try:
                notes_text += p.read_text(encoding="utf-8", errors="replace")
            except Exception:
                pass
        src = rs.root / "sources.json"
        if src.exists():
            notes_text += src.read_text(encoding="utf-8", errors="replace")
    for u in urls:
        if u not in notes_text and "example.com" not in u:
            bulgular.append({
                "id": f"A-url-{hash(u)%9999}",
                "tur": "dayanaksiz_url",
                "ciddiyet": "major",
                "yer": {"dosya": dosya},
                "kanit": u,
                "oneri": "kaynağa ekle veya kaldır",
            })
    # notes tamamen boşsa ve teknik iddia varsa
    if not notes_text.strip() and (surumler or urls):
        bulgular.append({
            "id": "A-kaynaksiz",
            "tur": "kaynaksiz_icerik",
            "ciddiyet": "major",
            "yer": {"dosya": dosya},
            "kanit": "sources/notes boş",
            "oneri": "araştırma yap veya kaynaksız etiketle",
        })
    return bulgular


def bolum_denetle(metin: str, dosya: str = "", rs=None) -> list[dict]:
    b = []
    b.extend(yer_tutucu_bulgulari(metin, dosya))
    b.extend(tekrar_bulgulari(metin, dosya))
    b.extend(kaynak_dayanak_bulgulari(metin, rs=rs, dosya=dosya))
    return b


def yazi_kapisi(
    bulgular: list[dict],
    drafts: list | None = None,
    rs=None,
    sayfa_hedef: int | None = None,
    major_esik: int = 0,
) -> dict:
    kritik = sum(1 for x in bulgular if x.get("ciddiyet") == "kritik")
    major = sum(1 for x in bulgular if x.get("ciddiyet") == "major")
    acik = kritik == 0 and major <= major_esik
    return {
        "acik": acik,
        "kritik": kritik,
        "major": major,
        "toplam": len(bulgular),
        "neden": None if acik else f"kritik={kritik} major={major}",
    }
