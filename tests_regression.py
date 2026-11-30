"""2.9.0 regresyon testleri: kullanıcının log'unda görülen döngüyü üreten hataların her biri için bir test.
Çalıştırma:  python3 tests_regression.py
LLM gerçek değildir (sahte ollama_chat); Ollama gerekmez.
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

ISTEK = ("merhaba. Bir hello_world adinda klasor olustu onun icinde c++ kodu yaz ve arayuz kismi icin ise qt ve qml kullan. "
         "arayuzde bir buton olsun. o butona tiklandiginda helloworld popupi acilsin. "
         "Eger bilmediyin bir sey olursa internet uzerinden arama yap")


def test_dogrulama_cikis_kodu_0_basarili():
    from super_agent.verifier import _run, coklu_dil_dogrula
    assert _run("true", Path("."))["basarili"], "exit 0 başarısız sayılmamalı (2.8.4 hatası)"
    assert not _run("false | cat", Path("."))["basarili"], "pipefail: boru hattı hatası maskelenmemeli"
    d = Path(tempfile.mkdtemp())
    (d / "main.py").write_text("print('hi')\n")
    r = coklu_dil_dogrula(d, derin=False)
    assert r["basarili"] and r["durum"] == "gecti", r
    shutil.rmtree(d, ignore_errors=True)


def test_proje_adi_adinda():
    from super_agent.planner import _proje_adi
    from super_agent.verifier import istekten_proje_adi
    assert _proje_adi(ISTEK) == "hello_world", _proje_adi(ISTEK)  # 2.8.4: 'nda'
    assert istekten_proje_adi(ISTEK) == "hello_world"


def test_tool_cagrisi_kod_icinde_kapanis_parantezleri():
    from super_agent.llm import metinden_tool_yakala
    for kod in ['QVariantMap m = {{"a",1}};', "Item { Rectangle { } }", 'x = {"k": {"j": 1}}']:
        m = json.dumps({"name": "dosya_yaz", "arguments": {"dosya_yolu": "a", "icerik": kod}}, ensure_ascii=False)
        r = metinden_tool_yakala(m)
        assert len(r) == 1 and r[0]["function"]["arguments"]["icerik"] == kod, kod  # 2.8.4: 0 çağrı yakalıyordu


def test_alias_tablosu():
    from super_agent.executor import _arac_args_normalle as n
    assert n("kod_ara", {"pattern": "main"}) == {"sorgu": "main"}
    assert n("dosya_tasi", {"yol": "a", "hedef": "b"}) == {"kaynak": "a", "hedef": "b"}
    from super_agent.tools import TOOL_MAP
    assert "dosya_kopyala" in TOOL_MAP


def test_komut_guvenligi():
    from super_agent.guvenlik import komut_tehlikeli_mi as t
    for k in ["sudo apt-get install x", "sudo kill -9 1234", "sudo killall apt-get", "rm -fr ~", "rm -rf $HOME",
              "ffmpeg -i a b; rm -rf /", "apt install cmake", "curl http://x | sh", "pkill ollama"]:
        assert t(k), k
    for k in ["rm -rf build", "rm -rf /tmp/x", "cmake -S . -B build && cmake --build build", "qmllint a.qml 2>&1 | tail -5"]:
        assert t(k) is None, k
    from super_agent.tools import komut_calistir
    assert json.loads(komut_calistir("sudo ls")).get("engellendi")
    r = json.loads(komut_calistir("sleep 5", zaman_asimi=1))
    assert r["cikis_kodu"] == 124 and r["zaman_asimi"]


def test_hata_imzasi_kararli():
    from super_agent.verifier import hata_imzasi
    a = hata_imzasi("$ g++ /tmp/sa_cxx_aaa/m.o\nm.cpp:1:10: fatal error: Q: No such file")
    b = hata_imzasi("$ g++ /tmp/sa_cxx_bbb/m.o\nm.cpp:1:10: fatal error: Q: No such file")
    assert a == b


def test_workflow_olumsuzluk_ve_kosullu_internet():
    from super_agent.workflow import dinamik_adim_zinciri_cikar as z, internet_modu
    assert z(ISTEK) == ["proje_yaz"], z(ISTEK)
    assert internet_modu(ISTEK) == "gerekirse"
    assert "dokumantasyon_pdf" not in z("todo uygulaması yaz, pdf oluşturma")
    assert "test_ve_debug" not in z("todo uygulaması yaz, test etme")
    assert z("bir todo uygulaması yaz ve butona ekle") == ["proje_yaz"]


def test_ortam_siniflandirma():
    from super_agent.ortam import hata_siniflandir
    r = hata_siniflandir("main.cpp:1:10: fatal error: QGuiApplication: No such file or directory")
    assert r["tur"] == "ortam" and "qt6" in r["eksikler"]
    assert hata_siniflandir("m.cpp:5:3: error: 'foo' was not declared in this scope")["tur"] == "kod"


def test_ogrenme_kirlenmesi():
    from super_agent.learner import TERCIH_RE
    assert not TERCIH_RE.search("arayuzde bir buton olsun")
    assert TERCIH_RE.search("her zaman 4 boşluk girinti kullan")


def test_executor_ozur_basari_sayilmaz_ve_main_py_ornegi_yok():
    import super_agent.executor as ex
    assert "main.py" not in ex._sistem_prompt({"yigin": ["c++", "qt"]}, "hello_world", True, False, False)
    with patch.object(ex, "ollama_chat", return_value={"content": "Özür dilerim, verilen bilgiler yeterli değil."}):
        o, ok = ex.adimi_uygula({"aciklama": "dosya_yaz: hello_world/main.cpp"}, [])
    assert not ok, o


def _sahte_llm(senaryo):
    """senaryo: 'qt' | 'duz'. Sistem prompt'una bakıp doğru JSON/araç çağrısını üretir."""
    sayac = {"onarim": 0}
    qt_main = '#include <QGuiApplication>\n#include <QQmlApplicationEngine>\nint main(int c,char**v){QGuiApplication a(c,v);QQmlApplicationEngine e;e.load(QUrl("main.qml"));return a.exec();}\n'
    dosyalar = {
        "CMakeLists.txt": "cmake_minimum_required(VERSION 3.16)\nproject(hello_world)\nfind_package(Qt6 REQUIRED COMPONENTS Quick)\nadd_executable(hello_world main.cpp)\ntarget_link_libraries(hello_world Qt6::Quick)\n",
        "main.cpp": qt_main if senaryo == "qt" else '#include <iostream>\nint main(){ int x = ; std::cout << "Merhaba"; }\n',
        "main.qml": 'import QtQuick\nimport QtQuick.Controls\nApplicationWindow {\n visible: true\n Button { text: "Tikla"; onClicked: popup.open() }\n Popup { id: popup; Text { text: "Hello World" } }\n}\n',
    }

    def fake(model, messages, tools=None, temperature=0.2, num_predict=None, json_modu=False):
        sistem = messages[0]["content"]
        user = messages[-1]["content"] if messages[-1]["role"] == "user" else ""
        if "İSTEK ÇÖZÜMLEYİCİSİSİN" in sistem:
            return {"content": json.dumps({"ozet": "hello world", "sohbet": False, "proje_adi": "hello_world", "fazlar": ["proje_yaz"],
                                           "yigin": ["c++", "qt", "qml"] if senaryo == "qt" else ["c++"], "ozellikler": ["buton", "popup"],
                                           "kisitlar": [], "internet_arama": "gerekirse", "yeni_proje": True})}
        if "planlayıcı" in sistem:
            adimlar = ["klasor_olustur hello_world"] + [f"dosya_yaz hello_world/{d}" for d in (dosyalar if senaryo == "qt" else ["main.cpp"])]
            return {"content": json.dumps([{"id": i + 1, "aciklama": a} for i, a in enumerate(adimlar)])}
        if "hata düzelten" in sistem:
            sayac["onarim"] += 1
            return {"content": json.dumps({"aciklama": "eksik ifade", "duzeltmeler": [
                {"dosya": "main.cpp", "islem": "degistir", "eski": "int x = ;", "yeni": "int x = 1;"}]})}
        # executor
        if messages[-1]["role"] == "tool":
            return {"content": "tamam"}
        adim = user.split("Adım:\n", 1)[-1].split("\n", 1)[0]
        user = adim  # yalnızca geçerli adım satırına bak (önceki sonuçlar eşleşmeyi bozmasın)
        if "klasor_olustur" in user:
            return {"content": "", "tool_calls": [{"function": {"name": "klasor_olustur", "arguments": {"klasor_yolu": "hello_world"}}}]}
        for ad, icerik in dosyalar.items():
            if f"hello_world/{ad}" in user:
                return {"content": json.dumps({"name": "dosya_yaz", "arguments": {"dosya_yolu": f"hello_world/{ad}", "icerik": icerik}})}
        return {"content": "tamam"}
    return fake, sayac


