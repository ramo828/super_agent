"""Dinamik görev hattı: kullanıcı isteğindeki işlemleri ve sırayı çıkarır (sezgisel yedek katman).

Asıl anlama anlayici.gorev_coz içinde LLM ile yapılır; bu modül LLM yokken/başarısızken devreye girer.

Fazlar (yalnızca talep edilenler, kullanıcının belirttiği sırada):
  arastirma | proje_yaz | duzenle | test_ve_debug | dokumantasyon_pdf | hesaplama

2.9.0:
- Olumsuzluk: "pdf oluşturma", "test etme", "araştırma yapma", "PDF istemiyorum" artık o fazı tetiklemez
- Zayıf kelimeler ("ekle", "değiştir"...) proje yazma isteğinde ayrı bir 'duzenle' fazı üretmez
  ("bir buton ekle" → önce proje yaz, sonra gereksiz düzenleme turu)
- "internetten araştır" koşullu ("bilmediğin bir şey olursa ... ara") ise faz değil, araç izni sayılır
"""
from __future__ import annotations

import re
from typing import List

FAZLAR = (
    "arastirma",
    "proje_yaz",
    "duzenle",
    "test_ve_debug",
    "dokumantasyon_pdf",
    "sistem_gorevi",
    "hesaplama",
)

