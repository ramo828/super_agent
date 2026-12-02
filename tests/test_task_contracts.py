import json
import struct
import zlib
from pathlib import Path

import pytest

from super_agent.artifacts import TaskContract, publish_outputs, snapshot_outputs, validate_outputs
from super_agent.cleanup import cleanup_transient_data
from super_agent.graph import dugum, graph_dogrula, graph_yurut
from super_agent.onay import araci_onayla
from super_agent.run_store import RunStore
from super_agent.session import SessionManager
from super_agent.skill_manager import add_skill, prompt_context, select_skills, user_skills
from super_agent.task_context import cleanup_task_root, create_task_root, task_scope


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


def test_skill_metadata_is_persisted_and_used_in_prompt(tmp_path):
    add_skill(
        "focused-image",
        "Generate an image in a bounded task workspace.",
        ["pixel asset"],
        "Render and verify the requested image.",
        directory=tmp_path,
        tools=["dosya_yaz", "komut_calistir"],
        success_criteria=["A validated image file is delivered."],
        excludes=["image analysis only"],
        priority=12,
    )
    skill = user_skills(tmp_path)[0]
    assert skill["tools"] == ["dosya_yaz", "komut_calistir"]
    assert skill["success_criteria"] == ["A validated image file is delivered."]
    assert skill["priority"] == 12
    assert select_skills("pixel asset", directory=tmp_path)[0]["name"] == "focused-image"
    assert "focused-image" not in {
        item["name"] for item in select_skills("pixel asset; image analysis only", directory=tmp_path)
    }
    context = prompt_context([skill])
    assert "A validated image file is delivered." in context
    assert "dosya_yaz" in context
    with pytest.raises(ValueError, match="Kayıtsız araç adları"):
        add_skill(
            "unknown-tool-skill",
            "Reject tools that are not registered.",
            ["unknown tool"],
            "Do not execute tools.",
            directory=tmp_path,
            tools=["not_registered"],
        )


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
