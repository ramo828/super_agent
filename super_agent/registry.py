"""Araç kayıt sistemi: yeni araç eklemek = bir Python fonksiyonuna @arac(...) yazmak.

Örnek (araclar/ veya eklentiler/ klasörüne bir .py dosyası bırak, otomatik yüklenir):

    from super_agent.registry import arac

    @arac("İki sayıyı toplar.", grup="matematik", anahtar=("topla", "toplam"),
          parametreler={"a": "Birinci sayı", "b": "İkinci sayı"})
    def topla(a: int, b: int = 0) -> str:
        return str(a + b)

Şema; fonksiyon imzasından (tip ipuçları + varsayılan değerler) otomatik üretilir.
"""
import functools
import hashlib
import importlib
import importlib.util
import inspect
import json
import os
import pkgutil
import sys
from pathlib import Path
from typing import get_type_hints, get_origin, get_args, Union

from . import config

ARACLAR: dict[str, dict] = {}   # ad -> {"fn", "schema", "grup", "anahtar"}
YUKLEME_HATALARI: list[str] = []
_TIPLER = {str: "string", int: "integer", float: "number", bool: "boolean", dict: "object", list: "array"}

# Var olan araçlar için grup bilgisi (şemaları tools.py'de aynen korunur)
CEKIRDEK = {"mevcut_dosyalari_listele", "dosya_oku", "dosya_yaz", "klasor_olustur", "komut_calistir", "dosya_ara",
            "surec_baslat", "surec_log", "surec_durum", "surec_durdur", "surec_girdi_gonder", "http_istek_stdlib"}
# Bu gruplar her adımda gönderilir
HER_ZAMAN = {"cekirdek", "hafiza", "surec"}


def _norm(m: str) -> str:
    return (m or "").replace("İ", "i").replace("I", "ı").lower()


def sema_uret(fn, aciklama: str, parametreler: dict | None = None) -> dict:
    sig = inspect.signature(fn)
    props, gerekli = {}, []
    # get_type_hints future annotations metinlerini cozer
    try:
        hints = get_type_hints(fn)
    except Exception:
        hints = {}
    for ad, p in sig.parameters.items():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        ann = hints.get(ad, p.annotation)
        # str annotation (future) veya Union/Optional
        if isinstance(ann, str):
            al = ann.lower().replace(" ", "")
            if al in ("bool", "boolean"):
                ann = bool
            elif al in ("int", "integer"):
                ann = int
            elif al in ("float", "number"):
                ann = float
            elif "list" in al:
                ann = list
            elif "dict" in al:
                ann = dict
            else:
                ann = str
        origin = get_origin(ann)
        if origin is Union or str(origin) == "typing.Union" or str(origin) == "<class 'types.UnionType'>":
            args = [a for a in get_args(ann) if a is not type(None)]
            ann = args[0] if args else str
            origin = get_origin(ann)
        if origin in (list, tuple, set):
            ann = list
        elif origin is dict:
            ann = dict
        elif getattr(ann, "__args__", None) and not origin:
            ann = next((a for a in ann.__args__ if a is not type(None)), str)
        tip = _TIPLER.get(ann, "string")
        props[ad] = {"type": tip}
        if parametreler and ad in parametreler:
            props[ad]["description"] = parametreler[ad]
        if p.default is inspect.Parameter.empty:
            gerekli.append(ad)
    return {"type": "function", "function": {"name": fn.__name__, "description": aciklama,
            "parameters": {"type": "object", "properties": props, "required": gerekli}}}


def arac(aciklama: str, grup: str = "genel", anahtar: tuple = (), parametreler: dict | None = None):
    """Fonksiyonu agent aracı olarak kaydeder. grup: cekirdek/hafiza her zaman gönderilir;
    diğer gruplar adım metninde `anahtar` kelimelerinden biri geçince gönderilir."""
    def dekorator(fn):
        ARACLAR[fn.__name__] = {"fn": _sarmala(fn), "schema": sema_uret(fn, aciklama, parametreler),
                                "grup": grup, "anahtar": tuple(_norm(a) for a in anahtar)}
        return fn
    return dekorator


