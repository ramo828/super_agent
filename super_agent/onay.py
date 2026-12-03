"""Onay seviyeleri ve eylem sınıfları (2.12.0)."""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import shlex
import sys
import tempfile
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

from . import cli_ui


class EylemSinifi(str, Enum):
    OKU = "oku"
    CALISMA_YAZ = "calisma_yaz"
    AG = "ag"
    SISTEMI_DEGISTIR = "sistemi_degistir"
    INDIRILEN_KOD = "indirilen_kod"


def siniflandir(eylem: str, yol: str | None = None, run_root: Path | None = None) -> EylemSinifi:
    e = (eylem or "").lower()
    if any(k in e for k in ("crontab", "schtasks", "launchctl", "systemctl", "apt install", "pip install -g")):
        return EylemSinifi.SISTEMI_DEGISTIR
    if any(k in e for k in ("curl | sh", "wget | sh", "chmod +x", "indirilen")):
        return EylemSinifi.INDIRILEN_KOD
    if any(k in e for k in ("http://", "https://", "web_ara", "web_getir")):
        return EylemSinifi.AG
    if yol and run_root:
        try:
            Path(yol).resolve().relative_to(Path(run_root).resolve())
            return EylemSinifi.CALISMA_YAZ
        except ValueError:
            # proje veya jobs altında mı?
            s = str(Path(yol).resolve())
            if "/super_agent_jobs/" in s or s.startswith(str(Path.cwd())):
                return EylemSinifi.CALISMA_YAZ
            return EylemSinifi.SISTEMI_DEGISTIR
    return EylemSinifi.OKU


def onay_gerekli_mi(sinif: EylemSinifi) -> bool:
    return sinif in (
        EylemSinifi.CALISMA_YAZ, EylemSinifi.AG,
        EylemSinifi.SISTEMI_DEGISTIR, EylemSinifi.INDIRILEN_KOD,
    )


_YAZMA_ARACLARI = {
    "dosya_yaz", "metin_degistir", "dosya_sil", "klasor_olustur", "dosya_tasi",
    "dosya_kopyala", "csv_yaz", "belge_olustur", "pdf_olustur", "skill_olustur",
    "arayuz_ve_yapi_benzeri_kur",
    "dataset_append", "dataset_bitir",
}
_AG_ARACLARI = {
    "web_ara", "web_getir", "http_istek", "http_istek_stdlib", "dosya_indir",
    "public_asset_indir", "site_url_envanteri", "derin_arastirma_yurut",
    "izinli_dosya_indir", "site_url_listesi", "dokuman_tara",
}
_SUREC_ARACLARI = {"komut_calistir", "surec_baslat", "surec_durdur", "surec_girdi_gonder"}
_GUVENLI_AG_ARACLARI = {
    "web_ara", "web_getir", "derin_arastirma_yurut", "izinli_dosya_indir", "site_url_listesi",
}
_SENSOR_ARACLARI = {
    "adb_ekran_goruntusu", "adb_logcat_ve_crash", "adb_tanilama", "tarayici_ekran_goruntusu",
}
_SISTEM_ARACLARI = {
    "adb_apk_yukle_ve_test", "adb_ui_etkilesim", "debugger_calistir", "proje_tani_ve_test_et",
    "sql_analiz_ve_test",
}
_KALICI_ARACLAR = {"makale_ogren", "ogren", "skill_ekle", "unut"}
_OKU_ARACLARI = {
    "adb_cihazlar_ve_bilgi", "belge_oku", "dosya_ara", "dosya_oku",
    "farkli_renk_olasiligi", "fastboot_cihazlari_listele", "git_durum_ve_diff",
    "hafiza_durumu", "hata_ayikla_cikti", "hatirla", "hatirlatici_listele", "kod_ara",
    "matematik_hesapla", "mevcut_dosyalari_listele", "ortam_ve_arac_kontrol",
    "resim_analiz_et", "skills_listesi", "skill_detayi", "surec_durum", "surec_log",
    "dataset_durum",
}
_OTURUM_IZINLERI: set[str] = set()
_APPROVED_DATASET_JOBS: set[str] = set()
_APPROVED_GITHUB_REPOSITORIES: set[str] = set()

