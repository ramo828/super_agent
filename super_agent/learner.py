"""Öğrenme: her konuşma turundan, koddan, araç sonucundan, hatadan ve dokümandan kalıcı bilgi çıkarır.

Varsayılan öğrenme sezgiseldir (LLM çağırmaz, hızlıdır). LLM_OGRENME=True veya /ogren ile
LLM tabanlı bilgi damıtma da yapılabilir.
"""
import json
import logging
import math
import os
import re
from collections import Counter
from pathlib import Path

from . import knowledge as kb
from . import config
from .memory import ozet_cikar

_LOGGER = logging.getLogger(__name__)
URL_RE = re.compile(r"https?://[^\s)>\]\"']+")
KOD_RE = re.compile(r"```([\w+#.-]*)\n(.*?)```", re.DOTALL)
# 2.9.0: yalnızca AÇIK kalıcı tercih ifadeleri. Eskiden "olsun/kullan/önemli" da vardı ve
# "arayüzde bir buton olsun" gibi GÖREVE ÖZGÜ cümleler kalıcı 'tercih' olarak kaydedilip sonraki projeleri bozuyordu.
TERCIH_RE = re.compile(
    r"\b(her zaman|hiçbir zaman|hicbir zaman|bundan sonra|bundan böyle|genelde|tercih(?:im)?|severim|sevmiyorum)\b", re.IGNORECASE)
ACIK_RE = re.compile(r"(?:unutma|hatırla|aklında tut|not al|kaydet)\s*[:,\-]?\s*(.+)", re.IGNORECASE | re.DOTALL)
ISIM_RE = re.compile(r"\b(?:benim adım|adım|ismim)\s+([A-ZÇĞİÖŞÜa-zçğıöşü]{2,20})", re.IGNORECASE)
_SECRET_PATTERNS = (
    re.compile(r"(?im)(-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----)", re.DOTALL),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(
        r"""(?i)(["']?[A-Z0-9_-]*(?:API[_-]?KEY|ACCESS[_-]?KEY|REFRESH[_-]?TOKEN|"""
        r"""CLIENT[_-]?SECRET|SECRET|TOKEN|PASSWORD|PASSWD|CREDENTIALS|JWT)[A-Z0-9_-]*["']?"""
        r"""\s*[:=]\s*["']?)[^"'\s,;}{]+"""
    ),
    re.compile(r"(?i)([?&](?:key|api[_-]?key|token|access[_-]?token|password|secret)=)[^&\s]+"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
    re.compile(r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{8,}"),
    re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE),
)
_OPAQUE_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z0-9_+/=-]{40,})(?![A-Za-z0-9_])")


def _high_entropy_token(value: str) -> bool:
    counts = Counter(value)
    entropy = -sum(
        (count / len(value)) * math.log2(count / len(value))
        for count in counts.values()
    )
    return entropy >= 4.0


def _redact_sensitive(text: str) -> str:
    redacted = str(text or "")
    for pattern in _SECRET_PATTERNS:
        redacted = pattern.sub("[REDACTED]", redacted)
    return _OPAQUE_TOKEN_RE.sub(
        lambda match: "[REDACTED]" if _high_entropy_token(match.group(1)) else match.group(1),
        redacted,
    )


