import contextlib
import importlib
import io
import json
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from super_agent import (
    anlayici, brief, config, executor, finetune, hardware, llm, main,
    model_secici, planner, reminders, research, skill_manager, workflow, yonlendirici,
)

main = importlib.import_module("super_agent.main")
vision_tools = importlib.import_module("super_agent.araclar.debug_adb_vision")
web_tools = importlib.import_module("super_agent.araclar.web")


def test_model_memory_budget_uses_available_ram_and_vram():
    fits = hardware.HardwareSnapshot(14, 7.0, "test GPU", 4.0, 3.75)
    too_tight = hardware.HardwareSnapshot(14, 6.8, "test GPU", 4.0, 3.75)
    roomy = hardware.HardwareSnapshot(16, 8.0, "test GPU", 4.0, 3.75)
    with patch("super_agent.hardware.model_size_gb", return_value=8.0):
        assert hardware.model_can_load("large-model", hardware=fits)[0]
        assert not hardware.model_can_load("large-model", hardware=too_tight)[0]
    with patch("super_agent.hardware.model_size_gb", return_value=8.3):
        assert not hardware.model_can_load("very-large-model", hardware=fits)[0]
        assert hardware.model_can_load("very-large-model", force_large=True, hardware=roomy)[0]


def test_escalation_defaults_to_detected_capacity():
    with patch.object(model_secici, "_ESKALASYON_ENV", None), \
            patch.object(model_secici, "_agir_model_yuklenebilir", side_effect=[False, True]):
        assert model_secici._eskalasyon_aktif()
    with patch.object(model_secici, "_ESKALASYON_ENV", "0"), \
            patch.object(model_secici, "_agir_model_yuklenebilir") as can_load:
        assert not model_secici._eskalasyon_aktif()
        can_load.assert_not_called()


def test_ollama_retries_stay_within_total_timeout_budget():
    import pytest

    timeouts = []

    def fail_request(*_args, **kwargs):
        timeouts.append(kwargs["timeout"])
        raise llm.requests.Timeout("fixture timeout")

    with patch.object(llm.requests, "post", fail_request), \
            patch.object(llm.time, "sleep", lambda _seconds: None), \
            patch.object(llm.config, "LLM_DENEME", 3), \
            patch.object(llm.config, "LLM_TIMEOUT", 360):
        with pytest.raises(llm.OllamaHata):
            llm.ollama_chat(
                "qwen2.5:7b",
                [{"role": "user", "content": "fixture"}],
                timeout_budget=0.01,
            )

        assert len(timeouts) == 1
        assert 0 < timeouts[0] <= 0.01

    timeouts.clear()
    with patch.object(llm.requests, "post", fail_request), \
            patch.object(llm.time, "sleep", lambda _seconds: None), \
            patch.object(llm.config, "LLM_TIMEOUT", 0.01):
        with pytest.raises(llm.OllamaHata):
            llm.ollama_chat(
                "qwen2.5:7b",
                [{"role": "user", "content": "fixture"}],
            )
    assert len(timeouts) == 1
    assert 0 < timeouts[0] <= 0.01


def test_ollama_stream_aggregates_output_and_reports_progress():
    chunks = [
        {"message": {"content": "Hello ", "thinking": "checking "}, "done": False},
        {"message": {"content": "world", "thinking": "answer", "tool_calls": [
            {"function": {"name": "matematik_hesapla", "arguments": {"ifade": "5 + 7"}}},
        ]}, "done": True, "done_reason": "stop"},
    ]

    class StreamResponse:
        status_code = 200

        def __init__(self):
            self.closed = False

        def iter_lines(self):
            return (json.dumps(chunk).encode() for chunk in chunks)

        def close(self):
            self.closed = True

    response = StreamResponse()
    progress = []
    with patch.object(llm.requests, "post", return_value=response) as post:
        result = llm.ollama_chat(
            "qwen2.5:7b", [{"role": "user", "content": "calculate 5 + 7"}],
            progress_callback=progress.append,
        )

    assert result["content"] == "Hello world"
    assert result["thinking"] == "checking answer"
    assert result["tool_calls"][0]["function"]["name"] == "matematik_hesapla"
    assert progress and all(elapsed >= 0 for elapsed in progress)
    assert post.call_args.kwargs["stream"] is True
    assert post.call_args.kwargs["json"]["stream"] is True
    assert response.closed


def test_ollama_stream_closes_response_when_cancelled():
    import pytest

    class InterruptedStreamResponse:
        status_code = 200

        def __init__(self):
            self.closed = False

        def iter_lines(self):
            raise KeyboardInterrupt
            yield b""

        def close(self):
            self.closed = True

    response = InterruptedStreamResponse()
    with patch.object(llm.requests, "post", return_value=response), \
            pytest.raises(KeyboardInterrupt):
        llm.ollama_chat("qwen2.5:7b", [{"role": "user", "content": "fixture"}])
    assert response.closed


def test_ollama_stream_deadline_closes_a_stalled_response():
    import threading
    import pytest

    class StalledStreamResponse:
        status_code = 200

        def __init__(self):
            self.closed = False
            self.closed_event = threading.Event()

        def iter_lines(self):
            self.closed_event.wait(1)
            if self.closed:
                raise llm.requests.ConnectionError("response closed at deadline")
            yield b'{"message":{"content":"late"},"done":true}'

        def close(self):
            self.closed = True
            self.closed_event.set()

    response = StalledStreamResponse()
    started = time.monotonic()
    with patch.object(llm.requests, "post", return_value=response), \
            pytest.raises(llm.OllamaHata, match="total request budget exceeded"):
        llm.ollama_chat(
            "qwen2.5:7b", [{"role": "user", "content": "fixture"}], timeout_budget=0.02,
        )

    assert response.closed
    assert time.monotonic() - started < 0.5


def test_ollama_stream_unexpected_http_chunk_closes_as_ollama_hata():
    import pytest

    class BrokenChunkResponse:
        status_code = 200

        def __init__(self):
            self.closed = False

        def iter_lines(self):
            raise AttributeError("'NoneType' object has no attribute 'read'")
            yield b""

        def close(self):
            self.closed = True

    response = BrokenChunkResponse()
    with patch.object(llm.requests, "post", return_value=response), \
            pytest.raises(llm.OllamaHata, match="streaming response ended unexpectedly"):
        llm.ollama_chat("gemma4-claude:latest", [{"role": "user", "content": "fixture"}])
    assert response.closed