_DATASET_NETWORK_TOOLS = {"dataset_baslat", "dataset_batch_cek"}
_DATASET_LOCAL_TOOLS = {"dataset_append", "dataset_bitir", "dataset_durum"}
_GITHUB_TOOLS = {
    "github_ara", "github_repo_bilgi", "github_clone", "github_branch_listele",
    "github_commit_log", "github_diff", "github_dosya_oku",
}
_SCOPED_PUBLIC_NETWORK_TOOLS = _GITHUB_TOOLS | {"dataset_batch_cek"}


def _eylem_imzasi(ad: str, args: dict) -> str:
    canonical = json.dumps({"tool": ad, "args": args}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _kalici_izin_yolu() -> Path:
    return Path.home() / ".super_agent" / "approval_allowlist.json"


def _kalici_izin_var_mi(signature: str) -> bool:
    path = _kalici_izin_yolu()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return False
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"Approval allowlist could not be read: {exc}") from exc
    return isinstance(data, list) and signature in data


def _kalici_izin_ekle(signature: str) -> None:
    path = _kalici_izin_yolu()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            data = []
        if not isinstance(data, list):
            raise ValueError("Approval allowlist must contain a JSON list.")
        if signature not in data:
            data.append(signature)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
            json.dump(data, tmp)
            tmp.flush()
            os.fsync(tmp.fileno())
            temporary = Path(tmp.name)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"Approval allowlist could not be updated: {exc}") from exc


def _tool_type(tool: str, args: dict) -> str:
    if tool in _AG_ARACLARI or tool in _DATASET_NETWORK_TOOLS or tool in _GITHUB_TOOLS:
        return "network"
    if tool.startswith("tarayici_"):
        return "network"
    if tool.startswith("re_") or tool in _SISTEM_ARACLARI:
        return "system"
    if tool in _SENSOR_ARACLARI:
        return "sensor"
    if tool in _KALICI_ARACLAR:
        return "persistent"
    if tool in _SUREC_ARACLARI:
        return "command"
    if tool in _YAZMA_ARACLARI:
        return "write"
    if tool.startswith(("ekran_", "ses_")):
        return "sensor"
    if tool.startswith("zamanlama_"):
        return "system"
    if tool.startswith(("hatirlatici_", "hatırlatıcı_")) and tool != "hatirlatici_listele":
        return "persistent"
    if tool in _OKU_ARACLARI:
        return "read"
    return "system"


def _onay_detaylari(tool: str, kind: str, args: dict) -> dict:
    paths = [
        str(args[key])
        for key in ("dosya_yolu", "kaynak", "hedef", "yol", "cikti_yolu", "cwd", "klasor_yolu")
        if args.get(key)
    ]
    return {
        "tool": tool,
        "action": kind,
        "command": args.get("komut"),
        "paths": paths,
        "url": args.get("url"),
        "query": args.get("sorgu") or args.get("query") or args.get("q"),
        "name": args.get("ad") or args.get("name"),
        "schedule": args.get("ifade"),
        "script": args.get("script_yolu"),
        "repository": args.get("repository"),
        "job_id": args.get("job_id"),
    }


def register_dataset_scope(job_id: str) -> None:
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", job_id or ""):
        _APPROVED_DATASET_JOBS.add(job_id)


def register_github_repository_scope(repository: str) -> None:
    slug = (repository or "").strip().removeprefix("https://github.com/").removesuffix(".git").strip("/")
    if re.fullmatch(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}", slug):
        _APPROVED_GITHUB_REPOSITORIES.add(slug.casefold())


def _approved_external_scope(tool: str, args: dict) -> bool:
    if tool in _DATASET_NETWORK_TOOLS:
        return str(args.get("job_id") or "") in _APPROVED_DATASET_JOBS
    if tool in _GITHUB_TOOLS:
        if tool == "github_ara" and (
            args.get("search_type", "repositories") == "repositories"
            or not args.get("repository")
        ):
            return False
        repository = (str(args.get("repository") or "").strip()
                      .removeprefix("https://github.com/").removesuffix(".git").strip("/"))
        return repository.casefold() in _APPROVED_GITHUB_REPOSITORIES
    return False