_KALIPLAR: dict[str, list[str]] = {
    "arastirma": [
        r"\baraştır", r"\barastir", r"\bön\s*araştırma", r"\bon\s*arastirma",
        r"\bbilgi\s*topla", r"\bnedir\b", r"\bözellikleri", r"\bozellikleri",
        r"\bincele", r"\baraştırıp", r"\barastirip", r"\böğren\b", r"\bogren\b",
        r"\banaliz\s*et", r"\bkaynak\s*tara",
        r"\bhukuk\w*|\bmevzuat\w*|\bkanun\w*|\byönetmelik\w*|\bcayma\s+hakkı\b|\blegal\b|\bstatute\b|\bconsumer\s+law\b",
        r"\bweb\s+üzerinden\b.{0,160}\b(?:bul|ara|araştır|arastir|find|search|verify)\b",
        r"\bonline\b.{0,80}\b(?:find|search|verify|research)\b",
    ],
    "proje_yaz": [
        r"\bproje\w*\s*(yaz|oluştur|olustur)", r"\buygulama\w*\s*(yaz|oluştur|olustur)",
        r"\bkodla\b", r"\bsıfırdan\b", r"\bsifirdan\b",
        r"\b(yaz|oluştur|olustur|yap).{0,40}\b(uygulama|proje|otomasyon|modül|modul|program|oyun|script|site|arayüz|arayuz)\w*",
        r"\b(uygulama|otomasyon|sistem|modül|modul|program)\w*\s*(yaz|oluştur|olustur)",
        r"\bkod(u|unu)?\s*yaz", r"\bbackend\b", r"\bfrontend\b", r"\bqml\b", r"\bcargo\b",
        r"\bklasör\s*oluştur", r"\bklasor\s*olustur", r"\bklas[öo]r(\s+ad[ıi]nda)?\b.{0,60}\b(yaz|oluştur|olustur)",
        # 2.16: kur / api / endpoint
        r"\b(kur|kurulum|hazırla|hazirla|geliştir|gelistir)\b",
        r"\b(api|endpoint|crud|servis|sunucu|server).{0,30}\b(kur|yaz|oluştur|olustur|yap|hazırla|hazirla)\b",
        r"\b(kur|yaz|oluştur|olustur|yap).{0,30}\b(api|endpoint|crud|servis|fastapi|flask)\b",
        r"\bbuild\b.{0,30}\b(?:app|application|project|program|tool)\b",
        r"\b(?:app|application|project|program|tool)\b.{0,30}\bbuild\b",
        r"\bfastapi\b", r"\bflask\b", r"\buvicorn\b",
    ],
    "duzenle": [
        r"\bduzenle\b", r"\bdüzenle\b", r"\brefactor\b", r"\bgüncelle\b", r"\bguncelle\b",
        r"\bdeğiştir\b", r"\bdegistir\b", r"\bekle\b", r"\bdüzelt\b", r"\bduzelt\b",
        r"\bmevcut\s+proje", r"\bmevcut\s+dosya", r"\bözellik\s*ekle", r"\bozellik\s*ekle",
        r"\bgüncelleme\b", r"\bguncelleme\b", r"\byeniden\s*yaz",
    ],
    "test_ve_debug": [
        r"\btest\b", r"\bdebug\b", r"\bhata\s*ayıkla", r"\bhata\s*ayikla",
        r"\bderle", r"\bbuild\b", r"\bclippy\b", r"\blinter\b",
        r"\bhataları\s*bul", r"\bhatalari\s*bul", r"\bhataları\s*düzelt", r"\bhatalari\s*duzelt",
        r"\bçalıştır\b", r"\bcalistir\b", r"\bdoğrula\b", r"\bdogrula\b",
        r"\bunittest\b", r"\bpytest\b", r"\bcargo\s+test\b", r"\bcargo\s+check\b",
    
        r"\bkan[ıi]t\b", r"\bçıktı\s*göster", r"\bcikti\s*goster", r"\bgöster\b", r"\bgoster\b",
        r"\bdoğrula\b", r"\bdogrula\b", r"\bçalıştır\b", r"\bcalistir\b", r"\brun\b",
        r"\bhttp\s*istek", r"\brequest\b", r"\bendpoint\s*dene",
    ],
    "dokumantasyon_pdf": [
        r"\bpdf\b", r"\bkitap\b", r"\bel\s*kitab", r"\brapor\b",
        r"\bkullanım\s*kılavuz", r"\bkullanim\s*kilavuz", r"\bdokümantasyon\b", r"\bdokumantasyon\b",
        r"\bmanual\b", r"\bhandbook\b",
    ],
    "sistem_gorevi": [
        r"\btara\b", r"\btaramak\b", r"\bizle\b", r"\byakala\b", r"\bdinle\b",
        r"\bhat[ıi]rlatıcı\b", r"\bhat[ıi]rlat\b", r"\breminders?\b",
        r"\bpaket\b", r"\ba[gğ]\b", r"\bnetwork\b", r"\bscan\b", r"\bcapture\b",
        r"\bmonitor\b", r"\bhandshake\b", r"\bdeauth\b", r"\bpentest\b",
        r"\bsızma\b", r"\bsizma\b", r"\bgüvenlik\s*test", r"\bguvenlik\s*test",
        r"\bpenetrasyon\b", r"\bag\s*aray[uü]z", r"\bnetwork\s*interface\b", r"\bwlan\d*\b", r"\bmon\d*\b",
        r"\bport\s*tara", r"\bnmap\b", r"\bairodump\b", r"\baireplay\b",
        r"\btcpdump\b", r"\bwireshark\b", r"\btshark\b", r"\bairmon\b",
        r"\blog\s*takip", r"\bsistem\s*bakım", r"\bsistem\s*bakim",
        r"\bmonitor\s*mod", r"\bkablosuz\b", r"\bwifi\b", r"\bwireless\b",
    ],
    "hesaplama": [
        r"\bmatematik\w*|\bmath(?:ematics)?\b|\bhesapla(?:ma|mak)?\b|\bcalculate\b|\bsolve\b",
        r"\bdenklem\w*|\bequation\w*|\bolas[ıi]l[ıi]k\w*|\bprobability\b|\bpercent(?:age)?\b|\by[üu]zde\b",
        r"\b(?:çarpı|çarpma|çarp|carpi|carpma|carp|artı|arti|eksi|bölü|bolu|times|plus|minus|multiplied\s+by|divided\s+by)\b",
    ],
}

_ZAYIF_DUZENLE = {r"\bekle\b", r"\bdeğiştir\b", r"\bdegistir\b", r"\bgüncelle\b", r"\bguncelle\b"}

# eşleşmenin hemen çevresinde olumsuzluk var mı?
_OLUMSUZ_SONRA = re.compile(
    r"^[\wçğıöşü\s,'\"]{0,24}?\b(yapma|etme|istemiyorum|istemem|olmasın|olmasin|gerek\s*yok|gerekmez|"
    r"yazma|oluşturma|olusturma|üretme|uretme|kullanma|ekleme|değiştirme|degistirme|düzenleme|duzenleme)\b")
