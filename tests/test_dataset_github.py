import json
import csv
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from super_agent import artifacts, sandbox, skill_manager
from super_agent import onay
from super_agent.araclar import dataset_collection as dataset
from super_agent.araclar import github_research as github
from super_agent.task_context import (
    activate_task_root,
    cleanup_task_root,
    create_task_root,
    deactivate_task_root,
)
from super_agent.tools import TOOL_MAP


class _Response:
    def __init__(self, value, status=200):
        self.text = json.dumps(value)
        self.status_code = status


def _install_workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox, "workspace_root", lambda: tmp_path)
    return tmp_path


def test_dataset_250_records_runs_five_batches_and_publishes_only_final_file(tmp_path, monkeypatch):
    workspace = _install_workspace(tmp_path, monkeypatch)
    run_id, task_root = create_task_root(workspace)
    activate_task_root(task_root)
    calls = []

    def fake_http(method, url, **kwargs):
        query = parse_qs(urlsplit(url).query)
        offset = int(query["offset"][0])
        limit = int(query["limit"][0])
        calls.append((offset, limit))
        return _Response({
            "data": [{"id": number, "label": f"row-{number}"} for number in range(offset + 1, offset + limit + 1)]
        })

    monkeypatch.setattr(dataset, "safe_http_request", fake_http)
    schema = json.dumps({"id": "integer", "label": "string"})
    started = json.loads(dataset.dataset_baslat(
        target=250,
        batch_size=50,
        schema_json=schema,
        source_url="https://api.example.test/items",
        job_id="records250",
    ))
    assert started["batch_size"] == 50

    for _ in range(5):
        result = json.loads(dataset.dataset_batch_cek("records250"))
        assert result["basarili"] is True
    assert calls == [(0, 50), (50, 50), (100, 50), (150, 50), (200, 50)]

    finished = json.loads(dataset.dataset_bitir("records250"))
    assert finished["basarili"] is True
    assert finished["records"] == 250
    assert finished["temporary_state_removed"] is True
    assert not (workspace / ".super_agent_datasets").exists()

    contract = artifacts.TaskContract((".jsonl",), dataset=True, dataset_target=250)
    validation = artifacts.validate_outputs(
        contract, workspace, artifacts.snapshot_outputs(workspace), task_root=task_root,
    )
    assert validation["basarili"] is True
    assert validation["artifacts"][0]["records"] == 250
    published = artifacts.publish_outputs(validation, contract, workspace, run_id)
    cleanup_task_root(task_root, workspace)
    report = artifacts.evaluate_success_criteria(
        contract, published, cleanup_complete=True, final_paths_only=True,
    )
    deactivate_task_root()

    assert report["criteria_passed"] is True
    final_path = Path(report["artifacts"][0]["path"])
    assert final_path == workspace / "artifacts" / "dataset.jsonl"
    assert final_path.is_file()
    assert not (workspace / ".super_agent_tasks" / run_id).exists()
    assert not list(workspace.rglob("*.py"))
    assert sum(1 for _ in final_path.open(encoding="utf-8")) == 250


def test_dataset_resume_keeps_cursor_and_adapts_batch_size(tmp_path, monkeypatch):
    _install_workspace(tmp_path, monkeypatch)
    requested = []

    def limited_http(method, url, **kwargs):
        query = parse_qs(urlsplit(url).query)
        offset = int(query["offset"][0])
        limit = int(query["limit"][0])
        requested.append((offset, limit))
        if len(requested) == 1:
            raise dataset._RetryableFetchError("HTTP 429")
        return _Response({"data": [{"id": number} for number in range(offset + 1, offset + limit + 1)]})

    monkeypatch.setattr(dataset, "safe_http_request", limited_http)
    schema = json.dumps({"id": "integer"})
    first = json.loads(dataset.dataset_baslat(
        target=4,
        batch_size=2,
        schema_json=schema,
        source_url="https://api.example.test/items",
        job_id="resumable-job",
    ))
    assert first["resumed"] is False
    retry = json.loads(dataset.dataset_batch_cek("resumable-job"))
    assert retry["batches"][0]["retry"] is True
    assert retry["batches"][0]["batch_size"] == 1

    resumed = json.loads(dataset.dataset_baslat(
        target=4,
        batch_size=2,
        schema_json=schema,
        source_url="https://api.example.test/items",
        job_id="resumable-job",
    ))
    assert resumed["resumed"] is True
    assert resumed["cursor"] == 0
    assert resumed["batch_size"] == 1
    next_batch = json.loads(dataset.dataset_batch_cek("resumable-job"))
    assert next_batch["written"] == 1
    assert requested == [(0, 2), (0, 1)]