def _owned_dataset_job(tool: str, args: dict) -> bool:
    if tool not in _DATASET_LOCAL_TOOLS:
        return False
    job_id = str(args.get("job_id") or "")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", job_id):
        return False
    from .sandbox import workspace_root

    root = workspace_root().resolve()
    jobs = root / ".super_agent_datasets"
    job = jobs / job_id
    state = job / "state.json"
    if jobs.is_symlink() or job.is_symlink() or state.is_symlink() or not state.is_file():
        return False
    try:
        data = json.loads(state.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("job_id") == job_id


def _task_scoped_action(tool: str, kind: str, args: dict) -> bool:
    """Allow only run-owned writes and bounded local commands in the isolated task directory."""
    from .task_context import current_task_root
    from .sandbox import workspace_root

    task_root = current_task_root()
    if not task_root:
        return False
    task_root = Path(task_root)
    if task_root.is_symlink():
        return False
    task_root = Path(task_root).resolve()
    marker = task_root / ".super-agent-owned.json"
    if marker.is_symlink() or not marker.is_file():
        return False
    try:
        owner = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if (
        not isinstance(owner, dict)
        or owner.get("run_id") != task_root.name
        or not re.fullmatch(r"[0-9a-f]{32}", task_root.name)
    ):
        return False

    if kind in {"write", "read"} and _owned_dataset_job(tool, args):
        return True

    if kind == "write":
        target = next(
            (args.get(key) for key in ("dosya_yolu", "yol", "cikti_yolu", "hedef", "klasor_yolu") if args.get(key)),
            None,
        )
        if not target:
            return False
        path = Path(str(target)).expanduser()
        if not path.is_absolute():
            path = task_root / path
        try:
            path.resolve().relative_to(task_root)
            return True
        except ValueError:
            return False

    if kind != "command" or tool != "komut_calistir":
        return False
    cwd = Path(str(args.get("cwd") or task_root)).expanduser()
    if not cwd.is_absolute():
        cwd = task_root / cwd
    try:
        cwd.resolve().relative_to(task_root)
    except ValueError:
        return False

    command = str(args.get("komut") or "").strip()
    if not command or re.search(r"[;&|<>`\n]|\$\(", command):
        return False
    try:
        tokens = shlex.split(command)
    except ValueError:
        return False
    if not tokens or Path(tokens[0]).name not in {
        "python", "python3", "pytest", "ruff", "node", "npm", "go", "cargo",
        "rustc", "javac", "java", "make", "cmake",
    }:
        return False
    if "-c" in tokens or any(token in {"install", "upgrade", "publish"} for token in tokens):
        return False
    from .guvenlik import komut_tehlikeli_mi
    return komut_tehlikeli_mi(command) is None


def _workspace_scoped_write(tool: str, kind: str, args: dict) -> bool:
    if kind != "write" or tool in {"dosya_sil", "dosya_tasi", "dosya_kopyala", "skill_ekle"}:
        return False
    from .guvenlik import yol_guvenli
    from .sandbox import workspace_root

    keys = ("dosya_yolu", "yol", "cikti_yolu", "hedef", "klasor_yolu")
    targets = [args.get(key) for key in keys if args.get(key)]
    if not targets:
        return False
    root = workspace_root().resolve()
    try:
        for value in targets:
            path = Path(str(value)).expanduser()
            if not path.is_absolute():
                path = root / path
            cursor = path
            while cursor != root and cursor.parent != cursor:
                if cursor.is_symlink():
                    return False
                cursor = cursor.parent
            resolved = path.resolve()
            resolved.relative_to(root)
            yol_guvenli(resolved, yazma=True)
    except (OSError, PermissionError, ValueError):
        return False
    return True


_SCOPE_COMMANDS = {"nmap", "airodump-ng", "aireplay-ng", "airmon-ng", "tcpdump"}
_NMAP_VALUE_OPTIONS = {
    "-D", "-e", "-g", "-iL", "-iR", "-oA", "-oG", "-oN", "-oX", "-p",
    "-S", "--data-length", "--exclude", "--excludefile", "--interface",
    "--max-rate", "--min-rate", "--proxies", "--script", "--script-args",
    "--source-ip", "--source-port", "--top-ports",
}


def _scope_tokens() -> list[str]:
    raw = os.getenv("SUPER_AGENT_NETWORK_SCOPE")
    if raw is not None:
        return [value.strip() for value in raw.split(",") if value.strip()]
    path = Path(os.getenv(
        "SUPER_AGENT_NETWORK_SCOPE_FILE",
        str(Path.home() / ".super_agent" / "network_scope.json"),
    )).expanduser()
    try:
        if path.is_symlink():
            return ["<invalid-scope-file>"]
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        return ["<invalid-scope-file>"]
    values = data.get("targets") if isinstance(data, dict) else data
    if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
        return ["<invalid-scope-file>"]
    return [value.strip() for value in values if value.strip()]


def _scope_is_valid(scope: list[str]) -> bool:
    for entry in scope:
        try:
            ipaddress.ip_network(entry, strict=False)
            continue
        except ValueError:
            if "/" in entry or entry.casefold() == "any":
                return False
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}", entry):
                return False
    return True


