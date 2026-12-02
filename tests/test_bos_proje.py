"""Regresyon: 'Proje klasörü boş — hiç kaynak dosya yazılmamış.' hatası (2.16.1).

Senaryo: planlayıcı (7B) yalnızca 'Klasör oluşturma' adımı üretiyor → hiç dosya yazılmıyor →
onarım turları da boş klasörde bir şey üretemiyordu. Artık (1) plan dosya yazmıyorsa tamamlanır,
(2) onarım boş projeyi 'sıfırdan yaz' modunda doldurur.
"""
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

FASTAPI_SPEC = {"yigin": ["python", "web", "fastapi"], "ozet": "fastapi saat api, / html sayfa",
                "ozellikler": ["saat ve dakika degistirme", "/ html"], "kisitlar": [], "internet_arama": "yok"}

MAIN_PY = ("from fastapi import FastAPI\nfrom fastapi.responses import HTMLResponse\napp = FastAPI()\n\n"
           "@app.get('/', response_class=HTMLResponse)\ndef index():\n    return '<h1>saat</h1>'\n")


@contextmanager
def _workspace(path):
    previous = os.environ.get("SUPER_AGENT_WORKSPACE")
    os.environ["SUPER_AGENT_WORKSPACE"] = str(path)
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("SUPER_AGENT_WORKSPACE", None)
        else:
            os.environ["SUPER_AGENT_WORKSPACE"] = previous


def _sahte_llm(monkey_modul, cevaplar):
    """modul.ollama_chat'i sırayla cevaplar döndüren sahte ile değiştirir; eski fonksiyonu döner."""
    eski = monkey_modul.ollama_chat
    cagri = {"n": 0}

    def sahte(model, mesajlar, **kw):
        c = cevaplar[min(cagri["n"], len(cevaplar) - 1)]
        cagri["n"] += 1
        return {"content": c}
    monkey_modul.ollama_chat = sahte
    return eski, cagri


def test_plan_sadece_klasor_dosya_yazmiyor():
    from super_agent.planner import plan_dosya_yaziyor_mu
    assert plan_dosya_yaziyor_mu([{"aciklama": "Klasör oluşturma"}]) is False
    assert plan_dosya_yaziyor_mu(["klasor_olustur: /tmp/x", "komut_calistir: python3 -m venv /tmp/x/.venv"]) is False
    assert plan_dosya_yaziyor_mu([{"aciklama": "dosya_yaz: /tmp/x/main.py — api"}]) is True
    assert plan_dosya_yaziyor_mu([{"aciklama": "main.py dosyasını oluştur"}]) is True
    assert plan_dosya_yaziyor_mu(["Klasör oluşturma ve dosya yazma adımları"]) is False
    assert plan_dosya_yaziyor_mu(["Hesap makinesi uygulaması ve test dosyası oluştur"]) is False


def test_plan_test_istegi_tek_vague_adimi_somutlastirir():
    import super_agent.planner as pl
    eski, _ = _sahte_llm(pl, ['[{"id":1,"aciklama":"Hesap makinesi uygulaması ve test dosyası oluştur"}]'])
    istek = "Komut satırında çalışan basit bir hesap makinesi uygulaması yaz ve test et"
    spec = {
        "yigin": [],
        "ozet": istek,
        "ozellikler": [],
        "kisitlar": [],
        "internet_arama": "yok",
        "proje_adi": "hesap_makinesi",
    }
    try:
        plan = pl.plan_olustur(istek, faz="proje", spec=spec)
    finally:
        pl.ollama_chat = eski

    aciklamalar = [adim["aciklama"] for adim in plan]
    assert any("main.py" in adim for adim in aciklamalar)
    assert any("test_main.py" in adim for adim in aciklamalar)
    assert any("komut_calistir" in adim and "unittest" in adim for adim in aciklamalar)


