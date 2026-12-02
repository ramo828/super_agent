"""Dinamik istek anlama: kullanıcı mesajından bir 'görev tanımı' (spec) çıkarır.

Eski sürümde proje adı, dil/çatı ve faz kararları SABİT regex/şablonlarla veriliyordu
(ör. "adinda" kelimesinden proje adı olarak "nda" çıkıyordu; C++/Qt için sabit 5 adımlık plan).
Burada karar önce LLM'e (JSON modu, düşük sıcaklık) bırakılır; çıktı DOĞRULANIR (uydurma faz/ad elenir),
LLM yoksa/yanlışsa sezgisel yedek kullanılır. Aktif proje diskte tutulur: "butonun rengini değiştir"
gibi sonraki mesajlar doğru klasöre gider.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

from . import config
from .llm import json_cikar, ollama_chat
from .workflow import FAZLAR, dinamik_adim_zinciri_cikar, internet_modu

_TR = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")

_AD_STOP = {
    "yaz", "olustur", "oluştur", "olusun", "olsun", "yap", "kod", "kodu", "uygulama", "uygulamasi", "proje", "projesi",
    "bir", "yeni", "basit", "kucuk", "küçük", "the", "a", "an", "app", "olan", "icin", "için", "ile", "ve", "veya", "gibi",
    "klasor", "klasör", "klasoru", "klasörü", "dizin", "folder", "dosya", "adinda", "adında", "adli", "adlı", "isimli",
    "named", "called", "ac", "aç", "ekle", "sil", "kullan", "icinde", "içinde", "onun", "bunun", "buna", "bu", "su", "şu",
    "arayuz", "arayüz", "qt", "qml", "python", "rust", "cpp", "c", "go", "node", "merhaba", "selam", "lutfen", "lütfen",
    "benim", "senin", "bana", "sen", "ben", "mesela", "ornek", "örnek", "yazilim", "yazılım", "program", "oyun",
    "ruby", "perl", "bash", "shell",
    # Faz adlari asla klasor adi olamaz
    "proje_yaz", "duzenle", "arastirma", "test_ve_debug", "dokumantasyon_pdf", "sistem_gorevi", "test", "debug", "pdf",
    # 2.16: ad kelimelerinin kendisi ad olamaz
    "adi", "adı", "isim", "name", "klasor", "klasör", "main", "api", "server", "servis", "service",
}

_ISIM = r"[A-Za-z][A-Za-z0-9_-]{1,39}"

_AD_KALIPLARI = [
    # "hello_world adinda/adlı/isimli klasör" -> ad ÖNCE gelir
    rf"\b({_ISIM})\s+(?:ad[ıi]nda|adl[ıi]|isimli|isminde|ismindeki|named|called)\b",
    # "adı: foo", "adi = foo", "name: foo"
    rf"\b(?:ad[ıi]|ismi|isim|name)\s*[:=]\s*['\"]?({_ISIM})['\"]?",
    # "adlı foo", "named foo"
    rf"\b(?:adl[ıi]|isimli|named|called)\s+['\"]?({_ISIM})['\"]?",
    # tırnak içi: "foo"
    rf"['\"`]({_ISIM})['\"`]",
    # "foo klasörü / foo dizini"
    rf"\b({_ISIM})\s+(?:klas[öo]r\w*|dizin\w*|folder)\b",
    # "klasör foo", "proje foo"
    rf"\b(?:klas[öo]r\w*|folder|proje)\s+({_ISIM})\b",
    # "proje adi/adı X", "Proje adi crud_api"
    rf"\bproje\s+ad[ıi]\s+({_ISIM})\b",
    # "X adinda proje"
    rf"\b({_ISIM})\s+ad[ıi]nda\s+(?:bir\s+)?proje\b",
]


def _slug(ad: str) -> str:
    ad = ad.translate(_TR)
    ad = re.sub(r"[^A-Za-z0-9_-]+", "_", ad).strip("_-")
    return ad.replace("-", "_")[:40]


def proje_adi_cikar(istek: str) -> str | None:
    """Kullanıcının AÇIKÇA verdiği proje/klasör adını çıkarır; yoksa None (uydurma yok)."""
    t = re.sub(r"\s+", " ", (istek or "").strip())
    for pat in _AD_KALIPLARI:
        for m in re.finditer(pat, t, re.I):
            ad = m.group(1)
            if ad.lower().translate(_TR) in {s.translate(_TR) for s in _AD_STOP}:
                continue
            s = _slug(ad)
            if len(s) >= 2:
                return s
    # "hesap makinesi uygulaması" -> hesap_makinesi (1-2 kelime)
    m = re.search(r"\b((?:[A-Za-zçğıöşüÇĞİÖŞÜ][\wçğıöşü]{1,20}\s+)?[A-Za-zçğıöşüÇĞİÖŞÜ][\wçğıöşü]{2,20})\s+"
                  r"(?:uygulamas[ıi]|projesi|otomasyonu|sistemi|aray[uü]z[uü])\b", t, re.I)
    if m:
        stop = {x.translate(_TR) for x in _AD_STOP}
        parcalar = [w for w in re.split(r"\s+", m.group(1)) if w.lower().translate(_TR) not in stop]
        if parcalar:
            s = _slug("_".join(parcalar).lower())
            if len(s) >= 3:
                return s
    # snake_case / kebab-case belirteç (todo_app, my-app)
    for m in re.finditer(rf"\b({_ISIM}(?:[_-][A-Za-z0-9]+)+)\b", t):
        s = _slug(m.group(1))
        if s.lower() not in _AD_STOP and len(s) >= 3:
            return s
    return None



# Faz / jenerik adlar — klasör adı olarak reddedilir
_FAZ_ADLARI = {
    "proje_yaz", "duzenle", "arastirma", "test_ve_debug", "dokumantasyon_pdf", "sistem_gorevi",
    "proje", "project", "app", "src", "tmp", "test", "new", "yeni",
}


def konu_slug_uret(istek: str) -> str:
    """Acik ad yoksa istekten anlamli kisa slug uret (pixel_art, todo, chat_bot...).

    Faz adlarini (proje_yaz vb.) ASLA kullanma. Cakismada _2, _3 eklemek cagiranin isi.
    """
    acik = proje_adi_cikar(istek)
    if acik and acik.lower() not in _FAZ_ADLARI:
        return acik

    t = re.sub(r"\s+", " ", (istek or "").strip())
    # boyut + konu: 64x64 pixel art -> pixel_art_64
    m = re.search(
        r"(\d{1,4})\s*[x×]\s*(\d{1,4})\s*(?:px|pixel)?\s*([A-Za-zçğıöşüÇĞİÖŞÜ][\wçğıöşü-]{2,20})?",
        t, re.I,
    )
    if m:
        w, konu = m.group(1), (m.group(3) or "").strip()
        if re.search(r"pixel\s*art|piksel\s*art|piksel", t, re.I):
            return f"pixel_art_{w}"
        if konu and konu.lower().translate(_TR) not in {s.translate(_TR) for s in _AD_STOP}:
            return _slug(f"{konu}_{w}")

    # bilinen konu kalıpları
    kaliplar = [
        (r"\bturtle\b.{0,100}\b(?:visual|görsel|gorsel|eff?ekt|effect|çizim|cizim|draw|shape|şekil|sekil)\w*", "turtle_art"),
        (r"\b(?:visual|görsel|gorsel|eff?ekt|effect|çizim|cizim|draw|shape|şekil|sekil)\w*.{0,100}\bturtle\b", "turtle_art"),
        (r"pixel\s*art|piksel\s*art|piksel\s*karakter", "pixel_art"),
        (r"\btodo\b|yapilacaklar|yapılacaklar", "todo_app"),
        (r"\bchat\s*bot\b|sohbet\s*bot", "chat_bot"),
        (r"hesap\s*makine", "hesap_makinesi"),
        (r"\bblog\b", "blog"),
        (r"\bapi\b.*\b(rest|flask|fastapi)\b|\b(rest|flask|fastapi)\b.*\bapi\b", "api_server"),
        (r"oyun\s*(motor|clone|kopya)?|game\s*(engine|clone)?", "oyun"),
        (r"\bweb\s*site\b|\bwebsite\b|\blanding\b", "website"),
        (r"\bscraper\b|web\s*kaz[iı]", "scraper"),
        (r"\bdashboard\b|panel", "dashboard"),
        (r"\bcli\b|komut\s*sat[iı]r", "cli_tool"),
        (r"karakter\s*(olustur|çiz|ciz|generate)", "karakter"),
    ]
    for pat, slug in kaliplar:
        if re.search(pat, t, re.I):
            return slug

    # Anlamli isim sozcukleri (stopword haric, en fazla 3)
    stop = {x.translate(_TR) for x in _AD_STOP} | _FAZ_ADLARI
    kelimeler = re.findall(r"[A-Za-zçğıöşüÇĞİÖŞÜ][A-Za-zçğıöşüÇĞİÖŞÜ0-9]{2,20}", t)
    sec = []
    for k in kelimeler:
        kl = k.lower().translate(_TR)
        if kl in stop or kl.isdigit():
            continue
        if kl not in sec:
            sec.append(kl)
        if len(sec) >= 3:
            break
    if sec:
        s = _slug("_".join(sec[:2]))
        if s and s.lower() not in _FAZ_ADLARI and len(s) >= 3:
            return s
    return "app"


def guvenli_proje_adi(istek: str, onerilen: str | None = None) -> str:
    """Plan/executor icin nihai klasor adi. Faz adi ve bos asla donmez."""
    adaylar = [onerilen, proje_adi_cikar(istek), None]
    for a in adaylar:
        if not a:
            continue
        s = _slug(str(a))
        if s and s.lower() not in _FAZ_ADLARI and len(s) >= 2:
            return s
    return konu_slug_uret(istek)


_YIGIN_SOZLUGU: list[tuple[str, str]] = [
    (r"(?<![\w])c\+\+|\bcpp\b|\bc\+\+17\b", "c++"), (r"\bqt\s*[56]?\b|\bqt[56]\b", "qt"), (r"\bqml\b|\bqt\s*quick\b", "qml"),
    (r"\brust\b|\bcargo\b", "rust"),     (r"\bpython\b|\bpy\b|\bturtle\b|\bdjango\b|\bflask\b|\bfastapi\b", "python"),
    (r"\bgolang\b|\bgo\s+(?:dili|ile|lang)\b", "go"), (r"\bnode(?:\.?js)?\b|\bjavascript\b|\btypescript\b|\breact\b|\bvue\b", "node"),
    (r"\bflutter\b|\bdart\b", "flutter"), (r"\barduino\b|\besp32\b|\bplatformio\b", "arduino"),
    (r"\bjava\b|\bkotlin\b|\bandroid\b", "jvm"), (r"\bc#|\.net\b|\bdotnet\b", "dotnet"),
    (r"\bphp\b|\blaravel\b", "php"), (r"\bruby\b|\brails\b", "ruby"),
    (r"\bperl\b", "perl"), (r"\bbash\b|\bshell\b|\bsh\s+betik", "shell"),
    (r"\bsqlite\b|\bsql\b", "sql"), (r"(?<![\w+#])c\s+dili\b|\bansi\s+c\b", "c"),
    (r"\bhtml\b|\bcss\b", "web"),
]


def _pixel_art_istegi(istek: str) -> bool:
    t = (istek or "").lower()
    return bool(re.search(
        r"pixel\s*art|pixelart|piksel\s*art|pikselart|"
        r"\d{2,4}\s*[x×]\s*\d{2,4}|"
        r"\b(png|sprite)\b.*\b(ciz|çiz|olustur|oluştur|yap|draw|generate)\b|"
        r"\b(ciz|çiz|olustur|oluştur|yap|draw)\b.*\b(png|sprite|pixel|piksel|kedi|ayı|ayi|kalp|heart)\b",
        t, re.I,
    ))


def yigin_tespit(istek: str) -> list[str]:
    """Istekten yigin cikar. Pixel art/goruntu uretimi -> daima python (Qt/C++ degil)."""
    t = (istek or "").lower()
    choice = re.search(
        r"(?im)^\s*kullanıcı tercihi:\s*(?:use\s+)?(python|ruby|perl|bash|shell)\b",
        t,
    )
    if choice:
        return ["shell" if choice.group(1) in ("bash", "shell") else choice.group(1)]
    # Kullanici acikca baska dil demediyse pixel art = python + pillow
    if _pixel_art_istegi(istek):
        if re.search(r"\b(c\+\+|cpp|qt|qml|rust|cargo|java)\b", t):
            pass  # kullanici bilerek istedi
        else:
            return ["python"]
    out = []
    for pat, ad in _YIGIN_SOZLUGU:
        dil = {"shell": "bash"}.get(ad, ad)
        if ad in ("python", "ruby", "perl", "shell") and re.search(
            rf"\b{dil}\s+(?:kullanma|kullanmayin|kullanmayın|yazma|olmasin|olmasın)\b|"
            rf"\b(?:don't|do\s+not|never)\s+(?:use|write\s+in|code\s+in)\s+{dil}\b",
            t,
        ):
            continue
        if re.search(pat, t) and ad not in out:
            out.append(ad)
    return out


def gorev_cakismasi(istek: str) -> str | None:
    """Return a short clarification question only for explicit contradictory constraints."""
    text = (istek or "").lower()
    languages = ("python", "ruby", "perl", "bash")
    for language in languages:
        required = re.search(
            rf"\b(?:use|using|write\s+in|code\s+in|must\s+use)\s+{language}\b|"
            rf"\b{language}\s+(?:ile\s+(?:yaz|kodla|geliştir|gelistir)|kullan)\b",
            text,
        )
        forbidden = re.search(
            rf"\b{language}\s+(?:kullanma|kullanmayin|kullanmayın|yazma|olmasin|olmasın)\b|"
            rf"\b(?:don't|do\s+not|never)\s+(?:use|write\s+in|code\s+in)\s+{language}\b",
            text,
        )
        if required and forbidden:
            return f"İstekte hem {language} kullanılması hem de kullanılmaması isteniyor. Hangisini tercih ediyorsunuz?"

    requires_web = bool(re.search(
        r"\b(?:internetten|web(?:\s+üzerinden)?)\s+(?:ara|araştır|arastir|search|research)\b|"
        r"\binternet\s+(?:zorunlu|gerekli)\b",
        text,
    ))
    forbids_web = bool(re.search(
        r"\b(?:internetsiz|offline|no\s+internet|no\s+web|internet(?:i)?\s+(?:kullanma|olmasin|olmasın))\b",
        text,
    ))
    if requires_web and forbids_web:
        return "İstekte internet araştırması hem zorunlu hem de yasaklanmış. İnternet kullanılsın mı?"
    return None


def basit_mesaj_mi(istek: str) -> bool:
    """Selam/teşekkür gibi iş içermeyen kısa mesaj."""
    t = (istek or "").strip().lower()
    if len(t) > 50:
        return False
    gorev = ("oluştur", "olustur", "yap", "yaz", "ara", "araştır", "arastir", "pdf", "kitap", "proje", "kod", "dosya", "kur",
             "öğren", "ogren", "test", "backend", "arayüz", "arayuz", "qml", "qt", "uygulama", "form", "klasör", "klasor",
             "oyun", "arac", "düzelt", "duzelt", "derle", "çalıştır", "calistir")
    if any(g in t for g in gorev):
        return False
    basit = ("merhaba", "selam", "hey", "hi", "hello", "nasılsın", "nasilsin", "teşekkür", "tesekkur", "sağol", "sagol")
    return len(re.findall(r"\w+", t)) <= 4 and any(b in t for b in basit)


# ---------------------------------------------------------------- aktif proje


def _aktif_proje_devami_mi(istek: str) -> bool:
    if re.search(r"\b(?:yeni\s+proje|new\s+project|s[iı]f[iı]rdan|from\s+scratch)\b", istek, re.I):
        return False
    return bool(re.search(
        r"\b(?:ekle|eklesin|çiz|çizsin|ciz|cizsin|değiştir|degistir|düzenle|duzenle|"
        r"güncelle|guncelle|düzelt|duzelt|add|include|draw|modify|change|update|fix|"
        r"button|feature)\w*\b",
        istek, re.I,
    ))


def proje_adi_belirle(istek: str, spec: dict | None = None, mevcut_klasorler: list | None = None) -> dict:
    """Tek merkez: açık ad > konu slug > yığın+özellik. Çakışmada _2,_3.

    Döner: {ad, gerekce, acik, cakisma}
    """
    spec = spec or {}
    istek = istek or ""
    mevcut = set(mevcut_klasorler or [])
    try:
        from . import config as cfg
        ws = getattr(cfg, "WORKSPACE", None) or getattr(cfg, "PROJECT_ROOT", None)
        if ws and Path(ws).is_dir():
            for c in Path(ws).iterdir():
                if c.is_dir():
                    mevcut.add(c.name)
    except Exception:
        pass

    acik = proje_adi_cikar(istek)
    phases = spec.get("fazlar") or []
    duzenle = bool(any(f in phases for f in ("duzenle", "test_ve_debug")) and "proje_yaz" not in phases)
    if not acik and (duzenle or _aktif_proje_devami_mi(istek)):
        active = aktif_proje_oku()
        if active.get("ad"):
            return {"ad": active["ad"], "gerekce": "aktif_proje_devami", "acik": False, "cakisma": False}

    gerekce = ""
    if acik and acik.lower() not in _AD_STOP and acik.lower() not in _FAZ_ADLARI:
        ad = acik
        gerekce = "acik_ad"
    else:
        # konu tabanlı
        ad = konu_slug_uret(istek)
        gerekce = "konu_slug"
        # fastapi / stack ipuçları
        low = istek.lower()
        if re.search(r"fastapi|flask|django", low) and not re.search(r"fastapi|flask|django", ad, re.I):
            yigin = "fastapi" if "fastapi" in low else ("flask" if "flask" in low else "django")
            oz = "crud" if re.search(r"\bcrud\b", low) else (
                "system_info" if re.search(r"sistem|system|cpu|ram|saat|clock", low) else "api"
            )
            ad = f"{yigin}_{oz}"
            gerekce = "yigin_ozellik"
        # doğrula
        if not re.match(r"^[a-z][a-z0-9_]{2,30}$", ad.lower()):
            ad = re.sub(r"[^a-z0-9_]", "_", ad.lower()).strip("_")
            if not ad or ad[0].isdigit():
                ad = "app_" + (ad or "proj")
            gerekce += "+slug_fix"
        if ad.lower() in _FAZ_ADLARI or ad.lower() in _AD_STOP:
            ad = "user_project"
            gerekce = "fallback_generic"
        if re.search(r"_\d{2,}$", ad):
            ad = re.sub(r"_\d{2,}$", "", ad)
            gerekce += "+strip_numeric"

    # çakışma
    cakisma = False
    base = ad
    if duzenle:
        akt = aktif_proje_oku()
        if akt.get("ad"):
            return {"ad": akt["ad"], "gerekce": "aktif_proje", "acik": False, "cakisma": False}
    n = 2
    while ad in mevcut or (getattr(__import__("super_agent.config", fromlist=["WORKSPACE"]), "WORKSPACE", Path(".")) / ad).exists():
        # yalnızca yeni projede _N
        if duzenle:
            break
        cakisma = True
        ad = f"{base}_{n}"
        n += 1
        if n > 30:
            break
        gerekce = gerekce + "+cakisma" if "+cakisma" not in gerekce else gerekce

    return {"ad": ad, "gerekce": gerekce, "acik": bool(acik), "cakisma": cakisma}


def aktif_proje_oku() -> dict:
    try:
        d = json.loads(Path(config.AKTIF_PROJE_DOSYASI).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def aktif_proje_yaz(ad: str | None, yol: str | None = None, yigin: list[str] | None = None, istek: str = "") -> None:
    if not ad:
        return
    try:
        Path(config.AKTIF_PROJE_DOSYASI).parent.mkdir(parents=True, exist_ok=True)
        Path(config.AKTIF_PROJE_DOSYASI).write_text(json.dumps({
            "ad": ad, "yol": yol or str((getattr(config, "WORKSPACE", config.PROJECT_ROOT) / ad)), "yigin": yigin or [],
            "istek": istek[:300], "zaman": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


_GIZLI = {".git", "node_modules", "target", "__pycache__", ".venv", "venv", "build", "dist", ".cache"}


def dizin_ozeti(kok: Path | str | None, maks: int = 40) -> str:
    """Kök altındaki GERÇEK dosyaların kısa listesi (planlayıcıya 'var olanı uydurma' bilgisi)."""
    if not kok:
        return ""
    kok = Path(kok)
    if not kok.is_dir():
        return ""
    satirlar = []
    for p in sorted(kok.rglob("*")):
        if any(part in _GIZLI for part in p.relative_to(kok).parts):
            continue
        if p.is_file():
            try:
                satirlar.append(f"- {p.relative_to(kok)} ({p.stat().st_size} B)")
            except OSError:
                continue
        if len(satirlar) >= maks:
            satirlar.append("- …")
            break
    return "\n".join(satirlar)


# ---------------------------------------------------------------- spec
_CACHE: dict[str, dict] = {}

_SISTEM = (
    "Sen bir yazılım asistanının İSTEK ÇÖZÜMLEYİCİSİSİN. Kullanıcı mesajını analiz et ve YALNIZCA tek bir JSON nesnesi döndür.\n"
    "Anahtarlar:\n"
    '  "ozet": 1 cümlelik görev özeti (Türkçe),\n'
    '  "sohbet": true yalnızca selam/teşekkür gibi iş içermeyen mesajsa, aksi halde false,\n'
    '  "proje_adi": kullanıcı açıkça ad verdiyse AYNEN o (a-z0-9_); vermediyse konudan kısa İngilizce/ASCII slug öner (pixel_art_64, todo_app). ASLA proje_yaz, duzenle, arastirma, test gibi faz adları kullanma. null yalnızca sohbetse,\n'
    '      "fazlar": sıralı liste; yalnızca şunlardan: arastirma, proje_yaz, duzenle, test_ve_debug, dokumantasyon_pdf, sistem_gorevi, hesaplama.\n      sistem_gorevi: kod/proje YAZMAYAN sistem işleri; izleme, ağ komutları ve yerel hatırlatıcı oluşturma/listeleme/silme.\n'
    "      Doğrudan hatırlatıcı/reminder oluşturma, listeleme veya silme isteğinde sistem_gorevi seç; kod/proje üretme.\n"
    "      Kullanıcının İSTEMEDİĞİ fazı ekleme. 'bilmiyorsan/olursa internetten ara' KOŞULLU izindir: arastirma EKLEME.\n"
    "      Sayısal işlem, denklem veya olasılık sorusu doğrudan hesaplama fazıdır; araştırma veya otomasyon değildir.\n"
    "      Sıfırdan kod/proje isteniyorsa proje_yaz; mevcut projede değişiklik/düzeltme duzenle; derle/çalıştır/test test_ve_debug;\n"
    "      pdf/kitap/rapor isteniyorsa dokumantasyon_pdf,\n"
    '  "yigin": kullanıcının söylediği dil/çatı listesi (küçük harf, ör. ["c++","qt","qml"]); söylemediyse [],\n'
    '  "ozellikler": istenen somut davranış/özellikler (kullanıcının kelimeleriyle kısa maddeler),\n'
    '  "kisitlar": kullanıcının "yapma/kullanma/olmasın" dediği şeyler,\n'
    '  "internet_arama": "yok" | "gerekirse" | "zorunlu",\n'
    '  "yeni_proje": true/false.\n'
    "Hiçbir açıklama, markdown veya ek metin yazma."
)


def _liste(v, n=8, uz=160) -> list[str]:
    if not isinstance(v, list):
        return []
    return [str(x).strip()[:uz] for x in v if isinstance(x, (str, int, float)) and str(x).strip()][:n]


def sezgisel_spec(istek: str, aktif: dict | None = None) -> dict:
    fazlar = dinamik_adim_zinciri_cikar(istek)
    if aktif and aktif.get("ad") and _aktif_proje_devami_mi(istek):
        fazlar = [f for f in fazlar if f != "proje_yaz"]
        if "duzenle" not in fazlar:
            fazlar.insert(0, "duzenle")
    ad = proje_adi_cikar(istek)
    if not ad and aktif and aktif.get("ad") and any(f in fazlar for f in ("duzenle", "test_ve_debug")) and "proje_yaz" not in fazlar:
        ad = aktif["ad"]
    return {
        "ozet": (istek or "").strip()[:160], "sohbet": basit_mesaj_mi(istek), "proje_adi": ad, "fazlar": fazlar,
        "yigin": yigin_tespit(istek) or (aktif.get("yigin") if aktif else []) or [],
        "ozellikler": [], "kisitlar": [], "internet_arama": internet_modu(istek),
        "yeni_proje": "proje_yaz" in fazlar, "kaynak": "sezgisel",
    }


def _dogrula(llm: dict, taban: dict, istek: str) -> dict:
    """LLM çıktısını sezgisel tabanla karşılaştırıp uydurmaları ele (özellikle pahalı/yan etkili fazlar)."""
    spec = dict(taban)
    spec["kaynak"] = "llm"
    ozet = llm.get("ozet")
    if isinstance(ozet, str) and ozet.strip():
        spec["ozet"] = ozet.strip()[:200]
    if isinstance(llm.get("sohbet"), bool):
        spec["sohbet"] = llm["sohbet"] and taban["sohbet"]  # LLM yalnızca sezgi de uygunsa sohbet sayabilir
    # proje adı: kullanıcının açık adı > LLM adı (metinde geçiyorsa)
    if not taban["proje_adi"]:
        ad = llm.get("proje_adi")
        if isinstance(ad, str) and ad.strip():
            s = _slug(ad.strip())
            if len(s) >= 2 and s.lower() not in _AD_STOP and s.lower() not in _FAZ_ADLARI:
                # Acik ad metinde geciyorsa veya konuya uygun slug ise kabul
                if s.lower() in (istek or "").lower().translate(_TR) or len(s) >= 4:
                    spec["proje_adi"] = s
    # fazlar
    ham = [f for f in (llm.get("fazlar") or []) if isinstance(f, str) and f in FAZLAR]
    ham = list(dict.fromkeys(ham))
    korumali = {"dokumantasyon_pdf", "arastirma", "test_ve_debug", "sistem_gorevi", "hesaplama"}
    fazlar = [f for f in ham if f not in korumali or f in taban["fazlar"]]
    if fazlar:
        # sezgisel taban pahalı bir fazı kanıtlıyorsa ama LLM atladıysa ekleme (LLM niyeti daha iyi bilir),
        # yalnızca açık PDF/araştırma isteklerini düşürme: bunlar taban'da varsa geri ekle
        for f in taban["fazlar"]:
            if (
                f in ("dokumantasyon_pdf", "test_ve_debug")
                or f == "arastirma" and taban["internet_arama"] == "zorunlu"
                or f in ("proje_yaz", "hesaplama")
            ) and f not in fazlar:
                fazlar.append(f)
        spec["fazlar"] = fazlar
    if "duzenle" in taban["fazlar"] and "proje_yaz" not in taban["fazlar"]:
        spec["fazlar"] = [f for f in spec["fazlar"] if f != "proje_yaz"]
        if "duzenle" not in spec["fazlar"]:
            spec["fazlar"].insert(0, "duzenle")
    if "sistem_gorevi" in taban["fazlar"] and "proje_yaz" not in taban["fazlar"]:
        spec["fazlar"] = [f for f in spec["fazlar"] if f != "proje_yaz"]
        if "sistem_gorevi" not in spec["fazlar"]:
            spec["fazlar"].insert(0, "sistem_gorevi")
        if re.search(r"\b(?:hat[ıi]rlatıcı|hat[ıi]rlat|reminders?)\b", (istek or ""), re.I):
            spec["proje_adi"] = None
            spec["yeni_proje"] = False
    # LLM yigin uydurmasini ele: pixel art -> python kilidi; metinde gecmeyen dil ekleme
    llm_y = [y.lower() for y in _liste(llm.get("yigin"), 8, 30)]
    if _pixel_art_istegi(istek) and not re.search(r"\b(c\+\+|cpp|qt|qml)\b", (istek or "").lower()):
        spec["yigin"] = ["python"]
    else:
        grounded = []
        raw = (istek or "").lower()
        for y in llm_y:
            # yigin etiketi istekte veya tabanda yoksa at (halusinasyon)
            if y in (taban.get("yigin") or []):
                grounded.append(y)
            elif y in raw or y.replace("+", "p") in raw:
                grounded.append(y)
            elif y == "c++" and ("c++" in raw or "cpp" in raw):
                grounded.append(y)
        spec["yigin"] = list(dict.fromkeys((taban.get("yigin") or []) + grounded))[:8]

    spec["ozellikler"] = _liste(llm.get("ozellikler"))
    spec["kisitlar"] = _liste(llm.get("kisitlar"))
    net = llm.get("internet_arama")
    if taban["internet_arama"] != "yok":
        spec["internet_arama"] = taban["internet_arama"]
    elif net in ("gerekirse", "zorunlu") and re.search(r"internet|web|google|online|net\b|ara(ma|ştır)", (istek or "").lower()):
        spec["internet_arama"] = "gerekirse"
    if isinstance(llm.get("yeni_proje"), bool):
        spec["yeni_proje"] = llm["yeni_proje"] or "proje_yaz" in spec["fazlar"]
    if not any(f in spec["fazlar"] for f in ("proje_yaz", "duzenle", "test_ve_debug")):
        spec["proje_adi"] = None
        spec["yeni_proje"] = False
    return spec


def gorev_coz(istek: str, onceki_baglam=None, proje_ozeti: str = "", llm_kullan: bool | None = None) -> dict:
    """İstekten görev tanımı (spec) üretir. Hiçbir koşulda istisna fırlatmaz."""
    aktif = aktif_proje_oku()
    anahtar = hashlib.sha1(f"{istek}|{aktif.get('ad')}".encode("utf-8")).hexdigest()
    if anahtar in _CACHE:
        return dict(_CACHE[anahtar])
    taban = sezgisel_spec(istek, aktif)
    kullan = config.DINAMIK_ANLAMA if llm_kullan is None else llm_kullan
    if kullan and not taban["sohbet"]:
        baglam = ""
        if aktif.get("ad"):
            baglam += f"Aktif proje: {aktif['ad']} (yığın: {', '.join(aktif.get('yigin') or []) or '?'})\n"
        if proje_ozeti:
            baglam += f"Proje hafızası:\n{proje_ozeti[:500]}\n"
        try:
            msg = ollama_chat(config.PLANNER_MODEL, [
                {"role": "system", "content": _SISTEM},
                {"role": "user", "content": f"{baglam}Kullanıcı mesajı:\n{istek}"},
            ], temperature=0.0, num_predict=700, json_modu=True)
            veri = json_cikar(msg.get("content") or "", dict)
            if isinstance(veri, dict):
                taban = _dogrula(veri, taban, istek)
        except Exception:
            pass  # LLM yok/bozuk: sezgisel spec ile devam
    if not taban.get("fazlar") and not taban.get("sohbet") and len((istek or "").strip()) > 3:
        taban["fazlar"] = ["arastirma"] if len((istek or "")) > 80 else []
    _CACHE[anahtar] = dict(taban)
    return taban