def _target_in_scope(target: str, scope: list[str]) -> bool:
    value = target.strip().strip("[]").rstrip(".")
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        address = None
    for entry in scope:
        try:
            network = ipaddress.ip_network(entry, strict=False)
        except ValueError:
            if address is None and value.casefold() == entry.rstrip(".").casefold():
                return True
        else:
            if address is not None and address in network:
                return True
    return False


def _scope_targets(tool: str, args: dict) -> tuple[list[str] | None, str | None]:
    if tool == "re_dinamik_iz":
        return [], "dynamic reverse execution cannot enforce destination scope and is disabled"
    if tool not in _SUREC_ARACLARI:
        return None, None
    command = str((args or {}).get("komut") or "").strip()
    if not command:
        return None, None
    try:
        tokens = shlex.split(command)
    except ValueError:
        return [], "command could not be parsed safely"
    matches = [
        (index, Path(token).name)
        for index, token in enumerate(tokens)
        if Path(token).name in _SCOPE_COMMANDS
    ]
    if not matches:
        return None, None
    if len(matches) != 1 or re.search(r"[;&|<>`\n]|\$\(", command):
        return [], "complex shell commands cannot be scope-validated"
    index, executable = matches[0]
    if executable == "nmap":
        targets = []
        cursor = index + 1
        while cursor < len(tokens):
            token = tokens[cursor]
            if token in _NMAP_VALUE_OPTIONS:
                cursor += 2
                continue
            if token.startswith("-"):
                cursor += 1
                continue
            targets.append(token)
            cursor += 1
        return (targets, None) if targets else ([], "nmap target is missing or indirect")
    if executable == "tcpdump":
        for cursor, token in enumerate(tokens[index + 1:], index + 1):
            if token == "-i" and cursor + 1 < len(tokens):
                return [tokens[cursor + 1]], None
            if token.startswith("-i") and len(token) > 2:
                return [token[2:]], None
        return [], "tcpdump interface is missing"
    return [], f"{executable} has no supported target parser and is disabled"


def _scope_audit(tool: str, targets: list[str], decision: str, reason: str) -> None:
    path = Path.home() / ".super_agent" / "security_audit.jsonl"
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.is_symlink():
        raise OSError("Security audit directory must not be a symlink.")
    flags = os.O_APPEND | os.O_CREAT | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags, 0o600)
    try:
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "tool": tool,
            "targets": targets,
            "decision": decision,
            "reason": reason,
        }
        os.write(descriptor, (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))
    finally:
        os.close(descriptor)


