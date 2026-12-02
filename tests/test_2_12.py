"""2.12.0 birim testleri — Ollama/internet gerekmez."""
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def test_run_store_atomik_ve_resume():
    from super_agent.run_store import RunStore
    with tempfile.TemporaryDirectory() as td:
        rs = RunStore("test_run", kok=Path(td) / "test_run")
        rs.brief_yaz({"gorev_turu": "kitap", "ozet": "x"})
        g = {
            "dugumler": [
                {"id": "a", "tur": "x", "bagimliliklar": [], "durum": "done"},
                {"id": "b", "tur": "y", "bagimliliklar": ["a"], "durum": "bekliyor"},
                {"id": "c", "tur": "z", "bagimliliklar": [], "durum": "bekliyor"},
            ]
        }
        rs.graph_yaz(g)
        assert rs.brief_oku()["gorev_turu"] == "kitap"
        o = rs.ozet()
        assert o["done"] == 1 and o["dugum_adet"] == 3
        # simüle et: b done
        rs.dugum_durum_guncelle("b", "done")
        g2 = rs.graph_oku()
        assert next(d for d in g2["dugumler"] if d["id"] == "b")["durum"] == "done"


def test_brief_uc_ornek_sezgisel():
    from super_agent.brief import brief_cikar, tr_normalize
    assert "hakkinda" in tr_normalize("hakkında")
    b1 = brief_cikar("Rust hakkında 40 sayfalık kitap yaz, A5, mavi tonlar", llm_fn=lambda *_: None)
    assert b1["gorev_turu"] == "kitap"
    assert b1["teslim"]["bicim"] == "pdf"
    assert b1["arastirma"]["dil"] == "en"
    assert b1["bicim_istegi"].get("sayfa_sayisi") == 40
    assert b1["bicim_istegi"].get("sayfa_boyutu") == "A5"

    b2 = brief_cikar("https://example.com/article sayfasından bilim adamlarını CSV çıkar", llm_fn=lambda *_: None)
    assert b2["gorev_turu"] == "veri_cikarimi"
    assert b2["teslim"]["bicim"] == "csv"

    b3 = brief_cikar("her gün sabah 9'da gazete özeti PDF üret", llm_fn=lambda *_: None)
    assert b3["gorev_turu"] == "otomasyon"
    assert b3["zamanlama"]["var"] is True
    assert "09:00" in (b3["zamanlama"]["ifade"] or "")


def test_brief_llm_sahte():
    from super_agent.brief import brief_cikar

    def fake(sys_p, user_p):
        return {
            "gorev_turu": "kitap",
            "teslim": {"bicim": "pdf"},
            "bicim_istegi": {"sayfa_sayisi": 20},
            "arastirma": {"gerekli": True, "dil": "en"},
            "zamanlama": {"var": False},
            "kaynaklar": [],
            "varsayimlar": [],
            "bloke_belirsizlikler": [],
            "ozet": "test",
        }

    b = brief_cikar("bir şey", llm_fn=fake)
    assert b["gorev_turu"] == "kitap" and b["bicim_istegi"]["sayfa_sayisi"] == 20


def test_brief_llm_ciktisi_acik_istekleri_kaybetmez():
    from super_agent.brief import brief_cikar

    def fake(*_):
        return {
            "gorev_turu": "kitap",
            "teslim": {"bicim": "kitap"},
            "bicim_istegi": {"sayfa_sayisi": None, "sayfa_boyutu": "A4", "renk_temasi": None},
            "arastirma": {"gerekli": True, "dil": "en"},
            "zamanlama": {"var": False},
            "kaynaklar": [],
            "varsayimlar": [],
            "bloke_belirsizlikler": [],
            "ozet": "Rust kitabı",
        }

    brief = brief_cikar("Rust hakkında 40 sayfalık kitap yaz, A5, mavi tonlar", llm_fn=fake)
    assert brief["gorev_turu"] == "kitap"
    assert brief["teslim"]["bicim"] == "pdf"
    assert brief["bicim_istegi"]["sayfa_sayisi"] == 40
    assert brief["bicim_istegi"]["sayfa_boyutu"] == "A5"
    assert brief["bicim_istegi"]["renk_temasi"]["ana"] == "#1a4f8b"


def test_graph_dongu_reddi_ve_bagimsiz_devam():
    from super_agent.graph import dongu_var_mi, graph_dogrula, graph_yurut, dugum

    dongulu = {"dugumler": [
        dugum("a", "t", bagimliliklar=["b"]),
        dugum("b", "t", bagimliliklar=["a"]),
    ]}
    assert dongu_var_mi(dongulu["dugumler"])
    assert "döngü" in " ".join(graph_dogrula(dongulu))

    # b başarısız → c bağımsız çalışır
    g = {"dugumler": [
        dugum("a", "t", bagimliliklar=[]),
        dugum("b", "t", bagimliliklar=["a"]),
        dugum("c", "t", bagimliliklar=[]),
    ]}
    cagrilan = []

    def isleyici(d):
        cagrilan.append(d["id"])
        if d["id"] == "b":
            return False, {"hata": "x"}
        return True, {}

    graph_yurut(g, isleyici, max_paralel=2, max_deneme=1)
    assert "c" in cagrilan
    assert next(x for x in g["dugumler"] if x["id"] == "c")["durum"] == "done"
    assert next(x for x in g["dugumler"] if x["id"] == "b")["durum"] == "bloke"