_OLUMSUZ_ONCE = re.compile(r"\b(hariç|haric|dışında|disinda|olmadan|without|no|asla|sakın|sakin)\s*$", re.I)
_KOSULLU = re.compile(r"\b(eğer|eger|gerekirse|olursa|bilmiyorsan|bilmediğin|bilmedigin|takılırsan|takilirsan|"
                      r"emin\s*değilsen|emin\s*degilsen|if)\b", re.I)


def _olumsuz_mu(metin: str, bas: int, son: int) -> bool:
    sonrasi = metin[son: son + 40]
    oncesi = metin[max(0, bas - 20): bas]
    # kelimenin kendisi "-ma/-me" olumsuz ekiyle bitiyorsa (pdf oluşturma): sonrası boşluk + yapma da olabilir
    if _OLUMSUZ_SONRA.match(sonrasi) or _OLUMSUZ_ONCE.search(oncesi):
        return True
    return False


def _ilk_eslesme_pozisyonu(metin: str, kaliplar: list[str]) -> int | None:
    best = None
    for pat in kaliplar:
        for m in re.finditer(pat, metin, re.I):
            if _olumsuz_mu(metin, m.start(), m.end()):
                continue
            if best is None or m.start() < best:
                best = m.start()
            break
    return best


def _kosullu_arastirma(metin: str, bas: int) -> bool:
    """'araştır/ara' ifadesi koşullu bir cümlenin parçası mı? (öncesindeki ~80 karakterde 'olursa/eğer...')"""
    return bool(_KOSULLU.search(metin[max(0, bas - 80): bas + 40]))


def dinamik_adim_zinciri_cikar(istek: str) -> List[str]:
    """Kullanıcı metninden faz listesini, metindeki geçiş sırasına göre döndürür."""
    t = (istek or "").strip().lower()
    if not t:
        return []

    bulunan: list[tuple[int, str]] = []
    for faz, kaliplar in _KALIPLAR.items():
        if faz == "duzenle":
            kal = kaliplar
            proje_var = _ilk_eslesme_pozisyonu(t, _KALIPLAR["proje_yaz"]) is not None
            if proje_var:  # proje yazılıyorsa yalnızca güçlü düzenleme kalıpları
                kal = [k for k in kaliplar if k not in _ZAYIF_DUZENLE]
            pos = _ilk_eslesme_pozisyonu(t, kal)
        elif faz == "arastirma":
            pos = None
            for pat in kaliplar:
                for m in re.finditer(pat, t, re.I):
                    if _olumsuz_mu(t, m.start(), m.end()) or _kosullu_arastirma(t, m.start()):
                        continue
                    pos = m.start() if pos is None else min(pos, m.start())
                    break
        else:
            pos = _ilk_eslesme_pozisyonu(t, kaliplar)
        if pos is not None:
            bulunan.append((pos, faz))

    bulunan.sort(key=lambda x: x[0])
    zincir = [f for _, f in bulunan]

    seen = set()
    tekil = []
    for f in zincir:
        if f not in seen:
            seen.add(f)
            tekil.append(f)

    build_app = bool(re.search(
        r"\bbuild\b.{0,30}\b(?:app|application|project|program|tool)\b|"
        r"\b(?:app|application|project|program|tool)\b.{0,30}\bbuild\b", t, re.I,
    ))
    if build_app and "proje_yaz" not in tekil:
        tekil.append("proje_yaz")
    if "hesaplama" in tekil and "proje_yaz" in tekil and not re.search(
        r"\b(?:hesapla(?:ma|mak)?|calculate|solve|çöz|coz)\b", t, re.I,
    ):
        tekil.remove("hesaplama")
    if build_app and "test_ve_debug" in tekil and not re.search(
        r"\b(?:test|pytest|unittest|run|çalıştır|calistir|debug)\b", t, re.I,
    ):
        tekil.remove("test_ve_debug")
    if "hesaplama" in tekil and "test_ve_debug" in tekil and not re.search(
        r"\b(?:test|pytest|unittest|çalıştır|calistir|derle|build|debug)\b", t, re.I,
    ):
        tekil.remove("test_ve_debug")

    if not tekil:
        if re.search(
            r"\d\s*[+×*÷/]\s*\d|\d+\s*\([^)]*(?<![a-z])x\b|(?<![a-z])x\b.{0,24}=|=\s*x\b",
            t, re.I,
        ):
            tekil = ["hesaplama"]
        elif re.search(r"\b(api|fastapi|flask|endpoint|crud|sunucu|server|kur|yaz|oluştur|olustur|kod)\b", t):
            tekil = ["proje_yaz"]
        elif re.search(r"\b(nedir|ne\s+demek)\b", t):
            tekil = ["arastirma"]
        elif len(t) > 80 and re.search(r"\b(api|fastapi|uygulama|proje)\b", t):
            tekil = ["proje_yaz"]
        else:
            tekil = []
    # kanıt/çalıştır — olumsuzluk yoksa test_ve_debug ekle
    for m in re.finditer(r"\b(kan[ıi]t|çalıştır|calistir|doğrula|dogrula)\b", t):
        if not _olumsuz_mu(t, m.start(), m.end()):
            if "test_ve_debug" not in tekil:
                tekil.append("test_ve_debug")
            break
    # "göster" tek başına zayıf; "saat göster" / "çıktı göster" ile
    if re.search(r"\b(çıktı\s*göster|cikti\s*goster|saat\s*göster|kan[ıi]t\s*göster)\b", t):
        if "test_ve_debug" not in tekil:
            tekil.append("test_ve_debug")
    if "hesaplama" in tekil and "test_ve_debug" in tekil and not re.search(
        r"\b(?:test|pytest|unittest|çalıştır|calistir|derle|build|debug)\b", t, re.I,
    ):
        tekil.remove("test_ve_debug")
    return tekil


