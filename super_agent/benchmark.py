"""Agent benchmark'ı: hafıza motoru, canlı bilgi birikimi, LLM zekası ve 'öğrenme kazancı' ölçümü.

Çalıştırma:  python -m super_agent.benchmark [hizli|tam] [--llmsiz]
CLI içinde:  /benchmark [hizli|tam]   /zeka (geçmiş + gelişim)

Not: Skorlar bu agent'ın kendi mini testlerine göre GÖRECELİ bir göstergedir (IQ değildir);
asıl değer, zaman içinde artıp artmadığını (öğrenme eğrisi) izlemektir.
"""
import json
import math
import random
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

import requests

from . import config
from . import knowledge as kb
from .llm import ollama_chat, metinden_tool_yakala

AGIRLIK = {"hafiza": 0.25, "zeka": 0.35, "ogrenme": 0.25, "birikim": 0.15}


# ---------------------------------------------------------------- yardımcılar
def llm_erisilebilir() -> bool:
    try:
        r = requests.get(config.OLLAMA_URL.replace("/api/chat", "/api/tags"), proxies=config.NO_PROXY, timeout=3)
        return r.ok
    except Exception:
        return False


def _sor(mesaj: str, model: str | None = None, sistem: str | None = None, num_predict: int = 200) -> str:
    m = [{"role": "system", "content": sistem}] if sistem else []
    m.append({"role": "user", "content": mesaj})
    return (ollama_chat(model or config.EXECUTOR_MODEL, m, temperature=0.0, num_predict=num_predict).get("content") or "").strip()


def _kod_cikar(yanit: str) -> str:
    m = re.search(r"```(?:python)?\n(.*?)```", yanit, re.DOTALL)
    return (m.group(1) if m else yanit).strip()


def _kod_calistir(kod: str, testler: str, sure: int = 10) -> bool:
    with tempfile.TemporaryDirectory() as d:
        dosya = Path(d) / "t.py"
        dosya.write_text(kod + "\n\n" + testler + "\n", encoding="utf-8")
        try:
            return subprocess.run([sys.executable, str(dosya)], capture_output=True, timeout=sure, cwd=d).returncode == 0
        except Exception:
            return False


# ---------------------------------------------------------------- A) hafıza motoru (LLM'siz, geçici DB)
def _sahte_kelime(rng: random.Random) -> str:
    hece = ["ka", "zor", "vel", "mi", "tra", "bux", "len", "dor", "quo", "sil", "nar", "fex", "pol", "ruk"]
    return "".join(rng.choice(hece) for _ in range(3)).capitalize()


def hafiza_testi(gurultu: int = 300) -> dict:
    """Bilgi tabanının geri çağırma (recall@3), gürültü altında dayanıklılık ve hız testi."""
    rng = random.Random(42)
    eski = kb.DB_YOLU
    with tempfile.TemporaryDirectory() as d:
        kb.DB_YOLU = Path(d) / "bench.db"
        try:
            olgular = []
            for i in range(20):
                ad, port, renk = _sahte_kelime(rng), str(rng.randint(2000, 9999)), rng.choice(["mavi", "kırmızı", "yeşil", "turuncu"])
                olgular.append((ad, port, renk))
                kb.ekle("bilgi", f"{ad} modülü {port} numaralı portta çalışır ve {renk} renkli arayüz kullanır.", source="bench")
            sorgu = lambda o: f"{o[0]} modülünün portu kaç, hangi portta çalışıyor?"
            vurus = lambda: sum(any(o[1] in n["content"] for n in kb.ara(sorgu(o), k=3, kullanimi_isle=False)) for o in olgular) / len(olgular)
            temiz = vurus()
            kelimeler = ["proje", "dosya", "sunucu", "veri", "kullanıcı", "ayar", "sistem", "rapor", "kod", "hata", "liste", "test"]
            for i in range(gurultu):
                kb.ekle("olay", f"Not {i}: " + " ".join(rng.choice(kelimeler) for _ in range(14)) + f" {rng.randint(1, 99999)}", source="gurultu")
            gurultulu = vurus()
            t0 = time.perf_counter()
            for o in olgular:
                kb.ara(sorgu(o), k=3, kullanimi_isle=False)
            ms = (time.perf_counter() - t0) * 1000 / len(olgular)
            n1 = kb.ekle("bilgi", "Aynı not iki kez eklenmemeli.", source="b")
            n2 = kb.ekle("bilgi", "Aynı not iki kez eklenmemeli.", source="b")
            tekil = n1 == n2 and n1 is not None
        finally:
            kb.DB_YOLU = eski
    hiz = max(0.0, min(1.0, (500 - ms) / 480))
    skor = 100 * (0.35 * temiz + 0.45 * gurultulu + 0.15 * hiz + 0.05 * (1 if tekil else 0))
    return {"skor": round(skor, 1), "recall_temiz": round(temiz, 2), "recall_gurultulu": round(gurultulu, 2),
            "sorgu_ms": round(ms, 2), "tekrar_onleme": tekil, "gurultu_not": gurultu}


