"""Planlayıcı: görev tanımından (spec) + gerçek ortam/dosya durumundan DİNAMİK plan üretir.

2.9.0:
- Sabit "C++/Qt için 5 adım / Qt6 / src/ düzeni" şablonları kalktı; plan prompt'u spec, ortam özeti (kurulu Qt5/Qt6,
  derleyiciler) ve mevcut gerçek dosyalarla kurulur. Şablon yalnızca LLM hiç yanıt vermezse son çare yedektir.
- Plan çıktısı doğrulanır/temizlenir (dict olmayan öğeler, tekrarlar, kendi içine kopyalama/taşıma adımları, PDF sızıntısı).
- Hata düzeltme (faz='duzenle') için artık onarim.py kullanılır; burada yalnızca açık düzenleme istekleri planlanır.
- _proje_adi: "adinda" kelimesinden "nda" çıkarma hatası giderildi (anlayici.proje_adi_cikar).
"""
from __future__ import annotations

import re

from . import config as cfg
from .anlayici import basit_mesaj_mi, dizin_ozeti, proje_adi_cikar, yigin_tespit, guvenli_proje_adi, konu_slug_uret
from .config import CONTEXT_TURNS
from .llm import json_cikar, ollama_chat
from .ortam import ortam_ozeti
from .workflow import dinamik_adim_zinciri_cikar


def _baglam_metni(onceki_baglam) -> str:
    if not onceki_baglam:
        return ""
    if isinstance(onceki_baglam, str):
        return onceki_baglam.strip()
    satirlar = []
    for t in onceki_baglam[-CONTEXT_TURNS:]:
        if not isinstance(t, dict):
            continue
        rol = "Kullanıcı" if t.get("role") == "user" else "Agent"
        icerik = " ".join(str(t.get("content", "")).split())
        satirlar.append(f"- {rol}: {icerik[:280]}")
    return "\n".join(satirlar)


def _basit_soru_mu(istek: str) -> bool:
    return basit_mesaj_mi(istek)


def _niyet(istek: str) -> str:
    """proje | arastirma | karisik | genel (geriye dönük)"""
    z = dinamik_adim_zinciri_cikar(istek)
    proje = any(f in z for f in ("proje_yaz", "duzenle", "test_ve_debug"))
    ara = "arastirma" in z or "dokumantasyon_pdf" in z
    if proje and ara:
        return "karisik"
    if proje:
        return "proje"
    if ara:
        return "arastirma"
    return "genel"


def _konu_cikar(istek: str) -> str:
    t = re.sub(r"\s+", " ", (istek or "").strip())
    m = re.search(r"([A-Za-zçğıöşüÇĞİÖŞÜ0-9_+#.-]{2,40})\s+(?:hakkında|hakkinda)\b", t, re.I)
    if m:
        return m.group(1).strip()[:80]
    y = yigin_tespit(t)
    return y[0] if y else t[:60]


def _proje_adi(istek: str) -> str:
    """Acik ad veya konudan slug; faz adi (proje_yaz) donmez."""
    return guvenli_proje_adi(istek)


# ---------------------------------------------------------------- plan temizleme
_KOPYA_RE = re.compile(r"\b(kopyala|kopyalan|copy|taşı|tasi|move|mv|cp)\b", re.I)


def plan_temizle(plan, faz: str | None = None, maks: int = 8) -> list[dict]:
    """LLM planını güvenli hale getirir: str→dict, boş/tekrar/gereksiz adımları ele, numaralandır."""
    if not isinstance(plan, list):
        return []
    temiz, gorulen = [], set()
    for a in plan:
        if isinstance(a, str):
            a = {"aciklama": a}
        if not isinstance(a, dict):
            continue
        ac = a.get("aciklama") or a.get("adim") or a.get("description") or a.get("step") or ""
        ac = " ".join(str(ac).split())
        if len(ac) < 4:
            continue
        anahtar = re.sub(r"\W+", " ", ac.lower()).strip()
        if anahtar in gorulen:
            continue
        low = ac.lower()
        if faz in ("proje", "duzenle", "test") and (re.search(r"\bpdf\s*(oluştur|olustur|yaz)|pdf_olustur", low)):
            continue
        # proje fazında dosyalar zaten doğrudan proje klasörüne yazılır; "kopyala/taşı" adımı anlamsızdır
        if faz == "proje" and _KOPYA_RE.search(low) and not re.search(r"\bdışarıdan|mevcut|indir", low):
            continue
        gorulen.add(anahtar)
        temiz.append({"id": len(temiz) + 1, "aciklama": ac, "durum": "bekliyor"})
        if len(temiz) >= maks:
            break
    return temiz


