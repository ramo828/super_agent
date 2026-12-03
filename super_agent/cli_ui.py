"""Shared terminal UI primitives for the interactive CLI and agent progress."""
from __future__ import annotations

import difflib
import json
import re
import sys
import threading
import time
from typing import Callable, Sequence

from . import config

_RESET = "\033[0m"
_BOLD = "\033[1m"
_DIM = "\033[2m"
_COLORS = {
    "cyan": "\033[36m",
    "green": "\033[32m",
    "yellow": "\033[33m",
    "red": "\033[31m",
    "magenta": "\033[35m",
    "blue": "\033[34m",
    "white": "\033[97m",
}
_STATUS_LOCK = threading.Lock()
_STATUS_TICK = 0
_CURRENT_STATUS = "Hazır"
_RUN_STATE = threading.local()
THINKING_MAX_CHARS = config.THINKING_MAX_CHARS


class C:
    """Compatibility color constants used by existing CLI code."""

    _enabled = config.CLI_RENK and bool(
        getattr(sys.stdout, "isatty", lambda: False)()
    )
    R = _RESET if _enabled else ""
    B = _BOLD if _enabled else ""
    DIM = _DIM if _enabled else ""
    CYAN = _COLORS["cyan"] if _enabled else ""
    GREEN = _COLORS["green"] if _enabled else ""
    YELLOW = _COLORS["yellow"] if _enabled else ""
    RED = _COLORS["red"] if _enabled else ""
    MAGENTA = _COLORS["magenta"] if _enabled else ""
    BLUE = _COLORS["blue"] if _enabled else ""
    WHITE = _COLORS["white"] if _enabled else ""
    SARI = YELLOW


COMMAND_GROUPS = (
    (
        "Oturum",
        (
            ("/help", "Komutları gruplu yardım ile göster.", "/help"),
            ("/gecmis", "Son konuşma kayıtlarını göster.", "/gecmis"),
            ("/yeni", "Yeni bir oturum başlat.", "/yeni"),
            ("/devam", "Run listesini göster veya bir run'ı sürdür.", "/devam <run_id>"),
            ("/durum", "Model, donanım ve hafıza durumunu göster.", "/durum"),
            ("/temizle", "Seçilen hafıza notlarını temizle.", "/temizle yontem"),
        ),
    ),
    (
        "Proje ve model",
        (
            ("/proje", "Aktif projeyi göster veya seç.", "/proje <ad>"),
            ("/model", "Planner/executor modelini göster veya ayarla.", "/model sec"),
        ),
    ),
    (
        "Skill ve hafıza",
        (
            ("/skills", "Skill kataloğunu ara veya yönet.", "/skills ara <konu>"),
            ("/hafiza", "İlgili yerel hafıza notlarını ara.", "/hafiza <konu>"),
            ("/unut", "Öğrenilmiş notları veya kaynağı sil.", "/unut <kaynak>"),
        ),
    ),
    (
        "Araştırma ve algoritma",
        (
            ("/arastirma", "Kaynakları ara, oku veya derin araştırma başlat.", "/arastirma derin <konu>"),
            ("/oku", "URL veya yerel belgeyi oku.", "/oku <url|dosya>"),
            ("/tara", "Belgeyi tara ve yapılandırılmış özet çıkar.", "/tara <dosya>"),
            ("/algo", "Algoritma atölyesini çalıştır veya geçmişi göster.", "/algo <problem>"),
        ),
    ),
    (
        "Bakım ve eğitim",
        (
            ("/benchmark", "Hızlı veya tam benchmark çalıştır.", "/benchmark [tam]"),
            ("/zeka", "Benchmark geçmişini göster.", "/zeka"),
            ("/egitim", "Doğrulanmış örnekleri yönet veya dışa aktar.", "/egitim disaaktar"),
            ("/hatirlatici", "Yerel hatırlatıcı ekle, listele veya sil.", "/hatirlatici ekle <tarih> | <metin>"),
            ("/ogren", "Son konuşmadan doğrulanabilir hafıza notları çıkar.", "/ogren"),
        ),
    ),
)
COMMAND_NAMES = tuple(
    command
    for _, entries in COMMAND_GROUPS
    for command, _, _ in entries
)
_COMMAND_ALIASES = {
    "/exit", "/quit", "/q", "/cik", "/çık", "/yeni", "/model", "/devam",
}
_SPINNER = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")


