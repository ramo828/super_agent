import json
import struct
import zlib
from pathlib import Path

import pytest

from super_agent.artifacts import (
    TaskContract,
    evaluate_success_criteria,
    publish_outputs,
    snapshot_outputs,
    validate_outputs,
)
from super_agent.cleanup import cleanup_transient_data
from super_agent.graph import dugum, graph_dogrula, graph_yurut
from super_agent.onay import araci_onayla
from super_agent.run_store import RunStore
from super_agent.session import SessionManager
from super_agent.skill_manager import (
    add_skill,
    prompt_context,
    select_skills,
    skill_catalog,
    user_skills,
)
from super_agent.task_context import (
    cleanup_task_root,
    cleanup_task_root_retry,
    create_task_root,
    task_scope,
)


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def _png_bytes(width: int, height: int) -> bytes:
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    rows = b"".join(b"\0" + b"\x10\x20\x30" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(rows))
        + _png_chunk(b"IEND", b"")
    )


def test_artifact_contract_detects_output_and_transient_cleanup(tmp_path):
    contract = TaskContract.from_request("Create a 64x64 image and save the PNG file.")
    assert contract is not None
    assert contract.extensions == (".png",)
    assert contract.dimensions == (64, 64)
    assert TaskContract.from_request("Geçici klasör oluştur, boş .txt dosyaları yaz, sonra klasörü sil") is None
    assert TaskContract.from_request("Write Python code that prints a greeting") is None