def araci_onayla(tool: str, args: dict, *, require_human: bool = False) -> str | None:
    """Enforce the human permission mode at execution time, independent of model arguments."""
    mode = os.getenv("SUPER_AGENT_PERMISSION_MODE", "workspace-auto").strip().lower()
    if mode not in {"read-only", "ask", "auto-edit", "workspace-auto", "full-auto"}:
        return f"Unknown SUPER_AGENT_PERMISSION_MODE: {mode}"
    kind = _tool_type(tool, args or {})
    targets, parse_error = _scope_targets(tool, args or {})
    if targets is not None:
        scope = _scope_tokens()
        out_of_scope = [target for target in targets if not _target_in_scope(target, scope)]
        reason = parse_error or (
            "scope is empty" if not scope else
            "configured scope contains an invalid entry" if not _scope_is_valid(scope) else
            "target is outside the configured scope" if out_of_scope else
            "scope matches; explicit human approval is still required"
        )
        try:
            _scope_audit(
                tool,
                targets,
                "blocked" if parse_error or not scope or not _scope_is_valid(scope) or out_of_scope else "scope_pass",
                reason,
            )
        except OSError as exc:
            return f"Security scope audit failed; offensive action denied: {exc}"
        if parse_error or not scope or not _scope_is_valid(scope) or out_of_scope:
            return f"Network scope check failed: {reason}."
        if mode not in {"ask", "workspace-auto"}:
            return "Scoped offensive commands require explicit human approval in ask mode."
        if not sys.stdin.isatty():
            return "Scoped offensive commands require interactive human approval; action denied."
        answer = cli_ui.ask_choice(
            "Kapsamlı ağ eylemi için onay",
            ["İzin ver (bir kez)", "Reddet"],
            default=2,
            details=json.dumps({"tool": tool, "targets": targets}, ensure_ascii=False, indent=2),
            aliases={"y": 1, "n": 2},
        )
        decision = "human_approval_granted" if answer == 1 else "human_approval_denied"
        try:
            _scope_audit(tool, targets, decision, "explicit human response")
        except OSError as exc:
            return f"Security scope audit failed; offensive action denied: {exc}"
        return None if answer == 1 else "Human approval denied for scoped offensive action."
    if kind == "read":
        return None
    if mode == "read-only":
        return f"Permission mode read-only blocks {kind} action {tool}."
    if mode == "workspace-auto" and _owned_dataset_job(tool, args or {}):
        return None
    if (
        mode == "workspace-auto"
        and kind == "network"
        and tool in _SCOPED_PUBLIC_NETWORK_TOOLS
        and _approved_external_scope(tool, args or {})
    ):
        return None
    if require_human:
        if not sys.stdin.isatty():
            return f"Tainted external data requires interactive human approval for {tool}; action denied."
        answer = cli_ui.ask_choice(
            "Güvenilmeyen dış veriden sonra yeni onay gerekiyor",
            ["İzin ver (bir kez)", "Reddet"],
            default=2,
            details=json.dumps(_onay_detaylari(tool, kind, args or {}), ensure_ascii=False, indent=2),
            aliases={"y": 1, "n": 2},
        )
        return None if answer == 1 else f"Human approval denied for tainted-context action {tool}."
    if mode in {"ask", "workspace-auto"} and _task_scoped_action(tool, kind, args or {}):
        return None
    if mode == "auto-edit":
        if kind == "write":
            from .sandbox import workspace_root
            target = args.get("dosya_yolu") or args.get("yol") or args.get("cikti_yolu")
            if target:
                try:
                    Path(str(target)).expanduser().resolve().relative_to(workspace_root())
                    return None
                except ValueError:
                    return f"auto-edit permits workspace writes only; blocked path: {target}"
        return f"Permission mode auto-edit blocks {kind} action {tool}."
    if mode == "workspace-auto":
        if _workspace_scoped_write(tool, kind, args or {}):
            return None
        if not sys.stdin.isatty():
            return f"Human approval required for {tool}; non-interactive execution is denied."
        answer = cli_ui.ask_choice(
            "Güvenli görev kapsamı dışındaki işlem için onay",
            ["İzin ver (bir kez)", "Reddet"],
            default=2,
            details=json.dumps(_onay_detaylari(tool, kind, args or {}), ensure_ascii=False, indent=2),
            aliases={"y": 1, "n": 2},
        )
        return None if answer == 1 else f"Human approval denied for {tool}."
    if mode == "full-auto":
        if kind in {"write", "command"} or tool in _GUVENLI_AG_ARACLARI:
            return None
        return f"full-auto only permits sandboxed actions and bounded public web tools; blocked {kind} action {tool}."

    signature = _eylem_imzasi(tool, args or {})
    if signature in _OTURUM_IZINLERI or _kalici_izin_var_mi(signature):
        return None
    if not sys.stdin.isatty():
        return f"Human approval required for {tool}; non-interactive execution is denied."

    answer = cli_ui.ask_choice(
        "İnsan onayı gerekiyor",
        ["İzin ver (bir kez)", "Bu oturumda izin ver", "Kalıcı izin ver", "Reddet"],
        default=4,
        details=json.dumps(_onay_detaylari(tool, kind, args or {}), ensure_ascii=False, indent=2),
        aliases={"y": 1, "s": 2, "p": 3, "n": 4},
    )
    if answer == 1:
        return None
    if answer == 2:
        _OTURUM_IZINLERI.add(signature)
        return None
    if answer == 3:
        _kalici_izin_ekle(signature)
        return None
    return f"Human approval denied for {tool}."


def yol_hapiste_mi(yol: Path, izinli: list[Path]) -> bool:
    r = yol.resolve()
    for kok in izinli:
        try:
            r.relative_to(kok.resolve())
            return True
        except ValueError:
            continue
    return False
