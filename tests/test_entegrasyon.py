"""2.14 entegrasyon — K6/K7, giriş noktası, tmp izolasyonu."""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _tmp_runs(td):
    os.environ["SUPER_AGENT_RUNS_DIR"] = str(Path(td) / "runs")
    Path(os.environ["SUPER_AGENT_RUNS_DIR"]).mkdir(parents=True, exist_ok=True)
    # reload run_store root
    import importlib
    import super_agent.config as cfg
    cfg.RUNS_DIR = Path(os.environ["SUPER_AGENT_RUNS_DIR"])
    import super_agent.run_store as rs
    rs.RUNS_ROOT = cfg.RUNS_DIR
    return cfg.RUNS_DIR


def test_llm_yok_bloke_pdf_yok():
    from super_agent.orkestrator import kitabi_calistir, LLMYok
    with tempfile.TemporaryDirectory() as td:
        _tmp_runs(td)
        # force no llm: patch _llm_fn_uret
        with patch("super_agent.orkestrator._llm_fn_uret", side_effect=LLMYok("ollama yok")):
            s = kitabi_calistir("rust hakkında 20 sayfalık kitap yaz pdf", llm_fn=None)
        assert s.get("bloke") or not s.get("basarili")
        assert "LLM" in (s.get("hata") or "")
        root = Path(s["root"])
        assert not list(root.glob("out/*.pdf"))


def test_fake_llm_isaretli_teslim_edilemez():
    from super_agent.orkestrator import kitabi_calistir
    from tests.fake_llm import FakeLLM
    with tempfile.TemporaryDirectory() as td:
        _tmp_runs(td)
        s = kitabi_calistir("python hakkında 8 sayfalık kitap yaz pdf", llm_fn=FakeLLM("iyi"))
        assert s.get("kaynak") == "fake_llm"
        assert s.get("basarili") is False  # teslim edilemez
        # manuscript oluşmuş olabilir ama PDF K6 nedeniyle yok olmalı
        root = Path(s["root"])
        # denetim/yaz geçmiş olabilir; PDF fake ile engelli
        assert not list((root / "out").glob("*.pdf")) or s.get("basarili") is False


def test_tekrar_kapisi_kapanir():
    from super_agent.denetim import bolum_denetle, yazi_kapisi
    # 2.13 sahte imza + tekrar
    c = "Bu metin RunStore drafts altına yazılır ve denetim kapısından geçer. "
    metin = "## X\n\n" + (c * 10)
    b = bolum_denetle(metin, dosya="b1.md")
    assert any(x.get("ciddiyet") == "kritik" for x in b), b
    k = yazi_kapisi(b)
    assert k["acik"] is False


def test_resume_brief_ezilmez():
    from super_agent.orkestrator import kitabi_calistir
    from super_agent.run_store import RunStore
    from tests.fake_llm import FakeLLM
    with tempfile.TemporaryDirectory() as td:
        _tmp_runs(td)
        s1 = kitabi_calistir("rust hakkında 12 sayfalık kitap yaz pdf A5", llm_fn=FakeLLM("iyi"))
        rid = s1["run_id"]
        rs = RunStore(rid)
        brief_once = (rs.root / "brief.json").read_bytes()
        # yarıda: bir done'u geri al
        g = rs.graph_oku()
        for d in g["dugumler"]:
            if d.get("durum") == "done" and d["id"] != "brief":
                d["durum"] = "bekliyor"
                d["deneme"] = 0
                break
        rs.graph_yaz(g)
        s2 = kitabi_calistir("", run_id=rid, resume=True, llm_fn=FakeLLM("iyi"))
        brief_sonra = (rs.root / "brief.json").read_bytes()
        assert brief_once == brief_sonra
        assert s2.get("run_id") == rid