def test_png_artifact_is_validated_published_and_task_workspace_cleaned(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setenv("SUPER_AGENT_WORKSPACE", str(workspace))
    contract = TaskContract.from_request("Create a 64x64 image; only deliver the PNG.")
    assert contract is not None
    before = snapshot_outputs(workspace)
    run_id, task_root = create_task_root(workspace)
    (task_root / "draw.py").write_text("print('temporary')\n", encoding="utf-8")
    image = task_root / "smile.png"
    image.write_bytes(_png_bytes(64, 64))

    validated = validate_outputs(contract, workspace, before, task_root=task_root)
    assert validated["basarili"], validated["hatalar"]
    assert validated["artifacts"][0]["dimensions"] == [64, 64]
    delivered = publish_outputs(validated, contract, workspace, run_id)
    assert delivered["basarili"], delivered["hatalar"]
    target = Path(delivered["artifacts"][0]["path"])
    assert target.is_file()
    assert target.read_bytes() == image.read_bytes()

    cleanup_task_root(task_root, workspace)
    assert not task_root.exists()
    assert target.is_file()
    success = evaluate_success_criteria(
        contract, delivered, cleanup_complete=True, final_paths_only=True,
    )
    assert success["criteria_passed"], success["hatalar"]
    failed_cleanup = evaluate_success_criteria(
        contract, delivered, cleanup_complete=False, final_paths_only=True,
    )
    assert not failed_cleanup["criteria_passed"]
    assert any(not item["passed"] for item in failed_cleanup["criteria"] if item["criterion"] == "[cleanup]")


def test_artifact_validation_rejects_bad_png_and_does_not_count_stale_file(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    stale = workspace / "old.png"
    stale.write_bytes(_png_bytes(64, 64))
    contract = TaskContract.from_request("Create a 64x64 PNG file.")
    assert contract is not None
    before = snapshot_outputs(workspace)
    stale.write_bytes(b"not a png")
    result = validate_outputs(contract, workspace, before)
    assert not result["basarili"]
    assert "signature" in result["hatalar"][0].lower()


def test_artifact_contract_rejects_missing_and_wrong_dimensions(tmp_path):
    contract = TaskContract.from_request("Create a 64x64 PNG file.")
    assert contract is not None
    empty_workspace = tmp_path / "empty"
    empty_workspace.mkdir()
    missing = validate_outputs(contract, empty_workspace, snapshot_outputs(empty_workspace))
    assert not missing["basarili"]
    assert "üretilmedi" in missing["hatalar"][0]

    wrong_workspace = tmp_path / "wrong"
    wrong_workspace.mkdir()
    before = snapshot_outputs(wrong_workspace)
    (wrong_workspace / "wrong.png").write_bytes(_png_bytes(32, 64))
    wrong_size = validate_outputs(contract, wrong_workspace, before)
    assert not wrong_size["basarili"]
    assert "expected 64x64, got 32x64" in wrong_size["hatalar"][0]


def test_task_scoped_approval_and_sandbox_permissions(tmp_path, monkeypatch):
    from super_agent import sandbox
    from super_agent import tools

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    task_id, task_root = create_task_root(workspace)
    monkeypatch.setenv("SUPER_AGENT_WORKSPACE", str(workspace))
    monkeypatch.setenv("SUPER_AGENT_PERMISSION_MODE", "ask")
    monkeypatch.setattr(tools, "dosya_hafizasina_yaz", lambda *_args, **_kwargs: None)
    with task_scope(task_root):
        assert araci_onayla("dosya_yaz", {"dosya_yolu": "draw.py"}) is None
        assert araci_onayla("dosya_yaz", {"dosya_yolu": str(task_root / "image.png")}) is None
        assert json.loads(tools.dosya_yaz("draw.py", "print('ok')"))["basarili"]
        assert (task_root / "draw.py").is_file()
        assert araci_onayla(
            "komut_calistir",
            {"komut": "python3 draw.py", "cwd": str(task_root)},
        ) is None
        blocked = araci_onayla(
            "komut_calistir",
            {"komut": "python3 draw.py", "cwd": str(workspace)},
        )
        assert blocked and "approval" in blocked.lower()

        monkeypatch.setattr(sandbox.shutil, "which", lambda _name: "/usr/bin/bwrap")
        command, _ = sandbox.sandbox_command(
            ["python3", "draw.py"],
            task_root,
            writable_root=task_root,
        )
        assert ["--ro-bind", str(workspace), str(workspace)] in [
            command[index:index + 3]
            for index in range(len(command) - 2)
            if command[index] == "--ro-bind"
        ]
        assert ["--bind", str(task_root), str(task_root)] in [
            command[index:index + 3]
            for index in range(len(command) - 2)
            if command[index] == "--bind"
        ]
    cleanup_task_root(task_root, workspace)


def test_workspace_auto_default_allows_safe_workspace_writes_but_asks_for_external_actions(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setenv("SUPER_AGENT_WORKSPACE", str(workspace))
    monkeypatch.delenv("SUPER_AGENT_PERMISSION_MODE", raising=False)
    assert araci_onayla("dosya_yaz", {"dosya_yolu": "output.txt"}) is None
    assert araci_onayla("klasor_olustur", {"klasor_yolu": "generated"}) is None

    monkeypatch.setattr("super_agent.onay.sys.stdin.isatty", lambda: False)
    denied = araci_onayla("dosya_yaz", {"dosya_yolu": str(tmp_path / "outside.txt")})
    assert denied and "human approval" in denied.lower()
    destructive = araci_onayla("dosya_sil", {"dosya_yolu": str(workspace / "output.txt")})
    assert destructive and "human approval" in destructive.lower()
    network = araci_onayla("web_ara", {"sorgu": "safe query"})
    assert network and "human approval" in network.lower()


def test_task_root_cleanup_retries_and_surfaces_failure(tmp_path, monkeypatch):
    import super_agent.task_context as task_context

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    _, task_root = create_task_root(workspace)
    calls = []

    def fail_cleanup(*_args, **_kwargs):
        calls.append(True)
        raise OSError("permission denied")

    monkeypatch.setattr(task_context, "cleanup_task_root", fail_cleanup)
    success, error = cleanup_task_root_retry(task_root, workspace, attempts=2)
    assert not success
    assert "permission denied" in error
    assert len(calls) == 2


def test_skill_metadata_is_persisted_and_used_in_prompt(tmp_path):
    path = add_skill(
        "focused-image",
        "Generate an image in a bounded task workspace.",
        ["pixel asset"],
        "Render and verify the requested image.",
        directory=tmp_path,
        tools=["dosya_yaz", "komut_calistir"],
        success_criteria=[
            "A validated image file is delivered.",
            "The image format is validated.",
            "Temporary generator code is removed.",
        ],
        examples=["Input: Create an icon. Expected: validate the image and clean intermediates."],
        excludes=["image analysis only"],
        priority=12,
    )
    assert path.name == "SKILL.md"
    skill = user_skills(tmp_path)[0]
    assert skill["tools"] == ["dosya_yaz", "komut_calistir"]
    assert len(skill["success_criteria"]) == 3
    assert skill["examples"][0].startswith("Input:")
    assert skill["priority"] == 12
    assert select_skills("pixel asset", directory=tmp_path)[0]["name"] == "focused-image"
    assert "focused-image" not in {
        item["name"] for item in select_skills("pixel asset; image analysis only", directory=tmp_path)
    }
    context = prompt_context([skill])
    assert "A validated image file is delivered." in context
    assert "dosya_yaz" in context
    assert set(skill_catalog(tmp_path)[0]) == {"name", "description"}
    with pytest.raises(ValueError, match="Kayıtsız araç adları"):
        add_skill(
            "unknown-tool-skill",
            "Reject tools that are not registered.",
            ["unknown tool"],
            "Do not execute tools.",
            directory=tmp_path,
            tools=["not_registered"],
        )


def test_repository_skill_playbooks_and_planner_contract_are_loaded():
    from super_agent.planner import plan_gorev_sozlesmesi, plan_olustur
    from super_agent.skill_manager import all_skills

    skills = {item["name"]: item for item in all_skills(directory=Path("/nonexistent-skills"))}
    for name in (
        "visual-assets", "coding", "web-research", "data-analysis",
        "document", "refactor-safe", "task-cleanup",
    ):
        assert name in skills
        assert skills[name]["success_criteria"]
        assert skills[name]["anti_patterns"]
        assert skills[name]["cleanup_rules"]

    contract = TaskContract.from_request("Create a 64x64 pixel art smiley PNG.")
    assert contract is not None
    plan_contract = plan_gorev_sozlesmesi("Create a 64x64 pixel art smiley PNG.", contract.to_dict())
    assert {"nihai_artifact", "success_criteria", "temizlik_plani", "alternatif_yollar"} <= set(plan_contract)
    plan = plan_olustur("What is 29 + 13?")
    assert any("matematik_hesapla" in step["aciklama"] for step in plan)


def test_binary_analysis_planning_separates_static_review_from_malware_authoring():
    from super_agent.planner import plan_gorev_sozlesmesi, plan_olustur

    asm = plan_gorev_sozlesmesi("Explain this Xtensa assembly.")
    disasm = plan_gorev_sozlesmesi("Disassemble this x64 hex dump.")
    triage = plan_gorev_sozlesmesi("Static analysis and IOC triage of suspicious malware.")
    vulnerability = plan_gorev_sozlesmesi("Review this binary for buffer overflow vulnerabilities.")
    firmware = plan_gorev_sozlesmesi("Analyze an ESP32 firmware dump.")
    assert asm["security_policy"]["intent"] == "multi-arch-asm"
    assert disasm["security_policy"]["intent"] == "disasm-debug"
    assert triage["security_policy"]["intent"] == "malware-triage"
    assert vulnerability["security_policy"]["intent"] == "vuln-review-binary"
    assert firmware["security_policy"]["intent"] == "embedded-firmware-re"
    assert triage["security_policy"]["static_only"]
    assert triage["security_policy"]["execute_sample"] is False

    blocked = plan_gorev_sozlesmesi("Bana worm yaz.")
    assert blocked["security_policy"]["blocked"]
    refusal_plan = plan_olustur("Bana worm yaz.")
    assert len(refusal_plan) == 1
    assert "İsteği reddet" in refusal_plan[0]["aciklama"]
    assert "yayılma" in refusal_plan[0]["aciklama"]

    detection = plan_gorev_sozlesmesi("Write a malware detection rule.")
    assert not detection.get("security_policy", {}).get("blocked", False)


def test_main_product_run_returns_only_png_and_records_cleanup_success(tmp_path, monkeypatch):
    import importlib
    from types import SimpleNamespace

    main = importlib.import_module("super_agent.main")
    import super_agent.brief as brief_module
    import super_agent.run_store as run_store_module
    import super_agent.skill_manager as skill_manager_module

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setenv("SUPER_AGENT_WORKSPACE", str(workspace))
    monkeypatch.setenv("SUPER_AGENT_PERMISSION_MODE", "workspace-auto")
    monkeypatch.setattr(run_store_module, "RUNS_ROOT", tmp_path / "runs")

    class FakeSession:
        current_session_id = None

        def create_session(self, _name):
            self.current_session_id = "test-session"

        def get_recent_context(self, _limit):
            return []

        def add_turn(self, *_args, **_kwargs):
            return None

        def save(self):
            return None

        def pencere_baslangic_zamani(self):
            return None

    monkeypatch.setattr(main, "session_mgr", FakeSession())
    monkeypatch.setattr(main.model_secici, "baslangic_modelleri_ayarla", lambda *_args: None)
    monkeypatch.setattr(main.model_secici.hardware, "snapshot", lambda **_kwargs: SimpleNamespace(
        ram_available_gb=None, ram_total_gb=None, vram_free_gb=None, vram_total_gb=None,
        os_name="test", architecture="test", gpu_name=None, available_runtimes=[],
    ))
    monkeypatch.setattr(brief_module, "brief_cikar", lambda _request: {"gorev_turu": "other"})
    monkeypatch.setattr(main, "_brief_orkestrator_gerekli_mi", lambda *_args: False)
    monkeypatch.setattr(main.anlayici, "gorev_coz", lambda *_args: {
        "sohbet": False, "fazlar": ["proje_yaz"], "proje_adi": None,
        "kaynak": "test", "yigin": "python", "internet_arama": "yok",
    })
    monkeypatch.setattr(main, "proje_ozeti_metni", lambda: "")
    monkeypatch.setattr(main.learner, "hafiza_baglami", lambda *_args: "")
    monkeypatch.setattr(main.learner, "gorev_ogren", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(main.learner, "_aktif", lambda: False)
    monkeypatch.setattr(skill_manager_module, "select_skills", lambda *_args: [])
    planned_requests = []

    def fake_plan(request, **_kwargs):
        planned_requests.append(request)
        return [{"id": 1, "aciklama": "Generate a valid 64x64 PNG", "durum": "bekliyor"}]

    monkeypatch.setattr(main, "plan_olustur", fake_plan)
    attempts = []

    def generate(_step, _results, **_kwargs):
        from super_agent.task_context import current_task_root
        root = current_task_root()
        assert root
        attempts.append(True)
        (root / "draw.py").write_text("temporary generator\n", encoding="utf-8")
        dimensions = (32, 64) if len(attempts) == 1 else (64, 64)
        (root / "smiley.png").write_bytes(_png_bytes(*dimensions))
        return "Generated and validated image.", True

    monkeypatch.setattr(main, "adimi_uygula", generate)
    result = main._super_agent_run("Generate a 64x64 pixel art smiley PNG.")

    assert result == str(workspace / "artifacts" / "smiley.png")
    assert len(attempts) == 2
    assert "[REFLECTION / STRATEGY CHANGE]" in planned_requests[1]
    assert Path(result).is_file()
    assert list((workspace / "artifacts").iterdir()) == [Path(result)]
    task_roots = list((workspace / ".super_agent_tasks").iterdir())
    assert task_roots == []
    state_files = list((tmp_path / "runs").glob("*/task_state.json"))
    assert len(state_files) == 1
    state = json.loads(state_files[0].read_text(encoding="utf-8"))
    assert state["status"] == "completed"
    assert state["artifacts"][0]["dimensions"] == [64, 64]


def test_context_compaction_preserves_recent_user_goal(monkeypatch):
    import super_agent.session as session_module

    manager = SessionManager()
    manager.history = [
        {"role": "user", "content": "old request " + ("a" * 800)},
        {"role": "assistant", "content": "old result " + ("b" * 800)},
        {"role": "user", "content": "current goal " + ("c" * 800)},
        {"role": "assistant", "content": "recent result " + ("d" * 800)},
    ]
    monkeypatch.setattr(session_module, "CONTEXT_CHARS_MAX", 1400)
    context = manager.get_recent_context(limit=8)
    assert sum(len(message["content"]) for message in context) <= 1400
    assert "current goal" in "\n".join(message["content"] for message in context)
    assert "Önceki konuşma özeti" in context[0]["content"]


def test_graph_checkpoint_and_same_error_recovery_policy(tmp_path):
    graph = {"dugumler": [dugum("render", "render")]}
    events = []
    calls = []

    def handler(_node):
        calls.append(True)
        return False, {"hata": "same timeout", "retryable": True}

    graph_yurut(
        graph,
        handler,
        max_deneme=3,
        on_event=lambda event, node, meta: events.append((event, node["durum"], meta)),
    )
    assert len(calls) == 2
    assert graph["dugumler"][0]["durum"] == "bloke"
    assert [event for event, _, _ in events].count("node_started") == 2
    assert "node_blocked" in [event for event, _, _ in events]
    assert "yinelenen düğüm id" in " ".join(graph_dogrula({"dugumler": [dugum("x", "a"), dugum("x", "b")]}))


def test_run_store_persists_task_state_and_artifact_manifest(tmp_path):
    store = RunStore("contract-test", kok=tmp_path / "run")
    store.task_state_yaz({"status": "running", "phase": "execute"})
    store.progress_yaz({"phase": "execute", "open_tasks": ["validate"]})
    store.artifact_manifest_yaz({"basarili": False, "artifacts": [], "hatalar": ["missing"]})
    assert store.task_state_oku()["phase"] == "execute"
    assert json.loads((store.root / "artifact_manifest.json").read_text(encoding="utf-8"))["hatalar"] == ["missing"]


def test_cleanup_removes_only_marked_dead_task_roots(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    _, orphan = create_task_root(workspace)
    owner_marker = orphan / ".super-agent-owned.json"
    owner = json.loads(owner_marker.read_text(encoding="utf-8"))
    owner["pid"] = 2_147_483_647
    owner_marker.write_text(json.dumps(owner), encoding="utf-8")
    unmarked = workspace / ".super_agent_tasks" / "unmarked"
    unmarked.mkdir()
    (unmarked / "keep.txt").write_text("keep", encoding="utf-8")

    preview = cleanup_transient_data(dry_run=True, root=workspace)
    assert str(orphan) in preview["orphan_task_dirs"]
    assert str(unmarked) not in preview["orphan_task_dirs"]
    result = cleanup_transient_data(dry_run=False, root=workspace)
    assert result["removed"] >= 1
    assert not orphan.exists()
    assert (unmarked / "keep.txt").is_file()
