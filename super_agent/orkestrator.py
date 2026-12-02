"""Canlı orkestratör (2.14.0).

K6: llm_fn=None ve LLM yoksa BLOKE; şablon metin üretimde başarı sayılmaz.
Resume brief.json'u ezmez. Yönlendirici sonucu llm çağrısına gider.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Callable

from .brief import brief_cikar
from .graph import graph_dogrula, graph_yurut, sablon_sec
from .run_store import RunStore


class LLMYok(Exception):
    """Üretim yolunda LLM bağlanamadı — run blokelenir."""


def _dogal_sira_anahtar(yol: Path) -> tuple:
    """b1, b2, ... b10 doğal sıra (glob lexical değil)."""
    m = re.search(r"(\d+)", yol.stem)
    return (int(m.group(1)) if m else 10**9, yol.stem)


def _konu_ve_baslik(brief: dict, istek: str):
    from .brief import konu_ve_baslik
    return konu_ve_baslik(brief, istek)

def _baslik_uret(brief: dict, istek: str) -> str:
    _, b = _konu_ve_baslik(brief, istek)
    return b



def _llm_fn_uret(rol: str = "yazar_uzun"):
    """yonlendirici + model_secici VRAM → gerçek ollama_chat sarmalayıcı."""
    try:
        from .yonlendirici import yonlendir
        from .llm import ollama_chat, json_cikar, kurulu_modeller
        from . import model_secici
        from .hardware import snapshot
        device = snapshot(refresh=True)
        vram = float(device.vram_total_gb or getattr(model_secici, "VRAM_LIMIT_GB", 4.0) or 4.0)
        sec = yonlendir(rol, kurulu=kurulu_modeller(), vram_gb=vram)
        model = sec.get("model")
        if not model:
            raise LLMYok("Kurulu yerel modellerden hiçbiri mevcut bellek bütçesine sığmıyor.")

        def fn(sys_p: str, user_p: str, *, json_modu: bool = False):
            msg = ollama_chat(
                model,
                [{"role": "system", "content": sys_p}, {"role": "user", "content": user_p}],
                temperature=0.2 if rol != "elestirmen" else 0.1,
                json_modu=json_modu,
            )
            content = msg.get("content") or ""
            if json_modu:
                return json_cikar(content, (dict, list)) or content
            return content

        fn.model = model  # type: ignore
        fn.secim = sec  # type: ignore
        return fn
    except Exception as e:
        raise LLMYok(str(e)) from e


def dugum_calistir_fabrikasi(
    rs: RunStore,
    brief: dict,
    llm_fn: Callable | None,
    istek: str = "",
) -> Callable[[dict], tuple[bool, dict]]:
    from .docspec import dogal_dilden_docspec, sayfa_kelime_butcesi
    from .arastirma import alt_soru_uret_sezgisel

    konu, baslik_kapak = _konu_ve_baslik(brief, istek)
    sayfa = int((brief.get("bicim_istegi") or {}).get("sayfa_sayisi") or 10)
    spec = dogal_dilden_docspec(istek or konu, brief.get("bicim_istegi"))
    toplam_kelime = sayfa_kelime_butcesi(
        spec, sayfa, float((brief.get("bicim_istegi") or {}).get("gorsel_yogunlugu") or 0)
    )
    fake_isaret = bool(getattr(llm_fn, "fake", False)) if llm_fn else False

    def calistir(d: dict) -> tuple[bool, dict]:
        tur = d.get("tur") or ""
        did = d.get("id")
        t0 = time.time()
        meta: dict[str, Any] = {"tur": tur}

        try:
            if tur in ("brief",):
                # brief zaten yazıldı; dokunma
                meta["ok"] = True

            elif tur in ("arastirma_plan", "alt_soru"):
                qs = None
                if llm_fn:
                    try:
                        ham = llm_fn(
                            "İngilizce 8-15 alt soru üret. Yalnızca JSON liste: "
                            '[{"alt_soru":"...","sorgular":["..."]}]',
                            f"Konu: {konu}\nİstek özeti: {(brief.get('ozet') or '')[:200]}",
                            json_modu=True,
                        )
                        if isinstance(ham, list) and ham:
                            qs = ham
                        elif isinstance(ham, dict) and isinstance(ham.get("sorular"), list):
                            qs = ham["sorular"]
                    except Exception as e:
                        meta["llm_alt_soru_hata"] = str(e)
                if not qs:
                    qs = alt_soru_uret_sezgisel(konu, adet=12)
                    meta["yedek"] = "sezgisel_alt_soru"
                    rs.log("uyari", {"olay": "sezgisel_alt_soru_kullanildi"})
                yol = rs.not_yaz("alt_sorular", {"sorular": qs, "dil": "en"})
                meta["cikti"] = str(yol)
                meta["adet"] = len(qs)

            elif tur in ("arastirma",):
                # Ağ yok / LLM yok: sahte about:blank not YAZMA — dürüst uyarı
                uyari = (
                    "araştırma yapılamadı (ağ veya LLM kaynak getirmedi); "
                    "içerik doğrulanmamış sayılır"
                )
                rs.cikti_yaz("arastirma_uyari.txt", uyari)
                # boş sources
                (rs.root / "sources.json").write_text("[]", encoding="utf-8")
                meta["uyari"] = uyari
                meta["notes"] = 0
                meta["kaynaksiz"] = True

            elif tur in ("plan_iskelet", "iskelet"):
                bolumler = []
                hedef_b = max(3, min(max(sayfa // 2, 3), 15))
                kelime_b = max(200, toplam_kelime // hedef_b)
                for i in range(1, hedef_b + 1):
                    bolumler.append({
                        "id": f"b{i}",
                        "baslik": f"{konu} — Bölüm {i}",
                        "hedef_kelime": kelime_b,
                    })
                yol = rs.root / "iskelet.json"
                yol.write_text(
                    json.dumps({"bolumler": bolumler, "baslik": konu}, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                meta["cikti"] = str(yol)
                meta["bolum"] = len(bolumler)

            elif tur in ("yaz_bolum", "yaz", "proje_yaz"):
                if llm_fn is None:
                    return False, {
                        "hata": "BLOKE: LLM yok — üretim yolunda şablon metin yazılmaz (K6)",
                        "kod": "LLM_YOK",
                    }
                iskelet_yol = rs.root / "iskelet.json"
                if iskelet_yol.exists():
                    bolumler = json.loads(iskelet_yol.read_text(encoding="utf-8")).get("bolumler") or []
                else:
                    bolumler = [{"id": "b1", "baslik": konu, "hedef_kelime": 400}]

                # Araştırma notlarını yazara ver (P0-C)
                not_metinleri = []
                for np in list(rs.notlari_listele())[:12]:
                    if np.stem == "alt_sorular":
                        continue  # alt soru listesi kaynak kanıt sayılmaz
                    try:
                        not_metinleri.append(np.read_text(encoding="utf-8", errors="replace")[:800])
                    except Exception:
                        pass
                src = rs.root / "sources.json"
                if src.exists():
                    try:
                        st = src.read_text(encoding="utf-8", errors="replace")
                        if st.strip() not in ("", "[]"):
                            not_metinleri.append("SOURCES:\n" + st[:1500])
                    except Exception:
                        pass
                arastirma_ctx = "\n---\n".join(not_metinleri) if not_metinleri else "(kaynak notu yok — iddiaları spekülatif işaretle)"

                yazilan = []
                onceki_ozet = ""
                for b in bolumler:
                    sys_p = (
                        "Türkçe teknik bölüm yaz. Yalnızca Markdown içerik döndür. "
                        "TODO, Lorem, yer tutucu, meta cümle YASAK. "
                        f"Konu mutlaka şudur: {konu}. Başka konuya kayma. "
                        "Kaynak notlarındaki iddiaları kullan; uydurma sürüm/URL yazma."
                    )
                    user_p = (
                        f"Konu: {konu}\n"
                        f"Başlık: {b['baslik']}\n"
                        f"Hedef kelime: {b.get('hedef_kelime')}\n"
                        f"Önceki bölüm özeti: {onceki_ozet or '(ilk bölüm)'}\n"
                        f"Kaynak notları:\n{arastirma_ctx}\n"
                    )
                    try:
                        ham = llm_fn(sys_p, user_p)
                    except Exception as e:
                        return False, {
                            "hata": f"yazım LLM hatası: {e}",
                            "kod": "LLM_HATA",
                            "retryable": isinstance(e, (TimeoutError, ConnectionError)),
                        }
                    if isinstance(ham, dict):
                        md = str(ham.get("metin") or ham.get("content") or "")
                    else:
                        md = str(ham or "")
                    md = md.strip()
                    if len(md.split()) < 40:
                        return False, {
                            "hata": f"bölüm çok kısa veya boş: {b['id']}",
                            "kod": "YAZIM_KISA",
                        }
                    # K6: bilinen şablon imzası
                    if "RunStore drafts altına yazılır" in md or "deterministik taslak" in md.lower():
                        return False, {
                            "hata": "şablon/placeholder metin tespit edildi — üretim reddedildi",
                            "kod": "SAHTE_METIN",
                        }
                    if not md.startswith("#"):
                        md = f"## {b['baslik']}\n\n{md}\n"
                    p = rs.draft_yaz(b["id"], md)
                    yazilan.append(str(p))
                    onceki_ozet = " ".join(md.split()[-40:])
                meta["drafts"] = yazilan
                meta["adet"] = len(yazilan)
                if fake_isaret:
                    meta["kaynak"] = "fake_llm"

            elif tur in ("elestir", "elestir_bolum", "denetle"):
                from .denetim import bolum_denetle, yazi_kapisi

                drafts = sorted(rs.draftlari_listele(), key=_dogal_sira_anahtar)
                tum_bulgular = []
                for f in drafts:
                    txt = f.read_text(encoding="utf-8", errors="replace")
                    tum_bulgular.extend(bolum_denetle(txt, dosya=f.name, rs=rs))
                kapı = yazi_kapisi(tum_bulgular, drafts=drafts, rs=rs, sayfa_hedef=sayfa)
                rs.cikti_yaz(
                    "denetim.json",
                    json.dumps({"bulgular": tum_bulgular, "kapi": kapı}, ensure_ascii=False, indent=2),
                )
                meta["bulgu"] = len(tum_bulgular)
                meta["kritik"] = kapı.get("kritik", 0)
                meta["kapi"] = kapı.get("acik")
                if not kapı.get("acik"):
                    return False, meta

            elif tur in ("belge_olustur", "pdf", "pdf_uret"):
                # Yazı kapısı tekrar
                den = rs.root / "out" / "denetim.json"
                if den.exists():
                    try:
                        k = json.loads(den.read_text(encoding="utf-8")).get("kapi") or {}
                        if k.get("acik") is False:
                            return False, {"hata": "yazı kapısı kapalı", "kapi": k}
                    except Exception:
                        pass
                if fake_isaret:
                    return False, {
                        "hata": "fake_llm çıktısı teslim edilemez (K6) — PDF üretilmez",
                        "kod": "FAKE_LLM_TESLIM_YASAK",
                    }
                from .md_pdf import belge_olustur
                drafts = rs.root / "drafts"
                parcalar = []
                iskelet = rs.root / "iskelet.json"
                sira = None
                if iskelet.exists():
                    try:
                        sira = [b["id"] for b in json.loads(iskelet.read_text(encoding="utf-8")).get("bolumler") or []]
                    except Exception:
                        sira = None
                if sira:
                    for bid in sira:
                        f = drafts / f"{bid}.md"
                        if f.exists():
                            parcalar.append(f.read_text(encoding="utf-8", errors="replace"))
                else:
                    for f in sorted(drafts.glob("*.md"), key=_dogal_sira_anahtar):
                        parcalar.append(f.read_text(encoding="utf-8", errors="replace"))
                if not parcalar:
                    return False, {"hata": "draft yok, PDF üretilmez"}
                manuscript = "\n\n".join(parcalar)
                ms = rs.root / "manuscript.md"
                ms.write_text(manuscript, encoding="utf-8")
                dspec = dogal_dilden_docspec(istek or konu, brief.get("bicim_istegi"))
                out = rs.root / "out" / "kitap.pdf"
                sonuc = belge_olustur(
                    ms, out, docspec=dspec, baslik=(baslik_kapak or konu)[:80], yazar="Super Agent"
                )
                meta.update(sonuc)
                # reportlab yok / txt fallback → BLOKE (K6)
                if not sonuc.get("basarili"):
                    return False, {
                        "hata": sonuc.get("hata") or "PDF üretilemedi",
                        "kod": "PDF_YOK",
                        **sonuc,
                    }
                # sayfa hedefi (pypdf ile mümkünse)
                sayfa_bulgu = None
                try:
                    from pypdf import PdfReader
                    n = len(PdfReader(str(out)).pages)
                    meta["sayfa_sayisi"] = n
                    tol = max(1, int(sayfa * 0.15))
                    if abs(n - sayfa) > tol and sayfa >= 5:
                        sayfa_bulgu = {
                            "tur": "kapsam_sayfa",
                            "ciddiyet": "major",
                            "hedef": sayfa,
                            "uretilen": n,
                            "mesaj": f"sayfa {n} hedef {sayfa} ±%15 dışında",
                        }
                        meta["sayfa_bulgu"] = sayfa_bulgu
                except Exception as e:
                    meta["sayfa_okuma"] = f"UYGULANMADI: {e}"
                manifest = {
                    "dosya": str(out),
                    "brief_tur": brief.get("gorev_turu"),
                    "baslik": konu,
                    "sayfa_hedef": sayfa,
                    "sayfa_uretilen": meta.get("sayfa_sayisi"),
                    "kaynak": "fake_llm" if fake_isaret else "llm",
                    "test": "pypdf_sayfa" if meta.get("sayfa_sayisi") else "yok",
                    "UYGULANMADI": [],
                }
                if sayfa_bulgu:
                    manifest["UYGULANMADI"].append(sayfa_bulgu["mesaj"])
                rs.cikti_yaz("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
                # major sayfa sapması kapıyı kapatmaz (yapılandırılabilir); raporlanır
                meta["yazi_kapisi"] = "gec"

            elif tur in ("plan", "test_ve_debug", "test"):
                meta["atlandi"] = True
            else:
                return False, {"hata": f"bilinmeyen düğüm türü: {tur}", "id": did}

            meta["sure_sn"] = round(time.time() - t0, 2)
            rs.log("dugum_ok", {"id": did, "tur": tur})
            return True, meta
        except Exception as e:
            rs.log("dugum_hata", {"id": did, "tur": tur, "hata": str(e)})
            return False, {
                "hata": str(e),
                "tur": tur,
                "retryable": isinstance(e, (TimeoutError, ConnectionError)),
            }

    return calistir


def kitabi_calistir(
    istek: str,
    llm_fn: Callable | None = None,
    run_id: str | None = None,
    resume: bool = False,
    brief: dict | None = None,
) -> dict:
    """Kitap/rapor hattı. resume=True: brief.json ezilmez, brief_cikar çağrılmaz."""
    rs = RunStore(run_id) if run_id else RunStore()

    if resume:
        brief = rs.brief_oku()
        if not brief:
            return {"basarili": False, "hata": "resume: brief.json yok", "run_id": rs.run_id}
        graph = rs.graph_oku()
        if not graph:
            return {"basarili": False, "hata": "resume: graph.json yok", "run_id": rs.run_id}
        # done olanlar kalsın; diğerleri bekliyor
        for d in graph.get("dugumler") or []:
            if d.get("durum") != "done":
                d["durum"] = "bekliyor"
                d["deneme"] = 0
    else:
        if brief is None:
            brief = brief_cikar(istek, llm_fn=llm_fn)
        graph = sablon_sec(
            brief.get("gorev_turu") or "kitap",
            konu=brief.get("ozet") or istek[:80],
            sayfa=(brief.get("bicim_istegi") or {}).get("sayfa_sayisi") or 10,
            url=(brief.get("kaynaklar") or [""])[0] if brief.get("kaynaklar") else "",
        )
        for d in graph.get("dugumler") or []:
            d["durum"] = "bekliyor"
            d["deneme"] = 0
        rs.brief_yaz(brief)
        rs.graph_yaz(graph)

    # K6: üretimde LLM zorunlu (fake_llm test istisnası işaretli)
    if llm_fn is None:
        try:
            llm_fn = _llm_fn_uret("yazar_uzun")
            rs.log("model_secim", getattr(llm_fn, "secim", {}))
        except LLMYok as e:
            rs.log("bloke", {"neden": str(e)})
            return {
                "basarili": False,
                "bloke": True,
                "hata": f"BLOKE: LLM yok — {e}. Şablon metin ile kitap üretilmez.",
                "run_id": rs.run_id,
                "root": str(rs.root),
                "brief": brief,
            }

    hatalar = graph_dogrula(graph)
    if hatalar:
        return {"basarili": False, "hata": "graph geçersiz: " + "; ".join(hatalar), "run_id": rs.run_id}

    isleyici = dugum_calistir_fabrikasi(rs, brief, llm_fn=llm_fn, istek=istek)
    def checkpoint(event: str, node: dict, meta: dict) -> None:
        rs.graph_yaz(graph)
        rs.log("graph_transition", {
            "event": event,
            "node_id": node.get("id"),
            "status": node.get("durum"),
            "attempt": node.get("deneme"),
            "error": str(meta.get("hata") or "")[:500],
        })

    graph_yurut(graph, isleyici, max_paralel=1, max_deneme=2, on_event=checkpoint)
    rs.graph_yaz(graph)

    ozet = rs.ozet()
    out_pdf = list((rs.root / "out").glob("*.pdf"))
    bloke = ozet.get("bloke", 0) > 0
    fake = bool(getattr(llm_fn, "fake", False))
    basarili = (not bloke) and (bool(out_pdf) or (rs.root / "manuscript.md").exists()) and not fake
    if fake:
        basarili = False  # teslim edilemez

    mesaj_kapi = ""
    den = rs.root / "out" / "denetim.json"
    if den.exists():
        try:
            mesaj_kapi = json.loads(den.read_text(encoding="utf-8")).get("kapi")
        except Exception:
            pass

    return {
        "basarili": basarili,
        "bloke": bloke or (llm_fn is None),
        "run_id": rs.run_id,
        "root": str(rs.root),
        "brief": brief,
        "ozet": ozet,
        "ciktilar": [str(p) for p in out_pdf],
        "manuscript": str(rs.root / "manuscript.md") if (rs.root / "manuscript.md").exists() else None,
        "kapi": mesaj_kapi,
        "kaynak": "fake_llm" if fake else "llm",
        "baslik": _baslik_uret(brief, istek),
    }


def orkestre_et(istek: str, llm_fn: Callable | None = None, brief: dict | None = None) -> dict:
    if brief is None:
        brief = brief_cikar(istek, llm_fn=llm_fn)
    tur = brief.get("gorev_turu")
    if tur in ("kitap", "rapor", "veri_cikarimi", "otomasyon"):
        return kitabi_calistir(istek, llm_fn=llm_fn, brief=brief)
    return {"basarili": True, "eski_faz": True, "brief": brief, "mesaj": "kod_projesi/sistem → mevcut faz zinciri"}
