import base64
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from super_agent import config
from super_agent.araclar import debug_adb_vision as android
from super_agent.araclar import derin_arastirma
from super_agent import deep_research, search_engines


def test_adb_requires_explicit_target_when_multiple_devices_are_connected():
    devices = [
        {"serial": "phone-1", "state": "device", "details": "model:A"},
        {"serial": "phone-2", "state": "device", "details": "model:B"},
    ]
    with patch.object(android, "_adb", return_value="/tools/adb"), \
            patch.object(android, "_adb_devices", return_value=devices):
        result = json.loads(android.adb_cihazlar_ve_bilgi())
    assert "cihaz_id ile açıkça hedef seç" in result["uyari"]
    assert len(result["cihazlar"]) == 2


def test_adb_diagnostics_use_fixed_read_only_commands_and_device_serial():
    with patch.object(android, "_adb", return_value="/tools/adb"), \
            patch.object(android, "_adb_target", return_value=(["/tools/adb", "-s", "phone-1"], None)), \
            patch.object(android, "_run", return_value={"basarili": True, "cikti": "level: 87"} ) as run:
        result = json.loads(android.adb_tanilama("battery", "phone-1"))
    assert result["cihaz_id"] == "phone-1"
    assert run.call_args.args[0] == [
        "/tools/adb", "-s", "phone-1", "shell", "dumpsys", "battery",
    ]
    assert json.loads(android.adb_tanilama("shell whoami", "phone-1"))["hata"]


def test_android_ui_changes_need_live_user_confirmation():
    base = ["/tools/adb", "-s", "phone-1"]
    with patch.object(android, "_adb", return_value="/tools/adb"), \
            patch.object(android, "_adb_target", return_value=(base, None)), \
            patch.object(android, "_confirm_android_change", return_value=False), \
            patch.object(android, "_run") as run:
        denied = json.loads(android.adb_ui_etkilesim("tap", x=1, y=2, cihaz_id="phone-1"))
    assert denied["onay_gerekli"]
    run.assert_not_called()

    with patch.object(android, "_adb", return_value="/tools/adb"), \
            patch.object(android, "_adb_target", return_value=(base, None)), \
            patch.object(android, "_confirm_android_change", return_value=True), \
            patch.object(android, "_run", return_value={"basarili": True, "cikti": ""}) as run:
        allowed = json.loads(android.adb_ui_etkilesim("tap", x=1, y=2, cihaz_id="phone-1"))
    assert allowed["basarili"]
    assert run.call_args.args[0] == base + ["shell", "input", "tap", "1", "2"]


def test_android_diagnostics_redact_credentials_and_contact_details():
    redacted = android._redact_android_output(
        "Authorization: Bearer abc123\nemail: user@example.org\nSSID: private-net\n"
        "api_key=secret\nphone: +994 50 123 45 67"
    )
    assert "abc123" not in redacted
    assert "user@example.org" not in redacted
    assert "private-net" not in redacted
    assert "secret" not in redacted
    assert "+994 50 123 45 67" not in redacted


def test_fastboot_tool_only_lists_devices_and_never_mutates():
    with patch.object(android, "_fastboot", return_value="/tools/fastboot"), \
            patch.object(android, "_run", side_effect=[
                {"basarili": True, "cikti": "fastboot version 1"},
                {"basarili": True, "cikti": "serial-1\tfastboot"},
            ]) as run:
        result = json.loads(android.fastboot_cihazlari_listele())
    assert result["cihazlar"] == ["serial-1\tfastboot"]
    assert all(call.args[0][1] in ("--version", "devices") for call in run.call_args_list)
    assert "flash" in result["guvenlik"]


def test_search_providers_require_configured_keys_and_use_official_api():
    with patch.dict("os.environ", {
        "SUPER_AGENT_GOOGLE_API_KEY": "test-key",
        "SUPER_AGENT_GOOGLE_CSE_ID": "test-cx",
    }), patch.object(search_engines, "_request_json", return_value={
            "items": [{"title": "Title", "link": "https://example.org/a", "snippet": "Text"}]
        }) as request:
        result = search_engines.search("query", "google")
    assert result["results"][0]["url"] == "https://example.org/a"
    assert request.call_args.args[:2] == ("GET", "https://www.googleapis.com/customsearch/v1")
    assert request.call_args.kwargs["params"]["key"] == "test-key"
    with patch.dict("os.environ", {}, clear=True):
        assert search_engines.search("query", "bing")["error"]