def _sarmala(fn):
    """wraps ile imzayi koru; cagri aninda tip donusumu; hatalari JSON olarak dondur."""
    @functools.wraps(fn)
    def calistir(**kwargs):
        try:
            sig = inspect.signature(fn)
            try:
                hints = get_type_hints(fn)
            except Exception:
                hints = {}
            coerced = {}
            yoksayilan = []
            for k, v in kwargs.items():
                if k not in sig.parameters:
                    yoksayilan.append(k)
                    continue
                ann = hints.get(k, sig.parameters[k].annotation)
                if isinstance(ann, str):
                    al = ann.lower().replace(" ", "")
                    if al in ("bool", "boolean"):
                        ann = bool
                    elif al in ("int", "integer"):
                        ann = int
                    elif al in ("float", "number"):
                        ann = float
                origin = get_origin(ann)
                if origin is Union or str(origin) == "<class 'types.UnionType'>":
                    args = [a for a in get_args(ann) if a is not type(None)]
                    ann = args[0] if args else str
                if ann is bool and isinstance(v, str):
                    vl = v.strip().lower()
                    if vl in ("true", "evet", "1", "yes", "on"):
                        v = True
                    elif vl in ("false", "hayir", "hayır", "0", "no", "off"):
                        v = False
                elif ann is int and isinstance(v, str):
                    try:
                        v = int(v.strip())
                    except ValueError:
                        # "port 8000" / "8000sn" gibi: ilk tam sayıyı çek
                        import re as _re
                        m = _re.search(r"-?\d+", v)
                        if m:
                            try:
                                v = int(m.group(0))
                            except ValueError:
                                return json.dumps({"hata": f"{k} integer olmali, alindi: {v!r}"}, ensure_ascii=False)
                        else:
                            return json.dumps({"hata": f"{k} integer olmali, alindi: {v!r}"}, ensure_ascii=False)
                elif ann is float and isinstance(v, (str, int)):
                    try:
                        v = float(v)
                    except ValueError:
                        return json.dumps({"hata": f"{k} float olmali, alindi: {v!r}"}, ensure_ascii=False)
                coerced[k] = v
            sonuc = fn(**coerced)
            sonuc = sonuc if isinstance(sonuc, str) else json.dumps(sonuc, ensure_ascii=False, default=str)
            if yoksayilan:
                try:
                    d = json.loads(sonuc)
                    if isinstance(d, dict):
                        d["uyari_yoksayilan_parametreler"] = yoksayilan
                        sonuc = json.dumps(d, ensure_ascii=False)
                except Exception:
                    pass
            return sonuc
        except Exception as e:
            return json.dumps({"hata": str(e)}, ensure_ascii=False)
    return calistir


def eklentileri_yukle() -> None:
    """Çekirdek araçları yükler; dış eklentiler yalnızca açık ve hash allowlist ile yüklenir."""
    from . import araclar
    for m in pkgutil.iter_modules(araclar.__path__):
        try:
            importlib.import_module(f"{araclar.__name__}.{m.name}")
        except Exception as e:
            YUKLEME_HATALARI.append(f"araclar.{m.name}: {e}")
    if os.getenv("SUPER_AGENT_ENABLE_PLUGINS") != "1":
        return
    izinli_hashler = {
        value.strip().lower()
        for value in os.getenv("SUPER_AGENT_PLUGIN_SHA256", "").split(",")
        if value.strip()
    }
    klasor = Path(config.EKLENTI_KLASORU)
    if klasor.is_dir():
        for dosya in sorted(klasor.glob("*.py")):
            if dosya.name.startswith("_"):
                continue
            try:
                digest = hashlib.sha256(dosya.read_bytes()).hexdigest()
                if digest not in izinli_hashler:
                    YUKLEME_HATALARI.append(f"eklentiler/{dosya.name}: SHA-256 izin listesinde değil")
                    continue
                spec = importlib.util.spec_from_file_location(f"eklenti_{dosya.stem}", dosya)
                modul = importlib.util.module_from_spec(spec)
                sys.modules[spec.name] = modul
                spec.loader.exec_module(modul)
            except Exception as e:
                YUKLEME_HATALARI.append(f"eklentiler/{dosya.name}: {e}")


def _kelimeler(metin: str) -> list[str]:
    import re as _re
    return _re.findall(r"[\wçğıöşü]+", _norm(metin))


def araclari_sec(adim_metni: str, tum_araclar: list[dict], grup_haritasi: dict[str, str],
                 ekstra_gruplar: tuple = ()) -> list[dict]:
    """Adım metnine göre ilgili araç şemalarını seçer (küçük modellerde bağlam/doğruluk kazancı).

    2.9.0: eşleşme artık KELİME ÖNEKİ ile yapılır. Eski alt-dize eşleşmesinde 'ara' anahtarı
    'arayüz', 'parametre', 'ekranda'... gibi kelimelerde tetikleniyor ve ilgisiz araçlar seçiliyordu.
    ekstra_gruplar: her zaman eklenecek gruplar (ör. internet araması serbestse 'web')."""
    if not config.TOOL_SECIMI:
        return tum_araclar
    metin = _norm(adim_metni)
    kelimeler = _kelimeler(adim_metni)
    web_var = "http" in metin or "www." in metin
    secilen = []
    for sema in tum_araclar:
        ad = sema["function"]["name"]
        grup = grup_haritasi.get(ad, "cekirdek")
        if grup in HER_ZAMAN or grup in ekstra_gruplar or (web_var and grup == "web"):
            secilen.append(sema)
            continue
        anahtar = ARACLAR.get(ad, {}).get("anahtar", ())
        if any(any(k == a or (len(a) >= 4 and k.startswith(a)) for k in kelimeler) or (" " in a and a in metin) for a in anahtar):
            secilen.append(sema)
    return secilen or tum_araclar
