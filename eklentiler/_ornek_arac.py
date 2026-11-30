"""Örnek eklenti. Kullanmak için dosyanın adını '_' olmadan değiştir (örn. benim_arac.py) ve agent'ı yeniden başlat.
Başında '_' olan dosyalar yüklenmez. Şema, fonksiyon imzasından otomatik üretilir."""
from super_agent.registry import arac


@arac("İki sayıyı toplar.", grup="matematik", anahtar=("topla", "toplam"),
      parametreler={"a": "Birinci sayı", "b": "İkinci sayı"})
def topla(a: int, b: int = 0) -> str:
    return str(a + b)