def test_yonlendirici_kurulu_olmayan_secilmez():
    from super_agent.yonlendirici import yonlendir
    kat = [
        {"ad": "heavy:70b", "saglayici": "ollama", "ctx": 8192, "arac_destegi": True,
         "guclu_yonler": ["kod"], "vram_gb": 40, "maliyet": 0, "seviye": 1},
        {"ad": "qwen2.5-coder:7b", "saglayici": "ollama", "ctx": 8192, "arac_destegi": True,
         "guclu_yonler": ["kod"], "vram_gb": 5, "maliyet": 0, "seviye": 0},
    ]
    # 4 GB varsayılan: rol eşleşmesi heavy'yi ezer (ceza alsa da coder seçilir çünkü kurulu ve rol uyumlu)
    r = yonlendir("kodlayici", katalog=kat, kurulu={"qwen2.5-coder:7b"}, vram_gb=4.0)
    assert r["model"] == "qwen2.5-coder:7b", r
    r2 = yonlendir("kodlayici", katalog=kat, kurulu={"qwen2.5-coder:7b", "heavy:70b"}, vram_gb=4.0)
    # heavy VRAM cezalı; coder rol+düşük ceza ile kazanmalı
    assert r2["model"] == "qwen2.5-coder:7b", r2


def test_alt_soru_en_ve_not_tazelik():
    from super_agent.arastirma import alt_soru_uret_sezgisel, not_olustur, tazelik_etiketle
    qs = alt_soru_uret_sezgisel("Rust", adet=12)
    assert len(qs) >= 10
    assert all(" " in q["alt_soru"] for q in qs)  # İngilizce cümle
    n = not_olustur("q", "bulgu", "kanit metin burada", "https://doc.rust-lang.org", "2019-01-01")
    n = tazelik_etiketle(n)
    assert n["eski_olabilir"] is True
    assert n["erisim_tarihi"]


def test_docspec_a5_renk_font():
    from super_agent.docspec import dogal_dilden_docspec, sayfa_kelime_butcesi, kontrast_uygun_mu
    s = dogal_dilden_docspec("küçük boy A5 mavi tonlar büyük punto")
    assert s["sayfa_boyutu"] == "A5"
    assert s["renk_temasi"]["ana"].startswith("#")
    assert s["yazi_tipi"]["boyut"] >= 12
    assert sayfa_kelime_butcesi(s, 10) > 1000
    assert kontrast_uygun_mu("#000000", "#ffffff")


def test_markdown_inline_ve_belge_olustur():
    from super_agent.md_pdf import markdown_parcala, inline_isaretle, belge_olustur
    bl = markdown_parcala("# Başlık\n\n**kalın** ve `kod`\n\n```\nprint(1)\n```\n")
    assert any(b["tur"] == "heading" for b in bl)
    assert any(b["tur"] == "code" for b in bl)
    assert "<b>" in inline_isaretle("**kalın**")
    with tempfile.TemporaryDirectory() as td:
        with patch.dict(os.environ, {"SUPER_AGENT_WORKSPACE": td}):
            md = Path(td) / "a.md"
            md.write_text("# T\n\n**x** `y`\n", encoding="utf-8")
            out = Path(td) / "out.pdf"
            r = belge_olustur(md, out, baslik="Test")
        # reportlab yoksa txt fallback — yine de blok sayılır
        assert r.get("blok", 0) >= 1 or r.get("basarili")


def test_csv_halusinasyon_reddi():
    from super_agent.csv_arac import satir_dogrula, csv_yaz
    ok, _ = satir_dogrula(
        {"isim": "Ada", "kanit_alintisi": "Ada Lovelace wrote notes"},
        "Ada Lovelace wrote notes on Babbage engine",
    )
    assert ok
    bad, neden = satir_dogrula(
        {"isim": "Uydurma", "kanit_alintisi": "bu metin kaynakta yok ki"},
        "Ada Lovelace wrote notes",
    )
    assert not bad and "kanit" in neden
    with tempfile.TemporaryDirectory() as td:
        with patch.dict(os.environ, {"SUPER_AGENT_WORKSPACE": td}):
            yol = Path(td) / "t.csv"
            r = csv_yaz(yol, [{"isim": "A", "yil": "1"}], ["isim", "yil"])
        assert r["basarili"] and yol.exists()
        assert "isim" in yol.read_text(encoding="utf-8-sig")


def test_zamanlama_onay_kapisi():
    from super_agent.zamanlama import zamanlama_olustur_plan, zamanlama_sil_plan
    p = zamanlama_olustur_plan("gazete", "her gün 09:00", "/tmp/job.py", onaylandi=False, os_adi="linux")
    assert p["onaylandi"] is False and p["sisteme_yazildi"] is False
    assert "cron" in p and "09:00" not in p["cron"]  # dakika saat
    assert p["cron"].startswith("0 9 ")
    p2 = zamanlama_olustur_plan("gazete", "her gün 09:00", "/tmp/job.py", onaylandi=True, os_adi="linux")
    assert p2["onaylandi"] is True
    s = zamanlama_sil_plan("gazete", os_adi="linux")
    assert s["onay_gerekli"] is True


def test_onay_siniflari():
    from super_agent.onay import siniflandir, onay_gerekli_mi, EylemSinifi
    assert siniflandir("crontab -e") == EylemSinifi.SISTEMI_DEGISTIR
    assert onay_gerekli_mi(EylemSinifi.SISTEMI_DEGISTIR)
    assert not onay_gerekli_mi(EylemSinifi.OKU)
    assert siniflandir("web_ara rust") == EylemSinifi.AG


def test_guvenlik_regresyon_2_12():
    from super_agent.guvenlik import komut_tehlikeli_mi as t
    assert t("echo hi & rm -rf ~")
    assert t(r"find / -exec rm -rf {} \;")
    assert t("sudo ls")
    assert t("echo $(pwd)") is None
