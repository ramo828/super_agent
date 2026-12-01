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
        "konu": None,
        "baslik": None,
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



def konu_ve_baslik(brief: dict, istek: str) -> tuple:
    """(konu, baslik). Ham istek ASLA ikisi de olmaz. Tek kelime konu geçerli (Rust, Docker)."""
    import re
    if brief.get("konu"):
        konu = str(brief["konu"]).strip()
        baslik = str(brief.get("baslik") or konu).strip()
        return konu[:80], baslik[:80]

    raw = (istek or "").strip()
    low = raw.lower()
    konu = None
    for ayir in (" hakkında", " üzerine", " ile ilgili", " about ", " on "):
        idx = low.find(ayir)
        if idx > 0:
            par = raw[:idx].strip()
            par = re.sub(r"(?i)^(bana |lütfen |lutfen |please |bir )", "", par).strip()
            if par and par.lower() not in ("kitap", "rapor", "belge", "book", "report", "pdf"):
                konu = par
                break
    if not konu:
        stop = {"yaz", "yazin", "yazın", "olustur", "oluştur", "pdf", "csv", "rapor", "kitap",
                "sayfalik", "sayfalık", "hakkinda", "hakkında", "bana", "lutfen", "lütfen", "please"}
        toks = re.findall(r"[\wçğıöşüÇĞİÖŞÜ]+", raw)
        aday = []
        for t in toks:
            if t.lower() in stop or t.isdigit():
                if aday:
                    break
                continue
            aday.append(t)
            if len(aday) >= 6:
                break
        if aday:
            konu = " ".join(aday)
    if not konu or konu.lower() in ("kitap", "rapor", "belge", "book", "report"):
        o = re.sub(r"(?i)\b(yaz|pdf|sayfa\w*|kitap|rapor|oluştur|olustur)\b", "", brief.get("ozet") or "")
        o = re.sub(r"\s+", " ", o).strip(" ,.-")
        konu = o[:60] if o else (brief.get("gorev_turu") or "genel konu")

    baslik = brief.get("baslik") or konu
    for kir in (" yaz", " pdf", " csv", ", A5", ", a5", " içindekiler", " mavi tema"):
        if kir.lower() in baslik.lower():
            baslik = re.sub(re.escape(kir), "", baslik, flags=re.I).strip(" ,")
    return str(konu)[:80], str(baslik)[:80]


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
    k, bas = konu_ve_baslik(b, istek)
    b["konu"] = k
    b["baslik"] = bas
    return b


def _istege_gore_brief_duzelt(brief: dict, istek: str) -> dict:
    """Keep explicit, machine-detectable requirements from being lost in a valid LLM response."""
    norm = tr_normalize(istek or "").lower()
    sezgisel = sezgisel_brief(istek)
    bicim = brief.setdefault("bicim_istegi", {})

    kitap_istegi = bool(
        re.search(r"\b(kitap|book|handbook|kilavuz)\b", norm)
        and re.search(r"\b(yaz|hazirla|olustur|uret|write|create|generate)\b", norm)
    ) or bool(re.search(r"\b\d+\s*sayfa", norm))
    if kitap_istegi:
        brief["gorev_turu"] = "kitap"
        brief.setdefault("teslim", {})["bicim"] = sezgisel["teslim"]["bicim"]

    if sezgisel.get("gorev_turu") == "veri_cikarimi":
        brief["gorev_turu"] = "veri_cikarimi"
        brief.setdefault("teslim", {})["bicim"] = sezgisel["teslim"]["bicim"]
        if sezgisel.get("kaynaklar"):
            brief["kaynaklar"] = sezgisel["kaynaklar"]

    if sezgisel.get("gorev_turu") == "otomasyon" and sezgisel["zamanlama"].get("var"):
        brief["gorev_turu"] = "otomasyon"
        brief["zamanlama"] = sezgisel["zamanlama"]
        if re.search(r"\bpdf\b", norm):
            brief.setdefault("teslim", {})["bicim"] = "pdf"

    if kitap_istegi:
        if sezgisel["bicim_istegi"].get("sayfa_sayisi") is not None:
            bicim["sayfa_sayisi"] = sezgisel["bicim_istegi"]["sayfa_sayisi"]
        if re.search(r"\ba[45]\b", norm):
            bicim["sayfa_boyutu"] = sezgisel["bicim_istegi"]["sayfa_boyutu"]
        if re.search(r"\bmavi\b", norm):
            bicim["renk_temasi"] = sezgisel["bicim_istegi"]["renk_temasi"]

    research_request = bool(re.search(
        r"\b(?:internet|web|online|çevrimiçi|cevrimici|araştır|arastir|search|research|verify)\b",
        norm,
    ))
    file_request = bool(re.search(
        r"\b(?:pdf|kitap|csv|excel|spreadsheet|download|indir|export)\b|"
        r"\b(?:dosya|file)\s+(?:oluştur|olustur|yaz|kaydet|create|write|save)\b",
        norm,
    ))
    if research_request and not file_request:
        brief["gorev_turu"] = "diger"
        brief.setdefault("teslim", {})["bicim"] = "cevap"
        brief["teslim"]["yol_tercihi"] = None
        brief.setdefault("arastirma", {})["gerekli"] = True
        brief["arastirma"]["dil"] = "en"

    direct_reminder = bool(re.search(r"\b(?:hat[ıi]rlatıcı|hat[ıi]rlat|reminders?)\b", norm))
    project_feature = bool(re.search(r"\b(?:uygulama|program|proje|app|feature|özellik|ozellik)\b", norm))
    if direct_reminder and not project_feature:
        brief["gorev_turu"] = "sistem"
        brief.setdefault("teslim", {})["bicim"] = "cevap"
        brief.setdefault("zamanlama", {})["var"] = False

    return brief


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
                return _istege_gore_brief_duzelt(brief, istek)
            # bir onarım denemesi
            if ham is not None:
                ham2 = llm_fn(
                    sistem + " Önceki çıktı geçersizdi; yalnızca geçerli JSON üret.",
                    f"İstek:\n{istek}\nHatalar: {hatalar}\nÖnceki: {json.dumps(ham, ensure_ascii=False)[:500]}",
                )
                brief2, h2 = brief_dogrula(ham2)
                if brief2 and not h2:
                    return _istege_gore_brief_duzelt(brief2, istek)
        except Exception:
            pass
    return _istege_gore_brief_duzelt(sezgisel_brief(istek), istek)