# ---------------------------------------------------------------- yedek (yalnızca LLM yoksa)
def _yedek_dosyalar(spec: dict, kok: str) -> list[tuple[str, str]]:
    y = set(spec.get("yigin") or [])
    ozet = "; ".join(spec.get("ozellikler") or []) or spec.get("ozet", "")
    if y & {"qt", "qml"}:
        from .ortam import qt_durum
        d = qt_durum()
        sur = "Qt5 (QtQuick 2.15)" if d["qt5"] and not d["qt6"] else "Qt6"
        return [(f"{kok}/CMakeLists.txt", f"{sur} Quick projesi derleme dosyası (qml dosyası kaynak/qrc olarak yüklenmeli)"),
                (f"{kok}/main.cpp", f"QGuiApplication + QQmlApplicationEngine ile qml yükle. İstek: {ozet}"),
                (f"{kok}/main.qml", f"Arayüz. İstek: {ozet}")]
    if "rust" in y:
        return [(f"{kok}/Cargo.toml", "Cargo manifest"), (f"{kok}/src/main.rs", f"Giriş noktası. İstek: {ozet}")]
    if "go" in y:
        return [(f"{kok}/go.mod", "Go modülü"), (f"{kok}/main.go", f"Giriş noktası. İstek: {ozet}")]
    if "node" in y:
        return [(f"{kok}/package.json", "npm manifest"), (f"{kok}/index.js", f"Giriş noktası. İstek: {ozet}")]
    if y & {"c++", "c"}:
        return [(f"{kok}/main.cpp" if "c++" in y else f"{kok}/main.c", f"Giriş noktası. İstek: {ozet}")]
    return [(f"{kok}/main.py", f"Giriş noktası. İstek: {ozet}")]


def _yedek_plan(spec: dict, kok: str) -> list[dict]:
    adimlar = [f"klasor_olustur: {kok}"]
    for yol, amac in _yedek_dosyalar(spec, kok):
        adimlar.append(f"dosya_yaz: {yol} — {amac}")
    return plan_temizle(adimlar)


# ---------------------------------------------------------------- prompt
def _sistem_proje(spec: dict, kok: str) -> str:
    kisit = "; ".join(spec.get("kisitlar") or []) or "yok"
    yigin = ", ".join(spec.get("yigin") or []) or "kullanıcı belirtmedi (en uygun, en yalın seçimi yap)"
    net = {"yok": "internet araması yok", "gerekirse": "emin olmadığın API/sürüm için web_ara kullanılabilir",
           "zorunlu": "önce web_ara ile gerekli bilgiyi doğrula"}.get(spec.get("internet_arama", "yok"))
    return (
        "Yazılım proje planlayıcısısın. YALNIZCA JSON liste döndür: "
        '[{"id":1,"aciklama":"..."}].\n'
        "GÖREV: İstenen çalışan uygulamayı yazmak. PDF üretme.\n"
        f"- Teknoloji yığını (kullanıcının söylediğine KESİNLİKLE uy): {yigin}\n"
        f"- Kısıtlar: {kisit}\n- İnternet: {net}\n"
        f"- Proje klasörü: {kok} (tüm dosyalar DOĞRUDAN burada/altında oluşturulur)\n"
        "- Aşağıdaki ORTAM bilgisine göre uygulanabilir seçimler yap (ör. yalnız Qt5 kuruluysa Qt5 kullan); "
        "kurulu olmayan bir şeyin derlenmesini bekleme.\n"
        "- Her adım TEK somut iş: klasor_olustur <yol> | dosya_yaz <tam yol> — <dosyanın amacı> | komut_calistir <komut>.\n"
        "- Dosya sayısını minimumda tut (küçük istek = 2-4 dosya). Kopyalama/taşıma adımı YAZMA. Aynı işi tekrarlama.\n"
        "- Kullanıcının istemediği özellik/şablon ekleme. En fazla 7 adım.\n"
        "- İstek neyi istiyorsa GERÇEK implementasyon yaz. pixel art / NxN resim: YALNIZCA Python (ASLA C++/Qt/QML/PyQt/PySide). venv + pip install pillow, Image.new('RGB',(N,N)), putpixel/grid, PNG kaydet, python ile boyut assert (w==N and h==N).  (64x64 pixel art → PIL/numpy ile piksel çizen kod; yalnızca print('emoji') YASAK). Dosyalar birbiriyle tutarlı olmalı (adlar, yüklenen yollar, hedef adları)."
    )