def test_plan_tamamlanir_fastapi():
    from super_agent.planner import plan_dosya_adimlariyla_tamamla, plan_dosya_yaziyor_mu
    plan = [{"id": 1, "aciklama": "Klasör oluşturma", "durum": "bekliyor"}]
    yeni = plan_dosya_adimlariyla_tamamla(plan, FASTAPI_SPEC, "/tmp/ws/clock")
    metin = " ".join(a["aciklama"] for a in yeni)
    assert plan_dosya_yaziyor_mu(yeni)
    assert "dosya_yaz: /tmp/ws/clock/main.py" in metin
    assert "requirements.txt" in metin
    assert yeni[0]["aciklama"].lower().startswith("klas")  # klasör adımı önce


def test_plan_genel_klasor_adimini_somutlastirir():
    from super_agent.planner import plan_dosya_adimlariyla_tamamla

    plan = [{"id": 1, "aciklama": "Klasör oluşturma ve dosya yazma adımları"}]
    yeni = plan_dosya_adimlariyla_tamamla(plan, FASTAPI_SPEC, "/tmp/ws/clock")

    assert yeni[0]["aciklama"] == "klasor_olustur: /tmp/ws/clock"
    assert not any(
        a["aciklama"] == "Klasör oluşturma ve dosya yazma adımları"
        for a in yeni
    )


def test_plan_olustur_tek_klasor_adimi_duzelir():
    import super_agent.planner as pl
    eski, _ = _sahte_llm(pl, ['[{"id":1,"aciklama":"Klasör oluşturma"}]'])
    try:
        plan = pl.plan_olustur("bana python ile basit fastapi uygulamasi yaz, clock endpointi saati gostersin",
                               faz="proje", spec=dict(FASTAPI_SPEC, proje_adi="clock"))
    finally:
        pl.ollama_chat = eski
    assert pl.plan_dosya_yaziyor_mu(plan), plan
    assert any("main.py" in a["aciklama"] for a in plan)


def test_plan_zaten_dosya_yaziyorsa_dokunulmaz():
    import super_agent.planner as pl
    llm_plan = '[{"id":1,"aciklama":"klasor_olustur: /tmp/ws/c"},{"id":2,"aciklama":"dosya_yaz: /tmp/ws/c/main.py — api"}]'
    eski, _ = _sahte_llm(pl, [llm_plan])
    try:
        plan = pl.plan_olustur("fastapi saat api", faz="proje", spec=dict(FASTAPI_SPEC, proje_adi="c"))
    finally:
        pl.ollama_chat = eski
    assert len(plan) == 2


def test_onar_bos_proje_json():
    import super_agent.onarim as on
    cevap = json.dumps({"aciklama": "api yazildi", "duzeltmeler": [
        {"dosya": "main.py", "islem": "yaz", "icerik": MAIN_PY},
        {"dosya": "requirements.txt", "islem": "yaz", "icerik": "fastapi\nuvicorn\n"}]})
    eski, _ = _sahte_llm(on, [cevap])
    try:
        with tempfile.TemporaryDirectory() as td:
            kok = Path(td) / "clock"
            kok.mkdir()
            with _workspace(kok):
                r = on.onar(FASTAPI_SPEC, kok, {"durum": "bos_proje", "hatalar": "Proje klasörü boş"}, "fastapi saat api")
            assert len(r["uygulanan"]) == 2, r
            assert "FastAPI()" in (kok / "main.py").read_text()
    finally:
        on.ollama_chat = eski


def test_onar_bos_proje_farkli_anahtarlar():
    """7B modeller 'dosyalar'/'yol'/'content' gibi farklı anahtarlar kullanabilir; 'degistir' dese bile boşta yazılır."""
    import super_agent.onarim as on
    cevap = json.dumps({"files": [{"path": "main.py", "content": MAIN_PY, "islem": "degistir"}]})
    eski, _ = _sahte_llm(on, [cevap])
    try:
        with tempfile.TemporaryDirectory() as td:
            kok = Path(td) / "c"
            kok.mkdir()
            with _workspace(kok):
                r = on.onar(FASTAPI_SPEC, kok, {"durum": "bos_proje"}, "fastapi saat api")
            assert r["uygulanan"] and (kok / "main.py").is_file(), r
    finally:
        on.ollama_chat = eski