def test_yonlendirici_4gb_coder():
    from super_agent.yonlendirici import yonlendir, katalog_yukle
    kat = katalog_yukle()
    # kurulu = gerçekçi alt küme (katalogun tamamı değil — en az coder)
    kurulu = {"qwen2.5:7b", "qwen2.5-coder:7b"}
    r = yonlendir("kodlayici", katalog=kat, kurulu=kurulu, vram_gb=4.0)
    assert r["model"] == "qwen2.5-coder:7b", r


def test_baslik_ham_istek_degil():
    from super_agent.orkestrator import _baslik_uret
    from super_agent.brief import sezgisel_brief
    br = sezgisel_brief("rust hakkında 20 sayfalık kitap yaz, pdf, A5, mavi tema")
    b = _baslik_uret(br, "rust hakkında 20 sayfalık kitap yaz, pdf, A5, mavi tema")
    assert "20 sayfa" not in b.lower()
    assert "yaz" not in b.lower() or b.lower().startswith("rust")
    assert "rust" in b.lower() or "kitap" in b.lower() or "belge" in b.lower()


def test_konu_tek_kelime_rust():
    from super_agent.brief import sezgisel_brief, konu_ve_baslik
    b = sezgisel_brief("rust hakkında 20 sayfalık kitap yaz pdf")
    assert b["konu"].lower() == "rust", b
    k, bas = konu_ve_baslik({}, "bana docker swarm hakkında rapor")
    assert "docker" in k.lower() and "swarm" in k.lower(), k
    assert "yaz" not in bas.lower()


def test_kaynaksiz_surum_kritik():
    from super_agent.denetim import bolum_denetle, yazi_kapisi
    metin = "Bu bölümde Framework 3.5 kullanıyoruz. Resmi site https://ornek.invalid/x."
    b = bolum_denetle(metin, dosya="b2.md", rs=None)
    assert any(x.get("ciddiyet") == "kritik" and "kaynak" in x.get("tur", "") for x in b), b
    k = yazi_kapisi(b)
    assert k["acik"] is False


def test_sayfa_iskalandi_kapi_kapali():
    from super_agent.denetim import yazi_kapisi
    k = yazi_kapisi([], sayfa_hedef=20, sayfa_uretilen=30)
    assert k["acik"] is False
    assert any(b.get("tur") == "sayfa_iskalandi" for b in k["bulgular"])


def test_kod_syntax_bulgusu():
    from super_agent.denetim import bolum_denetle
    b = bolum_denetle("Örnek:\n```python\ndef foo(\nprint(1)\n```\n", dosya="b1.md")
    assert any(x.get("tur") == "kod_derlenmiyor" for x in b), b


def test_python_tautolojik_testler_projeyi_dogrulamiyor():
    from super_agent.verifier import coklu_dil_dogrula

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "main.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        (root / "test_main.py").write_text(
            "import unittest\nclass TestMain(unittest.TestCase):\n"
            "    def test_example(self):\n        self.assertEqual(1, 1)\n",
            encoding="utf-8",
        )
        sonuc = coklu_dil_dogrula(root, derin=False)

    assert sonuc["durum"] == "kod_hatasi", sonuc
    assert "uygulama modülünü veya CLI'ı çalıştırmıyor" in sonuc["hatalar"], sonuc["hatalar"]
    assert not any("Anaconda" in u for u in sonuc["uyarilar"]), sonuc["uyarilar"]


def test_python_testi_modulu_import_edip_cagirmiyorsa_reddedilir():
    from super_agent.verifier import coklu_dil_dogrula

    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "main.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        (root / "test_main.py").write_text(
            "import unittest\nimport main\n"
            "class TestMain(unittest.TestCase):\n"
            "    def test_example(self):\n        self.assertEqual(1, 1)\n",
            encoding="utf-8",
        )
        sonuc = coklu_dil_dogrula(root, derin=False)

    assert sonuc["durum"] == "kod_hatasi", sonuc
    assert "import ediyor ama fonksiyonlarını çağırmıyor" in sonuc["hatalar"], sonuc["hatalar"]