def test_router_uses_measured_tool_score_and_avoids_heavy_default():
    catalog = [
        {"ad": "qwen2.5-coder:latest", "saglayici": "ollama", "ctx": 8192, "arac_destegi": True,
         "guclu_yonler": ["kod"], "vram_gb": 4.36, "olculen": {}},
        {"ad": "qwen2.5-coder-agent:latest", "saglayici": "ollama", "ctx": 8192, "arac_destegi": True,
         "guclu_yonler": ["kod"], "vram_gb": 4.7,
         "olculen": {"kod_skoru": 100, "arac_skoru": 100}},
        {"ad": "gemma4:12b-it-qat", "saglayici": "ollama", "ctx": 6144, "arac_destegi": True,
         "guclu_yonler": ["kod"], "vram_gb": 7.2,
         "olculen": {"kod_skoru": 100, "arac_skoru": 100}},
    ]
    with patch.object(yonlendirici.hardware, "snapshot", return_value=hardware.HardwareSnapshot(14, 9, "test", 4, 3.7)), \
            patch.object(yonlendirici.hardware, "model_can_load", return_value=(True, "fits")):
        selected = yonlendirici.yonlendir(
            "kodlayici", katalog=catalog,
            kurulu={"qwen2.5-coder:latest", "qwen2.5-coder-agent:latest", "gemma4:12b-it-qat"},
            vram_gb=4,
        )
    assert selected["model"] == "qwen2.5-coder-agent:latest"


def test_vision_router_skips_installed_models_that_exceed_memory_budget():
    fits = hardware.HardwareSnapshot(14, 8, "test GPU", 4, 3.5)

    def can_load(model, size, **kwargs):
        return (model == "llava:latest", "fits" if model == "llava:latest" else "too large")

    with patch.object(vision_tools.config, "VISION_MODEL", ""), \
            patch.dict("os.environ", {"SUPER_AGENT_VISION_MODEL": ""}), \
            patch.object(vision_tools, "kurulu_modeller", return_value={"gemma4:12b-it-qat", "llava:latest"}), \
            patch.object(vision_tools.hardware, "snapshot", return_value=fits), \
            patch.object(vision_tools.hardware, "model_size_gb", side_effect=lambda model: 7.2 if "gemma4" in model else 1.0), \
            patch.object(vision_tools.hardware, "model_can_load", side_effect=can_load):
        assert vision_tools._vision_model_sec() == "llava:latest"


def test_planner_adds_separate_test_file_when_plan_mentions_tests_only_in_request():
    request = "Python two_sum projesi oluştur, unittest testleri yaz ve çalıştır."
    raw_plan = [
        {"id": 1, "aciklama": "klasor_olustur: two_sum"},
        {"id": 2, "aciklama": "dosya_yaz: two_sum/main.py — Giriş noktası. İstek: unittest testleri yaz."},
    ]
    spec = {"proje_adi": "two_sum", "yigin": ["python"], "kisitlar": [], "ozellikler": [],
            "ozet": request, "internet_arama": "yok"}
    response = {"content": json.dumps(raw_plan)}
    with patch.object(planner, "ollama_chat", return_value=response):
        plan = planner.plan_olustur(request, faz="proje", spec=spec)
    assert any("test_main.py" in step["aciklama"] for step in plan)
    assert any("two_sum/main.py" in step["aciklama"] for step in plan)


def test_planner_removes_test_code_steps_targeting_the_application_file():
    request = "Python projesi oluştur: fizzbuzz.py yaz, unittest testleri ekle ve çalıştır."
    raw_plan = [
        {"id": 1, "aciklama": "dosya_yaz: fizzbuzz/fizzbuzz.py — Uygulama fonksiyonu"},
        {"id": 2, "aciklama": "fizzbuzz.py dosyasına test fonksiyonlarını ekle"},
        {"id": 3, "aciklama": "fizzbuzz.py dosyasına unittest modülünü aktar"},
        {"id": 4, "aciklama": "komut_calistir ile unittest testlerini çalıştır"},
    ]
    spec = {"proje_adi": "fizzbuzz", "yigin": ["python"], "kisitlar": [], "ozellikler": [],
            "ozet": request, "internet_arama": "yok"}
    with patch.object(planner, "ollama_chat", return_value={"content": json.dumps(raw_plan)}):
        plan = planner.plan_olustur(request, faz="proje", spec=spec)
    descriptions = [step["aciklama"] for step in plan]
    assert any("fizzbuzz.py" in step and "Uygulama" in step for step in descriptions)
    assert any("unittest testlerini çalıştır" in step for step in descriptions)
    assert any("test_main.py" in step for step in descriptions)
    assert not any("test fonksiyonlarını" in step or "unittest modülünü" in step for step in descriptions)


def test_planner_adds_separate_test_file_to_fallback_plan():
    request = "Python fizzbuzz projesi oluştur, unittest testleri ekle ve çalıştır."
    spec = {"proje_adi": "fizzbuzz", "yigin": ["python"], "kisitlar": [], "ozellikler": [],
            "ozet": request, "internet_arama": "yok"}
    with patch.object(planner, "ollama_chat", return_value={"content": ""}):
        plan = planner.plan_olustur(request, faz="proje", spec=spec)
    assert any("test_main.py" in step["aciklama"] for step in plan)


def test_analyzer_preserves_existing_project_and_reminder_intent():
    edit_request = "Mevcut string_tools projesinde iki bug düzelt."
    reminder_request = "Create a local one-time reminder for tomorrow."
    wrong_project = {"content": json.dumps({
        "proje_adi": "string_tools", "fazlar": ["proje_yaz"], "yigin": ["python"],
        "ozellikler": [], "kisitlar": [], "internet_arama": "yok", "yeni_proje": True,
    })}
    wrong_reminder = {"content": json.dumps({
        "proje_adi": "one_time_reminder", "fazlar": ["proje_yaz"], "yigin": ["python"],
        "ozellikler": [], "kisitlar": [], "internet_arama": "yok", "yeni_proje": True,
    })}
    research_request = (
        "Web üzerinden yalnızca resmi Python kaynağını kullanarak Python 3.14.0 final sürümünün "
        "kesin çıkış tarihini bul. Tek cümleyle ISO tarih ve doğrudan resmi kaynak URL’sini ver. Dosya oluşturma."
    )
    wrong_research = {"content": json.dumps({
        "proje_adi": "web_research", "fazlar": ["sistem_gorevi"], "yigin": ["python"],
        "ozellikler": [], "kisitlar": [], "internet_arama": "zorunlu", "yeni_proje": True,
    })}
    create_request = "Python projesi oluştur: fizzbuzz.py dosyasını yaz, unittest testleri ekle ve çalıştır."
    wrong_create = {"content": json.dumps({
        "proje_adi": "fizzbuzz", "fazlar": ["duzenle"], "yigin": ["python"],
        "ozellikler": [], "kisitlar": [], "internet_arama": "yok", "yeni_proje": False,
    })}
    with patch.object(anlayici, "_CACHE", {}), patch.object(anlayici, "aktif_proje_oku", return_value={}), \
            patch.object(anlayici, "ollama_chat", return_value=wrong_project):
        edit = anlayici.gorev_coz(edit_request, llm_kullan=True)
    with patch.object(anlayici, "_CACHE", {}), patch.object(anlayici, "aktif_proje_oku", return_value={}), \
            patch.object(anlayici, "ollama_chat", return_value=wrong_reminder):
        reminder = anlayici.gorev_coz(reminder_request, llm_kullan=True)
    with patch.object(anlayici, "_CACHE", {}), patch.object(anlayici, "aktif_proje_oku", return_value={}), \
            patch.object(anlayici, "ollama_chat", return_value=wrong_research):
        research_spec = anlayici.gorev_coz(research_request, llm_kullan=True)
    with patch.object(anlayici, "_CACHE", {}), patch.object(anlayici, "aktif_proje_oku", return_value={}), \
            patch.object(anlayici, "ollama_chat", return_value=wrong_create):
        create_spec = anlayici.gorev_coz(create_request, llm_kullan=True)
    assert "duzenle" in edit["fazlar"] and "proje_yaz" not in edit["fazlar"]
    assert reminder["fazlar"] == ["sistem_gorevi"]
    assert reminder["proje_adi"] is None
    assert "arastirma" in research_spec["fazlar"]
    assert "sistem_gorevi" not in research_spec["fazlar"]
    assert research_spec["proje_adi"] is None
    assert "proje_yaz" in create_spec["fazlar"]
    assert "test_ve_debug" in create_spec["fazlar"]