def _redact_value(value):
    if isinstance(value, str):
        return _redact_sensitive(value)
    if isinstance(value, dict):
        return {key: _redact_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    return value


def _aktif() -> bool:
    return config.ENABLE_LEARNING and os.getenv("SUPER_AGENT_NO_LEARN", "").strip().lower() not in {
        "1", "true", "yes", "on",
    }


def _cumleler(metin: str) -> list[str]:
    return [c.strip() for c in re.split(r"(?<=[.!?\n])\s+", metin) if 8 < len(c.strip()) < 300]


def kod_ogren(metin: str, kaynak: str, session: str | None = None, importance: float = 1.0) -> int:
    """Metindeki ``` kod bloklarını özetleyip saklar. Döner: saklanan blok sayısı."""
    n = 0
    for dil, kod in KOD_RE.findall(metin or ""):
        kod = kod.strip()
        if len(kod) < 30:
            continue
        ozet = ozet_cikar(Path(f"x.{dil or 'txt'}" if dil != "python" else "x.py"), kod)
        icerik = f"{ozet}\n{kod[:1200]}"
        if kb.ekle("kod", icerik, title=f"{dil or 'kod'} parçası", source=kaynak, session=session,
                   tags=" ".join(kb.anahtar_kelimeler(kod, 5)), importance=importance):
            n += 1
    return n


def tur_ogren(role: str, content: str, session_id: str | None, meta: dict | None = None) -> None:
    """Her konuşma turunda çağrılır: olayı kaydeder ve içinden tercih/isim/URL/kod çıkarır."""
    if not _aktif() or not (content or "").strip():
        return
    content = _redact_sensitive(content)
    try:
        rol_ad = "Kullanıcı" if role == "user" else "Agent"
        etiket = " ".join(kb.anahtar_kelimeler(content, 6))
        kb.ekle("olay", f"{rol_ad}: {content.strip()[:1500]}", source=f"oturum:{session_id}",
                tags=etiket, session=session_id, importance=0.8)
        kod_ogren(content, f"oturum:{session_id}", session_id)
        for url in dict.fromkeys(URL_RE.findall(content)):
            kb.ekle("kaynak", f"Görülen bağlantı: {url}", source=url, session=session_id, importance=0.7)
        if role != "user":
            return
        m = ACIK_RE.search(content)
        if m:
            kb.ekle("bilgi", m.group(1).strip()[:500], title="Kullanıcı notu", source="kullanıcı",
                    session=session_id, importance=3.0, tags=" ".join(kb.anahtar_kelimeler(m.group(1), 5)))
        for c in _cumleler(KOD_RE.sub("", content)):
            if TERCIH_RE.search(c):
                kb.ekle("tercih", c, source="kullanıcı", session=session_id, importance=2.0,
                        tags=" ".join(kb.anahtar_kelimeler(c, 5)))
        m = ISIM_RE.search(content)
        if m:
            kb.ekle("bilgi", f"Kullanıcının adı {m.group(1)}.", title="Kullanıcı", source="kullanıcı",
                    session=session_id, importance=3.0, anahtar="kullanici_adi")
    except Exception:
        _LOGGER.exception("Conversation learning failed.")
        pass


def arac_sonucu_ogren(ad: str, args: dict, sonuc: str, sure: float, session_id: str | None = None) -> None:
    """Her araç çağrısından sonra: başarı ölçümü + hata dersi + yazılan kodun özeti."""
    args = _redact_value(args or {})
    sonuc = _redact_sensitive(sonuc or "")
    try:
        arac_sonucu_skorla(ad, args or {}, sonuc or "", session_id)
    except Exception:
        _LOGGER.exception("Tool result scoring failed.")
    if not _aktif():
        return
    try:
        try:
            veri = json.loads(sonuc)
        except Exception:
            veri = {}
        hata = veri.get("hata") if isinstance(veri, dict) else None
        cikis = veri.get("cikis_kodu") if isinstance(veri, dict) else None
        basarili = not hata and cikis in (None, 0)
        kb.olcum_ekle("arac", ad, sure, basarili)
        if not basarili:
            neden = hata or (veri.get("stderr") or "")[:300]
            komut = args.get("komut") or args.get("dosya_yolu") or args.get("url") or ""
            kb.ekle("ders", f"{ad}({str(komut)[:150]}) başarısız oldu: {str(neden)[:300]}",
                    title="Araç hatası", source=ad, session=session_id, importance=1.5,
                    tags=" ".join(kb.anahtar_kelimeler(f"{ad} {komut} {neden}", 6)))
        elif ad == "dosya_yaz" and args.get("dosya_yolu"):
            yol = Path(args["dosya_yolu"]).expanduser()
            try:
                metin = yol.resolve().read_text(encoding="utf-8", errors="replace")
            except Exception:
                _LOGGER.exception("Could not read the file for learning; using provided write content.")
                metin = args.get("icerik", "")
            icerik = f"{ozet_cikar(yol, metin)}\n{metin[:800]}"
            kb.ekle("kod", icerik, title=yol.name, source=str(args["dosya_yolu"]), session=session_id,
                    importance=1.3, anahtar=f"kod:{yol.resolve()}",
                    tags=" ".join(kb.anahtar_kelimeler(metin, 6)))
    except Exception:
        _LOGGER.exception("Tool result learning failed.")
        pass


def dokuman_ogren(kaynak: str, metin: str, baslik: str = "", kod_bloklari: list[str] | None = None,
                  tur: str = "dokuman", importance: float = 1.0, konu: str = "", maks_parca: int = 400) -> dict:
    """Bir makale/doküman/web sayfasını parçalayıp bilgi tabanına işler (kod örnekleriyle birlikte)."""
    if not _aktif():
        return {"parca": 0, "kod": 0}
    kaynak = _redact_sensitive(kaynak)
    metin = _redact_sensitive(metin)
    baslik = _redact_sensitive(baslik)
    konu = _redact_sensitive(konu)
    parca = 0
    etiket_konu = konu.strip()
    for i, p in enumerate(kb.parcala(metin)[:maks_parca]):
        if kb.ekle(tur, p, title=baslik or kaynak, source=kaynak, importance=importance,
                   tags=f"{etiket_konu} {' '.join(kb.anahtar_kelimeler(p, 5))}".strip()):
            parca += 1
    kod = 0
    for blok in (kod_bloklari or [])[:80]:
        blok = _redact_sensitive(blok).strip()
        if len(blok) < 8:
            continue
        if kb.ekle("kod_ornegi", blok[:1500], title=baslik or kaynak, source=kaynak,
                   importance=max(importance, 1.3), tags=f"{etiket_konu} {' '.join(kb.anahtar_kelimeler(blok, 5))}".strip()):
            kod += 1
    if parca or kod:
        kb.bakim()
    return {"parca": parca, "kod": kod}


def ozet_cikar_sezgisel(metin: str, baslik: str = "", cumle: int = 5) -> str:
    """LLM'siz çıkarımsal özet: en bilgi yoğun (anahtar kelime sıklığı) cümleler."""
    cs = _cumleler(metin)[:400]
    if not cs:
        return ""
    sayac: dict[str, int] = {}
    for t in kb.jetonlar(metin):
        if len(t) > 3:
            sayac[t] = sayac.get(t, 0) + 1
    skorlu = []
    for idx, c in enumerate(cs):
        jt = [t for t in kb.jetonlar(c) if len(t) > 3]
        if jt:
            skorlu.append((sum(sayac.get(t, 0) for t in set(jt)) / (len(jt) ** 0.5) + (2 if idx < 3 else 0), idx, c))
    en_iyi = sorted(sorted(skorlu, reverse=True)[:cumle], key=lambda x: x[1])
    return " ".join(c for _, _, c in en_iyi)


def gorev_ogren(istek: str, sonuc: str, adimlar: list[dict], basarili: bool, sure: float,
                session_id: str | None = None, dogrulandi: bool = True) -> None:
    """Görev bitince: sonuç özeti, başarılı yöntem (plan) veya başarısızlık dersi saklar."""
    if not _aktif():
        return
    istek = _redact_sensitive(istek)
    sonuc = _redact_sensitive(sonuc)
    adimlar = _redact_value(adimlar)
    try:
        kb.olcum_ekle("gorev", istek[:80], sure, basarili)
        etiket = " ".join(kb.anahtar_kelimeler(istek, 6))
        kb.ekle("gorev", f"İstek: {istek[:300]} | Sonuç ({'başarılı' if basarili else 'başarısız'}): {sonuc[:300]}",
                source=f"oturum:{session_id}", session=session_id, tags=etiket, importance=1.0)
        if basarili and dogrulandi and len(adimlar) >= 2:  # 2.9.0: doğrulanmamış plan 'işe yarayan yöntem' olmaz
            plan = " → ".join(a.get("aciklama", "")[:80] for a in adimlar[:10])
            kb.ekle("yontem", f"'{istek[:150]}' için işe yarayan plan: {plan}", source=f"oturum:{session_id}",
                    session=session_id, tags=etiket, importance=1.5)
        elif not basarili and adimlar:
            son = adimlar[-1]
            kb.ekle("ders", f"'{istek[:120]}' işinde '{son.get('aciklama', '')[:120]}' adımı başarısız oldu: "
                            f"{son.get('ozet', '')[:250]}", title="Başarısız görev", source=f"oturum:{session_id}",
                    session=session_id, tags=etiket, importance=1.5)
        if config.LLM_OGRENME:
            llm_ile_damitla(f"Kullanıcı: {istek}\nAgent: {sonuc}", session_id)
    except Exception:
        _LOGGER.exception("Task learning failed.")
        pass


def llm_ile_damitla(metin: str, session_id: str | None = None) -> list[str]:
    """LLM ile metinden kalıcı, tekrar kullanılabilir bilgiler çıkarır ve saklar."""
    if not _aktif():
        return []
    metin = _redact_sensitive(metin)
    from .llm import ollama_chat
    mesajlar = [
        {"role": "system", "content": "Verilen konuşma/metinden gelecekte işe yarayacak KALICI bilgileri çıkar: "
         "kullanıcı tercihleri, proje gerçekleri, teknik kurallar, öğrenilen dersler. "
         "Her satıra bir bilgi yaz, en fazla 6 satır, kısa Türkçe cümleler. Bilgi yoksa sadece YOK yaz."},
        {"role": "user", "content": metin[:3500]},
    ]
    try:
        yanit = ollama_chat(config.OGRENME_MODELI, mesajlar, temperature=0.1, num_predict=300).get("content", "")
    except Exception:
        _LOGGER.exception("Distillation model request failed.")
        return []
    bilgiler = []
    for satir in yanit.splitlines():
        satir = re.sub(r"^[\-\*\d.\)\s]+", "", satir).strip()
        if len(satir) > 15 and satir.upper() != "YOK":
            if kb.ekle("bilgi", satir[:300], title="Damıtılmış bilgi", source=f"oturum:{session_id}",
                       session=session_id, importance=1.8, tags=" ".join(kb.anahtar_kelimeler(satir, 5))):
                bilgiler.append(satir)
    return bilgiler[:6]


def hafiza_baglami(sorgu: str, session_id: str | None = None, son_tur_zamani: str | None = None,
                   maks_karakter: int | None = None) -> str:
    """Planlayıcı/adım prompt'una eklenecek bağlam; ders/yontem/bilgi öncelikli."""
    if not _aktif() or not sorgu:
        return ""
    haric = (session_id, son_tur_zamani) if session_id and son_tur_zamani else None
    limit = maks_karakter or config.MEMORY_CONTEXT_CHARS
    # Önce çözüm kalıpları
    onemli = kb.baglam_metni(
        sorgu, k=max(4, config.MEMORY_TOP_K // 2),
        maks_karakter=limit // 2,
        kinds=("ders", "yontem", "bilgi", "kod_ornegi"),
        haric_son_olaylar=haric,
    )
    genel = kb.baglam_metni(
        sorgu, k=config.MEMORY_TOP_K,
        maks_karakter=limit - len(onemli),
        haric_son_olaylar=haric,
    )
    parcalar = [p for p in (onemli, genel) if p]
    return "\n".join(parcalar)[:limit]


# --- Pekistirmeli ogrenme skorlari (2.9.4) ---
_SKOR_DOSYA = Path(getattr(config, "SESSIONS_DIR", Path("sessions"))) / "strateji_skor.json"


def _skor_yukle() -> dict:
    try:
        if _SKOR_DOSYA.is_file():
            return json.loads(_SKOR_DOSYA.read_text(encoding="utf-8"))
    except Exception:
        _LOGGER.exception("Strategy score load failed.")
        pass
    return {"strateji": {}, "toplam_odul": 0, "toplam_ceza": 0}


def _skor_kaydet(d: dict) -> None:
    try:
        _SKOR_DOSYA.parent.mkdir(parents=True, exist_ok=True)
        _SKOR_DOSYA.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        _LOGGER.exception("Strategy score save failed.")
        pass


def odul_ceza(anahtar: str, puan: int, neden: str = "", session_id: str | None = None) -> float:
    if not anahtar:
        return 0.0
    d = _skor_yukle()
    st = d.setdefault("strateji", {})
    kayit = st.setdefault(anahtar, {"skor": 0.0, "n": 0, "son_neden": ""})
    kayit["skor"] = float(kayit.get("skor") or 0) + int(puan)
    kayit["n"] = int(kayit.get("n") or 0) + 1
    kayit["son_neden"] = (neden or "")[:200]
    if puan >= 0:
        d["toplam_odul"] = int(d.get("toplam_odul") or 0) + puan
    else:
        d["toplam_ceza"] = int(d.get("toplam_ceza") or 0) + abs(puan)
    _skor_kaydet(d)
    try:
        if puan != 0:
            kb.ekle(
                "ders" if puan < 0 else "yontem",
                f"skor {puan:+d} [{anahtar}]: {neden}"[:400],
                source="odul_ceza",
                session=session_id,
                importance=1.5 if puan < 0 else 1.0,
                tags=anahtar,
            )
    except Exception:
        _LOGGER.exception("Strategy score note persistence failed.")
        pass
    return float(kayit["skor"])


def strateji_skoru(anahtar: str) -> float:
    d = _skor_yukle()
    return float((d.get("strateji") or {}).get(anahtar, {}).get("skor") or 0)


def arac_sonucu_skorla(ad: str, args: dict, sonuc: str, session_id: str | None = None) -> None:
    import json as _json
    s = sonuc if isinstance(sonuc, str) else str(sonuc)
    try:
        data = _json.loads(s) if s.strip().startswith("{") else {}
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    if data.get("ikili_koruma") or (data.get("hata") and "ikili" in str(data.get("hata")).lower()):
        odul_ceza("ikili_metin_yazma", -3, str(data.get("hata"))[:120], session_id)
    if data.get("hata") and "literal" in str(data.get("hata")).lower():
        odul_ceza("literal_tool_ad", -3, str(data.get("hata"))[:120], session_id)
    if ad == "dosya_yaz" and data.get("py_compile") == "ok":
        odul_ceza("py_compile_ok", +2, str(data.get("dosya") or "")[:80], session_id)
    if ad == "dosya_yaz" and data.get("py_compile") == "fail":
        odul_ceza("py_compile_fail", -3, str(data.get("hata"))[:120], session_id)
    if data.get("engellendi"):
        odul_ceza("sudo_veya_tehlike", -4, str(data.get("hata"))[:120], session_id)
    if ad == "klasor_olustur" and data.get("basarili") and data.get("dogrulandi"):
        odul_ceza("klasor_ok", +1, str(data.get("klasor") or "")[:80], session_id)
    if ad in ("web_ara", "web_getir") and not data.get("hata"):
        odul_ceza("web_arastirma", +1, ad, session_id)