# ---------------------------------------------------------------- B) canlı birikim
def birikim_olc() -> dict:
    ist = kb.istatistik()
    degerli = sum(v for k, v in ist["turler"].items() if k != "olay")
    skor = min(100.0, 22 * math.log10(1 + degerli) + 8 * math.log10(1 + ist["farkli_kaynak"]))
    return {"skor": round(skor, 1), "toplam_not": ist["toplam_not"], "ogrenilmis_bilgi_notu": degerli,
            "turler": ist["turler"], "farkli_kaynak": ist["farkli_kaynak"], "kullanilan_not": ist["kullanilan_not"],
            "gorev_egrisi": kb.olcum_ozeti("gorev"), "arac_egrisi": kb.olcum_ozeti("arac")}


# ---------------------------------------------------------------- C) LLM testleri
def _mantik() -> dict:
    sorular = [
        ("Bir sayıyı 3 ile çarpıp 4 ekleyince 19 oluyor. Sayı kaçtır? Sadece sayıyı yaz.", r"\b5\b"),
        ("Ali, Veli'den uzun. Veli, Can'dan uzun. En kısa kim? Tek kelimeyle yaz.", r"can"),
        ("17 çarpı 23 kaçtır? Sadece sayıyı yaz.", r"\b391\b"),
    ]
    dogru = sum(bool(re.search(r, _sor(s).lower())) for s, r in sorular)
    return {"skor": 100 * dogru / len(sorular), "dogru": dogru, "toplam": len(sorular)}


def _kod(tam: bool) -> dict:
    gorevler = [
        ("Python'da fib(n) fonksiyonu yaz: fib(0)=0, fib(1)=1, n>=2 için toplam. Sadece kod ver.",
         "assert fib(0)==0 and fib(1)==1 and fib(10)==55 and fib(15)==610"),
        ("Python'da kelime_say(metin) fonksiyonu yaz: metni küçük harfe çevirip boşluklara göre bölerek {kelime: adet} sözlüğü döndürsün. Sadece kod ver.",
         "assert kelime_say('a B a')=={'a':2,'b':1} and kelime_say('')=={}"),
        ("Python'da asal_mi(n) fonksiyonu yaz (n<2 için False). Sadece kod ver.",
         "assert [i for i in range(20) if asal_mi(i)]==[2,3,5,7,11,13,17,19]"),
    ]
    gorevler = gorevler if tam else gorevler[:1]
    dogru = sum(_kod_calistir(_kod_cikar(_sor(g, num_predict=400)), t) for g, t in gorevler)
    return {"skor": 100 * dogru / len(gorevler), "dogru": dogru, "toplam": len(gorevler)}


