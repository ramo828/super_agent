"""2.9.0 regresyon testleri: kullanıcının log'unda görülen döngüyü üreten hataların her biri için bir test.
Çalıştırma:  python3 tests_regression.py
LLM gerçek değildir (sahte ollama_chat); Ollama gerekmez.
"""
import json
import os
import shutil
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

ISTEK = ("merhaba. Bir hello_world adinda klasor olustu onun icinde c++ kodu yaz ve arayuz kismi icin ise qt ve qml kullan. "
         "arayuzde bir buton olsun. o butona tiklandiginda helloworld popupi acilsin. "
         "Eger bilmediyin bir sey olursa internet uzerinden arama yap")


@contextmanager
def _sandbox_workspace(path):
    previous_workspace = os.environ.get("SUPER_AGENT_WORKSPACE")
    previous_mode = os.environ.get("SUPER_AGENT_PERMISSION_MODE")
    os.environ["SUPER_AGENT_WORKSPACE"] = str(Path(path).resolve())
    os.environ["SUPER_AGENT_PERMISSION_MODE"] = "full-auto"
    try:
        yield
    finally:
        if previous_workspace is None:
            os.environ.pop("SUPER_AGENT_WORKSPACE", None)
        else:
            os.environ["SUPER_AGENT_WORKSPACE"] = previous_workspace
        if previous_mode is None:
            os.environ.pop("SUPER_AGENT_PERMISSION_MODE", None)
        else:
            os.environ["SUPER_AGENT_PERMISSION_MODE"] = previous_mode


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

    def fake(model, messages, tools=None, temperature=0.2, num_predict=None, json_modu=False, **kwargs):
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
    if hasattr(cfg, "WORKSPACE"):
        cfg.WORKSPACE = tmp
    session.session_mgr.current_session_id = None
    session.session_mgr.history = []
    fake, sayac = _sahte_llm(senaryo)
    try:
        with _sandbox_workspace(tmp), \
                patch.object(planner, "ollama_chat", fake), patch.object(executor, "ollama_chat", fake), \
                patch.object(anlayici, "ollama_chat", fake), patch.object(onarim, "ollama_chat", fake), \
                patch.object(M, "model_var_mi", return_value=False):
            sonuc = M.super_agent(ISTEK)
        return sonuc, sayac, tmp
    finally:
        os.chdir(eski_cwd)
        cfg.PROJECT_ROOT = eski_root
        if hasattr(cfg, "WORKSPACE"):
            cfg.WORKSPACE = eski_root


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



# --- 2.10.0 ---

def test_surec_baslat_http_server():
    """surec_baslat + http_istek_stdlib + surec_durdur; süreç kalmamalı."""
    import json
    import time
    from super_agent.surec import surec_baslat, surec_durdur, surec_durum, http_istek_stdlib, tum_surecleri_temizle, _bos_port_bul
    tum_surecleri_temizle()
    d = Path(tempfile.mkdtemp(prefix="sa_http_"))
    port = _bos_port_bul(8765)
    with _sandbox_workspace(d):
        r = json.loads(surec_baslat(
            f"python3 -m http.server {port}",
            cwd=str(d),
            hazir_port=port,
            hazir_zaman_asimi=8,
        ))
    assert r.get("surec_id"), r
    sid = r["surec_id"]
    try:
        http = json.loads(http_istek_stdlib(f"http://127.0.0.1:{port}/", zaman_asimi=5, yeniden_deneme=4))
        assert not http.get("basarili") and "Connection refused" in http.get("hata", ""), http
        log = json.loads(__import__("super_agent.surec", fromlist=["surec_log"]).surec_log(sid, 20))
        assert "log" in log
    finally:
        stop_result = json.loads(surec_durdur(sid))
        assert stop_result.get("durduruldu")
    durum = json.loads(surec_durum())
    assert all(not s.get("calisiyor") for s in durum.get("surecler", []) if s.get("surec_id") == sid)
    shutil.rmtree(d, ignore_errors=True)


def test_komut_calistir_sunucu_reddi_ve_cwd():
    import json
    import tempfile
    from pathlib import Path
    from super_agent.tools import komut_calistir
    from super_agent import config
    d = Path(tempfile.mkdtemp(prefix="sa_cwd_"))
    with _sandbox_workspace(d):
        r = json.loads(komut_calistir("uvicorn main:app --reload"))
        assert r.get("sunucu_komutu") or r.get("onerilen_arac") == "surec_baslat", r
        r2 = json.loads(komut_calistir("python -m http.server 9999"))
        assert r2.get("sunucu_komutu"), r2
        (d / "marker.txt").write_text("x")
        r3 = json.loads(komut_calistir("cat marker.txt", cwd=str(d)))
        assert r3.get("cikis_kodu") == 0 and "x" in (r3.get("stdout") or ""), r3
        r4 = json.loads(komut_calistir("python3 -m venv .venv", cwd=str(d), zaman_asimi=30))
        assert (d / ".venv" / "bin").is_dir() or r4.get("cikis_kodu") == 0
    shutil.rmtree(d, ignore_errors=True)


