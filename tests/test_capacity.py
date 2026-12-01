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
    with patch.object(anlayici, "_CACHE", {}), patch.object(anlayici, "ollama_chat", return_value=wrong_project):
        edit = anlayici.gorev_coz(edit_request, llm_kullan=True)
    with patch.object(anlayici, "_CACHE", {}), patch.object(anlayici, "ollama_chat", return_value=wrong_reminder):
        reminder = anlayici.gorev_coz(reminder_request, llm_kullan=True)
    with patch.object(anlayici, "_CACHE", {}), patch.object(anlayici, "ollama_chat", return_value=wrong_research):
        research_spec = anlayici.gorev_coz(research_request, llm_kullan=True)
    with patch.object(anlayici, "_CACHE", {}), patch.object(anlayici, "ollama_chat", return_value=wrong_create):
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


def test_short_test_commands_do_not_get_background_process_tools():
    assert not executor._uzun_surec_adimi("pytest -q tests")
    assert executor._uzun_surec_adimi("Start the local server with surec_baslat")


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
        assert path.suffix == ".json"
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