def _paint(text: str, color: str, *, bold: bool = False, dim: bool = False, stream=None) -> str:
    stream = stream or sys.stdout
    if not config.CLI_RENK or not getattr(stream, "isatty", lambda: False)():
        return text
    prefix = _COLORS.get(color, "") + (_BOLD if bold else "") + (_DIM if dim else "")
    return f"{prefix}{text}{_RESET}"


def redact_text(value: object, max_chars: int = 4000) -> str:
    text = str(value or "")
    from .learner import _redact_sensitive

    text = _redact_sensitive(text)
    text = re.sub(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}", "Bearer [REDACTED]", text)
    text = re.sub(r"\b(?:gh[pousr]_[A-Za-z0-9_]{12,}|sk-[A-Za-z0-9_-]{16,})\b", "[REDACTED]", text)
    text = re.sub(
        r"(?i)\b(api[_-]?key|access[_-]?token|password|passwd|secret|token|authorization)\b"
        r"(\s*[:=]\s*)(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)",
        r"\1\2[REDACTED]",
        text,
    )
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text)
    return text[:max(0, max_chars)]


def panel(
    title: str,
    content: str | Sequence[str],
    *,
    color: str = "cyan",
    stream=None,
    max_chars: int = 4000,
) -> str:
    stream = stream or sys.stdout
    body = "\n".join(content) if not isinstance(content, str) else content
    body = redact_text(body, max_chars)
    lines = body.splitlines() or [""]
    width = max(36, min(88, max(len(title) + 4, *(len(line) + 2 for line in lines))))
    top = f"┌─ {title} " + "─" * max(0, width - len(title) - 4) + "┐"
    bottom = "└" + "─" * width + "┘"
    rendered = [top, *(f"│ {line[:width - 2].ljust(width - 2)} │" for line in lines), bottom]
    output = "\n".join(_paint(line, color, stream=stream) for line in rendered)
    print(output, file=stream)
    return output


def header(version: str, *, stream=None) -> None:
    stream = stream or sys.stdout
    panel(
        f"Super Agent {version}",
        "Yerel, araç kullanan görev ajanı",
        color="cyan",
        stream=stream,
    )
    print(_paint(
        "/help  /skills  /model  /proje  /durum  /temizle  /devam  /hafiza  /algo",
        "cyan",
        dim=True,
        stream=stream,
    ), file=stream)
    print(_paint("Doğal dille görev ver · /q ile çık", "dim", stream=stream), file=stream)


def input_prompt() -> str:
    return _paint("Siz › ", "blue", bold=True)


def help_text() -> str:
    sections = ["Super Agent komutları"]
    for group, commands in COMMAND_GROUPS:
        sections.append(f"\n{group}")
        for command, description, example in commands:
            sections.append(f"  {command:<14} {description} Örnek: {example}")
    sections.append("\nÇıkış: /q | exit | quit")
    return "\n".join(sections)


def print_help(*, stream=None) -> None:
    panel("Yardım", help_text(), color="cyan", stream=stream, max_chars=8000)


def known_command(raw: str) -> bool:
    base = (raw.strip().split(maxsplit=1) or [""])[0].lower()
    return base in set(COMMAND_NAMES) | _COMMAND_ALIASES


def command_suggestion(raw: str) -> str:
    token = (raw.strip().split(maxsplit=1) or [""])[0].lower()
    options = sorted(set(COMMAND_NAMES) | _COMMAND_ALIASES)
    match = difflib.get_close_matches(token, options, n=1, cutoff=0.48)
    return f"Bilinmeyen komut: {token}. Bunu mu demek istediniz: {match[0]}?" if match else (
        f"Bilinmeyen komut: {token}. Komutları görmek için /help yazın."
    )


