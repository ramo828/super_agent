"""Hata onarım motoru (eski 'duzenle' planlayıcı+executor döngüsünün yerine).

Eski akışta derleyici hatası düzeltme adımına HİÇ ulaşmıyordu (adım metni 160 karaktere kırpılıyordu ve model
sadece "ÖNCEKİ İSTEK: merhaba..." görüyordu), model de tüm dosyayı baştan yazıp aynı hatayı üretiyordu.
Burada: gerçek hata + ilgili dosya içerikleri + ortam bilgisi tek bir JSON-modlu çağrıyla modele verilir,
model 'eski→yeni' yamaları (veya eksik dosya için tam içerik) döndürür, yamalar güvenle uygulanır.
İnternet serbestse ve hata tekrarlıyorsa önce web_ara ile ipucu toplanır.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import config as cfg
from .anlayici import dizin_ozeti
from .guvenlik import yol_guvenli
from .llm import json_cikar, ollama_chat
from .ortam import ortam_ozeti

_KONUM_RE = re.compile(r"([\w./-]+\.\w{1,5}):(\d+)")


def _dosya_bul(kok: Path, ad: str) -> Path | None:
    p = Path(ad)
    for aday in (kok / p, kok / p.name):
        if aday.is_file():
            return aday
    for q in kok.rglob(p.name):
        if q.is_file() and "build" not in q.relative_to(kok).parts:
            return q
    return None


def hata_dosyalari(kok: Path, hatalar: str, maks: int = 4) -> list[tuple[Path, int]]:
    out, gorulen = [], set()
    for ad, satir in _KONUM_RE.findall(hatalar or ""):
        f = _dosya_bul(kok, ad)
        if f and f not in gorulen:
            gorulen.add(f)
            out.append((f, int(satir)))
        if len(out) >= maks:
            break
    return out


def _numarali(f: Path, satir: int, tam_limit: int = 6000) -> str:
    txt = f.read_text(encoding="utf-8", errors="replace")
    satirlar = txt.splitlines()
    if len(txt) <= tam_limit:
        secilen, bas = satirlar, 1
    else:
        bas = max(1, satir - 40)
        secilen = satirlar[bas - 1: satir + 40]
    return "\n".join(f"{bas + i:4d}| {s}" for i, s in enumerate(secilen))


def _internet_ipucu(hatalar: str, spec: dict) -> str:
    if spec.get("internet_arama", "yok") == "yok":
        return ""
    ilk = next((s.strip() for s in (hatalar or "").splitlines() if re.search(r"error|hata|Error", s)), "")
    if not ilk:
        return ""
    try:
        from .tools import TOOL_MAP
        sorgu = re.sub(r"[\w./-]+\.\w+:\d+(:\d+)?:?", "", ilk)[:120] + " " + " ".join((spec.get("yigin") or [])[:3])
        r = json.loads(TOOL_MAP["web_ara"](sorgu=sorgu.strip(), adet=3))
        return "\n".join(f"- {x.get('baslik','')}: {x.get('ozet','')[:200]}" for x in (r.get("sonuclar") or [])[:3])
    except Exception:
        return ""


def _yama_uygula(kok: Path, d: dict) -> tuple[bool, str]:
    ad = str(d.get("dosya") or "").strip()
    if not ad:
        return False, "dosya adı yok"
    hedef = (kok / ad).resolve()
    try:
        hedef.relative_to(kok.resolve())
    except ValueError:
        return False, f"{ad}: proje dışına yazma reddedildi"
    try:
        yol_guvenli(hedef, yazma=True)
    except PermissionError as e:
        return False, str(e)
    islem = (d.get("islem") or ("yaz" if "icerik" in d else "degistir")).lower()
    if islem in ("yaz", "olustur", "write"):
        from .tools import dosya_yaz
        r = json.loads(dosya_yaz(str(hedef), str(d.get("icerik") or "")))
        return bool(r.get("basarili")), r.get("hata") or f"{ad} yazıldı"
    eski, yeni = d.get("eski"), d.get("yeni")
    if not isinstance(eski, str) or not isinstance(yeni, str) or not eski:
        return False, f"{ad}: eski/yeni eksik"
    if not hedef.is_file():
        return False, f"{ad}: dosya yok (yeni dosya için islem=yaz kullan)"
    txt = hedef.read_text(encoding="utf-8", errors="replace")
    n = txt.count(eski)
    if n == 0:  # girinti/boşluk farkı toleransı
        norm = lambda s: re.sub(r"[ \t]+", " ", s).strip()
        satirlar = txt.splitlines(keepends=True)
        hedef_n = norm(eski)
        for i in range(len(satirlar)):
            for j in range(i + 1, min(i + 1 + eski.count("\n") + 2, len(satirlar) + 1)):
                if norm("".join(satirlar[i:j])) == hedef_n:
                    eski, n = "".join(satirlar[i:j]), 1
                    break
            if n:
                break
    if n != 1:
        return False, f"{ad}: eski metin {'bulunamadı' if n == 0 else f'{n} kez geçiyor'}"
    hedef.write_text(txt.replace(eski, yeni, 1), encoding="utf-8")
    return True, f"{ad} yamalandı"


def onar(spec: dict, kok: Path | str, dogrulama: dict, istek: str, tur: int = 1, onceki: list[str] | None = None) -> dict:
    """Bir onarım turu. Döner: {"uygulanan": [...], "basarisiz": [...], "aciklama": str, "model": str}"""
    kok = Path(kok)
    hatalar = (dogrulama.get("hatalar") or "")[:3500]
    dosyalar = hata_dosyalari(kok, hatalar)
    baglam = []
    for f, s in dosyalar:
        baglam.append(f"### {f.relative_to(kok)}\n{_numarali(f, s)}")
    if not dosyalar:  # konum yoksa küçük dosyaları ver
        for f in sorted(kok.rglob("*"))[:200]:
            if f.is_file() and f.stat().st_size < 3000 and f.suffix in (".cpp", ".h", ".qml", ".py", ".rs", ".go", ".js", ".txt", ".toml", ".json") \
                    and "build" not in f.relative_to(kok).parts and len(baglam) < 4:
                baglam.append(f"### {f.relative_to(kok)}\n{_numarali(f, 1)}")
    ipucu = _internet_ipucu(hatalar, spec) if tur >= 2 else ""
    sistem = (
        "Sen hata düzelten bir yazılım mühendisisin. Derleme/test hatalarını inceleyip YALNIZCA şu JSON'u döndür:\n"
        '{"aciklama":"kök neden (1 cümle)","duzeltmeler":[\n'
        '  {"dosya":"proje köküne göre yol","islem":"degistir","eski":"dosyadan BİREBİR kopyalanmış, dosyada TEK kez geçen metin","yeni":"yerine gelecek metin"},\n'
        '  {"dosya":"yeni/eksik dosya yolu","islem":"yaz","icerik":"dosyanın TAM içeriği"}]}\n'
        "KURALLAR: Yalnız hatayı gideren en küçük değişiklik. 'eski' metin satır numarası içermez, girintisi birebir aynıdır. "
        "Eksik dosya (ör. CMakeLists.txt) için islem=yaz. Yer tutucu ('...') yazma. Kullanıcının istemediği dil/çatı ekleme. "
        "Hata 'ortam eksik' (kurulu olmayan paket) ise kodu değiştirme: duzeltmeler boş liste ver."
    )
    user = (
        f"KULLANICI İSTEĞİ: {istek[:500]}\nÖzellikler: {'; '.join(spec.get('ozellikler') or []) or '-'}\n"
        f"Yığın: {', '.join(spec.get('yigin') or []) or '-'} | Kısıtlar: {'; '.join(spec.get('kisitlar') or []) or '-'}\n\n"
        f"ORTAM:\n{ortam_ozeti()}\n\nPROJE DOSYALARI:\n{dizin_ozeti(kok)}\n\nHATALAR (tur {tur}):\n{hatalar}\n\n"
        f"İLGİLİ DOSYALAR:\n" + ("\n\n".join(baglam) or "(konum çıkarılamadı)")
    )
    if onceki:
        user += "\n\nÖNCEKİ DENEMELER (aynısını tekrarlama):\n" + "\n".join(f"- {o}" for o in onceki[-3:])
    if ipucu:
        user += f"\n\nİNTERNET İPUÇLARI:\n{ipucu}"
    sonuc = {"uygulanan": [], "basarisiz": [], "aciklama": "", "model": cfg.EXECUTOR_MODEL}
    try:
        msg = ollama_chat(cfg.EXECUTOR_MODEL, [{"role": "system", "content": sistem}, {"role": "user", "content": user}],
                          temperature=0.1, json_modu=True)
    except Exception as e:
        sonuc["basarisiz"].append(f"LLM hatası: {e}")
        return sonuc
    veri = json_cikar(msg.get("content") or "", dict) or {}
    sonuc["aciklama"] = str(veri.get("aciklama") or "")[:300]
    for d in (veri.get("duzeltmeler") or [])[:8]:
        if not isinstance(d, dict):
            continue
        ok, mesaj = _yama_uygula(kok, d)
        (sonuc["uygulanan"] if ok else sonuc["basarisiz"]).append(mesaj)
    return sonuc