def _arac() -> dict:
    from .tools import TOOLS, GRUP_HARITASI
    from .registry import araclari_sec
    # 1) araç seçimi (LLM'siz): doğru gruplar geliyor mu?
    ad = lambda m: {s["function"]["name"] for s in araclari_sec(m, TOOLS, GRUP_HARITASI)}
    secim = sum([
        "web_getir" in ad("https://example.com adresini oku"),
        "belge_oku" in ad("rapor.pdf dosyasını oku"),
        "tarayici_ac" in ad("selenium ile siteye gir"),
        "web_getir" not in ad("main.py dosyasına fonksiyon ekle"),
    ]) / 4
    # 2) model doğru aracı ve argümanı çağırıyor mu?
    okuma = [s for s in TOOLS if s["function"]["name"] in ("dosya_oku", "dosya_yaz", "komut_calistir")]
    msg = ollama_chat(config.EXECUTOR_MODEL, [
        {"role": "system", "content": "Araçları kullanarak görevi yap."},
        {"role": "user", "content": "config.py dosyasını tamamen oku."}], tools=okuma, temperature=0.0, num_predict=150)
    calls = msg.get("tool_calls") or metinden_tool_yakala(msg.get("content") or "")
    cagri = bool(calls) and calls[0].get("function", {}).get("name") == "dosya_oku" and \
        "config.py" in json.dumps(calls[0].get("function", {}).get("arguments", {}))
    return {"skor": round(100 * (0.4 * secim + 0.6 * (1 if cagri else 0)), 1), "arac_secimi": secim, "dogru_arac_cagrisi": cagri}


def _sezgisel() -> dict:
    """Real heuristic/algorithm checks; the old regex-only intent parser is no longer used as scoring."""
    from .algo.oracle import brute_force_lis, lis_upper_bound
    from .algo.formalize import formalize_problem
    from .algo.algo_atolyesi import algorithmic_triyaj

    rng = random.Random(2106)
    lis_cases = 0
    lis_total = 40
    for _ in range(lis_total):
        values = [rng.randint(-5, 9) for _ in range(rng.randint(0, 9))]
        lis_cases += lis_upper_bound(values) == brute_force_lis(values)
    triage = algorithmic_triyaj("N <= 200000 için en küçük maliyeti bul")
    formal = formalize_problem("N <= 200000 için en kısa yolu bul")
    cases_ok = (
        lis_cases == lis_total,
        triage["algoritmik"],
        formal["kenar_durumlar"] and formal["hedef_karmasiklik"],
    )
    passed = sum(bool(case) for case in cases_ok)
    return {"skor": round(100 * passed / len(cases_ok), 1), "lis_oracle": lis_cases,
            "lis_toplam": lis_total, "dogru": passed, "toplam": len(cases_ok)}


def _plan() -> dict:
    from .planner import plan_olustur
    plan = plan_olustur("JSON kalıcı depolu çok dosyalı CRUD CLI yaz, eksik girdiyi reddet ve testleri ayrı dosyada çalıştır")
    aciklamalar = [str(a.get("aciklama", "")) for a in plan] if isinstance(plan, list) else []
    tests = any(re.search(r"\b(test|pytest|unittest)\b", text, re.I) for text in aciklamalar)
    implementations = any(re.search(r"\b(dosya_yaz|metin_degistir)\b", text, re.I) for text in aciklamalar)
    validation = any(re.search(r"\b(çalıştır|calistir|run|kontrol|doğrula|dogrula)\b", text, re.I) for text in aciklamalar)
    edge = any(re.search(r"boş|eksik|hata|geçersiz|girdi", text, re.I) for text in aciklamalar)
    kapsama = sum((tests, implementations, validation, edge)) / 4
    return {"skor": round(100 * kapsama, 1), "adim": len(aciklamalar),
            "test": tests, "uygulama": implementations, "dogrulama": validation, "kenar_durum": edge}


def _talimat() -> dict:
    y = re.sub(r"[^\wçğıöşü]", "", _sor("Sadece 'evet' veya 'hayır' yaz, başka hiçbir şey yazma: Python yorumlanan bir dil midir?").lower())
    return {"skor": 100.0 if y == "evet" else 0.0, "yanit": y[:30]}