def test_dataset_deduplicates_by_key_and_rejects_bad_schema(tmp_path, monkeypatch):
    _install_workspace(tmp_path, monkeypatch)

    def duplicate_http(method, url, **kwargs):
        query = parse_qs(urlsplit(url).query)
        offset = int(query["offset"][0])
        return _Response({"data": [{"id": 1}, {"id": 1}] if offset == 0 else [{"id": 2}, {"id": 3}]})

    monkeypatch.setattr(dataset, "safe_http_request", duplicate_http)
    with pytest.raises(ValueError, match="Schema"):
        dataset.dataset_baslat(
            target=3,
            schema_json="[]",
            batch_size=2,
            source_url="https://api.example.test/items",
        )
    with pytest.raises(ValueError, match="personal"):
        dataset._validate_records([{"email": "person@example.test"}], {"email": "string"})
    with pytest.raises(ValueError, match="personal identifiers"):
        dataset._parse_schema('{"full_name":"string"}')

    dataset.dataset_baslat(
        target=3,
        batch_size=2,
        schema_json='{"id":"integer"}',
        source_url="https://api.example.test/items",
        job_id="dedupe-job",
        dedupe_key="id",
    )
    dataset.dataset_batch_cek("dedupe-job")
    dataset.dataset_batch_cek("dedupe-job")
    status = json.loads(dataset.dataset_durum("dedupe-job"))
    assert status["written"] == 3
    assert status["cursor"] == 4


def test_dataset_recovers_an_orphaned_committed_chunk_and_writes_csv(tmp_path, monkeypatch):
    workspace = _install_workspace(tmp_path, monkeypatch)
    dataset.dataset_baslat(
        target=2,
        schema_json='{"id":"integer","meta":"object"}',
        batch_size=2,
        job_id="csv-resume",
        output_format="csv",
    )
    directory = dataset._job_dir("csv-resume")
    chunk = directory / "chunks" / "chunk-00000000.json"
    chunk.write_text(json.dumps({
        "fetched": 1,
        "next_cursor": 1,
        "exhausted": False,
        "records": [{"id": 1, "meta": {"x": 1}}],
    }), encoding="utf-8")
    resumed = json.loads(dataset.dataset_durum("csv-resume"))
    assert resumed["written"] == 1
    assert resumed["cursor"] == 1

    dataset.dataset_append("csv-resume", '[{"id":2,"meta":{"x":2}}]')
    final = json.loads(dataset.dataset_bitir("csv-resume"))
    assert final["basarili"] is True
    with Path(final["final_path"]).open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [row["id"] for row in rows] == ["1", "2"]
    assert json.loads(rows[1]["meta"]) == {"x": 2}
    assert not (workspace / ".super_agent_datasets").exists()


def test_github_tools_are_registered_and_bound_to_public_repo_scope(monkeypatch):
    repo_info = {
        "name": "super_agent",
        "full_name": "ramo828/super_agent",
        "description": "agent",
        "default_branch": "main",
        "stargazers_count": 1,
        "topics": ["agents"],
        "size": 20,
        "archived": False,
        "license": {"spdx_id": "MIT"},
        "html_url": "https://github.com/ramo828/super_agent",
    }

    def fake_http(method, url, **kwargs):
        if url.endswith("/readme"):
            return _Response({"encoding": "base64", "content": "IyBUZXN0Cg=="})
        return _Response(repo_info)

    monkeypatch.setattr(github, "safe_http_request", fake_http)
    result = json.loads(github.github_repo_bilgi("ramo828/super_agent"))
    assert result["default_branch"] == "main"
    assert result["untrusted_external_data"] is True
    assert {"github_ara", "github_clone", "github_branch_listele", "github_commit_log",
            "github_diff", "github_dosya_oku"} <= TOOL_MAP.keys()
    assert skill_manager.load_skill("github-research")["name"] == "github-research"


