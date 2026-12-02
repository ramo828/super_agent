"""Opt-in, topic-specific research packs kept outside the agent's core flow."""
from __future__ import annotations

import json
import re
from collections.abc import Callable


_TURKISH_DISTANCE_SALE_RE = re.compile(
    r"cayma|mesafeli|internet alışveriş|internet alisveris",
    re.I,
)
_ENGLISH_DISTANCE_SALE_RE = re.compile(
    r"online purchases?|distance (?:sales?|contracts?)|consumer.{0,30}withdrawal",
    re.I,
)
_TURKEY_JURISDICTION_RE = re.compile(r"turkey|turkish|türkiye|turkiye|6502", re.I)
_AZERBAIJAN_RE = re.compile(r"azerbaycan|azerbaijan|qazax|baku", re.I)
_GERMANY_RE = re.compile(r"\b(?:almanya|germany|deutschland|bundesministerium)\b", re.I)
_EU_GDPR_RE = re.compile(r"\b(?:gdpr|gdrp|eu data protection|data protection regulation)\b", re.I)
_DISTANCE_SALE_GUIDE = (
    "https://tuketici.ticaret.gov.tr/yayinlar/tuketici-bilgi-rehberi/"
    "mesafeli-sozlesmeler-hakkinda-bilgilendirme"
)
_AZERBAIJAN_PRIMARY = "https://e-qanun.az/"
_GERMANY_PRIMARY = "https://www.gesetze-im-internet.de/stgb/"
_EU_PRIMARY = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32016R0679"


def _is_turkey_distance_sale_request(request: str) -> bool:
    text = request or ""
    return bool(
        _TURKISH_DISTANCE_SALE_RE.search(text)
        or (
            _TURKEY_JURISDICTION_RE.search(text)
            and _ENGLISH_DISTANCE_SALE_RE.search(text)
        )
    )


def legal_queries(request: str) -> dict[str, list[str]] | None:
    if _AZERBAIJAN_RE.search(request or ""):
        return {
            "english": [
                "Azerbaijan official primary legislation e-qanun English adult consent criminal code",
                "Azerbaijan official Ministry of Justice law database criminal code adult private conduct",
            ],
            "local": [
                "Azərbaycan e-qanun Cinayət Məcəlləsi rəsmi mətn yetkin şəxslər razılıq",
                "Azərbaycan Ədliyyə Nazirliyi qanunvericilik məlumat sistemi Cinayət Məcəlləsi",
            ],
        }
    if not _is_turkey_distance_sale_request(request):
        return None
    return {
        "english": [
            "Turkey Law No. 6502 Article 48 distance contracts withdrawal right official",
            "Turkey Distance Contracts Regulation withdrawal right exceptions official text",
        ],
        "local": [
            "6502 sayılı Kanun 48 inci madde mesafeli sözleşme cayma hakkı site:tuketici.ticaret.gov.tr",
            "Mesafeli Sözleşmeler Yönetmeliği cayma hakkı istisnalar resmi metin site:mevzuat.gov.tr",
        ],
    }


def legal_official_fallbacks(request: str) -> list[str]:
    if _is_turkey_distance_sale_request(request):
        return [_DISTANCE_SALE_GUIDE]
    if _AZERBAIJAN_RE.search(request or ""):
        return [_AZERBAIJAN_PRIMARY]
    if _GERMANY_RE.search(request or ""):
        return [_GERMANY_PRIMARY]
    if _EU_GDPR_RE.search(request or ""):
        return [_EU_PRIMARY]
    return []


def source_guard(answer: str, request: str) -> str:
    """Append verified primary-source context and prevent unsupported legal certainty."""
    text = str(answer or "").strip()
    fallbacks = legal_official_fallbacks(request)
    if not fallbacks:
        return text
    urls = "\n".join(f"- Resmî birincil kaynak: {url}" for url in fallbacks)
    if not any(url in text for url in fallbacks):
        text = f"{text.rstrip()}\n\n{urls}".strip()
    if "doğrulanamadı" not in text.lower() and "verified" not in text.lower():
        text = (
            f"{text.rstrip()}\n\n"
            "Madde/süre/suç sonucu açıkça doğrulanamadan kesin hukuki hüküm verilmemiştir; "
            "somut uyuşmazlık için yerel lisanslı hukuk uzmanına danışın."
        )
    return text


