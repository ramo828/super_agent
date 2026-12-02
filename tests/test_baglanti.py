import tempfile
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


def test_surec_baslat_kisa_basarili_komutu_basarisiz_saymaz():
    import json
    import os
    import tempfile
    from super_agent import surec

    eski_log, eski_kayit = surec._LOG_DIR, surec._KAYIT_DOSYASI
    eski_workspace = os.environ.get("SUPER_AGENT_WORKSPACE")
    with tempfile.TemporaryDirectory() as td:
        surec._LOG_DIR = Path(td) / "logs"
        surec._KAYIT_DOSYASI = Path(td) / "processes.json"
        surec._LOG_DIR.mkdir()
        os.environ["SUPER_AGENT_WORKSPACE"] = td
        try:
            sonuc = json.loads(surec.surec_baslat("exit 0", cwd=td, hazir_mod="hemen"))
            hata = json.loads(surec.surec_baslat("exit 3", cwd=td, hazir_mod="hemen"))
        finally:
            surec._LOG_DIR, surec._KAYIT_DOSYASI = eski_log, eski_kayit
            if eski_workspace is None:
                os.environ.pop("SUPER_AGENT_WORKSPACE", None)
            else:
                os.environ["SUPER_AGENT_WORKSPACE"] = eski_workspace

    assert sonuc["cikis_kodu"] == 0
    assert sonuc["basarili"] is True
    assert "hata" not in sonuc
    assert hata["cikis_kodu"] == 3
    assert hata["basarili"] is False
    assert "hata" in hata


def test_executor_goreli_yollari_proje_kokune_baglar():
    from super_agent.executor import _kok_yolu, _planlanan_dosya_yolu
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        kok = Path(td) / "harcama_cli"
        kok.mkdir()
        assert _kok_yolu("main.py", str(kok)) == str(kok / "main.py")
        assert _kok_yolu("harcama_cli/main.py", str(kok)) == str(kok / "main.py")
        assert _kok_yolu("harcama_cli", str(kok)) == str(kok)
        try:
            _kok_yolu("../disari.py", str(kok))
        except ValueError:
            pass
        else:
            raise AssertionError("project path escaped the selected root")
        assert _planlanan_dosya_yolu(
            "dosya_yaz: harcama_cli/test_main.py — unittest testlerini yaz",
            str(kok),
        ) == str(kok / "test_main.py")


def test_executor_bagimlilik_kisitini_tanir():
    from super_agent.executor import _harici_bagimlilik_yasak, _paket_kurulum_komutu

    assert _harici_bagimlilik_yasak("Python CLI oluştur, harici bağımlılık kullanmadan")
    assert not _harici_bagimlilik_yasak("Python CLI oluştur")
    assert _paket_kurulum_komutu("python3 -m pip install pytest")
    assert _paket_kurulum_komutu(".venv/bin/pip install -r requirements.txt")
    assert _paket_kurulum_komutu("npm ci")
    assert not _paket_kurulum_komutu("python3 -m unittest")


def test_executor_plan_disi_dosyayi_yazmaz():
    from unittest.mock import patch
    from super_agent import executor

    with tempfile.TemporaryDirectory() as td:
        kok = Path(td) / "harcama_cli"
        kok.mkdir()
        dis_dosya = kok / "requirements.txt"
        yanitlar = iter([
            {
                "content": "",
                "tool_calls": [{
                    "function": {
                        "name": "dosya_yaz",
                        "arguments": {"dosya_yolu": str(dis_dosya), "icerik": "pytest"},
                    }
                }],
            },
            {"content": "Tamam.", "tool_calls": []},
        ])
        with patch.object(executor, "ollama_chat", side_effect=lambda *a, **k: next(yanitlar)), \
                patch.object(executor, "arac_sonucu_ogren"):
            sonuc, basarili = executor.adimi_uygula(
                {"id": 1, "aciklama": "dosya_yaz: harcama_cli/test_main.py — unittest testlerini yaz"},
                [],
                spec={"yigin": ["python"], "ozellikler": []},
                kok=str(kok),
                gorev="Harici bağımlılık kullanmadan CLI oluştur ve unittest testlerini yaz.",
            )

    assert basarili is False
    assert not dis_dosya.exists()
    assert "Plan dışı dosya değişikliği reddedildi" in sonuc
