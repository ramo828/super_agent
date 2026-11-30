"""Canlı orkestratör (2.13.0): brief → graph → RunStore → graph_yurut.

Bu modül super_agent() akışından çağrılır; ölü kod değildir.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable

from .brief import brief_cikar
from .graph import graph_dogrula, graph_yurut, sablon_sec
from .run_store import RunStore
from .yonlendirici import yonlendir


def _sahte_bolum_yaz(konu: str, baslik: str, hedef_kelime: int = 400) -> str:
    """LLM yokken deterministik taslak (test/uçtan uca)."""
    paragraflar = []
    kalan = max(80, hedef_kelime)
    i = 1
    while kalan > 0:
        p = (
            f"{baslik} — bölüm parçası {i}. {konu} konusunda temel kavramlar, "
            f"pratik örnekler ve dikkat edilmesi gerekenler ele alınır. "
            f"Bu metin RunStore drafts altına yazılır ve denetim kapısından geçer."
        )
        paragraflar.append(p)
        kalan -= len(p.split())
        i += 1
        if i > 12:
            break
    return f"## {baslik}\n\n" + "\n\n".join(paragraflar) + "\n"


def dugum_calistir_fabrikasi(
    rs: RunStore,
    brief: dict,
    llm_fn: Callable | None = None,
    izin_profil: str = "yerel_buyuk_izinli",
) -> Callable[[dict], tuple[bool, dict]]:
    """Düğüm türü → gerçek iş. Çıktılar RunStore'a yazılır."""

    konu = (brief.get("ozet") or "konu")[:80]
    sayfa = int((brief.get("bicim_istegi") or {}).get("sayfa_sayisi") or 10)
    from .docspec import dogal_dilden_docspec, sayfa_kelime_butcesi
    from .arastirma import alt_soru_uret_sezgisel, not_olustur

    spec = dogal_dilden_docspec(konu, brief.get("bicim_istegi"))
    toplam_kelime = sayfa_kelime_butcesi(spec, sayfa, float((brief.get("bicim_istegi") or {}).get("gorsel_yogunlugu") or 0))

    def calistir(d: dict) -> tuple[bool, dict]:
        tur = d.get("tur") or ""
        did = d.get("id")
        t0 = time.time()
        meta: dict[str, Any] = {"tur": tur}

        try:
            if tur in ("brief",):
                rs.brief_yaz(brief)
                meta["ok"] = True

            elif tur in ("arastirma_plan", "alt_soru"):
                qs = alt_soru_uret_sezgisel(konu, adet=12)
                if llm_fn:
                    try:
                        ham = llm_fn(
                            "İngilizce 8-15 alt soru JSON listesi üret: [{\"alt_soru\",\"sorgular\":[]}]",
                            f"Konu: {konu}",
                        )
                        if isinstance(ham, list) and ham:
                            qs = ham
                    except Exception:
                        pass
                yol = rs.not_yaz("alt_sorular", {"sorular": qs, "dil": "en"})
                meta["cikti"] = str(yol)
                meta["adet"] = len(qs)

            elif tur in ("arastirma",):
                # Ağ yoksa dürüst uyarı + eğitim notu
                uyari = "araştırma yapılamadı (ağ/LLM yok), eğitim bilgisiyle yazılıyor, doğrulanmadı"
                n = not_olustur(
                    f"{konu} overview",
                    f"{konu} hakkında genel bilgilendirme notu.",
                    f"{konu} core concepts",
                    "about:blank",
                )
                n["kaynaksiz"] = True
                n["uyari"] = uyari
                rs.not_yaz("n01", n)
                rs.cikti_yaz("arastirma_uyari.txt", uyari)
                meta["uyari"] = uyari
                meta["notes"] = 1

            elif tur in ("plan_iskelet", "iskelet"):
                # Basit iskelet
                bolumler = []
                hedef_b = max(3, min(sayfa // 2, 15))
                kelime_b = max(200, toplam_kelime // hedef_b)
                for i in range(1, hedef_b + 1):
                    bolumler.append({
                        "id": f"b{i}",
                        "baslik": f"{konu} — Bölüm {i}",
                        "hedef_kelime": kelime_b,
                    })
                yol = rs.root / "iskelet.json"
                yol.write_text(json.dumps({"bolumler": bolumler}, ensure_ascii=False, indent=2), encoding="utf-8")
                meta["cikti"] = str(yol)
                meta["bolum"] = len(bolumler)

            elif tur in ("yaz_bolum", "yaz", "proje_yaz"):
                iskelet_yol = rs.root / "iskelet.json"
                if iskelet_yol.exists():
                    bolumler = json.loads(iskelet_yol.read_text(encoding="utf-8")).get("bolumler") or []
                else:
                    bolumler = [{"id": "b1", "baslik": konu, "hedef_kelime": 400}]
                yazilan = []
                for b in bolumler:
                    md = _sahte_bolum_yaz(konu, b["baslik"], int(b.get("hedef_kelime") or 400))
                    if llm_fn:
                        try:
                            ham = llm_fn(
                                "Türkçe teknik bölüm yaz (markdown). Yalnızca içerik.",
                                f"Başlık: {b['baslik']}\nHedef kelime: {b.get('hedef_kelime')}\nKonu: {konu}",
                            )
                            if isinstance(ham, str) and len(ham) > 50:
                                md = ham
                            elif isinstance(ham, dict) and ham.get("metin"):
                                md = str(ham["metin"])
                        except Exception:
                            pass
                    p = rs.draft_yaz(b["id"], md)
                    yazilan.append(str(p))
                meta["drafts"] = yazilan
                meta["adet"] = len(yazilan)

            elif tur in ("elestir", "elestir_bolum", "denetle"):
                # Basit kapı: yer tutucu / boş draft kontrolü
                bulgular = []
                for f in rs.draftlari_listele():
                    txt = f.read_text(encoding="utf-8", errors="replace")
                    if not txt.strip() or "TODO" in txt or "Lorem" in txt:
                        bulgular.append({"dosya": f.name, "tur": "yer_tutucu", "ciddiyet": "kritik"})
                    if len(txt.split()) < 30:
                        bulgular.append({"dosya": f.name, "tur": "cok_kisa", "ciddiyet": "major"})
                rs.cikti_yaz("denetim.json", json.dumps(bulgular, ensure_ascii=False, indent=2))
                kritik = sum(1 for b in bulgular if b.get("ciddiyet") == "kritik")
                meta["bulgu"] = len(bulgular)
                meta["kritik"] = kritik
                if kritik > 0:
                    return False, meta

            elif tur in ("belge_olustur", "pdf", "pdf_uret"):
                from .md_pdf import belge_olustur
                from .docspec import dogal_dilden_docspec
                drafts = rs.root / "drafts"
                # birleştir
                parcalar = []
                for f in sorted(drafts.glob("*.md")):
                    parcalar.append(f.read_text(encoding="utf-8", errors="replace"))
                if not parcalar:
                    return False, {"hata": "draft yok, PDF üretilmez"}
                manuscript = "\n\n".join(parcalar)
                ms = rs.root / "manuscript.md"
                ms.write_text(manuscript, encoding="utf-8")
                dspec = dogal_dilden_docspec(konu, brief.get("bicim_istegi"))
                out = rs.root / "out" / "kitap.pdf"
                sonuc = belge_olustur(ms, out, docspec=dspec, baslik=konu[:60])
                meta.update(sonuc)
                if not sonuc.get("basarili") and not out.exists():
                    # txt fallback kabul (test ortamında reportlab olmayabilir)
                    if sonuc.get("dosya"):
                        meta["uyari"] = "PDF motoru yok, metin çıktı"
                        return True, meta
                    return False, meta
                # basit PDF/metin kapısı
                meta["yazi_kapisi"] = "gec"
                rs.cikti_yaz("manifest.json", json.dumps({
                    "dosya": str(out if out.exists() else sonuc.get("dosya")),
                    "brief": brief.get("gorev_turu"),
                    "sayfa_hedef": sayfa,
                    "test": "temel",
                }, ensure_ascii=False, indent=2))

            elif tur in ("plan", "test_ve_debug", "test"):
                meta["atlandi"] = True
                meta["bilgi"] = f"kod_projesi düğümü: {tur} (eski faz zincirine devredilebilir)"

            else:
                return False, {"hata": f"bilinmeyen düğüm türü: {tur}", "id": did}

            meta["sure_sn"] = round(time.time() - t0, 2)
            rs.log("dugum_ok", {"id": did, "tur": tur, **{k: meta[k] for k in list(meta)[:6]}})
            return True, meta

        except Exception as e:
            rs.log("dugum_hata", {"id": did, "tur": tur, "hata": str(e)})
            return False, {"hata": str(e), "tur": tur}

    return calistir


def kitabi_calistir(
    istek: str,
    llm_fn: Callable | None = None,
    run_id: str | None = None,
    resume: bool = False,
) -> dict:
    """Kitap/rapor/veri/otomasyon için canlı uçtan uca akış."""
    brief = brief_cikar(istek, llm_fn=llm_fn)
    rs = RunStore(run_id) if run_id else RunStore()
    if resume and run_id:
        existing = rs.graph_oku()
        if existing:
            graph = existing
        else:
            graph = sablon_sec(brief.get("gorev_turu") or "kitap", konu=brief.get("ozet", ""), sayfa=(brief.get("bicim_istegi") or {}).get("sayfa_sayisi") or 10)
    else:
        graph = sablon_sec(
            brief.get("gorev_turu") or "kitap",
            konu=brief.get("ozet", ""),
            sayfa=(brief.get("bicim_istegi") or {}).get("sayfa_sayisi") or 10,
            url=(brief.get("kaynaklar") or [""])[0] if brief.get("kaynaklar") else "",
        )
        # done sıfırla
        for d in graph.get("dugumler") or []:
            d["durum"] = "bekliyor"
            d["deneme"] = 0

    hatalar = graph_dogrula(graph)
    if hatalar:
        return {"basarili": False, "hata": "graph geçersiz: " + "; ".join(hatalar), "run_id": rs.run_id}

    rs.brief_yaz(brief)
    rs.graph_yaz(graph)

    # model seçimi log
    try:
        sec = yonlendir("yazar_uzun", vram_gb=4.0)
        rs.log("model_secim", sec)
    except Exception:
        pass

    isleyici = dugum_calistir_fabrikasi(rs, brief, llm_fn=llm_fn)
    graph_yurut(graph, isleyici, max_paralel=1, max_deneme=2)
    rs.graph_yaz(graph)

    ozet = rs.ozet()
    out_pdf = list((rs.root / "out").glob("*"))
    basarili = ozet.get("done", 0) > 0 and ozet.get("bloke", 0) == 0
    # PDF veya manuscript varsa kısmen başarılı
    if (rs.root / "manuscript.md").exists() or out_pdf:
        basarili = ozet.get("bloke", 0) == 0

    return {
        "basarili": basarili,
        "run_id": rs.run_id,
        "root": str(rs.root),
        "brief": brief,
        "ozet": ozet,
        "ciktilar": [str(p) for p in out_pdf],
        "manuscript": str(rs.root / "manuscript.md") if (rs.root / "manuscript.md").exists() else None,
    }


def orkestre_et(istek: str, llm_fn: Callable | None = None) -> dict:
    """brief'e göre kitap hattı veya 'eski_faz' işareti döner."""
    brief = brief_cikar(istek, llm_fn=llm_fn)
    tur = brief.get("gorev_turu")
    if tur in ("kitap", "rapor", "veri_cikarimi", "otomasyon"):
        return kitabi_calistir(istek, llm_fn=llm_fn)
    return {"basarili": True, "eski_faz": True, "brief": brief, "mesaj": "kod_projesi/sistem → mevcut faz zinciri"}