def test_read_only_web_research_does_not_enter_file_or_report_orchestrator():
    request = (
        "Web üzerinden yalnızca resmi Python kaynağını kullanarak Python 3.14.0 final sürümünün "
        "kesin çıkış tarihini bul. Tek cümleyle ISO tarih ve doğrudan resmi kaynak URL’sini ver. Dosya oluşturma."
    )
    wrong_brief = {
        "gorev_turu": "veri_cikarimi", "teslim": {"bicim": "csv", "yol_tercihi": "report.csv"},
        "arastirma": {"gerekli": True, "dil": "en"}, "ozet": request,
    }
    result = brief.brief_cikar(request, llm_fn=lambda *_: wrong_brief)
    assert result["gorev_turu"] == "diger"
    assert result["teslim"]["bicim"] == "cevap"
    assert result["arastirma"]["gerekli"]
    assert workflow.internet_modu(request) == "zorunlu"


def test_read_only_legal_question_bypasses_document_orchestrator_but_reports_do_not():
    legal_question = "Türkiye'de internetten alınan üründe cayma hakkı kaç gün? Kaynağını doğrula."
    legal_report = "Türkiye'de cayma hakkını araştır ve kaynakçalı PDF rapor oluştur."
    false_brief = {"gorev_turu": "veri_cikarimi"}
    assert not main._brief_orkestrator_gerekli_mi(false_brief, legal_question)
    assert main._brief_orkestrator_gerekli_mi(
        {"gorev_turu": "rapor"}, legal_report,
    )
    math_request = "7/12 + 5/18 kesrini en sade biçimde hesapla."
    assert not main._brief_orkestrator_gerekli_mi(
        {"gorev_turu": "otomasyon"}, math_request,
    )


def test_approval_details_include_folder_and_search_query_targets():
    from super_agent import onay

    folder = onay._onay_detaylari(
        "klasor_olustur", "write", {"klasor_yolu": "/tmp/fastapi_crud"},
    )
    search = onay._onay_detaylari(
        "web_ara", "network", {"sorgu": "Azerbaijan Criminal Code official"},
    )
    assert folder["paths"] == ["/tmp/fastapi_crud"]
    assert search["query"] == "Azerbaijan Criminal Code official"


def test_fastapi_sqlite_fallback_requires_pydantic_request_models():
    from super_agent import verifier

    bad_main = (
        "from fastapi import FastAPI\n"
        "from sqlalchemy import create_engine, Column, Integer, String\n"
        "app = FastAPI()\n"
        "class Item(Base):\n"
        "    __tablename__ = 'items'\n"
        "def create_item(item: Item):\n"
        "    return item\n"
    )
    good_main = (
        "from fastapi import FastAPI, HTTPException\n"
        "from pydantic import BaseModel\n"
        "from sqlalchemy.orm import Session, declarative_base\n"
        "app = FastAPI()\n"
        "class ItemCreate(BaseModel):\n"
        "    name: str\n"
        "class Item(Base):\n"
        "    __tablename__ = 'items'\n"
    )
    assert verifier._fastapi_sqlite_kapi(bad_main, "FastAPI SQLite SQLAlchemy CRUD") is not None
    assert verifier._fastapi_sqlite_kapi(good_main, "FastAPI SQLite SQLAlchemy CRUD") is None


def test_short_test_commands_do_not_get_background_process_tools():
    assert not executor._uzun_surec_adimi("pytest -q tests")
    assert executor._uzun_surec_adimi("Start the local server with surec_baslat")


def test_math_phase_uses_exact_calculator_for_arithmetic_and_linear_equations():
    from super_agent.tools import TOOL_MAP

    calculate = TOOL_MAP["matematik_hesapla"]
    cases = [
        ("347 × 286", "sonuc", "99242"),
        ("5(2x - 3) = 35", "x", "5"),
        ("7/12 + 5/18", "sonuc", "31/36"),
        ("240 * (1 - 15/100) * (1 + 8/100)", "sonuc", "5508/25"),
        ("3 * 2 / (5 * 4 / 2)", "sonuc", "3/5"),
    ]
    for expression, key, expected in cases:
        result = json.loads(calculate(ifade=expression))
        assert result[key] == expected, (expression, result)
    probability = json.loads(TOOL_MAP["farkli_renk_olasiligi"](kirmizi=3, mavi=2))
    assert probability["olasilik"] == "3/5"


def test_math_phase_routes_and_exposes_only_the_calculation_tool():
    from super_agent.faz_arac import arac_izinli_mi

    request = "5 matematik sorusunu çöz ve cevapları doğrula."
    assert workflow.dinamik_adim_zinciri_cikar(request) == ["hesaplama"]
    assert workflow.dinamik_adim_zinciri_cikar("347 çarpı 286 kaç eder?") == ["hesaplama"]
    assert workflow.dinamik_adim_zinciri_cikar("7/12 + 5/18 kesrini en sade biçimde hesapla.") == ["hesaplama"]
    assert workflow.dinamik_adim_zinciri_cikar("5(2x - 3) = 35") == ["hesaplama"]
    assert workflow.dinamik_adim_zinciri_cikar("Build a math app") == ["proje_yaz"]
    assert arac_izinli_mi("hesaplama", "matematik_hesapla")[0]
    assert not arac_izinli_mi("hesaplama", "surec_durdur")[0]


