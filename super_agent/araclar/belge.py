"""Belge okuma: pdf, docx, pptx, html, txt/md/kod dosyaları ve URL'ler."""
import json

from ..belgeler import metin_cikar
from ..learner import dokuman_ogren
from ..registry import arac


@arac("PDF, DOCX, PPTX, XLSX, CSV, HTML, TXT dosyasını veya bir URL'yi okur. Uzun belgelerde sayfa/parça numarasıyla ilerle.",
      grup="belge", anahtar=("pdf", "docx", "pptx", "xlsx", "excel", "csv", "belge", "doküman", "dokuman", "makale", "kitap", "rapor", "word", "sunum", "tablo"),
      parametreler={"kaynak": "Dosya yolu veya URL", "baslangic": "Başlangıç karakteri (sayfalama)",
                    "maks_karakter": "Bu çağrıda dönecek karakter", "ogren": "true ise belge bilgi tabanına kaydedilir"})
def belge_oku(kaynak: str, baslangic: int = 0, maks_karakter: int = 5000, ogren: bool = True) -> str:
    try:
        b = metin_cikar(kaynak)
    except Exception as e:
        return json.dumps({"hata": str(e)}, ensure_ascii=False)
    metin = b["metin"]
    if ogren and baslangic == 0:
        dokuman_ogren(b["kaynak"], metin, b["baslik"], b["kodlar"], importance=1.0)
    parca = metin[baslangic: baslangic + maks_karakter]
    kalan = max(0, len(metin) - baslangic - len(parca))
    return json.dumps({"kaynak": b["kaynak"], "tur": b["tur"], "baslik": b["baslik"], "toplam_karakter": len(metin),
                       "baslangic": baslangic, "icerik": parca,
                       "devam": f"Devamı için baslangic={baslangic + len(parca)} kullan" if kalan else "bitti"},
                      ensure_ascii=False)
