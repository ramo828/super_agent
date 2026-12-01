"""2.16 kod projesi: ad, faz, plan, bos_proje, faz araç kısıtı."""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def test_t2_proje_adi_crud_api():
    from super_agent.anlayici import proje_adi_cikar, proje_adi_belirle
    assert proje_adi_cikar("Proje adi crud_api") == "crud_api"
    r = proje_adi_belirle("Proje adi crud_api")
    assert r["ad"] == "crud_api", r


def test_t1_adsiz_fastapi_anlamli_ad():
    from super_agent.anlayici import proje_adi_belirle
    r = proje_adi_belirle("fastapi ile api kur, saat göster, sistem bilgisi")
    assert r["ad"] not in ("proje_yaz", "app", "api", "test", "main")
    assert "fastapi" in r["ad"] or "system" in r["ad"] or "api" in r["ad"], r
    assert not r["ad"][0].isdigit()


def test_adi_stopword_tuzagi():
    from super_agent.anlayici import proje_adi_cikar
    # "adi" tek başına ad olamaz
    assert proje_adi_cikar("proje adi") is None or proje_adi_cikar("proje adi") != "adi"


def test_cakisma_sonek():
    from super_agent.anlayici import proje_adi_belirle
    with tempfile.TemporaryDirectory() as td:
        os.environ["SUPER_AGENT_WORKSPACE"] = td
        import super_agent.config as cfg
        cfg.WORKSPACE = Path(td)
        (Path(td) / "fastapi_system_info").mkdir()
        r = proje_adi_belirle("fastapi ile sistem bilgisi api kur")
        # çakışma varsa _2
        assert r["ad"] != "fastapi_system_info" or r.get("cakisma")
        # en azından mevcut klasörle aynı değilse veya _2
        assert r["ad"] == "fastapi_system_info_2" or not (Path(td) / r["ad"]).exists() or r["ad"].endswith("_2")


def test_faz_kur_ve_kanit():
    from super_agent.workflow import dinamik_adim_zinciri_cikar
    z = dinamik_adim_zinciri_cikar("fastapi ile api kur, saat göster, kanıt sun")
    assert "proje_yaz" in z, z
    assert "test_ve_debug" in z, z


def test_faz_arac_arastirma_dosya_yaz_yasak():
    from super_agent.faz_arac import arac_izinli_mi
    ok, msg = arac_izinli_mi("arastirma", "dosya_yaz")
    assert ok is False, msg
    ok2, _ = arac_izinli_mi("proje_yaz", "dosya_yaz")
    assert ok2 is True
    ok3, _ = arac_izinli_mi("test_ve_debug", "surec_baslat")
    assert ok3 is True


def test_plan_dogrula_tek_adim_red():
    from super_agent.planner import plan_dogrula
    r = plan_dogrula(["klasor_olustur: /tmp/x"], {"ozet": "fastapi saat api"}, "proje_yaz")
    assert r["gecerli"] is False
    assert r["eksikler"]


def test_plan_test_istegine_ayri_dosya_ve_gereksiz_ozet_adimi_eklemez():
    import json
    from unittest.mock import patch
    from super_agent.planner import plan_olustur

    istek = "Python harcama takip CLI oluştur; unittest testlerini yaz ve çalıştır"
    ham = [
        {"id": 1, "aciklama": "klasor_olustur: harcama_cli"},
        {"id": 2, "aciklama": "dosya_yaz: harcama_cli/main.py"},
        {"id": 3, "aciklama": "Harcama takip CLI projesi oluşturmak için gerekli adımları belirle"},
    ]
    spec = {
        "yigin": ["python"], "kisitlar": [], "ozellikler": [], "ozet": istek,
        "internet_arama": "yok", "proje_adi": "harcama_cli",
    }
    with patch("super_agent.planner.ollama_chat", return_value={"content": json.dumps(ham)}):
        plan = plan_olustur(istek, faz="proje", spec=spec)

    aciklamalar = [a["aciklama"] for a in plan]
    assert any("test_main.py" in a for a in aciklamalar), aciklamalar
    assert not any("gerekli adımları belirle" in a for a in aciklamalar), aciklamalar


def test_fastapi_yedek_plan_icerik():
    from super_agent.planner import _fastapi_yedek_plan
    plan = _fastapi_yedek_plan({"ozet": "fastapi saat ve sistem bilgisi"}, "/tmp/ws/demo")
    metin = " ".join(str(x) for x in plan).lower()
    assert "main.py" in metin or "dosya_yaz" in metin
    assert "uvicorn" in metin or "surec" in metin
    assert "saat" in metin


def test_verifier_bos_proje():
    from super_agent.verifier import dogrula
    with tempfile.TemporaryDirectory() as td:
        # empty
        r = dogrula(td)
        assert r.get("durum") in ("bos_proje", "kod_hatasi")  # bos tercihen
        # Completely missing
        r2 = dogrula(str(Path(td) / "yok"))
        assert r2.get("durum") == "bos_proje"