def test_math_prompts_do_not_hardcode_a_single_probability_scenario():
    request = "Calculate 5 + 7."
    spec = {"fazlar": ["hesaplama"], "yigin": [], "kisitlar": [], "ozet": request}
    prompts = [
        main._faz_istek("hesaplama", request, ""),
        executor._sistem_prompt(spec, None, False, False, False),
    ]
    with patch.object(
        planner, "ollama_chat",
        return_value={"content": json.dumps([{"id": 1, "aciklama": "matematik_hesapla: 5 + 7"}])},
    ) as chat:
        planner.plan_olustur(request, faz="hesaplama", spec=spec)
    prompts.append(chat.call_args.args[1][0]["content"])

    for prompt in prompts:
        assert "iadesiz iki çekiliş" not in prompt
        assert "farkli_renk_olasiligi" not in prompt


def test_math_executor_calls_calculator_before_answering():
    from unittest.mock import patch

    schemas = [{
        "type": "function",
        "function": {"name": "matematik_hesapla", "description": "exact math", "parameters": {}},
    }]
    with patch.object(executor, "araclari_sec", return_value=schemas), \
            patch.object(executor, "ollama_chat", side_effect=[
                {"tool_calls": [{"function": {"name": "matematik_hesapla", "arguments": {"ifade": "347 * 286"}}}]},
                {"content": "347 × 286 = 99242."},
            ]):
        answer, success = executor.adimi_uygula(
            {"aciklama": "matematik_hesapla: calculate 347 * 286"},
            [], spec={"fazlar": ["hesaplama"], "internet_arama": "yok"},
            gorev="347 × 286",
        )
    assert success
    assert "99242" in answer


def test_text_fallback_accepts_standalone_structured_tool_call_after_tool_result():
    schema = [{
        "type": "function",
        "function": {"name": "web_getir", "description": "fetch", "parameters": {
            "type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"],
        }},
    }]
    first = {"tool_calls": [{"function": {"name": "web_getir", "arguments": {"url": "https://example.com"}}}]}
    second = {"content": '{"name":"web_getir","arguments":{"url":"https://example.com"}}'}
    with patch.object(executor, "araclari_sec", return_value=schema), \
            patch.object(executor, "ollama_chat", side_effect=[first, second, {"content": "Kaynak okundu ve tamamlandı."}]), \
            patch.dict(executor.TOOL_MAP, {"web_getir": lambda **_: '{"url":"https://example.com","icerik":"ok"}'}), \
            patch("super_agent.onay.araci_onayla", return_value=None):
        answer, success = executor.adimi_uygula(
            {"aciklama": "web_getir: Fetch https://example.com"},
            [],
            spec={"fazlar": ["arastirma"], "internet_arama": "zorunlu"},
            gorev="Fetch the official page",
        )
    assert success
    assert "ok" in answer


def test_unexposed_process_tool_calls_never_execute():
    schema = [{
        "type": "function",
        "function": {"name": "komut_calistir", "description": "short command", "parameters": {}},
    }]
    fake_process_tool = {"function": {"name": "surec_durdur", "arguments": {"surec_id": "33333"}}}
    with patch.object(executor, "araclari_sec", return_value=schema), \
            patch.object(executor, "ollama_chat", side_effect=[
                {"tool_calls": [fake_process_tool]},
                {"content": "I will only use tools provided for this step."},
            ]), \
            patch.dict(executor.TOOL_MAP, {"surec_durdur": lambda **_: (_ for _ in ()).throw(AssertionError("executed"))}):
        _, success = executor.adimi_uygula(
            {"aciklama": "Check the short command result"}, [], spec={"internet_arama": "yok"},
        )
    assert success


def test_turtle_requests_use_python_and_a_meaningful_project_name():
    request = "Merhaba, turtle kullanarak basit görsel effekt kodu yaz."
    assert anlayici.yigin_tespit(request) == ["python"]
    project = anlayici.proje_adi_belirle(request, {"fazlar": ["proje_yaz"]})
    assert project["ad"] == "turtle_art"


def test_project_followup_keeps_the_active_project_name():
    request = "Şimdi renkli kare, üçgenler ve daireler çizsin."
    with patch.object(anlayici, "aktif_proje_oku", return_value={"ad": "turtle_art"}):
        project = anlayici.proje_adi_belirle(request, {"fazlar": ["proje_yaz"]})
        spec = anlayici.sezgisel_spec(request, {"ad": "turtle_art", "yigin": ["python"]})
    assert project == {
        "ad": "turtle_art", "gerekce": "aktif_proje_devami", "acik": False, "cakisma": False,
    }
    assert spec["fazlar"] == ["duzenle"]
    assert spec["yigin"] == ["python"]


def test_new_turtle_project_uses_a_clear_name_instead_of_active_project():
    request = "Create a new project that draws shapes using turtle."
    with patch.object(anlayici, "aktif_proje_oku", return_value={"ad": "old_project"}):
        project = anlayici.proje_adi_belirle(request, {"fazlar": ["proje_yaz"]})
    assert project["ad"] == "turtle_art"


def test_png_verification_does_not_require_raster_output_for_qt_or_turtle():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "main.py").write_text("from PyQt6.QtWidgets import QApplication\n", encoding="utf-8")
        assert not importlib.import_module("super_agent.verifier").png_cikti_dogrula(root)
        (root / "main.py").write_text(
            "from PIL import Image\nimage = Image.new('RGB', (8, 8))\nimage.save('out.png')\n",
            encoding="utf-8",
        )
        errors = importlib.import_module("super_agent.verifier").png_cikti_dogrula(root)
        assert errors and "PNG çıktısı bulunamadı" in errors[0]


def test_legal_questions_are_routed_to_research_and_require_primary_sources():
    request = (
        "Türkiye'de tüketicinin internet alışverişi cayma hakkı kaç gün? "
        "Resmî mevzuat maddesini ve istisnaları belirt."
    )
    assert "arastirma" in workflow.dinamik_adim_zinciri_cikar(request)
    prompt = main._faz_istek("arastirma", request, "")
    assert "resmî birincil kaynaklardan" in prompt
    assert "ASLA uydurma" in prompt
    assert executor._resmi_hukuk_sorgusu("withdrawal period 14 days").endswith("site:tuketici.ticaret.gov.tr")
    assert executor._resmi_hukuk_kaynagi("https://tuketici.ticaret.gov.tr/yayinlar/mesafeli-sozlesmeler")
    assert not executor._resmi_hukuk_kaynagi("https://www.mevzuat.gov.tr")
    assert not executor._resmi_hukuk_kaynagi("https://example.com/law")
    assert not executor._arac_basarili(
        json.dumps({"url": "https://tuketici.ticaret.gov.tr/empty", "baslik": "empty", "icerik": ""}), "web_getir",
    )