def ogrenme_kazanci_testi(adet: int = 3) -> dict:
    """Model bilmediği (her çalıştırmada rastgele uydurulan) olguları hafızadan öğrenerek cevaplayabiliyor mu?
    Hafızasız ve hafızalı doğruluk karşılaştırılır; fark = gerçek öğrenme kazancı."""
    rng = random.Random(time.time_ns())
    eski = kb.DB_YOLU
    hafizasiz = hafizali = 0
    with tempfile.TemporaryDirectory() as d:
        kb.DB_YOLU = Path(d) / "bench_ogren.db"
        try:
            for _ in range(adet):
                lib, anahtar = _sahte_kelime(rng), f"{_sahte_kelime(rng).lower()}{rng.randint(10, 99)}"
                kb.ekle("bilgi", f"{lib} kütüphanesinin yapılandırma anahtarı '{anahtar}' değeridir.", source="bench")
                for i in range(30):  # dikkat dağıtıcı notlar
                    kb.ekle("olay", f"Not {i}: {_sahte_kelime(rng)} kütüphanesi hakkında genel bir not {rng.randint(1, 9999)}.", source="g")
                soru = f"{lib} kütüphanesinin yapılandırma anahtarı nedir? Sadece anahtarı yaz."
                hafizasiz += anahtar in _sor(soru, num_predict=40).lower()
                baglam = kb.baglam_metni(soru, k=4, maks_karakter=800)
                hafizali += anahtar in _sor(f"Hatırladıklarım:\n{baglam}\n\nSoru: {soru}", num_predict=40).lower()
        finally:
            kb.DB_YOLU = eski
    a, b = hafizasiz / adet, hafizali / adet
    return {"skor": round(100 * b, 1), "hafizasiz_dogruluk": round(a, 2), "hafizali_dogruluk": round(b, 2),
            "ogrenme_kazanci": round(b - a, 2)}


# ---------------------------------------------------------------- ana akış
def calistir(mod: str = "hizli", llm: bool = True) -> dict:
    t0 = time.time()
    tam = mod == "tam"
    sonuc: dict = {"zaman": datetime.now().isoformat(timespec="seconds"), "mod": mod, "model": config.EXECUTOR_MODEL}
    sonuc["hafiza"] = hafiza_testi(300 if tam else 150)
    sonuc["birikim"] = birikim_olc()
    sonuc["sezgisel"] = _sezgisel()
    sonuc["tool_generation"] = None
    sonuc["hedef_ortalama"] = None
    sonuc["zeka"] = sonuc["ogrenme"] = None
    if llm and llm_erisilebilir():
        testler = {"mantik": _mantik, "kod": lambda: _kod(tam), "arac": _arac, "talimat": _talimat}
        if tam:
            testler["plan"] = _plan
        detay = {}
        for ad, fn in testler.items():
            ts = time.time()
            try:
                detay[ad] = fn()
            except Exception as e:
                detay[ad] = {"skor": 0.0, "hata": str(e)[:150]}
            detay[ad]["sure_sn"] = round(time.time() - ts, 1)
        sonuc["zeka"] = {"skor": round(sum(v["skor"] for v in detay.values()) / len(detay), 1), "detay": detay}
        sonuc["tool_generation"] = round((detay["kod"]["skor"] + detay["arac"]["skor"]) / 2, 1)
        sonuc["hedef_ortalama"] = round((sonuc["tool_generation"] + sonuc["sezgisel"]["skor"]) / 2, 1)
        try:
            sonuc["ogrenme"] = ogrenme_kazanci_testi(5 if tam else 3)
        except Exception as e:
            sonuc["ogrenme"] = {"skor": 0.0, "hata": str(e)[:150]}
    else:
        sonuc["not"] = "Ollama erişilemedi veya --llmsiz: zeka/öğrenme testleri atlandı."
    parcalar = {k: sonuc[k]["skor"] for k in AGIRLIK if sonuc.get(k)}
    agirlik = sum(AGIRLIK[k] for k in parcalar)
    sonuc["genel_skor"] = round(sum(AGIRLIK[k] * v for k, v in parcalar.items()) / agirlik, 1) if agirlik else 0.0
    sonuc["sure_sn"] = round(time.time() - t0, 1)
    _kaydet(sonuc)
    return sonuc


def _gecmis() -> list[dict]:
    try:
        return json.loads(Path(config.BENCHMARK_FILE).read_text(encoding="utf-8"))
    except Exception:
        return []