def internet_modu(istek: str) -> str:
    """'yok' | 'gerekirse' | 'zorunlu': kullanıcı internet araması istiyor mu?"""
    t = (istek or "").lower()
    choice = re.search(r"(?im)^\s*kullanıcı tercihi:\s*([^\n.]*)", t)
    if choice:
        selected = choice.group(1)
        if re.search(r"\b(hayır|hayir|no|offline|yok|kullanma|kullanılmasın|kullanilmasin)\b", selected):
            return "yok"
        if re.search(r"\b(evet|yes|internet|web|online|araştır|arastir|kullan)\b", selected):
            return "zorunlu"
    m = re.search(r"\b(internet|web|google|online|çevrimiçi|cevrimici|net)\w*\b.{0,160}\b(ara|arama|araştır|arastir|bak|öğren|ogren|bul|find|search|verify)", t) \
        or re.search(r"\b(ara|araştır|arastir|bul|find|search|verify)\w*\b.{0,40}\b(internet|web|google)\w*", t)
    if not m:
        return "yok"
    return "gerekirse" if _KOSULLU.search(t) else "zorunlu"


def faz_aciklama(faz: str) -> str:
    return {
        "arastirma": "Bilgi toplama / özellik çıkarma",
        "proje_yaz": "Sıfırdan proje veya kod yazma",
        "duzenle": "Mevcut dosya/proje düzenleme",
        "test_ve_debug": "Derleme, test, hata ayıklama",
        "dokumantasyon_pdf": "PDF / kılavuz / rapor",
        "sistem_gorevi": "Sistem/ağ komutları (izleme, tarama, yakalama, bakımlı süreçler)",
        "hesaplama": "Matematiksel hesaplama ve doğrulama",
    }.get(faz, faz)


# Geriye dönük: eski _niyet benzeri tek etiket
def niyet_ozet(istek: str) -> str:
    z = dinamik_adim_zinciri_cikar(istek)
    if not z:
        return "genel"
    if len(z) > 1:
        return "karisik"
    return {
        "arastirma": "arastirma",
        "proje_yaz": "proje",
        "duzenle": "proje",
        "test_ve_debug": "proje",
        "dokumantasyon_pdf": "arastirma",
    }.get(z[0], "genel")