def test_research_step_summary_preserves_complete_answer_for_final_output():
    with patch.object(main, "plan_olustur", return_value=[{"id": 1, "aciklama": "web araştırması"}]), \
            patch.object(main, "adimi_uygula", return_value=("x" * 900, True)):
        _, kayitlar, tamamlandi = main._plan_ve_uygula(
            "kaynak göster", None, None, None, faz="arastirma",
        )
    assert tamamlandi
    assert len(kayitlar[0]["ozet"]) == 900


def test_web_getir_extracts_document_text_instead_of_decoding_binary_as_html():
    with patch.object(web_tools, "metin_cikar", return_value={
        "baslik": "resmi_rehber.docx", "metin": "Resmî rehberin okunabilir metin içeriği.",
        "kodlar": [], "baglantilar": [], "tur": "docx", "kaynak": "https://ticaret.gov.tr/rehber.docx",
    }):
        result = json.loads(web_tools.web_getir(
            "https://ticaret.gov.tr/rehber.docx", maks_karakter=200, ogren=False,
        ))
    assert result["tur"] == "docx"
    assert result["icerik"] == "Resmî rehberin okunabilir metin içeriği."


def test_legal_research_queries_are_targeted_and_plan_is_deterministic():
    request = "Türkiye'de tüketicinin internet alışverişi cayma hakkı kaç gün? Resmî mevzuat maddesini belirt."
    assert research.is_legal_request(request)
    queries = research.legal_queries(request)
    assert any("6502" in query and "Article 48" in query for query in queries["english"])
    assert any("6502" in query and "site:tuketici.ticaret.gov.tr" in query for query in queries["local"])
    assert any("site:mevzuat.gov.tr" in query for query in queries["local"])
    assert research.legal_official_fallbacks(request) == [
        "https://tuketici.ticaret.gov.tr/yayinlar/tuketici-bilgi-rehberi/"
        "mesafeli-sozlesmeler-hakkinda-bilgilendirme"
    ]
    with patch.object(planner, "ollama_chat", side_effect=AssertionError("legal plan must not rely on LLM output")):
        plan = planner.plan_olustur(
            request, faz="arastirma", spec={"proje_adi": None, "ozet": request},
        )
    assert len(plan) == 1
    assert "aynı URL'yi tekrarlama" in plan[0]["aciklama"]


def test_generic_legal_research_does_not_use_turkey_distance_sales_pack():
    requests = [
        "EU GDPR compliance obligations for a small business",
        "EU consumer withdrawal rights for online purchases",
    ]

    for request in requests:
        queries = research.legal_queries(request)
        all_queries = " ".join(queries["english"] + queries["local"])

        assert "Turkey" not in all_queries
        assert "6502" not in all_queries
    assert research.legal_official_fallbacks(requests[0]) == [
        "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32016R0679"
    ]
    assert research.legal_official_fallbacks(requests[1]) == []


def test_additional_legal_domain_primary_sources_are_deterministic():
    assert research.legal_official_fallbacks("Azerbaycan Ceza Kanunu yetişkin rıza") == ["https://e-qanun.az/"]
    assert research.legal_official_fallbacks("Almanya yetişkin rıza") == ["https://www.gesetze-im-internet.de/stgb/"]
    assert research.legal_official_fallbacks("EU GDPR veri sorumlusu") == [
        "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32016R0679"
    ]


def test_legal_executor_prompt_requires_primary_source_and_blocks_unverified_articles():
    prompt = executor._sistem_prompt(
        {"fazlar": ["arastirma"], "internet_arama": "zorunlu"},
        None, False, True, False,
    )
    assert "HUKUKİ KESİNLİK" in prompt
    assert "doğrulanamadı" in prompt
    assert "madde numarası" in prompt


def test_source_guard_adds_primary_source_and_uncertainty_warning():
    from super_agent import domain_packs

    guarded = domain_packs.source_guard(
        "Yetişkinler arası rıza çerçevesinde genel bilgilendirme.",
        "Azerbaycan yetişkin rıza",
    )
    assert "https://e-qanun.az/" in guarded
    assert "Madde/süre/suç sonucu" in guarded
    assert "hukuk uzmanına" in guarded


def test_successful_official_fetch_clears_a_previous_failed_legal_fetch():
    schemas = [
        {"type": "function", "function": {"name": "web_ara", "description": "search", "parameters": {}}},
        {"type": "function", "function": {"name": "web_getir", "description": "fetch", "parameters": {}}},
    ]
    fetched = []
    searches = []
    source_urls = [
        "https://tuketici.ticaret.gov.tr/yayinlar/rehber/ilk",
        "https://tuketici.ticaret.gov.tr/yayinlar/rehber/ikinci",
    ]

    def fake_fetch(url, maks_karakter=5000, ogren=True):
        fetched.append((url, maks_karakter))
        if len(fetched) == 1:
            return json.dumps({"hata": "connection timeout"})
        return json.dumps({"url": url, "baslik": "Resmî rehber", "icerik": "Doğrulanmış cayma hakkı içeriği."})

    def fake_search(sorgu, adet=5):
        searches.append(sorgu)
        url = source_urls[len(searches) - 1]
        return json.dumps({"sonuclar": [{"url": url, "baslik": "Resmî rehber"}]})

    with patch.object(executor, "araclari_sec", return_value=schemas), \
            patch.object(executor, "ollama_chat", side_effect=[
                {"tool_calls": [{"function": {"name": "web_ara", "arguments": {"sorgu": "search first"}}}]},
                {"tool_calls": [{"function": {"name": "web_getir", "arguments": {"url": source_urls[0]}}}]},
                {"tool_calls": [{"function": {"name": "web_ara", "arguments": {"sorgu": "search second"}}}]},
                {"tool_calls": [{"function": {"name": "web_getir", "arguments": {"url": source_urls[1]}}}]},
                {"content": (
                    "Cayma hakkı 14 gündür. İstisnalar arasında kişiye özel mallar ve çabuk bozulan ürünler vardır; "
                    "bu hallerde cayma hakkı kullanılamaz. "
                    f"Kaynak: {research.legal_official_fallbacks('Türkiye cayma hakkı')[0]}"
                )},
                {"content": (
                    "Cayma hakkı 14 gündür. İstisnalar arasında kişiye özel mallar ve çabuk bozulan ürünler vardır; "
                    "bu hallerde cayma hakkı kullanılamaz. "
                    f"Kaynak: {research.legal_official_fallbacks('Türkiye cayma hakkı')[0]}"
                )},
            ]), \
            patch.dict(executor.TOOL_MAP, {"web_getir": fake_fetch, "web_ara": fake_search}), \
            patch("super_agent.onay.araci_onayla", return_value=None), \
            patch.object(executor, "arac_sonucu_ogren"):
        answer, success = executor.adimi_uygula(
            {"aciklama": "web_ara ve web_getir: resmî hukuk kaynağını doğrula"},
            [], spec={"fazlar": ["arastirma"], "internet_arama": "zorunlu"},
            gorev="Türkiye'de mevzuat uyarınca cayma hakkı nedir?",
        )
    assert success
    assert "14 gündür" in answer
    assert [limit for _, limit in fetched] == [18000, 18000, 18000]
    assert searches == [research.legal_queries(
        "Türkiye'de mevzuat uyarınca cayma hakkı nedir?"
    )["english"][i] + " site:tuketici.ticaret.gov.tr" for i in range(2)]


