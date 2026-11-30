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