def test_github_clone_is_task_root_only_shallow_and_does_not_run_repository_code(tmp_path, monkeypatch):
    workspace = _install_workspace(tmp_path, monkeypatch)
    _, task_root = create_task_root(workspace)
    activate_task_root(task_root)
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if "clone" in command:
            target = Path(command[-1])
            (target / ".git").mkdir(parents=True)
            return subprocess.CompletedProcess(command, 0, "", "filtered")
        return subprocess.CompletedProcess(command, 0, "main\n", "")

    monkeypatch.setattr(github.shutil, "which", lambda _: "/usr/bin/git")
    monkeypatch.setattr(github.subprocess, "run", fake_run)
    monkeypatch.setattr(github, "_api_get", lambda *args, **kwargs: {"size": 20, "default_branch": "main"})
    result = json.loads(github.github_clone("ramo828/super_agent", depth=20))
    assert result["basarili"] is True
    assert result["code_execution"] is False
    assert "--depth" in calls[0] and "20" in calls[0]
    assert "--no-recurse-submodules" in calls[0]
    assert "https://github.com/ramo828/super_agent.git" in calls[0]
    assert not any("build" in command or "install" in command for command in calls)
    cleanup_task_root(task_root, workspace)
    deactivate_task_root()
    assert not (workspace / ".super_agent_tasks").joinpath(task_root.name).exists()


def test_github_code_search_returns_only_bounded_file_paths(tmp_path, monkeypatch):
    workspace = _install_workspace(tmp_path, monkeypatch)
    _, task_root = create_task_root(workspace)
    activate_task_root(task_root)
    directory = task_root / "github" / "owner_repo"
    directory.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(directory)], check=True)
    source = directory / "source.txt"
    source.write_text("needle and confidential source text\n", encoding="utf-8")
    subprocess.run(["git", "add", "source.txt"], cwd=directory, check=True)
    result = json.loads(github.github_ara(
        "needle", search_type="code", repository="owner/repo", limit=1,
    ))
    assert result["matching_files"] == ["source.txt"]
    assert "confidential source text" not in json.dumps(result)
    cleanup_task_root(task_root, workspace)
    deactivate_task_root()


def test_github_repository_parser_rejects_non_github_targets():
    with pytest.raises(ValueError, match="public GitHub"):
        github._repository("https://example.com/owner/repo")
    with pytest.raises(ValueError, match="public GitHub"):
        github._repository("../owner/repo")


def test_planner_includes_dataset_batch_plan_and_resume_fields():
    dataset_plan = __import__("super_agent.planner", fromlist=["plan_gorev_sozlesmesi"]).plan_gorev_sozlesmesi(
        "Collect dataset target=250 batch_size=50; resume job_id=run42",
        {"extensions": [".jsonl"], "dataset": True, "dataset_target": 250},
    )
    assert dataset_plan["nihai_artifact"]["planned_batches"] == 5
    assert dataset_plan["resume_from"]["dataset_job_id"] == "run42"
    assert dataset_plan["execution_strategy"]["checkpoint_after_each_batch"] is True
    github_plan = __import__("super_agent.planner", fromlist=["plan_gorev_sozlesmesi"]).plan_gorev_sozlesmesi(
        "Clone github.com/ramo828/super_agent and summarize branches and commits"
    )
    assert github_plan["execution_strategy"]["commit_log_limit"] == 20
    assert "repository" in github_plan["resume_from"]


def test_new_skill_playbooks_have_required_fields_and_registered_tools():
    required = {
        "dataset-collection", "github-research", "embedded-esp", "tinyml-tflite",
        "lvgl-ui", "flutter-dart", "python-automation", "edu-content",
        "git-workflow", "security-iot-basic",
    }
    for name in required:
        skill = skill_manager.load_skill(name)
        assert skill is not None
        assert skill["triggers"] and skill["success_criteria"]
        assert skill["anti_patterns"] and skill["cleanup_rules"] and skill["instructions"]
        assert set(skill["tools"]) <= TOOL_MAP.keys()


def test_scoped_research_and_dataset_progress_do_not_repeat_approval(tmp_path, monkeypatch):
    _install_workspace(tmp_path, monkeypatch)
    monkeypatch.setenv("SUPER_AGENT_PERMISSION_MODE", "workspace-auto")
    monkeypatch.setattr(onay, "_APPROVED_GITHUB_REPOSITORIES", set())
    onay.register_github_repository_scope("ramo828/super_agent")
    assert onay.araci_onayla(
        "github_commit_log",
        {"repository": "ramo828/super_agent"},
        require_human=True,
    ) is None
    monkeypatch.setattr(onay, "_APPROVED_DATASET_JOBS", set())
    onay.register_dataset_scope("approved-job")
    assert onay.araci_onayla(
        "dataset_batch_cek",
        {"job_id": "approved-job"},
        require_human=True,
    ) is None
    assert onay.araci_onayla(
        "github_commit_log",
        {"repository": "other/repository"},
        require_human=True,
    )
    assert not onay._approved_external_scope(
        "github_ara",
        {"search_type": "repositories", "repository": "ramo828/super_agent"},
    )
