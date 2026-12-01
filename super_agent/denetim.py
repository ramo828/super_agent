"""Yazı denetimi A–G (2.15). Deterministik önce; alt_sorular kaynak sayılmaz."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any


def _sid(*parts: str) -> str:
    h = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:10]
    return h


def _shingles(text: str, n: int = 5) -> set[str]:
    toks = re.findall(r"\w+", text.lower())
    return {" ".join(toks[i : i + n]) for i in range(max(0, len(toks) - n + 1))}


def _kaynak_metni(rs) -> str:
    """Yalnızca sources.json + notes/n*.json (kanit içeren). alt_sorular hariç."""
    if rs is None:
        return ""
    pieces = []
    src = rs.root / "sources.json"
    if src.exists():
        try:
            st = src.read_text(encoding="utf-8", errors="replace").strip()
            if st and st != "[]":
                pieces.append(st)
        except Exception:
            pass
    for p in rs.notlari_listele():
        if p.stem == "alt_sorular":
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        if "kanit_alintisi" in txt or "bulgu" in txt or p.stem.startswith("n"):
            pieces.append(txt)
    return "\n".join(pieces)


def tekrar_bulgulari(metin: str, dosya: str = "") -> list[dict]:
    bulgular = []
    cumleler = [c.strip() for c in re.split(r"[.!?]\s+", metin) if len(c.strip()) > 40]
    sayac: dict[str, int] = {}
    for c in cumleler:
        k = re.sub(r"\s+", " ", c.lower())
        sayac[k] = sayac.get(k, 0) + 1
    for k, n in sayac.items():
        if n >= 3:
            bulgular.append({
                "id": f"F-{_sid(k)}",
                "tur": "tekrar",
                "ciddiyet": "kritik",
                "yer": {"dosya": dosya},
                "kanit": k[:120],
                "oneri": "tekrarlayan paragrafı kaldır",
                "adet": n,
            })
    sh = _shingles(metin, 5)
    toks = re.findall(r"\w+", metin.lower())
    if len(toks) > 100 and len(sh) < len(toks) / 20:
        bulgular.append({
            "id": f"F-sh-{_sid(dosya, str(len(sh)))}",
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
        (r"\bAs an AI\b", "meta"),
        (r"\bElbette!\b", "meta"),
    ):
        if re.search(pat, metin, re.I):
            bulgular.append({
                "id": f"E-{_sid(ad, dosya)}",
                "tur": "yer_tutucu" if ad != "meta" else "meta_cumle",
                "ciddiyet": "kritik",
                "yer": {"dosya": dosya},
                "kanit": ad,
                "oneri": "kaldır veya gerçek içerikle değiştir",
            })
    if len(metin.split()) < 30:
        bulgular.append({
            "id": f"D-kisa-{_sid(dosya)}",
            "tur": "cok_kisa",
            "ciddiyet": "major",
            "yer": {"dosya": dosya},
            "kanit": f"kelime={len(metin.split())}",
            "oneri": "bölümü genişlet",
        })
    s = metin.strip()
    if s and len(s) > 80 and s[-1] not in ".!?:;\"'”»)" and not s.endswith("```"):
        son = s.splitlines()[-1].strip() if s.splitlines() else s
        if len(son) > 20 and not re.search(r"[.!?]$", son):
            bulgular.append({
                "id": f"E-kesik-{_sid(dosya)}",
                "tur": "kesik_cikti",
                "ciddiyet": "kritik",
                "yer": {"dosya": dosya},
                "kanit": son[-80:],
                "oneri": "bölümü tamamla",
            })
    return bulgular


def kod_bulgulari(metin: str, dosya: str = "") -> list[dict]:
    """B: derlenmeyen/syntax bozuk python blokları (ağsız, py_compile)."""
    import tempfile, os
    bulgular = []
    for m in re.finditer(r"```(?:python|py)?\n(.*?)```", metin, re.S | re.I):
        kod = m.group(1)
        if not kod.strip():
            continue
        try:
            compile(kod, "<blok>", "exec")
        except SyntaxError as e:
            bulgular.append({
                "id": f"B-syn-{_sid(kod[:40])}",
                "tur": "kod_derlenmiyor",
                "ciddiyet": "kritik",
                "yer": {"dosya": dosya},
                "kanit": str(e)[:120],
                "oneri": "kod bloğunu düzelt",
            })
    return bulgular


def kaynak_dayanak_bulgulari(metin: str, rs=None, dosya: str = "") -> list[dict]:
    """A: alt_sorular kaynak DEĞİL. notes boş + teknik iddia = kritik."""
    bulgular = []
    notes_text = _kaynak_metni(rs)
    urls = re.findall(r"https?://[^\s\)\]]+", metin)
    surumler = re.findall(r"\bv?\d+\.\d+(?:\.\d+)?\b", metin)

    if not notes_text.strip():
        if surumler or urls:
            bulgular.append({
                "id": f"A-kaynaksiz-{_sid(dosya)}",
                "tur": "kaynaksiz_icerik",
                "ciddiyet": "kritik",
                "yer": {"dosya": dosya},
                "kanit": f"surum={surumler[:3]} url={urls[:2]} notes_bos=1",
                "oneri": "kaynak ekle veya iddiayı kaldır",
            })
        return bulgular

    for u in urls:
        if u not in notes_text:
            bulgular.append({
                "id": f"A-url-{_sid(u)}",
                "tur": "dayanaksiz_url",
                "ciddiyet": "major",
                "yer": {"dosya": dosya},
                "kanit": u,
                "oneri": "kaynağa ekle veya kaldır",
            })
    for s in surumler:
        if s not in notes_text and f"v{s}" not in notes_text:
            bulgular.append({
                "id": f"A-ver-{_sid(s, dosya)}",
                "tur": "dayanaksiz_surum",
                "ciddiyet": "kritik",
                "yer": {"dosya": dosya},
                "kanit": s,
                "oneri": "sürümü kaynakla doğrula veya kaldır",
            })
    return bulgular


def kapsam_bulgulari(rs=None, drafts: list | None = None) -> list[dict]:
    """D: iskelet bölümleri eksik mi?"""
    if rs is None:
        return []
    iskelet = rs.root / "iskelet.json"
    if not iskelet.exists():
        return []
    try:
        import json
        bolumler = json.loads(iskelet.read_text(encoding="utf-8")).get("bolumler") or []
    except Exception:
        return []
    mevcut = {p.stem for p in (drafts or list(rs.draftlari_listele()))}
    bulgular = []
    for b in bolumler:
        bid = b.get("id")
        if bid and bid not in mevcut:
            bulgular.append({
                "id": f"D-eksik-{_sid(bid)}",
                "tur": "eksik_bolum",
                "ciddiyet": "kritik",
                "yer": {"dosya": bid},
                "kanit": f"iskelette var, drafts yok: {bid}",
                "oneri": "bölümü yaz",
            })
    return bulgular


def bolum_denetle(metin: str, dosya: str = "", rs=None) -> list[dict]:
    b = []
    b.extend(yer_tutucu_bulgulari(metin, dosya))
    b.extend(tekrar_bulgulari(metin, dosya))
    b.extend(kaynak_dayanak_bulgulari(metin, rs=rs, dosya=dosya))
    b.extend(kod_bulgulari(metin, dosya))
    return b


def yazi_kapisi(
    bulgular: list[dict],
    drafts: list | None = None,
    rs=None,
    sayfa_hedef: int | None = None,
    sayfa_uretilen: int | None = None,
    major_esik: int = 0,
) -> dict:
    # D kapsam
    if rs is not None:
        bulgular = list(bulgular) + kapsam_bulgulari(rs, drafts)
    # D sayfa sapması → kritik (kapıyı kapatır)
    if sayfa_hedef and sayfa_uretilen is not None and sayfa_hedef >= 5:
        tol = max(1, int(sayfa_hedef * 0.15))
        if abs(sayfa_uretilen - sayfa_hedef) > tol:
            bulgular.append({
                "id": f"D-sayfa-{_sid(str(sayfa_hedef), str(sayfa_uretilen))}",
                "tur": "sayfa_iskalandi",
                "ciddiyet": "kritik",
                "yer": {"dosya": "pdf"},
                "kanit": f"hedef={sayfa_hedef} uretilen={sayfa_uretilen}",
                "oneri": "bölüm kelime hedeflerini yeniden dağıt",
                "kategori": "ISKALANDI",
            })
    kritik = sum(1 for x in bulgular if x.get("ciddiyet") == "kritik")
    major = sum(1 for x in bulgular if x.get("ciddiyet") == "major")
    acik = kritik == 0 and major <= major_esik
    return {
        "acik": acik,
        "kritik": kritik,
        "major": major,
        "toplam": len(bulgular),
        "bulgular": bulgular,
        "neden": None if acik else f"kritik={kritik} major={major}",
    }
