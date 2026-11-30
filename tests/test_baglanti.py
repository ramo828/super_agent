"""Ölü kod denetimi: canlı import yolu + TOOL_MAP (2.13 K1)."""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# super_agent.main içinden erişilmesi gereken modüller
CANLI_MODULLER = {
    "super_agent.brief",
    "super_agent.orkestrator",
    "super_agent.run_store",
    "super_agent.graph",
    "super_agent.yonlendirici",
}


def test_main_orkestrator_import_ediyor():
    src = (ROOT / "super_agent" / "main.py").read_text(encoding="utf-8")
    assert "orkestrator" in src and "orkestre_et" in src
    assert "brief_cikar" in src


def test_canli_moduller_import():
    for m in CANLI_MODULLER:
        __import__(m)


def test_tool_map_yeni_araclar():
    from super_agent.tools import TOOL_MAP
    for ad in ("belge_olustur", "csv_yaz", "zamanlama_olustur", "surec_baslat"):
        assert ad in TOOL_MAP, f"{ad} TOOL_MAP'te yok"


def test_yonlendirici_4gb_rol():
    """Varsayılan 4 GB'ta rol yönlendirme çalışmalı (Bulgu A düzeltmesi)."""
    from super_agent.yonlendirici import yonlendir, katalog_yukle
    kat = katalog_yukle()
    kurulu = {m["ad"] for m in kat}
    r_kod = yonlendir("kodlayici", katalog=kat, kurulu=kurulu, vram_gb=4.0)
    assert r_kod["model"] == "qwen2.5-coder:7b", r_kod
    r_yaz = yonlendir("yazar_uzun", katalog=kat, kurulu=kurulu, vram_gb=4.0)
    # yazar tercihen uzun_yazim; llama yoksa plan/ozet model
    assert r_yaz["model"] in kurulu
    r_el = yonlendir("elestirmen", katalog=kat, kurulu=kurulu, vram_gb=4.0)
    assert r_el["model"] in kurulu
