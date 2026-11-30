import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CANLI_MODULLER = {
    "super_agent.brief", "super_agent.orkestrator", "super_agent.run_store",
    "super_agent.graph", "super_agent.yonlendirici", "super_agent.denetim",
}


def test_main_orkestrator_import_ediyor():
    src = (ROOT / "super_agent" / "main.py").read_text(encoding="utf-8")
    assert "orkestre_et" in src and "brief_cikar" in src
    assert "kitabi_calistir" in src  # /devam


def test_canli_moduller_import():
    for m in CANLI_MODULLER:
        __import__(m)


def test_tool_map_yeni_araclar():
    from super_agent.tools import TOOL_MAP
    for ad in ("belge_olustur", "csv_yaz", "zamanlama_olustur", "surec_baslat"):
        assert ad in TOOL_MAP, ad


def test_yonlendirici_4gb_rol():
    from super_agent.yonlendirici import yonlendir, katalog_yukle
    kat = katalog_yukle()
    kurulu = {"qwen2.5:7b", "qwen2.5-coder:7b", "llama3.1:8b"}
    r_kod = yonlendir("kodlayici", katalog=kat, kurulu=kurulu, vram_gb=4.0)
    assert r_kod["model"] == "qwen2.5-coder:7b", r_kod
    r_yaz = yonlendir("yazar_uzun", katalog=kat, kurulu=kurulu, vram_gb=4.0)
    assert r_yaz["model"] in kurulu
