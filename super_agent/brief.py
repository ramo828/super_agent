"""LLM-önce niyet anlama / brief (2.12.0). Regex yalnızca yedek."""
from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

BRIEF_SCHEMA_ANAHTARLAR = {
    "gorev_turu", "teslim", "bicim_istegi", "kaynaklar", "zamanlama",
    "arastirma", "varsayimlar", "bloke_belirsizlikler", "ozet",
}
GOREV_TURLERI = {
    "kitap", "rapor", "veri_cikarimi", "otomasyon", "kod_projesi", "sistem", "sohbet", "diger",
}


def tr_normalize(metin: str) -> str:
    """Türkçe diakritik → ASCII benzeri (hakkinda, sayfalik)."""
    if not metin:
        return ""
    # özel TR eşlemeler
    tablo = str.maketrans({
        "ç": "c", "Ç": "C", "ğ": "g", "Ğ": "G", "ı": "i", "İ": "I",
        "ö": "o", "Ö": "O", "ş": "s", "Ş": "S", "ü": "u", "Ü": "U",
    })
    s = metin.translate(tablo)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s


def _varsayilan_brief(istek: str) -> dict:
    return {
        "gorev_turu": "diger",
        "teslim": {"bicim": "md", "yol_tercihi": None},
        "bicim_istegi": {
            "sayfa_sayisi": None, "sayfa_boyutu": "A4", "yazi_tipi": None,
            "renk_temasi": None, "gorsel": False, "gorsel_yogunlugu": 0,
            "kapak": True, "icindekiler": True,
        },
        "kaynaklar": [],
        "zamanlama": {"var": False, "ifade": None, "saat_dilimi": None},
        "arastirma": {"gerekli": False, "dil": "en"},
        "varsayimlar": [],
        "bloke_belirsizlikler": [],
        "ozet": (istek or "")[:200],
    }


def brief_dogrula(ham: Any) -> tuple[dict | None, list[str]]:
    """Şema doğrulama; (brief, hatalar)."""
    hatalar = []
    if not isinstance(ham, dict):
        return None, ["brief dict değil"]
    b = _varsayilan_brief(str(ham.get("ozet") or ""))
    tur = ham.get("gorev_turu")
    if tur not in GOREV_TURLERI:
        hatalar.append(f"geçersiz gorev_turu: {tur}")
    else:
        b["gorev_turu"] = tur
    if isinstance(ham.get("teslim"), dict):
        b["teslim"].update({k: v for k, v in ham["teslim"].items() if k in ("bicim", "yol_tercihi")})
    if isinstance(ham.get("bicim_istegi"), dict):
        b["bicim_istegi"].update(ham["bicim_istegi"])
    if isinstance(ham.get("kaynaklar"), list):
        b["kaynaklar"] = ham["kaynaklar"]
    if isinstance(ham.get("zamanlama"), dict):
        b["zamanlama"].update(ham["zamanlama"])
    if isinstance(ham.get("arastirma"), dict):
        b["arastirma"].update(ham["arastirma"])
    if isinstance(ham.get("varsayimlar"), list):
        b["varsayimlar"] = ham["varsayimlar"]
    if isinstance(ham.get("bloke_belirsizlikler"), list):
        b["bloke_belirsizlikler"] = ham["bloke_belirsizlikler"]
    if ham.get("ozet"):
        b["ozet"] = str(ham["ozet"])[:300]
    if hatalar and tur not in GOREV_TURLERI:
        return None, hatalar
    return b, hatalar


