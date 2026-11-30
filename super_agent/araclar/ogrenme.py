"""Öğrenme araçları: makale/belge öğrenme ve dokümantasyon sitesi tarama (yeni dil/kütüphane öğrenmek için)."""
import json
import time
from collections import deque
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

from .. import config
from .. import knowledge as kb
from ..belgeler import metin_cikar, html_ayristir, indir, _kodla
from ..learner import dokuman_ogren, ozet_cikar_sezgisel, llm_ile_damitla
from ..registry import arac

ANAHTAR = ("öğren", "ogren", "dokümantasyon", "dokumantasyon", "docs", "documentation", "tara", "crawl",
           "makale", "kitap", "pdf", "docx", "oku", "yeni dil", "kütüphane", "kutuphane")
ATLA_UZANTI = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".zip", ".tar", ".gz", ".exe", ".mp4", ".css", ".js", ".woff", ".woff2"}


@arac("Bir makale/belge/PDF/DOCX/URL'yi baştan sona okuyup öğrenir: parçalara ayırıp hafızaya kaydeder ve özet çıkarır. "
      "Sonraki konuşmalarda bu bilgi hatırlanır.", grup="ogrenme", anahtar=ANAHTAR,
      parametreler={"kaynak": "Dosya yolu veya URL", "konu": "Etiket/konu (örn. 'rust async')",
                    "llm_ozet": "true ise LLM ile kalıcı bilgi damıtılır (yavaş ama daha zeki)"})
def makale_ogren(kaynak: str, konu: str = "", llm_ozet: bool = False) -> str:
    try:
        b = metin_cikar(kaynak)
    except Exception as e:
        return json.dumps({"hata": str(e)}, ensure_ascii=False)
    metin = b["metin"][:400_000]
    if len(metin.strip()) < 20:
        return json.dumps({"hata": "Belgeden anlamlı metin çıkarılamadı (taranmış/görsel PDF olabilir)."}, ensure_ascii=False)
    sonuc = dokuman_ogren(b["kaynak"], metin, b["baslik"], b["kodlar"], importance=1.5, konu=konu, maks_parca=600)
    ozet = ozet_cikar_sezgisel(metin, b["baslik"])
    if ozet:
        kb.ekle("ozet", ozet, title=b["baslik"], source=b["kaynak"], tags=konu, importance=2.0, anahtar=f"ozet:{b['kaynak']}")
    bilgiler = llm_ile_damitla(f"Başlık: {b['baslik']}\n{ozet or metin[:3000]}") if llm_ozet else []
    return json.dumps({"kaynak": b["kaynak"], "baslik": b["baslik"], "karakter": len(metin), "ogrenilen_parca": sonuc["parca"],
                       "kod_ornegi": sonuc["kod"], "ozet": ozet[:1200], "damitilan_bilgi": bilgiler}, ensure_ascii=False)


def _robots(taban: str):
    rp = RobotFileParser()
    try:
        rp.set_url(f"{taban}/robots.txt")
        rp.read()
        return rp
    except Exception:
        return None


@arac("Bir dokümantasyon sitesini (örn. yeni bir programlama dilinin docs'u) gezerek tüm sayfaları okur, metin ve kod "
      "örneklerini hafızaya kaydeder. Sonra o dilde kod yazarken hatırla aracıyla kullanılır.", grup="ogrenme",
      anahtar=ANAHTAR,
      parametreler={"baslangic_url": "Dokümantasyon başlangıç adresi", "konu": "Konu etiketi (örn. 'zig dili')",
                    "maks_sayfa": "En fazla sayfa", "yol_oneki": "Sadece bu yol önekiyle başlayan sayfalar (boşsa başlangıç klasörü)",
                    "gecikme": "İstekler arası saniye"})
def dokuman_tara(baslangic_url: str, konu: str = "", maks_sayfa: int = 25, yol_oneki: str = "", gecikme: float = 0.5) -> str:
    maks_sayfa = max(1, min(int(maks_sayfa), config.DOKUMAN_MAKS_SAYFA))
    p0 = urlparse(baslangic_url)
    if p0.scheme not in ("http", "https") or not p0.netloc:
        return json.dumps({"hata": "Geçerli bir http(s) adresi ver."}, ensure_ascii=False)
    taban = f"{p0.scheme}://{p0.netloc}"
    onek = yol_oneki or (p0.path if p0.path.endswith("/") else p0.path.rsplit("/", 1)[0] + "/")
    rp = _robots(taban)
    kuyruk, gorulen, basliklar = deque([baslangic_url.split("#")[0]]), set(), []
    parca = kod = hata = 0
    t0 = time.time()
    while kuyruk and len(gorulen) < maks_sayfa and time.time() - t0 < config.DOKUMAN_MAKS_SURE:
        url = kuyruk.popleft()
        if url in gorulen:
            continue
        gorulen.add(url)
        if rp and not rp.can_fetch(config.WEB_USER_AGENT, url):
            continue
        try:
            veri, ctype, son = indir(url)
            if "html" not in ctype and "text" not in ctype:
                continue
            h = html_ayristir(_kodla(veri), son)
        except Exception:
            hata += 1
            continue
        s = dokuman_ogren(son, h["metin"], h["baslik"], h["kodlar"], importance=1.4, konu=konu, maks_parca=40)
        parca += s["parca"]; kod += s["kod"]
        basliklar.append(h["baslik"] or son)
        for link, _ in h["baglantilar"]:
            pl = urlparse(link)
            if pl.netloc == p0.netloc and pl.path.startswith(onek) and Path(pl.path).suffix.lower() not in ATLA_UZANTI \
                    and link not in gorulen and link not in kuyruk:
                kuyruk.append(link.split("?")[0])
        time.sleep(max(0.0, float(gecikme)))
    kb.ekle("bilgi", f"'{konu or p0.netloc}' dokümantasyonu tarandı ({baslangic_url}): {len(gorulen)-hata} sayfa, "
            f"{parca} metin parçası, {kod} kod örneği hafızada. Başlıklar: {'; '.join(basliklar[:12])}",
            title="Öğrenilen dokümantasyon", source=baslangic_url, tags=konu, importance=2.5, anahtar=f"tara:{baslangic_url}")
    return json.dumps({"taranan_sayfa": len(gorulen) - hata, "hata": hata, "metin_parcasi": parca, "kod_ornegi": kod,
                       "bekleyen_sayfa": len(kuyruk), "sure_sn": round(time.time() - t0, 1), "basliklar": basliklar[:15]},
                      ensure_ascii=False)
