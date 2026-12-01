"""Smoke tests for workflow, tools, memory summaries."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

def test_workflow_order():
    from super_agent.workflow import dinamik_adim_zinciri_cikar
    z = dinamik_adim_zinciri_cikar("sadece market otomasyonu nedir araştır")
    assert z == ["arastirma"], z
    z2 = dinamik_adim_zinciri_cikar("hataları bul ve düzelt sonra PDF kullanım kılavuzu oluştur")
    assert "dokumantasyon_pdf" in z2
    assert z2.index([x for x in z2 if x in ("test_ve_debug", "duzenle")][0]) < z2.index("dokumantasyon_pdf")
    z3 = dinamik_adim_zinciri_cikar("önce araştır sonra uygulama yaz")
    assert z3[0] == "arastirma" and "proje_yaz" in z3

def test_tools_registered():
    from super_agent.tools import TOOL_MAP
    for n in (
        "metin_degistir", "kod_ara", "dosya_tasi", "dosya_sil",
        "proje_tani_ve_test_et", "hata_ayikla_cikti", "ortam_ve_arac_kontrol", "git_durum_ve_diff",
        "debugger_calistir", "adb_cihazlar_ve_bilgi", "adb_logcat_ve_crash",
        "adb_ekran_goruntusu", "adb_ui_etkilesim", "adb_apk_yukle_ve_test",
        "resim_analiz_et", "ekran_goruntusu_al", "arayuz_ve_yapi_benzeri_kur",
        "ses_kaydet_ve_isle",
    ):
        assert n in TOOL_MAP, n

def test_hata_parse():
    from super_agent.araclar.gelismis import hata_ayikla_cikti
    r = json.loads(hata_ayikla_cikti("src/main.rs:12: error: nope"))
    assert r["adet"] >= 1

def test_memory_multilang():
    from super_agent.memory import ozet_cikar
    from pathlib import Path
    rs = ozet_cikar(Path("x.rs"), "struct Foo {}\nfn bar() {}\nimpl Foo { fn baz() {} }")
    assert "struct" in rs or "fn" in rs
    qml = ozet_cikar(Path("a.qml"), "ApplicationWindow {\n id: root\n Button {}\n}")
    assert "type" in qml or "id" in qml

def test_vision_model_fn():
    from super_agent.araclar.debug_adb_vision import _vision_model_sec
    m = _vision_model_sec()
    assert isinstance(m, str) and len(m) > 0

def test_git_basarili_flag():
    import inspect
    from super_agent.araclar import gelismis
    src = inspect.getsource(gelismis.git_durum_ve_diff)
    assert "c1 == 0 or c1 == 0" not in src


def test_klasor_olustur_dogrulama():
    """klasor_olustur gerçek disk doğrulaması + literal isim reddi + çoklu yol."""
    import json
    import tempfile
    import shutil
    from super_agent.tools import klasor_olustur

    # Literal isim reddi
    r = json.loads(klasor_olustur("klasor"))
    assert "hata" in r or r.get("basarili") is False, r

    # Gerçek oluşturma + doğrulama (tek yol)
    tmp = Path(tempfile.mkdtemp(prefix="sa_test_"))
    try:
        hedef = tmp / "proje_xyz" / "src"
        r = json.loads(klasor_olustur(str(hedef)))
        assert r.get("basarili") is True, r
        assert r.get("dogrulandi") is True, r
        k = r.get("klasor")
        if isinstance(k, list):
            k = k[0]
        assert Path(k).is_dir(), f"Diskte yok: {k}"
        # Çoklu yol
        r2 = json.loads(klasor_olustur(f"{tmp}/a, {tmp}/b/c"))
        assert r2.get("basarili") is True, r2
        assert (tmp / "a").is_dir()
        assert (tmp / "b" / "c").is_dir()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_dosya_yaz_dogrulama():
    import json
    import tempfile
    import shutil
    from super_agent.tools import dosya_yaz

    tmp = Path(tempfile.mkdtemp(prefix="sa_test_"))
    try:
        dosya = tmp / "alt" / "test.txt"
        r = json.loads(dosya_yaz(str(dosya), "merhaba dünya\n"))
        assert r.get("basarili") is True, r
        assert r.get("dogrulandi") is True
        assert Path(r["dosya"]).is_file()
        assert Path(r["dosya"]).read_text(encoding="utf-8") == "merhaba dünya\n"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_proje_adi_ve_sablon_izolasyonu():
    """Varsayılan proje adı market_oto olmamalı; C++/Qt isteğinde Rust/Cargo/sepet şablonu yok."""
    from unittest.mock import patch
    from super_agent.planner import _proje_adi, plan_olustur

    assert _proje_adi("basit bir şey yaz") not in ("proje_yaz", "duzenle", "")
    assert len(_proje_adi("basit bir şey yaz")) >= 2
    assert _proje_adi("proje hello oluştur") == "hello"
    assert "market_oto" not in _proje_adi("C++ Qt arayüz buton")

    # LLM yokken yedek planı kullanır; C++/Qt isteğinde market/Cargo/sepet olmamalı
    with patch("super_agent.planner.ollama_chat", side_effect=RuntimeError("LLM disabled for fallback test")):
        plan = plan_olustur("C++ ve Qt/QML ile arayüz, butona basınca hello world", faz="proje")
    metin = " ".join(a.get("aciklama", "") for a in plan).lower()
    assert "market" not in metin and "sepet" not in metin and "stok" not in metin
    assert "productlist" not in metin and "cart.qml" not in metin
    assert "cargo.toml" not in metin and "main.rs" not in metin
    assert "cmake" in metin or "main.cpp" in metin or "qml" in metin


def test_version_sabit():
    from super_agent.config import VERSION, PROJECT_ROOT
    assert VERSION and isinstance(VERSION, str) and len(VERSION) >= 3
    assert PROJECT_ROOT.is_dir()




def test_executor_loop_runs_tools():
    """Sahte ollama: 1. tool_call klasor_olustur, 2. tool_call'suz bitti -> True + diskte klasor."""
    import json, tempfile, shutil
    from pathlib import Path
    from unittest.mock import patch
    import super_agent.executor as ex
    import super_agent.tools as tools_mod

    calls = {"n": 0}
    tmp = Path(tempfile.mkdtemp(prefix="sa_ex_"))
    hedef = str(tmp / "hello_app")

    def fake_ollama(model, messages, tools=None, temperature=0.1, num_predict=None):
        calls["n"] += 1
        if calls["n"] == 1:
            return {
                "role": "assistant",
                "content": "",
                "tool_calls": [{
                    "function": {
                        "name": "klasor_olustur",
                        "arguments": {"klasor_yolu": hedef},
                    }
                }],
            }
        return {"role": "assistant", "content": "Klasor olusturuldu, adim bitti.", "tool_calls": []}

    try:
        with patch.object(ex, "ollama_chat", side_effect=fake_ollama):
            ozet, ok = ex.adimi_uygula(
                {"aciklama": f"klasor_olustur: {hedef}"},
                [],
            )
        assert ok is True, ozet
        assert calls["n"] == 2, f"LLM {calls['n']} kez cagrildi, 2 olmali"
        assert Path(hedef).is_dir(), f"Klasor diskte yok: {hedef}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_executor_ast_tool_calls_in_loop():
    """for tur govdesi tool_calls islemeyi icermeli (girinti hatasi yok)."""
    import ast
    from pathlib import Path
    src = Path("super_agent/executor.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    found_loop = False
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "adimi_uygula":
            for child in node.body:
                if isinstance(child, ast.For):
                    # for body should contain tool_calls handling
                    body_src = ast.get_source_segment(src, child) or ""
                    assert "tool_calls" in body_src, "tool_calls for govdesinde degil"
                    assert "ollama_chat" in body_src
                    found_loop = True
    assert found_loop, "for tur dongusu bulunamadi"


def test_proje_adi_ceşitli_promptlar():
    from super_agent.planner import _proje_adi
    cases = [
        ("bir proje oluştur", "proje"),
        ("todo_app adlı bir proje oluştur", "todo_app"),
        ("proje hello oluştur", "hello"),
        ("hesap makinesi uygulaması yaz", "hesap_makinesi"),
        ("C++ ve Qt ile arayüz buton", "proje"),
    ]
    for inp, exp in cases:
        got = _proje_adi(inp)
        assert got not in ("proje_yaz", "duzenle", "arastirma", ""), f"{inp} -> {got}"
        assert len(got) >= 2
        assert got not in ("olu", "si", "takip", "makinesi", "olustur")


def test_no_market_template_in_source():
    from pathlib import Path
    bad = []
    for p in Path("super_agent").rglob("*.py"):
        text = p.read_text(encoding="utf-8", errors="replace")
        for token in ("market_oto", "ProductList", "Cart.qml"):
            if token in text and "sablon" not in text.lower() and "ASLA" not in text and "silindi" not in text:
                # allow comments about removal
                for i, line in enumerate(text.splitlines(), 1):
                    if token in line and not line.strip().startswith("#") and "sablon" not in line.lower() and "yok" not in line.lower() and "silindi" not in line.lower() and "priming" not in line.lower():
                        bad.append(f"{p}:{i}:{line.strip()[:80]}")
    # filter known safe lines
    bad = [b for b in bad if "market_oto vb" not in b and "market/sepet" not in b]
    assert not bad, "Template leakage:\n" + "\n".join(bad[:10])


def test_klasor_bosluklu_yol():
    import json, tempfile, shutil
    from pathlib import Path
    from super_agent.tools import klasor_olustur
    tmp = Path(tempfile.mkdtemp())
    try:
        hedef = tmp / "Yeni Proje" / "src"
        r = json.loads(klasor_olustur(str(hedef)))
        assert r.get("basarili") is True, r
        assert hedef.is_dir(), hedef
        # coklu virgul
        r2 = json.loads(klasor_olustur(f"{tmp / 'a'},{tmp / 'b' / 'c'}"))
        assert r2.get("basarili") is True
        assert (tmp / "a").is_dir() and (tmp / "b" / "c").is_dir()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_args_normalle():
    from super_agent.executor import _arac_args_normalle
    a = _arac_args_normalle("klasor_olustur", {"yol": "x", "recursive": True})
    assert "klasor_yolu" in a
    assert a["klasor_yolu"] == "x"
    # recursive should be stripped (not in signature)
    assert "recursive" not in a



def test_args_normalle_per_tool():
    """Regresyon: klasor/path takma adi dogru araca gitmeli, yanlis araca degil."""
    from super_agent.executor import _arac_args_normalle
    # klasor_olustur
    a = _arac_args_normalle("klasor_olustur", {"yol": "x"})
    assert a.get("klasor_yolu") == "x", a
    # mevcut_dosyalari_listele — klasor korunmali, klasor_yolu olmamali
    b = _arac_args_normalle("mevcut_dosyalari_listele", {"klasor": "proje"})
    assert b.get("klasor") == "proje", b
    assert "klasor_yolu" not in b
    # dosya_ara
    c = _arac_args_normalle("dosya_ara", {"klasor": "proje", "desen": "*.py"})
    assert c.get("klasor") == "proje", c
    # dosya_oku path -> dosya_yolu
    d = _arac_args_normalle("dosya_oku", {"path": "a.py"})
    assert d.get("dosya_yolu") == "a.py", d
    assert "klasor_yolu" not in d
    # dosya_yaz
    e = _arac_args_normalle("dosya_yaz", {"yol": "a.py", "content": "hi"})
    assert e.get("dosya_yolu") == "a.py", e
    assert e.get("icerik") == "hi", e


def test_arac_basarili():
    from super_agent.executor import _arac_basarili
    assert _arac_basarili('{"basarili": true, "klasor": "/x"}') is True
    assert _arac_basarili('{"hata": "yok"}') is False
    assert _arac_basarili('{"cikis_kodu": 1, "stderr": "err"}') is False
    assert _arac_basarili('{"cikis_kodu": 0}') is True
    assert _arac_basarili('{"basarili": false}') is False


def test_schema_bool_types():
    """future annotations metin olsa bile sema boolean/integer uretmeli."""
    from super_agent.tools import TOOL_MAP, TOOLS
    # metin_degistir may be in ARACLAR
    from super_agent import registry
    schemas = {s["function"]["name"]: s["function"] for s in TOOLS if "function" in s}
    # also registry
    for ad, meta in registry.ARACLAR.items():
        schemas[ad] = meta["schema"]["function"]
    # check a few known bool params if present
    for name in ("metin_degistir", "kod_ara", "proje_tani_ve_test_et"):
        if name not in schemas:
            continue
        props = schemas[name]["parameters"].get("properties") or {}
        for key, expected in (("tumunu", "boolean"), ("regex", "boolean"), ("derin", "boolean")):
            if key in props:
                assert props[key]["type"] == expected, f"{name}.{key} = {props[key]}"


def test_no_cikti_single_index():
    """Kaynakta cikti[-N] (slice olmayan) kalmamali."""
    import re
    from pathlib import Path
    bad = []
    for p in Path("super_agent").rglob("*.py"):
        text = p.read_text(encoding="utf-8", errors="replace")
        for i, line in enumerate(text.splitlines(), 1):
            if re.search(r'cikti\s*\[\s*-\d+\s*\](?!\s*:)', line):
                bad.append(f"{p}:{i}:{line.strip()}")
    assert not bad, bad


def test_pixel_art_slug_and_phase_ban():
    from super_agent.planner import _proje_adi
    from super_agent.anlayici import guvenli_proje_adi
    assert _proje_adi("python ile 64x64 pixel art karakter olustur") == "pixel_art_64"
    assert guvenli_proje_adi("proje_yaz") != "proje_yaz"
    assert guvenli_proje_adi("duzenle") != "duzenle"


def test_ikili_ve_literal_ve_py_compile():
    import json, tempfile, os
    from pathlib import Path
    from super_agent.tools import dosya_yaz, klasor_olustur
    import super_agent.config as cfg
    td = tempfile.mkdtemp()
    old = os.getcwd()
    try:
        os.chdir(td)
        cfg.PROJECT_ROOT = Path(td).resolve()
        r = json.loads(dosya_yaz("x.png", "hello"))
        assert r.get("ikili_koruma") or "ikili" in str(r.get("hata", "")).lower()
        r2 = json.loads(klasor_olustur("dosya_yaz"))
        assert r2.get("basarili") is False
        r3 = json.loads(dosya_yaz("t.py", "print(1)\n"))
        assert r3.get("py_compile") == "ok"
    finally:
        os.chdir(old)


def test_pixel_art_yigin_python():
    from super_agent.anlayici import yigin_tespit, sezgisel_spec, _dogrula
    s = "merhaba 256x256 boyutunda bir kedi pixelart olustur"
    assert yigin_tespit(s) == ["python"]
    taban = sezgisel_spec(s)
    assert taban["yigin"] == ["python"]
    spec = _dogrula({"yigin": ["c++", "qt"], "fazlar": ["proje_yaz"]}, taban, s)
    assert spec["yigin"] == ["python"], spec


if __name__ == "__main__":
    test_workflow_order()
    test_tools_registered()
    test_hata_parse()
    test_memory_multilang()
    test_vision_model_fn()
    test_git_basarili_flag()
    test_klasor_olustur_dogrulama()
    test_dosya_yaz_dogrulama()
    test_proje_adi_ve_sablon_izolasyonu()
    test_version_sabit()
    test_executor_loop_runs_tools()
    test_executor_ast_tool_calls_in_loop()
    test_proje_adi_ceşitli_promptlar()
    test_no_market_template_in_source()
    test_klasor_bosluklu_yol()
    test_args_normalle()
    test_args_normalle_per_tool()
    test_arac_basarili()
    test_schema_bool_types()
    test_no_cikti_single_index()
    test_pixel_art_slug_and_phase_ban()
    test_ikili_ve_literal_ve_py_compile()
    test_pixel_art_yigin_python()
    print("ALL SMOKE TESTS PASSED")