def plan_olustur(kullanici_istegi: str, onceki_baglam=None, proje_ozeti: str | None = None,
                 hafiza_notlari: str | None = None, faz: str | None = None, spec: dict | None = None) -> list[dict]:
    """faz: None | 'arastirma' | 'proje' | 'duzenle' | 'test' | 'pdf'. spec: anlayici.gorev_coz çıktısı."""
    if basit_mesaj_mi(kullanici_istegi):
        return [{"id": 1, "aciklama": f"Kısa Türkçe yanıt ver; araç yok. Mesaj: {kullanici_istegi}", "durum": "bekliyor"}]

    spec = spec or {"yigin": yigin_tespit(kullanici_istegi), "kisitlar": [], "ozellikler": [], "ozet": kullanici_istegi,
                    "internet_arama": "yok", "proje_adi": proje_adi_cikar(kullanici_istegi)}
    niyet = _niyet(kullanici_istegi)
    if faz in ("proje", "duzenle", "test"):
        niyet = "proje"
    elif faz in ("arastirma", "pdf"):
        niyet = "arastirma"
    force_pdf = faz == "pdf" or bool(
        faz is None and re.search(r"\b(pdf|kitap|rapor|kılavuz|kilavuz)\b", kullanici_istegi or "", re.I)
        and not re.search(r"\b(uygulama|proje)\s*(yaz|oluştur|olustur)", kullanici_istegi or "", re.I))
    konu = _konu_cikar(kullanici_istegi)
    kok = guvenli_proje_adi(kullanici_istegi, spec.get("proje_adi"))

    if faz == "duzenle":
        sistem = ("Düzenleme planlayıcısısın. YALNIZCA JSON liste: [{\"id\":1,\"aciklama\":\"...\"}].\n"
                  "Mevcut dosyaları oku (dosya_oku), sonra metin_degistir/dosya_yaz ile YALNIZCA gerekli değişikliği yap. "
                  "Tüm projeyi baştan yazma. pdf_olustur yok. En fazla 6 adım.")
        user = f"Düzenleme isteği:\n{kullanici_istegi}\n\nProje klasörü: {kok}\nGerçek dosyalar:\n{dizin_ozeti(kok) or '(yok)'}\n"
        maks, tur = 6, "duzenle"
    elif niyet in ("proje", "karisik") and faz not in ("arastirma", "pdf"):
        sistem = _sistem_proje(spec, kok)
        user = (f"Proje isteği:\n{kullanici_istegi}\n\nİstenen özellikler: {'; '.join(spec.get('ozellikler') or []) or '(istekten çıkar)'}\n"
                f"ORTAM:\n{ortam_ozeti()}\n")
        mevcut = dizin_ozeti(kok)
        if mevcut:
            user += f"\nMevcut dosyalar ({kok}):\n{mevcut}\n"
        if hafiza_notlari:
            user += f"\nİlgili notlar (yalnızca gerçekten uygunsa kullan):\n{hafiza_notlari[:500]}\n"
        maks, tur = 7, "proje"
    elif niyet == "arastirma" or faz in ("arastirma", "pdf"):
        sistem = ("Araştırma planlayıcısısın. YALNIZCA JSON liste: [{\"id\":1,\"aciklama\":\"...\"}].\n"
                  "web_ara + web_getir ile konuyu öğren; özetle; ogren ile kaydet.\n"
                  + ("Son adımda pdf_olustur ile belge üret.\n" if force_pdf else "pdf_olustur kullanma.\n")
                  + "Uygulama kodu yazma. En fazla 5 adım.")
        user = f"Araştırma (konu: {konu}):\n{kullanici_istegi}\n"
        maks, tur = 5, "arastirma"
    else:
        sistem = "Görev planlayıcısı. YALNIZCA JSON liste: [{\"id\":1,\"aciklama\":\"...\"}]. Dosya/web/komut araçlarını kullan. En fazla 7 adım."
        user = f"İstek:\n{kullanici_istegi}\n"
        b = _baglam_metni(onceki_baglam)
        if b:
            user += f"\nBağlam:\n{b}\n"
        maks, tur = 7, "genel"

    plan = None
    try:
        msg = ollama_chat(cfg.PLANNER_MODEL, [{"role": "system", "content": sistem}, {"role": "user", "content": user}],
                          temperature=0.1, json_modu=True)
        ham = json_cikar(msg.get("content") or "", (list, dict))
        if isinstance(ham, dict):  # {"plan":[...]} / {"adimlar":[...]}
            ham = next((v for v in ham.values() if isinstance(v, list)), None)
        plan = plan_temizle(ham, "proje" if tur == "proje" else faz, maks) or None
    except Exception:
        plan = None
    if plan:
        return plan

    # yedekler
    if tur == "arastirma":
        p = [f"web_ara: '{konu} nedir özellikleri' TR+EN", "web_getir ile 2 güvenilir kaynağı oku ve Türkçe özetle",
             f"ogren: '{konu}' kritik bulguları kaydet"]
        if force_pdf:
            p.append(f"pdf_olustur: '{konu}' bölümlü Türkçe belge")
        return plan_temizle(p)
    if tur == "duzenle":
        return plan_temizle([f"dosya_oku ile ilgili dosyaları incele ve isteği uygula: {kullanici_istegi[:300]}"])
    if tur == "proje":
        return _yedek_plan(spec, kok)
    return plan_temizle([kullanici_istegi[:300]])