def sezgisel_brief(istek: str) -> dict:
    """Regex yedek — LLM yok/başarısızken."""
    b = _varsayilan_brief(istek)
    n = tr_normalize(istek or "").lower()
    t = (istek or "").lower()

    if re.search(r"\b(kitap|book|handbook|kilavuz|kılavuz)\b", n) or re.search(r"\b\d+\s*sayfa", n):
        b["gorev_turu"] = "kitap"
        b["teslim"]["bicim"] = "pdf"
        b["arastirma"]["gerekli"] = True
        b["arastirma"]["dil"] = "en"
        m = re.search(r"(\d+)\s*sayfa", n)
        if m:
            b["bicim_istegi"]["sayfa_sayisi"] = int(m.group(1))
        if re.search(r"\ba5\b", n):
            b["bicim_istegi"]["sayfa_boyutu"] = "A5"
        if re.search(r"\bgorsel|görsel|resim|diagram\b", n):
            b["bicim_istegi"]["gorsel"] = True
            b["bicim_istegi"]["gorsel_yogunlugu"] = 1

    elif re.search(r"\b(csv|tablo|cikar|scrape|extract)\b", n) and re.search(r"(url|https?://|site|makale|html|sayfa)", n):
        b["gorev_turu"] = "veri_cikarimi"
        b["teslim"]["bicim"] = "csv"
        urls = re.findall(r"https?://[^\s]+", istek or "")
        b["kaynaklar"] = urls

    elif re.search(r"\b(her\s+gun|her\s+gün|her\s+sabah|cron|zamanla|schedule|09:00|9'da|9 da)\b", n):
        b["gorev_turu"] = "otomasyon"
        b["zamanlama"] = {"var": True, "ifade": "her gün 09:00", "saat_dilimi": None}
        if re.search(r"\bpdf\b", n):
            b["teslim"]["bicim"] = "pdf"
        m = re.search(r"(\d{1,2})[:\.](\d{2})", n)
        if m:
            b["zamanlama"]["ifade"] = f"her gün {int(m.group(1)):02d}:{m.group(2)}"
        elif re.search(r"\b(sabah\s*)?9\b", n):
            b["zamanlama"]["ifade"] = "her gün 09:00"

    elif re.search(r"\b(nmap|airodump|pentest|tcpdump|tara|izle)\b", n):
        b["gorev_turu"] = "sistem"

    elif re.search(r"\b(proje|uygulama|kodla|yazilim|yazılım|fastapi|flask)\b", n):
        b["gorev_turu"] = "kod_projesi"
        b["teslim"]["bicim"] = "script"

    elif re.search(r"\b(rapor|report)\b", n):
        b["gorev_turu"] = "rapor"
        b["teslim"]["bicim"] = "pdf"
        b["arastirma"]["gerekli"] = True

    # renk / font ipuçları
    if re.search(r"\bmavi\b", n):
        b["bicim_istegi"]["renk_temasi"] = {"ana": "#1a4f8b", "ikincil": "#4a90d9", "vurgu": "#0d2d52", "arka": "#ffffff"}
    if re.search(r"\bkucuk\s*boy|küçük\s*boy|a5\b", n):
        b["bicim_istegi"]["sayfa_boyutu"] = "A5"

    b["ozet"] = (istek or "")[:200]
    return b


def brief_cikar(istek: str, llm_fn=None) -> dict:
    """Önce LLM (varsa), şema doğrula, gerekirse bir onarım, sonra sezgisel yedek."""
    norm = tr_normalize(istek)
    if llm_fn is None:
        try:
            from .llm import ollama_chat, json_cikar
            from . import config as cfg

            def llm_fn(prompt_sys, prompt_user):
                msg = ollama_chat(
                    cfg.PLANNER_MODEL,
                    [{"role": "system", "content": prompt_sys}, {"role": "user", "content": prompt_user}],
                    temperature=0.1, json_modu=True,
                )
                return json_cikar(msg.get("content") or "", (dict,))
        except Exception:
            llm_fn = None

    sistem = (
        "Görev brief'i çıkar. YALNIZCA JSON döndür. Alanlar: "
        "gorev_turu (kitap|rapor|veri_cikarimi|otomasyon|kod_projesi|sistem|sohbet|diger), "
        "teslim:{bicim,yol_tercihi}, bicim_istegi:{sayfa_sayisi,sayfa_boyutu,yazi_tipi,renk_temasi,gorsel,gorsel_yogunlugu,kapak,icindekiler}, "
        "kaynaklar:[], zamanlama:{var,ifade,saat_dilimi}, arastirma:{gerekli,dil}, "
        "varsayimlar:[], bloke_belirsizlikler:[], ozet. "
        "Araştırma varsayılan dil 'en'. Belirsiz kritik noktaları bloke_belirsizlikler'e yaz."
    )
    if llm_fn:
        try:
            ham = llm_fn(sistem, f"İstek:\n{istek}\n\nNormalize:\n{norm}")
            brief, hatalar = brief_dogrula(ham)
            if brief and not hatalar:
                return brief
            # bir onarım denemesi
            if ham is not None:
                ham2 = llm_fn(
                    sistem + " Önceki çıktı geçersizdi; yalnızca geçerli JSON üret.",
                    f"İstek:\n{istek}\nHatalar: {hatalar}\nÖnceki: {json.dumps(ham, ensure_ascii=False)[:500]}",
                )
                brief2, h2 = brief_dogrula(ham2)
                if brief2 and not h2:
                    return brief2
        except Exception:
            pass
    return sezgisel_brief(istek)