def test_research_refusal_is_not_reported_as_success_after_a_tool_call():
    schemas = [
        {"type": "function", "function": {"name": "web_ara", "description": "search", "parameters": {}}},
        {"type": "function", "function": {"name": "web_getir", "description": "fetch", "parameters": {}}},
    ]
    with patch.object(executor, "araclari_sec", return_value=schemas), \
            patch.object(executor, "ollama_chat", side_effect=[
                {"tool_calls": [{"function": {"name": "web_ara", "arguments": {"sorgu": "search"}}}]},
                {"content": "Üzgünüm, bu içeriği okuyamıyorum."},
                {"content": "Üzgünüm, bu içeriği okuyamıyorum."},
            ]), \
            patch.dict(executor.TOOL_MAP, {"web_ara": lambda **_: json.dumps({
                "sonuclar": [{"url": "https://tuketici.ticaret.gov.tr/relevant"}],
            }), "web_getir": lambda **_: json.dumps({
                "url": "https://tuketici.ticaret.gov.tr/relevant",
                "baslik": "Official source",
                "icerik": "Verified legal source text.",
            })}), \
            patch("super_agent.onay.araci_onayla", return_value=None), \
            patch.object(executor, "arac_sonucu_ogren"):
        answer, success = executor.adimi_uygula(
            {"aciklama": "web_ara ve web_getir ile resmî hukuk kaynağını doğrula"},
            [], spec={"fazlar": ["arastirma"], "internet_arama": "zorunlu"},
            gorev="Türkiye'de mevzuat uyarınca cayma hakkı nedir?",
        )
    assert not success
    assert "reddetti/yetersiz bilgi" in answer


def test_legal_research_fetches_the_curated_official_html_fallback():
    schemas = [
        {"type": "function", "function": {"name": "web_ara", "description": "search", "parameters": {}}},
        {"type": "function", "function": {"name": "web_getir", "description": "fetch", "parameters": {}}},
    ]
    fallback = research.legal_official_fallbacks(
        "Türkiye'de internetten alınan üründe cayma hakkı kaç gün?"
    )[0]
    fetched = []

    def fake_fetch(url, maks_karakter=5000, ogren=True):
        fetched.append((url, maks_karakter))
        return json.dumps({
            "url": url, "baslik": "Resmî rehber",
            "icerik": "Cayma hakkı süresi on dört gündür. İstisnalar kaynakta belirtilmiştir.",
        })

    with patch.object(executor, "araclari_sec", return_value=schemas), \
            patch.object(executor, "ollama_chat", side_effect=[
                {"tool_calls": [{"function": {"name": "web_ara", "arguments": {"sorgu": "search"}}}]},
                {"content": "Arama sonuçları yetersiz."},
                {"content": (
                    "Cayma hakkı 14 gündür. İstisnalar arasında kişiye özel mallar ve çabuk bozulan ürünler vardır; "
                    "bu hallerde cayma hakkı kullanılamaz. "
                    f"Kaynak: {fallback}"
                )},
            ]), \
            patch.dict(executor.TOOL_MAP, {
                "web_ara": lambda **_: json.dumps({"sonuclar": []}),
                "web_getir": fake_fetch,
            }), \
            patch("super_agent.onay.araci_onayla", return_value=None), \
            patch.object(executor, "arac_sonucu_ogren"):
        answer, success = executor.adimi_uygula(
            {"aciklama": "web_ara ve web_getir ile resmî hukuk kaynağını doğrula"},
            [], spec={"fazlar": ["arastirma"], "internet_arama": "zorunlu"},
            gorev="Türkiye'de internetten alınan üründe cayma hakkı kaç gün?",
        )
    assert success
    assert fallback == fetched[0][0]
    assert fetched[0][1] == 18000
    assert "14 gündür" in answer


def test_empty_legal_search_uses_verified_official_fallback_immediately():
    schemas = [
        {"type": "function", "function": {"name": "web_ara", "description": "search", "parameters": {}}},
        {"type": "function", "function": {"name": "web_getir", "description": "fetch", "parameters": {}}},
    ]
    request = "Türkiye'de internetten alınan üründe cayma hakkı kaç gün ve hangi istisnalar var?"
    fallback = research.legal_official_fallbacks(request)[0]
    source = {
        "url": fallback,
        "baslik": "Resmî rehber",
        "icerik": (
            "Mesafeli sözleşmeler, 6502 sayılı Tüketicinin Korunması Hakkında Kanunun 48 inci maddesi "
            "ile düzenlenmektedir. Cayma hakkı on dört gün içinde kullanılabilir. "
            "Mesafeli sözleşmelerde cayma hakkı hangi durumlarda kullanılamaz? "
            "Özel istek ve ihtiyaçlar doğrultusunda hazırlanan mallar. "
            "Çiçek, yaş pasta gibi çabuk bozulabilen mallar."
        ),
    }
    with patch.object(executor, "araclari_sec", return_value=schemas), \
            patch.object(executor, "ollama_chat", return_value={
                "tool_calls": [{"function": {"name": "web_ara", "arguments": {"sorgu": "search"}}}],
            }) as llm_call, \
            patch.dict(executor.TOOL_MAP, {
                "web_ara": lambda **_: json.dumps({"sonuclar": []}),
                "web_getir": lambda **_: json.dumps(source, ensure_ascii=False),
            }), \
            patch("super_agent.onay.araci_onayla", return_value=None), \
            patch.object(executor, "arac_sonucu_ogren"):
        answer, success = executor.adimi_uygula(
            {"aciklama": "web_ara ve web_getir ile resmî hukuk kaynağını doğrula"},
            [], spec={"fazlar": ["arastirma"], "internet_arama": "zorunlu"},
            gorev=request,
        )
    assert success
    assert llm_call.call_count == 1
    assert "14 gün" in answer
    assert "çabuk bozulabilen" in answer
    assert "cayma hakkı kullanılamaz" in answer
    assert fallback in answer