def test_onar_bos_proje_json_yoksa_kod_blogu():
    import super_agent.onarim as on
    duz = "main.py\n```python\n" + MAIN_PY + "```\n"
    eski, cagri = _sahte_llm(on, ["Tamam, işte kod.", duz])  # 1. çağrı JSON yok, 2. çağrı kod bloğu
    try:
        with tempfile.TemporaryDirectory() as td:
            kok = Path(td) / "c"
            kok.mkdir()
            with _workspace(kok):
                r = on.onar(FASTAPI_SPEC, kok, {"durum": "bos_proje"}, "fastapi saat api")
            assert r["uygulanan"] and (kok / "main.py").is_file(), r
            assert cagri["n"] == 2
    finally:
        on.ollama_chat = eski


def test_onar_bos_proje_proje_disina_yazma_reddedilir():
    import super_agent.onarim as on
    cevap = json.dumps({"duzeltmeler": [{"dosya": "../kacak.py", "islem": "yaz", "icerik": "print(1)"}]})
    eski, _ = _sahte_llm(on, [cevap, cevap])
    try:
        with tempfile.TemporaryDirectory() as td:
            kok = Path(td) / "c"
            kok.mkdir()
            with _workspace(kok):
                r = on.onar(FASTAPI_SPEC, kok, {"durum": "bos_proje"}, "x")
            assert not r["uygulanan"] and not (Path(td) / "kacak.py").exists()
    finally:
        on.ollama_chat = eski


def test_onar_normal_hata_yolu_bozulmadi():
    """Boş olmayan projede eski yama akışı çalışmaya devam eder."""
    import super_agent.onarim as on
    cevap = json.dumps({"aciklama": "yazim", "duzeltmeler": [{"dosya": "main.py", "islem": "degistir", "eski": "prnt(1)", "yeni": "print(1)"}]})
    eski, _ = _sahte_llm(on, [cevap])
    try:
        with tempfile.TemporaryDirectory() as td:
            kok = Path(td)
            (kok / "main.py").write_text("prnt(1)\n")
            with _workspace(kok):
                r = on.onar({}, kok, {"durum": "kod_hatasi", "hatalar": "main.py:1: NameError"}, "x")
            assert r["uygulanan"] and (kok / "main.py").read_text() == "print(1)\n"
    finally:
        on.ollama_chat = eski


def test_onar_sistem_traceback_dosyasini_proje_disi_birakir():
    import super_agent.onarim as on

    with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as disari:
        kok = Path(td)
        (kok / "__init__.py").write_text("# project file\n", encoding="utf-8")
        main = kok / "main.py"
        main.write_text("raise SyntaxError()\n", encoding="utf-8")
        trace_dosyasi = Path(disari) / "__init__.py"
        trace_dosyasi.write_text("# external file\n", encoding="utf-8")

        assert on.hata_dosyalari(kok, f"{trace_dosyasi}:88: ImportError") == []
        assert on.hata_dosyalari(kok, "main.py:1: SyntaxError") == [(main.resolve(), 1)]


def test_verifier_bos_proje_hata_metni_dolu():
    from super_agent.verifier import coklu_dil_dogrula
    with tempfile.TemporaryDirectory() as td:
        r = coklu_dil_dogrula(Path(td), derin=False)
        assert r["durum"] == "bos_proje" and "boş" in r["hatalar"]


def test_uctan_uca_bos_proje_doldurulur_ve_gecer():
    """Kullanıcı log'u: plan yalnız klasör → doğrulama 'boş' → onarım main.py yazar → doğrulama geçer."""
    import super_agent.onarim as on
    from super_agent.verifier import dogrula
    cevap = json.dumps({"duzeltmeler": [{"dosya": "main.py", "islem": "yaz", "icerik": MAIN_PY}]})
    eski, _ = _sahte_llm(on, [cevap])
    try:
        with tempfile.TemporaryDirectory() as td:
            kok = Path(td) / "clock"
            kok.mkdir()
            d1 = dogrula(str(kok), derin=False)
            assert d1["durum"] == "bos_proje"
            with _workspace(kok):
                r = on.onar(FASTAPI_SPEC, kok, d1, "fastapi saat api")
            assert r["uygulanan"]
            d2 = dogrula(str(kok), derin=False)
            assert d2["durum"] in ("gecti", "ortam_eksik"), d2
    finally:
        on.ollama_chat = eski