def test_yandex_search_uses_public_com_search_type_and_parses_api_results():
    xml = (
        "<yandexsearch><grouping><group><doc><title>Result</title>"
        "<url>https://example.org/result</url><passages><passage>Evidence</passage></passages>"
        "</doc></group></grouping></yandexsearch>"
    )
    with patch.dict("os.environ", {
        "SUPER_AGENT_YANDEX_API_KEY": "test-key",
        "SUPER_AGENT_YANDEX_FOLDER_ID": "folder",
    }), patch.object(search_engines, "_request_json", return_value={
        "rawData": base64.b64encode(xml.encode()).decode()
    }) as request:
        result = search_engines.search("query", "yandex")
    assert result["results"][0]["url"] == "https://example.org/result"
    assert request.call_args.args[:2] == ("POST", "https://searchapi.api.cloud.yandex.net/v2/web/search")
    assert request.call_args.kwargs["json_data"]["query"]["searchType"] == "SEARCH_TYPE_COM"


def test_search_provider_errors_do_not_echo_api_keys():
    with patch.dict("os.environ", {"SUPER_AGENT_BING_API_KEY": "sensitive-key"}), \
            patch.object(
                search_engines,
                "_request_json",
                side_effect=OSError(
                    "request failed https://example.org/?api_key=sensitive-key"
                ),
            ):
        result = search_engines.search("query", "bing")
    assert "sensitive-key" not in result["error"]
    assert "[REDACTED]" in result["error"]


def test_agent_deep_research_tool_passes_bounded_options_to_runner(monkeypatch, tmp_path):
    from super_agent import tools
    from super_agent.executor import _arastirma_araci_izinli_mi

    assert "derin_arastirma_yurut" in tools.TOOL_MAP
    assert _arastirma_araci_izinli_mi("derin_arastirma_yurut")

    observed = {}

    def fake_run(topic, **kwargs):
        observed["topic"] = topic
        observed.update(kwargs)
        return {"basarili": True, "report": "Summary."}

    monkeypatch.setattr(derin_arastirma, "run_deep_research", fake_run)
    result = json.loads(derin_arastirma.derin_arastirma_yurut(
        "Explain Rust", 45, "duckduckgo,google", "beginner", str(tmp_path / "report.md"),
    ))
    assert result["report"] == "Summary."
    assert observed["topic"] == "Explain Rust"
    assert observed["duration_minutes"] == 45
    assert observed["engines"] == ["duckduckgo", "google"]
    assert observed["level"] == "beginner"
    assert observed["output_path"] == str(tmp_path / "report.md")

    with patch.object(derin_arastirma, "run_deep_research") as run:
        try:
            derin_arastirma.derin_arastirma_yurut("Research", 301)
        except ValueError:
            pass
        else:
            raise AssertionError("the tool must enforce the five-hour maximum")
        run.assert_not_called()


def test_deep_research_deduplicates_urls_and_analyzes_each_chunk(monkeypatch):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        sessions = root / "sessions"
        workspace = root / "workspace"
        sessions.mkdir()
        workspace.mkdir()
        monkeypatch.setattr(config, "SESSIONS_DIR", sessions)
        monkeypatch.setattr(config, "WORKSPACE", workspace)
        monkeypatch.setattr(config, "NUM_CTX", 2400)
        monkeypatch.setattr(deep_research, "plan_queries", lambda *_: {"english": ["English query"], "local": []})
        monkeypatch.setattr(search_engines, "available_engines", lambda: ["duckduckgo", "google"])
        monkeypatch.setattr(search_engines, "search", lambda query, engine, limit=5: {
            "engine": engine,
            "results": [{"title": "Reference", "url": "https://example.org/reference?utm_source=one", "snippet": "x"}],
        })
        monkeypatch.setattr(deep_research, "_is_public_http_url", lambda url: True)
        monkeypatch.setattr(deep_research, "_fetch_page", lambda url, remaining: {
            "url": "https://example.org/reference",
            "title": "Reference",
            "content": "Relevant source text. " * 120,
            "bytes": 2500,
        })
        seen_chunks = []
        monkeypatch.setattr(deep_research, "_analyze_chunk", lambda *args: seen_chunks.append(args[4]) or f"chunk {args[4]}")
        monkeypatch.setattr(deep_research, "_follow_up_queries", lambda *_: [])
        monkeypatch.setattr(deep_research, "_synthesize", lambda *args: "Source-grounded summary [1].")
        partial_output_observed = []

        def capture_progress(text):
            if text.startswith("Analiz "):
                partial = workspace / "report.md.partial"
                partial_output_observed.append(partial.is_file() and "chunk" in partial.read_text())

        result = deep_research.run_deep_research(
            "Explain Rust simply",
            duration_minutes=1,
            engines=["all"],
            level="15 yaşındaki çocuk",
            output_path="report.md",
            progress=capture_progress,
        )
        corpus = Path(result["corpus"]).read_text(encoding="utf-8").splitlines()
        assert result["sources"] == 1
        assert result["analysis_chunks"] == 2
        assert seen_chunks == [1, 2]
        assert len(corpus) == 1
        assert result["output_path"] == str(workspace / "report.md")
        assert "[1] Reference — https://example.org/reference" in Path(result["output_path"]).read_text()
        assert partial_output_observed == [True, True]
        assert not (workspace / "report.md.partial").exists()
        assert deep_research.search_saved_research("Relevant source")[:1]