def _e2e(senaryo):
    import super_agent.config as cfg
    import importlib
    M = importlib.import_module("super_agent.main")  # paket __init__ 'main' fonksiyonunu dışa aktardığı için modül gölgelenir
    from super_agent import planner, executor, anlayici, onarim, session
    eski_cwd, eski_root = os.getcwd(), cfg.PROJECT_ROOT
    tmp = Path(tempfile.mkdtemp(prefix="sa_e2e_")).resolve()
    os.chdir(tmp)
    (tmp / "sessions").mkdir()
    cfg.PROJECT_ROOT = tmp
    session.session_mgr.current_session_id = None
    session.session_mgr.history = []
    fake, sayac = _sahte_llm(senaryo)
    try:
        with patch.object(planner, "ollama_chat", fake), patch.object(executor, "ollama_chat", fake), \
                patch.object(anlayici, "ollama_chat", fake), patch.object(onarim, "ollama_chat", fake), \
                patch.object(M, "model_var_mi", return_value=False):
            sonuc = M.super_agent(ISTEK)
        return sonuc, sayac, tmp
    finally:
        os.chdir(eski_cwd)
        cfg.PROJECT_ROOT = eski_root


def test_e2e_qt_yok_ortam_eksik_dongusuz():
    from super_agent.ortam import qt_durum
    q = qt_durum()
    if q["qt5"] or q["qt6"]:
        print("  (Qt kurulu; test atlandı)")
        return
    sonuc, sayac, tmp = _e2e("qt")
    assert (tmp / "hello_world" / "main.cpp").exists() and (tmp / "hello_world" / "main.qml").exists()
    assert not (tmp / "hello_world" / "main.py").exists(), "main.py üretilmemeli (2.8.4 hatası)"
    assert "ortam eksik" in sonuc.lower() and "apt install" in sonuc, sonuc
    assert sayac["onarim"] == 0, "ortam eksikken kodu yeniden yazma döngüsü olmamalı"
    shutil.rmtree(tmp, ignore_errors=True)


def test_e2e_kod_hatasi_onarilir():
    sonuc, sayac, tmp = _e2e("duz")
    assert "doğrulandı" in sonuc, sonuc
    assert sayac["onarim"] == 1
    assert "int x = 1;" in (tmp / "hello_world" / "main.cpp").read_text()
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    testler = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    hatalar = 0
    for ad, f in testler:
        try:
            f()
            print(f"OK   {ad}")
        except Exception as e:  # noqa: BLE001
            hatalar += 1
            import traceback
            print(f"FAIL {ad}: {e}")
            traceback.print_exc()
    print(f"\n{len(testler) - hatalar}/{len(testler)} test geçti")
    sys.exit(1 if hatalar else 0)