def test_legal_answer_quality_requires_a_citation_and_actual_exception_categories():
    request = "Türkiye'de internetten alınan üründe cayma hakkı ve istisnaları"
    url = research.legal_official_fallbacks(request)[0]
    answer = (
        f"Cayma hakkı 14 gündür. İstisnalar: kişiye özel mallar ve çabuk bozulan ürünler; "
        f"bu hallerde cayma hakkı kullanılamaz. Kaynak: {url}"
    )
    assert executor._hukuki_yanit_yeterli_mi(answer, request)
    assert not executor._hukuki_yanit_yeterli_mi(
        "Cayma hakkı 14 gündür. Bu süre özel istekli mallar için değişebilir.", request,
    )
    assert not executor._hukuki_yanit_yeterli_mi(
        f"Cayma hakkı 14 gündür; kişiye özel ve çabuk bozulan ürünler istisnadır. Kaynak: {url[:-8]}",
        request,
    )


def test_official_consumer_page_is_reduced_to_the_relevant_legal_sections():
    url = research.legal_official_fallbacks("Türkiye cayma hakkı")[0]
    source = {
        "url": url, "baslik": "Resmî rehber", "toplam_karakter": 13000,
        "icerik": (
            "Mesafeli sözleşmeler, 6502 sayılı Tüketicinin Korunması Hakkında Kanunun 48 inci maddesi "
            "ile düzenlenmektedir.\n\n"
            "Mesafeli sözleşme yöntemiyle yapılan alışverişlerde cayma hakkı hangi sürede kullanılmalıdır?\n\n"
            "Cayma hakkı on dört gün içinde kullanılabilir.\n\n"
            "Mesafeli sözleşmelerde, ürünün fiyatı dışındaki ilave ödemeler nasıl düzenlenmiştir?\n\n"
            "Tüketicinin açık onayı gerekir.\n\n"
            "Mesafeli sözleşmelerde cayma hakkı hangi durumlarda kullanılamaz?\n\n"
            "Özel istek ve ihtiyaçlar doğrultusunda hazırlanan mallar.\n\n"
            "Çiçek, yaş pasta gibi çabuk bozulabilen mallar.\n\n"
            "Mesafeli yöntemle satın alınıp teslimatı yapılmış ürünler."
        ),
    }
    result = json.loads(executor._hukuk_kaynagini_odakla(json.dumps(source, ensure_ascii=False), "cayma hakkı"))
    assert result["icerik_odaklandi"]
    assert "6502 sayılı" in result["icerik"]
    assert "cayma hakkı hangi sürede" in result["icerik"]
    assert "cayma hakkı hangi durumlarda kullanılamaz" in result["icerik"]
    assert "teslimatı yapılmış ürünler" not in result["icerik"]
    answer = executor._hukuk_yanit_yedegi(json.dumps(result, ensure_ascii=False), "Türkiye cayma hakkı")
    assert answer
    assert executor._hukuki_yanit_yeterli_mi(answer, "Türkiye cayma hakkı")
    assert "Kanun'un 48. maddesi" in answer
    assert "15. madde" not in answer


def test_legal_search_snippets_alone_cannot_complete_a_research_task():
    schema = [{
        "type": "function",
        "function": {"name": "web_ara", "description": "search", "parameters": {}},
    }]
    with patch.object(executor, "araclari_sec", return_value=schema), \
            patch.object(executor, "ollama_chat", side_effect=[
                {"tool_calls": [{"function": {"name": "web_ara", "arguments": {"sorgu": "search"}}}]},
                {"content": "The answer is 14 days."},
                {"content": "The answer is 14 days."},
            ]), \
            patch.dict(executor.TOOL_MAP, {"web_ara": lambda **_: json.dumps({
                "sonuclar": [{
                    "url": "https://tuketici.ticaret.gov.tr/relevant",
                    "baslik": "Official consumer guidance",
                }],
            })}), \
            patch.object(executor, "arac_sonucu_ogren"):
        answer, success = executor.adimi_uygula(
            {"aciklama": "web_ara ve web_getir ile resmî hukuk kaynağını doğrula"},
            [], spec={"fazlar": ["arastirma"], "internet_arama": "zorunlu"},
            gorev="Türkiye'de mevzuat uyarınca cayma hakkı nedir?",
        )
    assert not success
    assert "kaynak metni açılamadığı" in answer


def test_research_phase_only_exposes_research_tools_and_requires_search_results():
    assert executor._arastirma_araci_izinli_mi("web_ara")
    assert executor._arastirma_araci_izinli_mi("web_getir")
    assert not executor._arastirma_araci_izinli_mi("metin_degistir")
    assert not executor._arac_basarili(
        json.dumps({"sorgu": "Python release", "sonuclar": []}), "web_ara",
    )
    assert executor._arac_basarili(
        json.dumps({"sorgu": "Python release", "sonuclar": [{"url": "https://python.org"}]}),
        "web_ara",
    )
    summary = executor._yapilandirilmis_ozet(
        "web_ara", json.dumps({"sonuclar": [{"baslik": "Release", "url": "https://python.org"}]}),
    )
    assert "https://python.org" in summary


def test_executor_keeps_final_answer_when_tools_have_run():
    result = executor._adim_ciktisi_uret(
        "Python 3.14.0 final: 2025-10-07 (https://peps.python.org/pep-0745/).",
        ["web_ara: sonuc=https://peps.python.org/pep-0745/"],
    )
    assert "2025-10-07" in result
    assert "https://peps.python.org/pep-0745/" in result


def test_executor_resolves_inline_plan_file_paths_for_scope_guard():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "fizzbuzz"
        assert executor._planlanan_dosya_yolu("Create `fizzbuzz.py` and implement fizzbuzz.", str(root)) == str(root / "fizzbuzz.py")
        assert executor._planlanan_dosya_yolu(
            "Use dosya_yaz exactly once to create greeting.py.",
            str(root),
        ) == str(root / "greeting.py")


def test_explicit_eval_exec_prohibition_is_enforced_by_code_guard():
    request = "Build a calculator; do not use eval/exec."
    assert executor._eval_exec_yasak(request)
    assert executor._dinamik_yurutme_var("result = eval(expression)")
    assert executor._dinamik_yurutme_var("result = builtins.exec(source)")
    assert not executor._dinamik_yurutme_var("result = left + right")


def test_test_code_is_identified_for_separate_test_files():
    test_code = "import unittest\nclass TestThing(unittest.TestCase):\n    pass\n"
    assert executor._test_kodu_var(test_code)
    assert not executor._test_kodu_var("def add(left, right):\n    return left + right\n")
    assert executor._test_dosyasi_mi("/tmp/project/test_main.py")
    assert executor._test_dosyasi_mi("/tmp/project/main_test.py")
    assert not executor._test_dosyasi_mi("/tmp/project/main.py")