def ask_choice(
    title: str,
    options: Sequence[str],
    *,
    default: int,
    details: str | None = None,
    aliases: dict[str, int] | None = None,
    input_fn: Callable[[str], str] | None = None,
    output: Callable[[str], None] | None = None,
    interactive: bool | None = None,
) -> int:
    """Ask a numbered choice; return a 1-based choice, defaulting safely off-TTY."""
    if not options or not 1 <= default <= len(options):
        raise ValueError("A valid default choice is required.")
    reader = input_fn or input
    writer = output or print
    if interactive is None:
        interactive = bool(getattr(sys.stdin, "isatty", lambda: False)())
    writer(_paint(f"{title}:", "yellow", bold=True))
    for index, option in enumerate(options, 1):
        marker = "  ← default" if index == default else ""
        choice = f"  [{index}] {redact_text(option, 240)}{marker}"
        writer(_paint(choice, "green" if index == default else "cyan"))
    if details:
        writer(_paint("  [?] Ayrıntı", "dim", dim=True))
    writer(_paint(f"Seçim [Enter={default}]:", "dim", dim=True))
    if not interactive:
        writer(f"Etkileşimsiz terminal; varsayılan seçildi: [{default}] {options[default - 1]}")
        return default
    normalized_aliases = {key.casefold(): value for key, value in (aliases or {}).items()}
    while True:
        try:
            answer = reader("> ").strip().casefold()
        except (EOFError, OSError):
            return default
        if not answer:
            return default
        if answer == "?" and details:
            panel("Ayrıntı", details, color="yellow", stream=sys.stdout)
            continue
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return int(answer)
        if answer in normalized_aliases and 1 <= normalized_aliases[answer] <= len(options):
            return normalized_aliases[answer]
        writer(f"Geçersiz seçim. 1-{len(options)} girin veya Enter ile varsayılanı seçin.")


def status(message: str | None, *, elapsed: float | None = None, stream=None) -> None:
    global _STATUS_TICK, _CURRENT_STATUS
    stream = stream or sys.stderr
    if message is not None:
        _CURRENT_STATUS = redact_text(message, 220).replace("\n", " ")
    text = _CURRENT_STATUS
    if elapsed is not None:
        text += f" · {_format_elapsed(elapsed)}"
    with _STATUS_LOCK:
        if getattr(stream, "isatty", lambda: False)():
            spinner = _SPINNER[_STATUS_TICK % len(_SPINNER)]
            _STATUS_TICK += 1
            print(f"\r\033[K{_paint(spinner, 'cyan', stream=stream)} {text}", end="", file=stream, flush=True)
        else:
            if message is not None:
                print(f"[status] {text}", file=stream, flush=True)


def clear_status(*, stream=None) -> None:
    stream = stream or sys.stderr
    if getattr(stream, "isatty", lambda: False)():
        print("\r\033[K", end="", file=stream, flush=True)


def plan_list(steps: Sequence[dict], *, stream=None) -> None:
    lines = [
        f"○ {index}. {str(step.get('aciklama', ''))[:160]}"
        for index, step in enumerate(steps, 1)
    ]
    panel("Plan", lines, color="green", stream=stream)


def step_progress(index: int, total: int, description: str, *, succeeded: bool | None = None, stream=None) -> None:
    marker = "▸" if succeeded is None else ("✔" if succeeded else "✖")
    color = "yellow" if succeeded is None else ("green" if succeeded else "red")
    print(_paint(f"{marker} {index}/{total} {redact_text(description, 180)}", color, stream=stream), file=stream or sys.stdout)