def _kaydet(sonuc: dict) -> None:
    try:
        g = _gecmis()
        g.append(sonuc)
        Path(config.BENCHMARK_FILE).parent.mkdir(parents=True, exist_ok=True)
        Path(config.BENCHMARK_FILE).write_text(json.dumps(g[-100:], ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def rapor(s: dict) -> str:
    g = _gecmis()
    onceki = next((x for x in reversed(g[:-1]) if x.get("mod") == s["mod"]), None) if g else None
    delta = lambda k, v: f" ({v - onceki[k]['skor']:+.1f})" if onceki and onceki.get(k) and v is not None else ""
    satir = [f"=== Agent Benchmark ({s['mod']}) — {s['zaman']} — {s['sure_sn']} sn ===",
             f"GENEL SKOR: {s['genel_skor']}/100" + (f" ({s['genel_skor'] - onceki['genel_skor']:+.1f} önceki ölçüme göre)" if onceki else "")]
    h = s["hafiza"]
    satir.append(f"Hafıza motoru : {h['skor']}{delta('hafiza', h['skor'])}  (recall {h['recall_temiz']} → gürültüde {h['recall_gurultulu']}, {h['sorgu_ms']} ms/sorgu)")
    b = s["birikim"]
    satir.append(f"Bilgi birikimi: {b['skor']}{delta('birikim', b['skor'])}  ({b['ogrenilmis_bilgi_notu']} öğrenilmiş not, {b['farkli_kaynak']} kaynak, toplam {b['toplam_not']})")
    gs = b["gorev_egrisi"]
    if gs["son_basari"] is not None:
        satir.append(f"Görev başarısı: son {gs['adet'] if gs['adet'] < 40 else 40} görevde %{gs['son_basari']*100:.0f}"
                     + (f" (öncekiler %{gs['onceki_basari']*100:.0f})" if gs["onceki_basari"] is not None else ""))
    if s.get("zeka"):
        z = s["zeka"]
        satir.append(f"Zeka (LLM)    : {z['skor']}{delta('zeka', z['skor'])}  " + ", ".join(f"{k}={v['skor']:.0f}" for k, v in z["detay"].items()))
        o = s["ogrenme"]
        if "hafizali_dogruluk" in o:
            satir.append(f"Öğrenme       : {o['skor']}{delta('ogrenme', o['skor'])}  (hafızasız %{o['hafizasiz_dogruluk']*100:.0f} → hafızalı %{o['hafizali_dogruluk']*100:.0f}, kazanç {o['ogrenme_kazanci']:+.2f})")
    else:
        satir.append(s.get("not", ""))
    satir.append(
        f"Sezgisel yönlendirme: {s['sezgisel']['skor']}/100 "
        f"({s['sezgisel']['dogru']}/{s['sezgisel']['toplam']} sabit test)"
    )
    if s.get("tool_generation") is not None:
        satir.append(
            f"Kod+araç üretimi: {s['tool_generation']}/100 "
            f"(model kodu ve araç seçimi); hedef ortalaması: {s['hedef_ortalama']}/100"
        )
    else:
        satir.append("Kod+araç üretimi: LLM erişimi olmadığı için ölçülmedi.")
    return "\n".join(satir)


def gecmis_raporu(son: int = 8) -> str:
    g = _gecmis()[-son:]
    if not g:
        return "Henüz benchmark kaydı yok. /benchmark ile ilk ölçümü yap."
    satir = ["Tarih                | Mod   | Genel | Hafıza | Zeka | Öğrenme | Birikim"]
    for x in g:
        sk = lambda k: f"{x[k]['skor']:.0f}" if x.get(k) else "-"
        satir.append(f"{x['zaman']} | {x['mod']:5} | {x['genel_skor']:5} | {sk('hafiza'):6} | {sk('zeka'):4} | {sk('ogrenme'):7} | {sk('birikim')}")
    if len(g) >= 2:
        satir.append(f"Gelişim (ilk→son genel skor): {g[0]['genel_skor']} → {g[-1]['genel_skor']} ({g[-1]['genel_skor'] - g[0]['genel_skor']:+.1f})")
    return "\n".join(satir)


if __name__ == "__main__":
    mod = "tam" if "tam" in sys.argv[1:] else "hizli"
    print(rapor(calistir(mod, llm="--llmsiz" not in sys.argv)))