def test_heavy_model_payload_is_memory_bounded():
    response = type("Response", (), {"status_code": 200, "json": lambda self: {"message": {"content": "ok"}}})()
    with patch.object(config, "NUM_CTX", 8192), patch.object(config, "NUM_CTX_MAKS", 16384), \
            patch.object(config, "ESCALATION_NUM_CTX", 6144), patch.object(config, "ESCALATION_KEEP_ALIVE", "2m"), \
            patch.object(config, "OLLAMA_THINKING", False), \
            patch.object(llm.requests, "post", return_value=response) as post:
        llm.ollama_chat("gemma4:12b-it-qat", [{"role": "user", "content": "return code"}], num_predict=200)
    payload = post.call_args.kwargs["json"]
    assert payload["think"] is False
    assert payload["keep_alive"] == "2m"
    assert payload["options"]["num_ctx"] <= 6144


def test_thinking_log_redacts_private_reasoning():
    result = llm.thinking_log({"_model": "local-model", "thinking": "private chain of thought"})
    assert "private chain of thought" not in result
    assert "iç muhakeme gizli" in result


def test_skill_manager_matches_and_stores_non_executable_skills():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        path = skill_manager.add_skill(
            "qml_helpers", "Qt Quick implementation hints", ["qml", "qt quick"],
            "Inspect the existing QML and tests before suggesting changes. `import os` is plain text.",
            directory=root,
        )
        assert path.name == "SKILL.md"
        assert not list(root.glob("*.py"))
        selected = skill_manager.select_skills("Build a QML app", directory=root)
        assert any(skill["name"] == "qml_helpers" for skill in selected)
        assert skill_manager.search_skills("qt quick", directory=root)[0]["name"] == "qml_helpers"


def test_finetune_export_requires_verified_examples_and_writes_jsonl():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db = root / "training.db"
        output = root / "dataset.jsonl"
        try:
            finetune.add_verified_example("Question", "Answer", "source", db_path=db)
        except ValueError:
            pass
        else:
            raise AssertionError("unverified sample was accepted")
        sample_id = finetune.add_verified_example(
            "Question", "Answer", "source", verified=True, db_path=db,
        )
        assert sample_id
        assert finetune.add_verified_example(
            "Question", "Answer", "source", verified=True, db_path=db,
        ) is None
        target, count = finetune.export_jsonl(output, db_path=db)
        record = json.loads(target.read_text(encoding="utf-8").strip())
        assert count == 1
        assert record["messages"] == [
            {"role": "user", "content": "Question"},
            {"role": "assistant", "content": "Answer"},
        ]


def test_research_fallback_abstracts_and_removes_private_details():
    raw = "Lütfen /home/alice/private.py için Gemma araştır; api_key=sk-12345678901234567890 https://private.example/path"
    queries = research.fallback_queries(raw)
    assert queries
    assert raw not in queries[0]
    assert "alice" not in queries[0]
    assert "12345678901234567890" not in queries[0]
    assert "https://" not in queries[0]


def test_research_phase_prompt_uses_targeted_queries_and_protects_raw_request():
    prompt = main._faz_istek("arastirma", "search this private request", "")
    assert "hedefli İngilizce alt-soruları" in prompt
    assert "gizli metinleri" in prompt


def test_executor_requires_one_tool_call_per_response():
    from super_agent.executor import _sistem_prompt

    prompt = _sistem_prompt({}, "/tmp/workspace", True, False, False)
    assert "Her yanıtta tam olarak bir araç çağrısı yap" in prompt
    assert "araç sonucu geldikten sonra sonraki araca geç" in prompt
    assert "dosya_yaz üst klasörleri kendisi oluşturur" in prompt


def test_same_validation_error_escalates_before_retry_stop():
    original_models = config.PLANNER_MODEL, config.EXECUTOR_MODEL
    config.PLANNER_MODEL, config.EXECUTOR_MODEL = "qwen2.5:7b", "qwen2.5-coder:7b"
    repair_models = []

    def fake_repair(*args, **kwargs):
        repair_models.append((config.PLANNER_MODEL, config.EXECUTOR_MODEL))
        return {"uygulanan": ["small fix"], "basarisiz": [], "aciklama": "changed approach"}

    try:
        with patch.object(main.verifier, "dogrula", return_value={
            "basarili": False, "hatalar": "same syntax error", "proje": "test-project",
        }), patch.object(main.verifier, "hata_imzasi", return_value="same-error"), \
                patch.object(main.model_secici, "guvenli_yukselt", return_value="gemma4:12b-it-qat"), \
                patch.object(main.kb, "ekle", return_value=None), \
                patch("super_agent.onarim.onar", side_effect=fake_repair), \
                contextlib.redirect_stdout(io.StringIO()):
            main._self_healing(
                "fix the project", "test-project", [], [], spec={}, kok="test-project",
            )
    finally:
        config.PLANNER_MODEL, config.EXECUTOR_MODEL = original_models
    assert repair_models[0] == ("qwen2.5:7b", "qwen2.5-coder:7b")
    assert repair_models[1] == ("gemma4:12b-it-qat", "gemma4:12b-it-qat")


def test_elapsed_time_format():
    assert main._format_elapsed(65) == "00:01:05"
    assert main._format_elapsed(3661) == "01:01:01"


def test_reminders_persist_and_deliver_due_items_once():
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "reminders.db"
        past = datetime.fromtimestamp(time.time() - 10).astimezone().isoformat(timespec="seconds")
        reminder = reminders.add_reminder("Call home", past, db_path=db)
        assert reminders.list_reminders(db_path=db)[0]["id"] == reminder["id"]
        due = reminders.claim_due(db_path=db)
        assert len(due) == 1 and due[0]["message"] == "Call home"
        assert reminders.claim_due(db_path=db) == []
        assert reminders.list_reminders(db_path=db) == []
        assert reminders.list_reminders(include_delivered=True, db_path=db)[0]["delivered"]


def test_reminder_tools_are_available_to_the_agent():
    from super_agent.tools import TOOL_MAP
    from super_agent.faz_arac import arac_izinli_mi
    assert {"hatirlatici_ekle", "hatirlatici_listele", "hatirlatici_sil"} <= set(TOOL_MAP)
    assert arac_izinli_mi("sistem_gorevi", "hatirlatici_ekle")[0]
    with tempfile.TemporaryDirectory() as tmp, patch.object(reminders, "DB_PATH", Path(tmp) / "reminders.db"):
        due = (datetime.now().astimezone() + timedelta(days=1)).isoformat(timespec="minutes")
        created = json.loads(TOOL_MAP["hatirlatici_ekle"](mesaj="Test reminder", zaman=due))
        assert created["id"] > 0
        assert json.loads(TOOL_MAP["hatirlatici_listele"]())["hatirlaticilar"][0]["message"] == "Test reminder"
        assert json.loads(TOOL_MAP["hatirlatici_sil"](hatirlatici_id=created["id"]))["silindi"]
