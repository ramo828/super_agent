"""İnternet araçları: sayfa okuma, arama, HTTP istekleri (GET/POST/...)."""
import json
import re
from urllib.parse import parse_qs, unquote, urlparse

from .. import config
from ..belgeler import html_ayristir, metin_cikar
from ..learner import dokuman_ogren
from ..registry import arac
from ..safe_http import request as safe_http_request


def _kisalt(m: str, n: int) -> str:
    return m if len(m) <= n else m[:n] + f"\n…[kısaltıldı, toplam {len(m)} karakter]"


@arac("Bir web sayfasını okur ve temiz metnini döner. Kalıcı öğrenme yalnızca açıkça istenirse yapılır.", grup="web",
      anahtar=("web", "internet", "site", "sayfa", "url", "haber", "makale", "indir"),
      parametreler={"url": "Tam adres (https://...)", "maks_karakter": "Dönen metnin üst sınırı",
                    "ogren": "true ise sayfa bilgi tabanına kaydedilir; varsayılan false"})
def web_getir(url: str, maks_karakter: int = 5000, ogren: bool = False) -> str:
    try:
        belge = metin_cikar(url)
    except Exception as e:
        return json.dumps({"hata": f"İndirilemedi: {e}"}, ensure_ascii=False)
    govde, baslik = belge["metin"], belge["baslik"]
    if ogren:
        dokuman_ogren(belge["kaynak"], govde, baslik, belge["kodlar"], tur="dokuman", importance=0.9)
    return json.dumps({"url": belge["kaynak"], "baslik": baslik, "tur": belge["tur"], "toplam_karakter": len(govde),
                       "icerik": _kisalt(govde, maks_karakter),
                       "baglanti_ornekleri": [b for b, _ in belge["baglantilar"][:15]]}, ensure_ascii=False)


@arac("İnternette arama yapar (DuckDuckGo) ve başlık/url/özet listesi döner.", grup="web",
      anahtar=("ara", "araştır", "arastir", "google", "internet", "web", "bul", "araştırma"),
      parametreler={"sorgu": "Arama ifadesi", "adet": "Sonuç sayısı (1-10)"})
def web_ara(sorgu: str, adet: int = 5) -> str:
    headers = {"User-Agent": config.WEB_USER_AGENT}
    try:
        r = safe_http_request(
            "POST",
            "https://html.duckduckgo.com/html/",
            data={"q": sorgu},
            headers=headers,
            timeout=config.WEB_TIMEOUT,
            max_bytes=config.WEB_MAKS_BAYT,
        )
        r.raise_for_status()
        html = r.text
    except Exception as e:
        # Yedek: lite API benzeri
        try:
            from urllib.parse import urlencode
            query = urlencode({"q": sorgu, "format": "json", "no_html": 1, "skip_disambig": 1})
            r = safe_http_request(
                "GET",
                "https://api.duckduckgo.com/?" + query,
                headers=headers,
                timeout=config.WEB_TIMEOUT,
                max_bytes=config.WEB_MAKS_BAYT,
            )
            r.raise_for_status()
            data = json.loads(r.text)
            sonuc = []
            if data.get("AbstractText"):
                sonuc.append({
                    "baslik": data.get("Heading") or sorgu,
                    "url": data.get("AbstractURL") or "",
                    "ozet": data.get("AbstractText", "")[:400],
                })
            for t in data.get("RelatedTopics", [])[: max(1, min(int(adet), 10))]:
                if isinstance(t, dict) and t.get("Text"):
                    sonuc.append({
                        "baslik": t.get("Text", "")[:80],
                        "url": t.get("FirstURL", ""),
                        "ozet": t.get("Text", "")[:300],
                    })
            return json.dumps({"sorgu": sorgu, "sonuclar": sonuc, "kaynak": "api"}, ensure_ascii=False)
        except Exception as e2:
            return json.dumps({"hata": f"Arama başarısız: {e} | yedek: {e2}"}, ensure_ascii=False)

    sonuc = []
    # Birden fazla selector dene (DuckDuckGo HTML değişebilir)
    patterns = [
        r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>(.*?)(?=<a[^>]+class="result__a"|$)',
        r'<a[^>]+rel="noopener"[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
    ]
    for pat in patterns:
        for m in re.finditer(pat, html, re.DOTALL | re.IGNORECASE):
            groups = m.groups()
            href = groups[0]
            baslik = groups[1] if len(groups) > 1 else ""
            devam = groups[2] if len(groups) > 2 else ""
            if "uddg=" in href:
                try:
                    href = unquote(parse_qs(urlparse(href).query).get("uddg", [href])[0])
                except Exception:
                    pass
            ozet_m = re.search(r'class="result__snippet"[^>]*>(.*?)</(?:a|div|span)>', devam, re.DOTALL)
            temiz = lambda s: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s or "")).strip()
            item = {"baslik": temiz(baslik), "url": href, "ozet": temiz(ozet_m.group(1)) if ozet_m else ""}
            if item["url"] and item not in sonuc:
                sonuc.append(item)
            if len(sonuc) >= max(1, min(int(adet), 10)):
                break
        if sonuc:
            break
    return json.dumps({"sorgu": sorgu, "sonuclar": sonuc}, ensure_ascii=False)


def _json_ya_da_metin(x):
    if isinstance(x, (dict, list)) or x is None:
        return x
    try:
        return json.loads(x)
    except Exception:
        return x


@arac("Herhangi bir HTTP isteği gönderir (GET, POST, PUT, DELETE...). veri: JSON metni veya düz metin.", grup="web",
      anahtar=("post", "put", "api", "istek", "request", "http", "gönder", "gonder"),
      parametreler={"url": "Hedef adres", "metot": "GET, POST, PUT, PATCH, DELETE", "veri": "Gövde (JSON metni)",
                    "basliklar": "Başlıklar (JSON metni)", "maks_karakter": "Yanıt metni üst sınırı"})
def http_istek(url: str, metot: str = "GET", veri: str = "", basliklar: str = "", maks_karakter: int = 4000) -> str:
    metot = (metot or "GET").upper()
    if metot not in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"):
        return json.dumps({"hata": f"Geçersiz metot: {metot}"}, ensure_ascii=False)
    basl = {"User-Agent": config.WEB_USER_AGENT}
    b = _json_ya_da_metin(basliklar)
    if isinstance(b, dict):
        basl.update({str(k): str(v) for k, v in b.items()})
    govde = _json_ya_da_metin(veri) if veri else None
    try:
        r = safe_http_request(
            metot,
            url,
            headers=basl,
            json_data=govde if isinstance(govde, (dict, list)) else None,
            data=None if isinstance(govde, (dict, list)) else govde,
            timeout=config.WEB_TIMEOUT,
            max_bytes=config.WEB_MAKS_BAYT,
            allow_redirects=True,
        )
    except Exception as e:
        return json.dumps({"hata": str(e)}, ensure_ascii=False)
    if r.status_code >= 400:
        return json.dumps({"hata": f"HTTP {r.status_code}", "url": r.url}, ensure_ascii=False)
    metin = r.text
    if "html" in (r.headers.get("Content-Type") or "").lower():
        metin = html_ayristir(metin, r.url)["metin"]
    return json.dumps({"durum_kodu": r.status_code, "url": r.url,
                       "icerik_turu": r.headers.get("Content-Type", ""), "yanit": _kisalt(metin, maks_karakter)},
                      ensure_ascii=False)
