import contextlib
import io
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from super_agent import anlayici, config, finetune, hardware
from super_agent.cleanup import cleanup_transient_data


def test_cleanup_preserves_learning_and_user_data():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        sessions = root / "sessions"
        runs = root / "runs"
        cache = root / "package" / "__pycache__"
        sessions.mkdir()
        research = sessions / "research" / "rust"
        research.mkdir(parents=True)
        corpus = research / "sources.jsonl"
        corpus.write_text('{"url":"https://example.org","content":"learned data"}\n', encoding="utf-8")
        (runs / "old-run" / "out").mkdir(parents=True)
        cache.mkdir(parents=True)

        preserved = (
            "knowledge.db", "benchmark_history.json", "benchmark_cross_domain_2026-12-01.jsonl",
            "project_memory.json", "strateji_skor.json", "reminders.db", "hardware_profile.json",
            "finetune.jsonl", "custom_dataset.jsonl", "notes.json",
        )
        for name in preserved:
            (sessions / name).write_text("preserve", encoding="utf-8")
        (sessions / "e420183a.json").write_text("transcript", encoding="utf-8")
        (sessions / "e420183a.log.jsonl").write_text("transcript", encoding="utf-8")
        (sessions / "aktif_proje.json").write_text("stale pointer", encoding="utf-8")
        (runs / "old-run" / "out" / "result.txt").write_text("run", encoding="utf-8")
        (cache / "module.pyc").write_bytes(b"cache")

        preview = cleanup_transient_data(dry_run=True, root=root)
        assert preview["removed"] == 0
        assert (sessions / "e420183a.json").exists()
        assert (runs / "old-run").exists()

        result = cleanup_transient_data(dry_run=False, root=root)
        assert result["removed"] == 5
        assert not (sessions / "e420183a.json").exists()
        assert not (sessions / "e420183a.log.jsonl").exists()
        assert not (sessions / "aktif_proje.json").exists()
        assert not (runs / "old-run").exists()
        assert not cache.exists()
        assert all((sessions / name).exists() for name in preserved)
        assert corpus.read_text(encoding="utf-8").startswith('{"url":"https://example.org"')


def test_hardware_snapshot_persists_static_profile():
    with tempfile.TemporaryDirectory() as directory:
        profile = Path(directory) / "hardware_profile.json"
        with (
            patch.object(hardware.config, "HARDWARE_PROFILE_FILE", profile),
            patch.object(hardware, "_read_ram", return_value=(16.0, 8.0)),
            patch.object(hardware, "_read_nvidia", return_value=("test GPU", 4.0, 3.5)),
            patch.object(hardware, "_runtime_inventory", return_value=("python3", "perl", "bash")),
            patch.object(hardware.platform, "system", return_value="TestOS"),
            patch.object(hardware.platform, "release", return_value="1.0"),
            patch.object(hardware.platform, "machine", return_value="x86_64"),
            patch.object(hardware.os, "cpu_count", return_value=8),
            patch.object(hardware, "_SNAPSHOT_CACHE", None),
        ):
            current = hardware.snapshot(refresh=True)
        saved = json.loads(profile.read_text(encoding="utf-8"))
    assert current.os_name == saved["os_name"] == "TestOS"
    assert saved["ram_total_gb"] == 16.0
    assert saved["gpu_name"] == "test GPU"
    assert saved["available_runtimes"] == ["python3", "perl", "bash"]
    assert "hostname" not in saved and "username" not in saved


def test_multilanguage_stack_detection_and_explicit_conflict():
    assert anlayici.yigin_tespit("Python ile küçük araç yaz") == ["python"]
    assert anlayici.yigin_tespit("Ruby ile küçük araç yaz") == ["ruby"]
    assert anlayici.yigin_tespit("Perl ile küçük araç yaz") == ["perl"]
    assert anlayici.yigin_tespit("Bash ile küçük araç yaz") == ["shell"]
    assert anlayici.yigin_tespit("Python kullanma, Ruby ile yaz") == ["ruby"]
    assert anlayici.yigin_tespit(
        "Python kullan ve Python kullanma\n\nKullanıcı tercihi: Python. Bu tercih çelişkiyi çözer."
    ) == ["python"]
    assert anlayici.gorev_cakismasi("Python kullan ve Python kullanma")
    assert anlayici.gorev_cakismasi("internetten araştır ama offline kal")
    assert anlayici.gorev_cakismasi("Python kullanma, Ruby ile yaz") is None
    assert anlayici.internet_modu(
        "internetten araştır ama offline kal\n\nKullanıcı tercihi: evet. Bu tercih çelişkiyi çözer."
    ) == "zorunlu"
    assert anlayici.internet_modu(
        "internetten araştır ama offline kal\n\nKullanıcı tercihi: hayır. Bu tercih çelişkiyi çözer."
    ) == "yok"


def test_direct_task_call_surfaces_unresolved_conflict():
    import importlib

    main = importlib.import_module("super_agent.main")
    assert main._super_agent_run("Ruby ile yaz ama Ruby kullanma").startswith("Seçim gerekiyor:")


def test_perl_runtime_is_required_but_compile_hooks_are_not_run():
    import importlib

    verifier = importlib.import_module("super_agent.verifier")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "main.pl").write_text("print 2 + 3;\n", encoding="utf-8")
        listing = json.dumps({"ogeler": [{"yol": "main.pl", "tip": "dosya"}]})
        with patch.object(verifier, "mevcut_dosyalari_listele", return_value=listing), \
                patch.object(verifier.shutil, "which", return_value=None):
            missing = verifier.coklu_dil_dogrula(root, derin=False)
        assert missing["durum"] == "ortam_eksik"
        assert "perl" in missing["ortam_eksik"]

        with patch.object(verifier, "mevcut_dosyalari_listele", return_value=listing), \
                patch.object(verifier.shutil, "which", return_value="/usr/bin/perl"):
            available = verifier.coklu_dil_dogrula(root, derin=False)
        assert available["durum"] == "gecti"
        assert any("perl -c" in warning for warning in available["uyarilar"])


def test_cli_pretrain_export_uses_verified_jsonl_exporter():
    import importlib

    main = importlib.import_module("super_agent.main")
    with tempfile.TemporaryDirectory() as directory:
        destination = Path(directory) / "training.jsonl"
    called = {}

    def fake_export(path=None):
        called["path"] = path
        return destination, 3

    output = io.StringIO()
    with patch.object(finetune, "export_jsonl", fake_export), \
            patch.object(sys, "argv", ["super_agent", "--pretrain-export", str(destination)]), \
            contextlib.redirect_stdout(output):
        main._cli_argv()
    assert called["path"] == destination
    assert "3 doğrulanmış örnek" in output.getvalue()


def test_module_entrypoint_routes_cli_flags_without_starting_chat():
    for option in ("--help", "--version"):
        result = subprocess.run(
            [sys.executable, "-B", "-m", "super_agent", option],
            cwd=config.PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        assert "Super Agent" in result.stdout


def test_cleanup_rejects_external_configured_runs_directory():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "project"
        root.mkdir()
        outside = Path(directory) / "runs"
        outside.mkdir()
        with patch.object(config, "PROJECT_ROOT", root), \
                patch.object(config, "SESSIONS_DIR", root / "sessions"), \
                patch.object(config, "RUNS_DIR", outside):
            try:
                cleanup_transient_data(dry_run=True)
            except ValueError as exc:
                assert "project root" in str(exc)
            else:
                raise AssertionError("external runs directories must not be cleaned")
