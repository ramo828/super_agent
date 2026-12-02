"""Hafıza araçları: hatırla / ogren / unut / hafiza_durumu (her adımda agent'a açık)."""
import json

from .. import knowledge as kb
from .. import learner
from ..registry import arac


@arac("Kalıcı hafızada (önceki konuşmalar, okunan makaleler, kodlar, dersler) arama yapar.", grup="hafiza",
      parametreler={"sorgu": "Aranacak konu", "adet": "Sonuç sayısı", "tur": "Boş veya: dokuman, kod_ornegi, kod, bilgi, tercih, ders, olay, yontem"})
def hatirla(sorgu: str, adet: int = 5, tur: str = "") -> str:
    notlar = kb.ara(sorgu, k=max(1, min(int(adet), 12)), kinds=[tur] if tur else None)
    return json.dumps({"sorgu": sorgu, "adet": len(notlar), "sonuclar": [
        {"tur": n["kind"], "kaynak": n["source"], "baslik": n["title"], "icerik": n["content"][:700], "tarih": n["created"]}
        for n in notlar]}, ensure_ascii=False)


@arac("Önemli bir bilgiyi kalıcı hafızaya kaydeder.", grup="hafiza",
      parametreler={"bilgi": "Kaydedilecek bilgi", "baslik": "Kısa başlık", "etiketler": "Boşlukla ayrılmış etiketler"})
def ogren(bilgi: str, baslik: str = "", etiketler: str = "") -> str:
    if not learner._aktif():
        return json.dumps({"hata": "Kalıcı öğrenme SUPER_AGENT_NO_LEARN veya yapılandırma ile kapalı."}, ensure_ascii=False)
    nid = kb.ekle("bilgi", bilgi, title=baslik, source="agent", tags=etiketler, importance=1.0)
    return json.dumps({"basarili": nid is not None, "not_id": nid}, ensure_ascii=False)


@arac("Bir kaynağa (URL/dosya) ait tüm hafıza notlarını siler.", grup="hafiza", parametreler={"kaynak": "Kaynak adı/URL"})
def unut(kaynak: str) -> str:
    return json.dumps({"silinen": kb.kaynagi_sil(kaynak)}, ensure_ascii=False)


@arac("Hafıza istatistiklerini (kaç not, hangi türler) gösterir.", grup="hafiza")
def hafiza_durumu() -> str:
    return json.dumps(kb.istatistik(), ensure_ascii=False)