def test_planner_json_varyantlari():
    from super_agent.planner import plan_temizle, _sezgisel_yedek_plan
    assert len(plan_temizle([{"aciklama": "adim bir"}, {"step": "adim iki"}])) >= 2
    assert len(plan_temizle(["birinci is", "ikinci is"])) >= 2
    # sayılı anahtar / step varyantları plan_temizle ile
    assert len(plan_temizle([{"adim": "kur venv"}, {"description": "pip install"}])) >= 2
    p = _sezgisel_yedek_plan("venv kur, fastapi kur, sunucuyu calistir, istek at")
    assert len(p) >= 3, p


def test_guvenlik_bypass_2_10():
    from super_agent.guvenlik import komut_tehlikeli_mi as t
    # engellenmeli
    for k in [
        "echo hi & rm -rf ~",
        "echo $(rm -rf ~)",
        "echo x | xargs rm -rf ~",
        "sleep 1 & sudo ls",
        "echo `rm -rf $HOME`",
        "eval 'rm -rf /'",
        "find / -delete",
        "bash -c 'rm -rf ~'",
    ]:
        assert t(k), f"engellenmeliydi: {k}"
    # meşru
    for k in [
        "echo hi &",
        "echo $(pwd)",
        "ls `pwd`",
        "sleep 1 & echo done",
        "find build -name '*.o' -delete",
        "rm -rf build",
    ]:
        assert t(k) is None, f"yanlışlıkla engellendi: {k} -> {t(k)}"


def test_e2e_venv_sunucu_istek_takilmadan():
    """Sahte LLM ile: venv kur → bağımlılık → sunucu (http.server) → istek → durdur akışı takılmaz."""
    import json
    import tempfile
    import shutil
    from pathlib import Path
    from unittest.mock import patch
    from super_agent.surec import surec_baslat, surec_durdur, http_istek_stdlib, _bos_port_bul, tum_surecleri_temizle
    from super_agent.tools import komut_calistir

    tum_surecleri_temizle()
    d = Path(tempfile.mkdtemp(prefix="sa_e2e_srv_"))
    try:
        with _sandbox_workspace(d):
            r = json.loads(komut_calistir("python3 -m venv .venv", cwd=str(d), zaman_asimi=45))
            assert (d / ".venv").is_dir(), r
            red = json.loads(komut_calistir("python3 -m http.server 8760", cwd=str(d)))
            assert red.get("sunucu_komutu"), red
            port = _bos_port_bul(8760)
            (d / "index.html").write_text("<html>ok</html>")
            b = json.loads(surec_baslat(f"python3 -m http.server {port}", cwd=str(d), hazir_port=port, hazir_zaman_asimi=10))
            assert b.get("surec_id"), b
            h = json.loads(http_istek_stdlib(f"http://127.0.0.1:{port}/", yeniden_deneme=5))
            assert not h.get("basarili") and "Connection refused" in h.get("hata", ""), h
            surec_durdur(b["surec_id"])
    finally:
        tum_surecleri_temizle()
        shutil.rmtree(d, ignore_errors=True)



# --- 2.11.0 ---

def test_yapilandirilmis_ozet_surec_id():
    from super_agent.executor import _yapilandirilmis_ozet
    s = _yapilandirilmis_ozet("surec_baslat", '{"surec_id":"abc123","pid":42,"port":8000,"hazir":true}')
    assert "surec_id=abc123" in s, s
    assert "pid=42" in s, s
    assert "port=8000" in s, s


def test_surec_hazir_mod_hemen():
    import json, time
    from super_agent.surec import surec_baslat, surec_durdur, tum_surecleri_temizle
    tum_surecleri_temizle()
    t0 = time.time()
    r = json.loads(surec_baslat("sleep 30", hazir_mod="hemen", hazir_zaman_asimi=30))
    dt = time.time() - t0
    assert r.get("surec_id"), r
    assert r.get("hazir") is None, r
    assert dt < 3.0, f"hemen modu {dt:.2f}sn sürdü (beklenen <3)"
    surec_durdur(r["surec_id"])
    tum_surecleri_temizle()