def dataset_progress(value: object, *, stream=None) -> bool:
    text = str(value or "")
    decoder = json.JSONDecoder()
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            data, _ = decoder.raw_decode(text[index:])
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(data, dict):
            continue
        state = data.get("state") if isinstance(data.get("state"), dict) else data
        required = ("written", "target", "cursor", "batch_size")
        if any(key in state for key in required):
            status(
                f"Dataset {state.get('written', '?')}/{state.get('target', '?')} · "
                f"cursor={state.get('cursor', '?')} · batch={state.get('batch_size', '?')}",
                stream=stream,
            )
            return True
    return False


def github_progress(value: object, *, stream=None) -> bool:
    text = str(value or "")
    decoder = json.JSONDecoder()
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            data, _ = decoder.raw_decode(text[index:])
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(data, dict):
            continue
        repository = data.get("repository") or data.get("repo")
        branches = data.get("branches")
        commits = data.get("commits")
        details = []
        if repository:
            details.append(str(repository))
        if isinstance(branches, list):
            details.append(f"branches={len(branches)}")
        elif isinstance(data.get("branch_count"), int):
            details.append(f"branches={data['branch_count']}")
        if isinstance(commits, list):
            details.append(f"commits={len(commits)}")
        elif isinstance(data.get("recent_commit_count"), int):
            details.append(f"commits={data['recent_commit_count']}")
        if details:
            status(f"GitHub {' · '.join(details)}", stream=stream)
            return True
    return False


def thinking_enabled(model: str, has_thinking: bool) -> bool:
    override = config.SHOW_THINKING
    if override is not None:
        if override.strip().lower() in {"0", "false", "no", "off"}:
            return False
        if override.strip().lower() in {"1", "true", "yes", "on"}:
            return has_thinking
    return has_thinking or bool(re.search(r"(?:qwen3|deepseek-r1|qwq|gemma4|reason|think)", model or "", re.I))


def thinking_panel(message: dict, model: str, stage: str, *, stream=None) -> bool:
    thinking = (
        (message or {}).get("thinking")
        or (message or {}).get("reasoning")
        or (message or {}).get("reasoning_content")
        or (message or {}).get("_thinking_available")
    )
    if not thinking_enabled(model, bool(thinking)):
        return False
    # Never render model-provided chain-of-thought; show only observable task status.
    safe_stage = redact_text(stage, 180)
    panel(
        "Thinking · safe progress",
        f"Model is analyzing the task. Private reasoning is not displayed.\nCurrent step: {safe_stage}",
        color="magenta",
        stream=stream or sys.stderr,
        max_chars=THINKING_MAX_CHARS,
    )
    return True


def thinking_callback(model: str, stage: str) -> Callable[[], None]:
    last_update = [0.0]

    def update() -> None:
        now = time.monotonic()
        if now - last_update[0] < 0.75:
            return
        last_update[0] = now
        thinking_panel({"_thinking_available": True}, model, stage, stream=sys.stderr)

    return update


def result_card(
    result: str,
    *,
    success: bool,
    elapsed: float | None = None,
    cleanup_status: str = "task-root cleanup checked when applicable",
    stream=None,
) -> None:
    lines = [f"Durum: {'Tamamlandı' if success else 'Başarısız'}"]
    if elapsed is not None:
        lines.append(f"Süre: {_format_elapsed(elapsed)}")
    lines.append(f"Temizlik: {cleanup_status}")
    paths = [line.strip() for line in str(result or "").splitlines() if line.strip()]
    if paths and all(line.startswith(("/", "./", "../")) for line in paths):
        lines.append("Çıktılar:")
        lines.extend(f"  {path}" for path in paths[:12])
    else:
        lines.append(redact_text(result, 1500))
    panel("Sonuç", lines, color="green" if success else "red", stream=stream)


def begin_run() -> None:
    _RUN_STATE.cleanup_status = "temizlik gerekmiyor"


def set_cleanup_status(status_text: str) -> None:
    _RUN_STATE.cleanup_status = redact_text(status_text, 120)


def get_cleanup_status() -> str:
    return getattr(_RUN_STATE, "cleanup_status", "temizlik durumu bilinmiyor")


def _format_elapsed(seconds: float) -> str:
    total = max(0, int(seconds))
    minutes, secs = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"