def focus_source(result: str, request: str) -> str:
    if not legal_official_fallbacks(request):
        return result
    try:
        data = json.loads(result)
    except (TypeError, ValueError):
        return result
    if not isinstance(data, dict) or data.get("url") not in legal_official_fallbacks(request):
        return result
    text = str(data.get("icerik") or "")

    def section(start: str, end: str) -> str:
        first = re.search(start, text, re.I)
        if not first:
            return ""
        next_section = re.search(end, text[first.end():], re.I)
        stop = first.end() + next_section.start() if next_section else min(len(text), first.start() + 5000)
        return text[first.start():stop].strip()

    legal_basis = re.search(
        r"Mesafeli sözleşmeler, 6502 sayılı Tüketicinin Korunması Hakkında Kanunun.{0,220}",
        text, re.I,
    )
    period = section(
        r"cayma hakkı hangi sürede",
        r"Mesafeli sözleşmelerde, ürünün fiyatı dışındaki ilave ödemeler",
    )
    exceptions = section(
        r"Mesafeli sözleşmelerde cayma hakkı hangi durumlarda kullanılamaz",
        r"Mesafeli yöntemle satın alınıp teslimatı yapılmış",
    )
    relevant = [
        f"Hukuki dayanak: {legal_basis.group(0)}" if legal_basis else "",
        period,
        exceptions,
    ]
    relevant = [part for part in relevant if part]
    if not period or not exceptions:
        return result
    data["icerik"] = "\n\n".join(relevant)
    data["toplam_karakter"] = len(text)
    data["icerik_odaklandi"] = True
    return json.dumps(data, ensure_ascii=False)


def answer_sufficient(
    answer: str,
    request: str,
    official_url_validator: Callable[[str], bool],
) -> bool:
    urls = re.findall(r"https://[^\s)\]>]+", answer or "", re.I)
    if not any(official_url_validator(url.rstrip(".,;")) for url in urls):
        return False
    fallbacks = legal_official_fallbacks(request)
    if not fallbacks:
        return True
    if not any(url in (answer or "") for url in fallbacks):
        return False
    normalized = (answer or "").replace("İ", "i").replace("I", "i").lower()
    period = bool(re.search(r"\b14\s*(?:gün\w*|days)\b|on dört gün|ondört gün", normalized))
    right_excluded = bool(re.search(
        r"cayma hakkı.{0,100}(?:kullanılamaz|kullanilamaz|kullanılamay|kullanilamay|"
        r"istisna|hariç|haric|yoktur)|"
        r"istisna.{0,120}(?:kullanılamaz|kullanilamaz|hakkı bulunmaz|hakkı yoktur|hariç|haric)",
        normalized,
    ))
    exception_categories = (
        r"özel istek|kişisel ihtiyaç|kişiye özel|özel ölç",
        r"çabuk bozul|bozulabil|son kullanma",
        r"hijyen|iç çamaşırı|küpe",
        r"dijital|cd|dvd|indirilen|elektronik ortam",
        r"otel|konaklama|belirli tarih|araba kiralama",
        r"ifa.*başla|hizmet.*başla|tüketicinin onayı",
        r"altın|mücevher|piyasa.*dalgalan",
    )
    category_count = sum(bool(re.search(pattern, normalized, re.I)) for pattern in exception_categories)
    return period and right_excluded and category_count >= 2


def answer_fallback(result: str | None, request: str) -> str | None:
    fallbacks = legal_official_fallbacks(request)
    if not result or not fallbacks:
        return None
    try:
        data = json.loads(result)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("url") not in fallbacks:
        return None
    source = str(data.get("icerik") or "")
    normalized = source.replace("İ", "i").replace("I", "i").lower()
    if (
        "on dört gün içinde" not in normalized
        or "cayma hakkı hangi durumlarda kullanılamaz" not in normalized
        or "6502 sayılı tüketicinin korunması hakkında kanunun 48" not in normalized
    ):
        return None
    category_sources = (
        ("özel istek ve ihtiyaçlar doğrultusunda hazırlanan mallar", "kişiye özel hazırlanan mallar"),
        ("çabuk bozulabilen", "çabuk bozulabilen mallar"),
        ("sağlık ve hijyen açısından uygun olmayan", "açılmış hijyen ürünleri"),
        ("belirli bir tarihte veya dönemde", "belirli tarihli konaklama, taşıma veya eğlence hizmetleri"),
        ("elektronik ortamda anında ifa edilen", "anında sunulan dijital içerik veya hizmetler"),
        ("tüketicinin onayı ile ifasına başlanan", "tüketici onayıyla erken başlanan hizmetler"),
    )
    categories = [summary for phrase, summary in category_sources if phrase in normalized]
    if len(categories) < 2:
        return None
    url = str(data["url"])
    return (
        "Resmî Ticaret Bakanlığı rehberine göre, mesafeli satışlarda tüketici cayma hakkını malı teslim aldıktan "
        "itibaren (hizmet sözleşmelerinde sözleşmenin kurulduğu andan itibaren) 14 gün içinde, gerekçe "
        "göstermeden ve cezai şart ödemeden kullanabilir; mal teslim edilmeden önce de cayabilir.\n\n"
        "Rehberde cayma hakkının kullanılamadığı başlıca istisnalar: "
        + "; ".join(categories)
        + ". Bu hallerde cayma hakkı kullanılamaz.\n\n"
        "Dayanak: rehber, mesafeli sözleşmeleri 6502 sayılı Kanun'un 48. maddesine dayandırıyor; "
        "istisnalar için ayrıca bir yönetmelik madde numarası bu sayfada doğrulanmadığından belirtmiyorum. "
        "Genel bilgilendirmedir; somut uyuşmazlık için hukuk uzmanına danışın.\n"
        f"Kaynak: {url}"
    )