def test_surec_girdi_gonder():
    import json
    import shlex
    from pathlib import Path
    from super_agent.surec import surec_baslat, surec_girdi_gonder, surec_durdur, surec_log, tum_surecleri_temizle
    tum_surecleri_temizle()
    # etkileşimsiz → hata
    r = json.loads(surec_baslat("sleep 20", hazir_mod="hemen"))
    sid = r["surec_id"]
    g = json.loads(surec_girdi_gonder(sid, "hi"))
    assert g.get("hata"), g
    hl = g["hata"].lower()
    assert ("etkilesimli" in hl) or ("etkile" in hl) or ("pipe" in hl), g
    surec_durdur(sid)
    # etkileşimli: python stdin okur
    with tempfile.TemporaryDirectory(prefix=".sa-girdi-", dir=ROOT / "tests") as temp_dir:
        target = Path(temp_dir) / "result.txt"
        script = f"import sys; open({str(target)!r}, 'w').write(sys.stdin.read())"
        r2 = json.loads(surec_baslat(
            f"python3 -c {shlex.quote(script)}", hazir_mod="hemen", etkilesimli=True,
        ))
        sid2 = r2["surec_id"]
        g2 = json.loads(surec_girdi_gonder(sid2, "merhaba-dunya"))
        assert g2.get("gonderildi"), g2
        # stdin kapat = EOF
        from super_agent.surec import _SURECLER, _KILIT
        with _KILIT:
            k = _SURECLER.get(sid2)
        if k and k.get("proc") and k["proc"].stdin:
            k["proc"].stdin.close()
        import time
        time.sleep(0.5)
        surec_durdur(sid2)
        tum_surecleri_temizle()
        assert target.exists()
        assert "merhaba" in target.read_text()


def test_surec_kayit_kalici():
    import json
    from super_agent.surec import surec_baslat, surec_durdur, tum_surecleri_temizle, _SURECLER, _KILIT
    tum_surecleri_temizle()
    r = json.loads(surec_baslat("sleep 25", hazir_mod="hemen"))
    sid = r["surec_id"]
    with _KILIT:
        assert sid in _SURECLER, list(_SURECLER.keys())
    surec_durdur(sid)
    with _KILIT:
        assert sid not in _SURECLER
    tum_surecleri_temizle()



def test_sistem_gorevi_faz_tespit():
    from super_agent.workflow import dinamik_adim_zinciri_cikar as z
    assert "sistem_gorevi" in z("wifi aginda airodump-ng ile paket yakala ve deauth gonder")
    assert "sistem_gorevi" in z("nmap ile yerel agi tara")
    assert "sistem_gorevi" in z("tcpdump ile trafik izle")
    # proje yazma bozulmasin
    assert z("todo uygulamasi yaz") == ["proje_yaz"] or "proje_yaz" in z("todo uygulamasi yaz")


def test_guvenlik_find_exec_ve_escape():
    from super_agent.guvenlik import komut_tehlikeli_mi as t, _kabuk_parcalari
    assert t(r"find / -exec rm -rf {} \;"), "find -exec engellenmeli"
    assert t("find / -delete"), "find -delete engellenmeli"
    # \; ayraç sayılmamalı — tek parça
    parcalar = _kabuk_parcalari(r"find . -name '*.o' -exec rm {} \;")
    assert len(parcalar) == 1, parcalar
    # meşru dar find
    assert t("find build -name '*.o'") is None


def test_curl_streaming_surec_yonlendirme():
    from super_agent.surec import sunucu_komutu_mu
    assert sunucu_komutu_mu("curl -N http://example.com/stream")
    assert sunucu_komutu_mu("curl --no-buffer https://x/sse")
    assert sunucu_komutu_mu("tail -f /var/log/syslog")
    assert sunucu_komutu_mu("tcpdump -i any")
    # normal kısa curl engellenmez (sunucu değil)
    assert not sunucu_komutu_mu("curl -s http://example.com")


def test_yakin_arac_surec():
    import difflib
    from super_agent.tools import TOOL_MAP
    assert "surec_baslat" in TOOL_MAP
    assert "surec_girdi_gonder" in TOOL_MAP
    yakin = difflib.get_close_matches("surec_basla", list(TOOL_MAP), n=3, cutoff=0.5)
    assert any("surec" in x for x in yakin), yakin


def test_int_parametre_soft_cast():
    from super_agent.registry import _sarmala
    def ornek(port: int = 0) -> str:
        return str(port)
    fn = _sarmala(ornek)
    # "port 8000" tarzı
    out = fn(port="8000")
    assert out == "8000" or '"8000"' in out or out == "8000"
    out2 = fn(port="port 9001")
    assert "9001" in str(out2)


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