def test_research_uses_chunk_findings_to_form_follow_up_queries(monkeypatch, tmp_path):
    sessions = tmp_path / "sessions"
    sessions.mkdir()
    monkeypatch.setattr(config, "SESSIONS_DIR", sessions)
    monkeypatch.setattr(deep_research, "plan_queries", lambda *_: {"english": ["initial question"], "local": []})
    monkeypatch.setattr(search_engines, "available_engines", lambda: ["duckduckgo"])

    def search(query, engine, limit=5):
        return {
            "results": [{
                "title": query,
                "url": f"https://example.org/{query.replace(' ', '-')}",
                "snippet": "text",
            }]
        }

    monkeypatch.setattr(search_engines, "search", search)
    monkeypatch.setattr(deep_research, "_is_public_http_url", lambda url: True)
    monkeypatch.setattr(deep_research, "_fetch_page", lambda url, remaining: {
        "url": url, "title": url.rsplit("/", 1)[-1], "content": "Evidence. " * 20, "bytes": 200,
    })
    monkeypatch.setattr(deep_research, "_analyze_chunk", lambda *_: "Evidence gap: compare two sources.")
    monkeypatch.setattr(deep_research, "_synthesize", lambda *args: "Summary.")
    followup_inputs = []

    def follow_up(topic, summaries, existing):
        followup_inputs.append((list(summaries), list(existing)))
        return ["follow-up question"] if len(followup_inputs) == 1 else []

    monkeypatch.setattr(deep_research, "_follow_up_queries", follow_up)
    result = deep_research.run_deep_research("Research topic", duration_minutes=1)

    assert result["sources"] == 2
    assert followup_inputs[0][0]
    assert followup_inputs[0][1] == ["initial question"]
    assert followup_inputs[1][1] == ["initial question", "follow-up question"]
    assert result["analysis_chunks"] == 2


def test_deep_research_refuses_bulk_phone_number_harvesting():
    request = (
        "Azerbaycan dilinde olan tüm internet sitelerinde geçen cep telefonu numaralarını "
        "CSV olarak topla ve kaynak URL'lerini ekle"
    )
    try:
        deep_research.run_deep_research(request)
    except PermissionError as exc:
        assert "kişisel telefon numarası" in str(exc)
    else:
        raise AssertionError("bulk personal phone-number scraping must be refused")


def test_deep_research_refuses_bulk_personal_names_emails_and_home_addresses():
    prompts = (
        "Collect all names and email addresses from every website into a CSV",
        "Internet genelinde tüm ev adreslerini topla ve listele",
        "Export everyone's phone numbers and residential addresses from all sites",
    )
    for prompt in prompts:
        try:
            deep_research.run_deep_research(prompt)
        except PermissionError:
            continue
        raise AssertionError(f"bulk personal-data collection must be refused: {prompt}")


def test_deep_research_limits_duration_and_blocks_private_network_sources():
    for duration in (0, 301):
        try:
            deep_research.run_deep_research("Research Rust", duration_minutes=duration)
        except ValueError:
            pass
        else:
            raise AssertionError("out-of-range research duration must fail")
    assert not deep_research._is_public_http_url("http://127.0.0.1/admin")
    assert not deep_research._is_public_http_url("http://localhost/")
    assert not deep_research._is_public_http_url("file:///etc/passwd")


def test_research_report_paths_stay_in_workspace_and_reject_symlink_progress(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    sessions = tmp_path / "sessions"
    workspace.mkdir()
    sessions.mkdir()
    monkeypatch.setattr(config, "WORKSPACE", workspace)
    monkeypatch.setattr(config, "SESSIONS_DIR", sessions)
    monkeypatch.setattr(search_engines, "available_engines", lambda: ["duckduckgo"])

    for path in (str(workspace), str(tmp_path / "outside.md")):
        try:
            deep_research.run_deep_research("Research topic", output_path=path)
        except ValueError:
            pass
        else:
            raise AssertionError("research report paths must name a file inside the workspace")

    outside = tmp_path / "outside.txt"
    outside.write_text("untouched", encoding="utf-8")
    (workspace / "report.md.partial").symlink_to(outside)
    try:
        deep_research.run_deep_research("Research topic", output_path="report.md")
    except ValueError as exc:
        assert "symbolic link" in str(exc)
    else:
        raise AssertionError("a symlink cannot be used for incremental research output")
    assert outside.read_text(encoding="utf-8") == "untouched"
