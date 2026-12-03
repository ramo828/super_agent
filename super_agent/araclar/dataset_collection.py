"""Resumable, schema-checked collection of public JSON datasets."""
from __future__ import annotations

import csv
import json
import math
import os
import re
import sqlite3
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .. import config
from ..registry import arac
from ..safe_http import SafeHTTPError, request as safe_http_request

_LOCK = threading.RLock()
_JOB_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}$")
_FIELD = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
_PERSONAL_FIELD = re.compile(
    r"(?:^|_)(?:name|names|full_?name|first_?name|last_?name|email|phone|mobile|address|"
    r"username|user_?id|contact|postal_?code)(?:_|$)",
    re.I,
)
_EMAIL_VALUE = re.compile(r"(?<![\w.+-])[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}(?![\w.-])", re.I)
_PHONE_VALUE = re.compile(r"(?<!\w)\+?(?:\d[\s().-]*){10,15}(?!\w)")
_TYPES = {"string", "integer", "number", "boolean", "object", "array", "any"}
_MAX_TARGET = 1_000_000
_MAX_BATCH = 1_000
_MAX_SCHEMA_FIELDS = 100
_MAX_JOB_BYTES = 128 * 1024 * 1024


def dataset_collection_requested(request: str) -> bool:
    text = (request or "").casefold()
    has_dataset = bool(re.search(r"\b(?:dataset|data\s+set|veri\s+seti|toplu\s+veri)\b", text))
    has_action = bool(re.search(
        r"\b(?:collect|scrape|download|create|generate|export|resume|collecting|"
        r"topla|indir|oluştur|olustur|üret|uret|devam\s+et|batch|target)\b",
        text,
    ))
    return has_dataset and has_action


class _RetryableFetchError(RuntimeError):
    pass


def _workspace() -> Path:
    from ..sandbox import workspace_root

    return workspace_root().resolve()


def _jobs_root() -> Path:
    root = _workspace() / ".super_agent_datasets"
    if root.is_symlink():
        raise ValueError(f"Dataset job directory must not be a symlink: {root}")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.resolve().parent != _workspace():
        raise ValueError("Dataset job directory escaped the workspace.")
    return root


def _job_dir(job_id: str) -> Path:
    if not _JOB_ID.fullmatch(job_id or ""):
        raise ValueError("job_id must use 1-48 letters, digits, underscores, or hyphens.")
    root = _jobs_root()
    candidate = root / job_id
    if candidate.is_symlink():
        raise ValueError("Dataset job directory must not be a symlink.")
    if candidate.exists() and candidate.resolve().parent != root:
        raise ValueError("Dataset job directory escaped the workspace.")
    return candidate


def _state_path(directory: Path) -> Path:
    return directory / "state.json"


def _atomic_json(path: Path, value: dict) -> None:
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, prefix=".state-", delete=False,
        ) as stream:
            json.dump(value, stream, ensure_ascii=False, separators=(",", ":"))
            stream.flush()
            os.fsync(stream.fileno())
            temporary = Path(stream.name)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()


def _save_state(directory: Path, state: dict) -> None:
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    _atomic_json(_state_path(directory), state)
    _update_run_progress(state)


def _update_run_progress(state: dict) -> None:
    from ..task_context import current_task_root

    task_root = current_task_root()
    if task_root is None:
        return
    run_root = Path(config.RUNS_DIR) / task_root.name
    if not (run_root / "task_state.json").is_file():
        return
    from ..run_store import RunStore

    store = RunStore(run_id=task_root.name)
    current = store.task_state_oku() or {}
    if current.get("status") != "running":
        return
    progress = {
        "job_id": state["job_id"],
        "status": state["status"],
        "target": state["target"],
        "written": state["written"],
        "cursor": state["cursor"],
        "batch_size": state["batch_size"],
        "errors": (state.get("errors") or [])[-3:],
    }
    current["dataset_progress"] = progress
    current["phase"] = "collect"
    current["updated_at"] = time.time()
    store.task_state_yaz(current)
    store.progress_yaz({
        "phase": "collect",
        "completed": [f"Collected {state['written']}/{state['target']} records; cursor={state['cursor']}"],
        "open_tasks": (
            ["validate final dataset", "remove resumable job state"]
            if state["written"] >= state["target"] or state.get("exhausted")
            else ["continue from the saved cursor", "validate and finalize the dataset"]
        ),
    })


def _load_state(job_id: str) -> tuple[Path, dict]:
    directory = _job_dir(job_id)
    state_file = _state_path(directory)
    if not state_file.is_file() or state_file.is_symlink():
        raise FileNotFoundError(f"Dataset job not found or invalid: {job_id}")
    state = json.loads(state_file.read_text(encoding="utf-8"))
    if not isinstance(state, dict) or state.get("job_id") != job_id:
        raise ValueError("Dataset job state is invalid.")
    _recover_orphan_chunks(directory, state)
    return directory, state


def _parse_schema(schema_json: str) -> dict[str, str]:
    try:
        raw = json.loads(schema_json)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("schema_json must be a JSON object mapping field names to types.") from exc
    if not isinstance(raw, dict) or not 1 <= len(raw) <= _MAX_SCHEMA_FIELDS:
        raise ValueError(f"Schema must contain 1-{_MAX_SCHEMA_FIELDS} fields.")
    schema = {}
    for field, kind in raw.items():
        if not isinstance(field, str) or not _FIELD.fullmatch(field):
            raise ValueError(f"Invalid dataset field name: {field!r}")
        if _PERSONAL_FIELD.search(field):
            raise ValueError(f"Bulk collection of personal identifiers is not supported: {field}")
        if not isinstance(kind, str) or kind.lower() not in _TYPES:
            raise ValueError(f"Unsupported type for {field}: {kind!r}")
        schema[field] = kind.lower()
    return schema


def _contains_personal_data(value) -> bool:
    if isinstance(value, str):
        return bool(_EMAIL_VALUE.search(value) or _PHONE_VALUE.search(value))
    if isinstance(value, dict):
        return any(
            _PERSONAL_FIELD.search(str(key)) or _contains_personal_data(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_contains_personal_data(item) for item in value)
    return False


def _validate_records(records: list, schema: dict[str, str]) -> list[dict]:
    if not isinstance(records, list):
        raise ValueError("Dataset records must be a JSON array.")
    normalized = []
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ValueError(f"Record {index} must be a JSON object.")
        try:
            json.dumps(record, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Record {index} contains a non-standard JSON value.") from exc
        missing = [field for field in schema if field not in record]
        if missing:
            raise ValueError(f"Record {index} is missing required fields: {', '.join(missing)}")
        clean = {}
        for field, kind in schema.items():
            value = record[field]
            if _PERSONAL_FIELD.search(field) or _contains_personal_data(value):
                raise ValueError(f"Record {index} contains a personal contact identifier.")
            valid = (
                kind == "any"
                or (kind == "string" and isinstance(value, str))
                or (kind == "integer" and isinstance(value, int) and not isinstance(value, bool))
                or (
                    kind == "number"
                    and isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and (not isinstance(value, float) or math.isfinite(value))
                )
                or (kind == "boolean" and isinstance(value, bool))
                or (kind == "object" and isinstance(value, dict))
                or (kind == "array" and isinstance(value, list))
            )
            if not valid:
                raise ValueError(f"Record {index} field {field!r} does not match schema type {kind}.")
            clean[field] = value
        normalized.append(clean)
    return normalized


def _validate_source(source_url: str) -> str:
    parsed = urlsplit(source_url.strip())
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ValueError("Dataset sources must be public HTTPS JSON endpoints.")
    if parsed.username or parsed.password or parsed.fragment:
        raise ValueError("Dataset source URLs cannot contain credentials or fragments.")
    for key, _ in parse_qsl(parsed.query, keep_blank_values=True):
        if re.search(r"token|secret|password|api[_-]?key|authorization", key, re.I):
            raise ValueError("Credentials in dataset source query parameters are not allowed.")
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path or "/", parsed.query, ""))


def _chunks_dir(directory: Path) -> Path:
    path = directory / "chunks"
    if path.is_symlink():
        raise ValueError("Dataset chunks path must not be a symlink.")
    path.mkdir(mode=0o700, exist_ok=True)
    return path


def _chunk_path(directory: Path, number: int) -> Path:
    return _chunks_dir(directory) / f"chunk-{number:08d}.json"


def _dedupe_database(directory: Path) -> Path:
    return directory / "dedupe.sqlite3"


def _insert_dedupe_keys(directory: Path, state: dict, records: list[dict]) -> None:
    key_field = state.get("dedupe_key")
    if not key_field:
        return
    with sqlite3.connect(_dedupe_database(directory)) as connection:
        connection.execute("CREATE TABLE IF NOT EXISTS seen (key TEXT PRIMARY KEY)")
        connection.executemany(
            "INSERT OR IGNORE INTO seen(key) VALUES (?)",
            (
                (json.dumps(record[key_field], ensure_ascii=False, sort_keys=True),)
                for record in records if record.get(key_field) is not None
            ),
        )


def _unique_records(directory: Path, state: dict, records: list[dict]) -> list[dict]:
    key_field = state.get("dedupe_key")
    if not key_field:
        return records
    if key_field not in state["schema"]:
        raise ValueError(f"dedupe_key must be a field in the schema: {key_field}")
    unique = []
    batch_keys = set()
    with sqlite3.connect(_dedupe_database(directory)) as connection:
        connection.execute("CREATE TABLE IF NOT EXISTS seen (key TEXT PRIMARY KEY)")
        for record in records:
            value = record.get(key_field)
            if value is None:
                unique.append(record)
                continue
            key = json.dumps(value, ensure_ascii=False, sort_keys=True)
            if key in batch_keys or connection.execute(
                "SELECT 1 FROM seen WHERE key = ?", (key,),
            ).fetchone():
                continue
            batch_keys.add(key)
            unique.append(record)
    return unique


def _recover_orphan_chunks(directory: Path, state: dict) -> None:
    for temporary in directory.glob(".state-*"):
        if temporary.is_file() and not temporary.is_symlink():
            temporary.unlink()
    chunks = directory / "chunks"
    if chunks.is_dir() and not chunks.is_symlink():
        for temporary in chunks.glob(".chunk-*"):
            if temporary.is_file() and not temporary.is_symlink():
                temporary.unlink()
    changed = False
    chunk_number = int(state.get("chunk_count", 0))
    while True:
        path = _chunk_path(directory, chunk_number)
        if not path.exists():
            break
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Invalid dataset chunk: {path.name}")
        chunk = json.loads(path.read_text(encoding="utf-8"))
        records = _validate_records(chunk.get("records"), state["schema"])
        state["written"] = int(state.get("written", 0)) + len(records)
        state["bytes_written"] = int(state.get("bytes_written", 0)) + path.stat().st_size
        state["cursor"] = int(chunk["next_cursor"])
        state["exhausted"] = bool(chunk.get("exhausted"))
        _insert_dedupe_keys(directory, state, records)
        chunk_number += 1
        state["chunk_count"] = chunk_number
        changed = True
    if changed:
        _save_state(directory, state)


def _commit_batch(
    directory: Path,
    state: dict,
    fetched: int,
    records: list[dict],
    next_cursor: int,
    exhausted: bool,
) -> None:
    accepted = _unique_records(directory, state, records)
    chunk = {
        "fetched": fetched,
        "next_cursor": next_cursor,
        "exhausted": bool(exhausted),
        "records": accepted,
    }
    encoded = json.dumps(chunk, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    current_bytes = int(state.get("bytes_written", 0))
    if current_bytes + len(encoded) > _MAX_JOB_BYTES:
        raise ValueError("Dataset job exceeded the 128 MiB collection limit.")
    target = _chunk_path(directory, int(state["chunk_count"]))
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            "wb", dir=target.parent, prefix=".chunk-", delete=False,
        ) as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
            temporary = Path(stream.name)
        os.replace(temporary, target)
        _insert_dedupe_keys(directory, state, accepted)
        state["written"] += len(accepted)
        state["bytes_written"] = current_bytes + len(encoded)
        state["cursor"] = next_cursor
        state["chunk_count"] += 1
        state["exhausted"] = bool(exhausted)
        state["status"] = "exhausted" if exhausted and state["written"] < state["target"] else "collecting"
        _save_state(directory, state)
    finally:
        if temporary and temporary.exists():
            temporary.unlink()


def _items(payload, items_key: str) -> list:
    if isinstance(payload, list):
        return payload
    value = payload
    for segment in items_key.split("."):
        if not isinstance(value, dict) or segment not in value:
            raise ValueError(f"Response does not contain items_key {items_key!r}.")
        value = value[segment]
    if not isinstance(value, list):
        raise ValueError(f"Response value at {items_key!r} is not an array.")
    return value


def _page_url(state: dict, batch_size: int) -> str:
    parsed = urlsplit(state["source_url"])
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query[state["limit_param"]] = str(batch_size)
    if state["pagination"] == "page":
        query[state["page_param"]] = str(state["cursor"])
    else:
        query[state["offset_param"]] = str(state["cursor"])
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), ""))


def _safe_result(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)


@arac(
    "Start or resume a public JSON dataset job. State and chunks are persisted in the workspace until dataset_bitir.",
    grup="dataset",
    anahtar=("dataset", "dataset collection", "veri seti", "toplu veri", "jsonl", "csv oluştur"),
    parametreler={
        "target": "Maximum unique records to collect (1-1,000,000)",
        "batch_size": "Requested records per page; bounded by model_capacity and remaining target",
        "model_capacity": "Optional maximum records handled in one model turn",
        "schema_json": "JSON object mapping required field names to string/integer/number/boolean/object/array/any",
        "source_url": "Optional public HTTPS JSON endpoint; must not contain credentials",
        "job_id": "Optional stable identifier used to resume after interruption",
        "output_format": "csv or jsonl",
        "pagination": "offset or page pagination",
        "items_key": "Dot-separated JSON key containing the records array",
        "dedupe_key": "Optional schema field used to drop duplicate records",
    },
)
def dataset_baslat(
    target: int,
    schema_json: str,
    batch_size: int = 0,
    source_url: str = "",
    job_id: str = "",
    output_format: str = "jsonl",
    pagination: str = "offset",
    items_key: str = "data",
    limit_param: str = "limit",
    offset_param: str = "offset",
    page_param: str = "page",
    dedupe_key: str = "",
    output_name: str = "",
    model_capacity: int = 0,
) -> str:
    with _LOCK:
        if not 1 <= int(target) <= _MAX_TARGET:
            raise ValueError(f"target must be between 1 and {_MAX_TARGET}.")
        capacity = int(model_capacity or batch_size)
        requested_batch = int(batch_size or capacity)
        if not 1 <= capacity <= _MAX_BATCH:
            raise ValueError(f"model_capacity or batch_size must be between 1 and {_MAX_BATCH}.")
        if not 1 <= requested_batch <= _MAX_BATCH:
            raise ValueError(f"batch_size must be between 1 and {_MAX_BATCH}.")
        if output_format.lower() not in {"csv", "jsonl"}:
            raise ValueError("output_format must be csv or jsonl.")
        if pagination not in {"offset", "page"}:
            raise ValueError("pagination must be offset or page.")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", items_key.replace(".", "_")):
            raise ValueError("items_key must contain only simple JSON object keys.")
        for name in (limit_param, offset_param, page_param):
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,39}", name):
                raise ValueError("Pagination parameter names must be simple identifiers.")
        schema = _parse_schema(schema_json)
        if dedupe_key and dedupe_key not in schema:
            raise ValueError("dedupe_key must be a field in schema_json.")
        normalized_source = _validate_source(source_url) if source_url.strip() else ""
        stable_id = job_id.strip() or uuid.uuid4().hex
        directory = _job_dir(stable_id)
        state_file = _state_path(directory)
        if state_file.exists():
            directory, state = _load_state(stable_id)
            expected = (int(target), schema, output_format.lower(), normalized_source)
            actual = (
                state["target"], state["schema"], state["output_format"], state["source_url"],
            )
            if expected != actual:
                raise ValueError("Existing job settings differ; resume with the original target, schema, format, and source.")
            if state.get("status") in {"completed", "cleanup_failed"}:
                raise ValueError("This job is already finished or needs cleanup; use a new job_id.")
            if normalized_source:
                from ..onay import register_dataset_scope

                register_dataset_scope(stable_id)
            return _safe_result({
                "basarili": True,
                "job_id": stable_id,
                "status": state["status"],
                "target": state["target"],
                "written": state["written"],
                "cursor": state["cursor"],
                "batch_size": state["batch_size"],
                "resumed": True,
            })

        directory.mkdir(mode=0o700, parents=False, exist_ok=False)
        _chunks_dir(directory)
        initial_cursor = 1 if pagination == "page" else 0
        state = {
            "schema_version": 1,
            "job_id": stable_id,
            "status": "collecting",
            "target": int(target),
            "written": 0,
            "cursor": initial_cursor,
            "model_capacity": capacity,
            "batch_size": min(requested_batch, capacity, int(target)),
            "output_format": output_format.lower(),
            "output_name": output_name.strip(),
            "source_url": normalized_source,
            "schema": schema,
            "pagination": pagination,
            "items_key": items_key,
            "limit_param": limit_param,
            "offset_param": offset_param,
            "page_param": page_param,
            "dedupe_key": dedupe_key or "",
            "chunk_count": 0,
            "bytes_written": 0,
            "exhausted": False,
            "errors": [],
        }
        _save_state(directory, state)
        if normalized_source:
            from ..onay import register_dataset_scope

            register_dataset_scope(stable_id)
        return _safe_result({
            "basarili": True,
            "job_id": stable_id,
            "status": state["status"],
            "target": state["target"],
            "written": 0,
            "cursor": initial_cursor,
            "batch_size": state["batch_size"],
            "resumed": False,
        })


@arac(
    "Fetch and append one or more bounded public JSON pages; cursor and partial batches are resumable.",
    grup="dataset",
    anahtar=("dataset batch", "dataset çek", "dataset collect", "batch fetch", "toplu veri çek"),
    parametreler={"job_id": "Stable job id returned by dataset_baslat", "max_batches": "Number of bounded pages, 1-10"},
)
def dataset_batch_cek(job_id: str, max_batches: int = 1) -> str:
    with _LOCK:
        if not 1 <= int(max_batches) <= 10:
            raise ValueError("max_batches must be between 1 and 10.")
        directory, state = _load_state(job_id)
        if not state["source_url"]:
            raise ValueError("This job has no public source_url; use dataset_append.")
        results = []
        for _ in range(int(max_batches)):
            if state["written"] >= state["target"] or state.get("exhausted"):
                break
            remaining = state["target"] - state["written"]
            batch_size = min(state["batch_size"], state["model_capacity"], remaining)
            try:
                response = safe_http_request(
                    "GET",
                    _page_url(state, batch_size),
                    headers={"Accept": "application/json", "User-Agent": f"SuperAgent/{config.VERSION}"},
                    timeout=min(30, config.WEB_TIMEOUT),
                    max_bytes=min(2_000_000, config.WEB_MAKS_BAYT),
                )
                if response.status_code == 429 or response.status_code >= 500:
                    raise _RetryableFetchError(f"HTTP {response.status_code}")
                if response.status_code >= 400:
                    state["errors"] = (state.get("errors") or []) + [
                        f"HTTP {response.status_code} at cursor {state['cursor']}"
                    ]
                    state["status"] = "failed"
                    _save_state(directory, state)
                    return _safe_result({"basarili": False, "job_id": job_id, "hata": state["errors"][-1]})
                try:
                    payload = json.loads(response.text)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Source returned invalid JSON: {exc}") from exc
                raw_records = _items(payload, state["items_key"])
                if len(raw_records) > batch_size:
                    raise ValueError(f"Source returned {len(raw_records)} records for a {batch_size}-record page.")
                records = _validate_records(raw_records, state["schema"])
            except (_RetryableFetchError, SafeHTTPError, TimeoutError) as exc:
                if batch_size > 1:
                    state["batch_size"] = max(1, batch_size // 2)
                    state["errors"] = (state.get("errors") or []) + [
                        f"Reduced batch size to {state['batch_size']} after {str(exc)[:160]}"
                    ]
                    _save_state(directory, state)
                    results.append({"cursor": state["cursor"], "retry": True, "batch_size": state["batch_size"]})
                    continue
                state["errors"] = (state.get("errors") or []) + [str(exc)[:240]]
                state["status"] = "failed"
                _save_state(directory, state)
                return _safe_result({"basarili": False, "job_id": job_id, "hata": state["errors"][-1]})
            except ValueError as exc:
                if batch_size > 1 and "response exceeds" in str(exc).casefold():
                    state["batch_size"] = max(1, batch_size // 2)
                    state["errors"] = (state.get("errors") or []) + [
                        f"Reduced batch size to {state['batch_size']} after response-size limit"
                    ]
                    _save_state(directory, state)
                    results.append({"cursor": state["cursor"], "retry": True, "batch_size": state["batch_size"]})
                    continue
                state["errors"] = (state.get("errors") or []) + [str(exc)[:240]]
                state["status"] = "failed"
                _save_state(directory, state)
                return _safe_result({"basarili": False, "job_id": job_id, "hata": state["errors"][-1]})

            fetched = len(records)
            exhausted = fetched == 0 or fetched < batch_size
            next_cursor = state["cursor"] + (1 if state["pagination"] == "page" else fetched)
            _commit_batch(directory, state, fetched, records, next_cursor, exhausted)
            results.append({
                "cursor": state["cursor"],
                "fetched": fetched,
                "written": state["written"],
                "batch_size": batch_size,
                "status": state["status"],
            })
        return _safe_result({
            "basarili": True,
            "job_id": job_id,
            "target": state["target"],
            "written": state["written"],
            "cursor": state["cursor"],
            "status": state["status"],
            "batches": results,
        })


@arac(
    "Append an already obtained, schema-checked JSON batch to a resumable dataset job.",
    grup="dataset",
    anahtar=("dataset append", "dataset ekle", "dataset yaz", "veri setine ekle"),
    parametreler={"job_id": "Stable job id", "records_json": "JSON array of record objects"},
)
def dataset_append(job_id: str, records_json: str) -> str:
    with _LOCK:
        directory, state = _load_state(job_id)
        if state["written"] >= state["target"]:
            raise ValueError("Dataset target has already been reached.")
        try:
            raw_records = json.loads(records_json)
        except json.JSONDecodeError as exc:
            raise ValueError(f"records_json is invalid: {exc}") from exc
        records = _validate_records(raw_records, state["schema"])
        remaining = state["target"] - state["written"]
        if len(records) > min(state["batch_size"], state["model_capacity"], remaining):
            raise ValueError("Batch exceeds the current capacity or remaining target.")
        _commit_batch(
            directory,
            state,
            len(records),
            records,
            state["cursor"] + len(records),
            exhausted=False,
        )
        return _safe_result({
            "basarili": True,
            "job_id": job_id,
            "written": state["written"],
            "cursor": state["cursor"],
            "batch_size": state["batch_size"],
        })


@arac(
    "Return durable dataset progress, schema, cursor, errors, and the next bounded batch size.",
    grup="dataset",
    anahtar=("dataset status", "dataset durum", "dataset progress", "veri seti ilerleme"),
    parametreler={"job_id": "Stable job id"},
)
def dataset_durum(job_id: str) -> str:
    with _LOCK:
        _, state = _load_state(job_id)
        return _safe_result({
            key: state.get(key)
            for key in (
                "job_id", "status", "target", "written", "cursor", "batch_size",
                "model_capacity", "output_format", "schema", "exhausted", "errors",
            )
        })


def _validated_output_name(state: dict) -> str:
    default = f"dataset.{state['output_format']}"
    name = state.get("output_name") or default
    if (
        Path(name).name != name or name in {".", ".."}
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", name)
        or Path(name).suffix.lower() != f".{state['output_format']}"
    ):
        raise ValueError("output_name must be a safe file name matching output_format.")
    return name


def _output_directory() -> Path:
    from ..task_context import current_task_root

    task_root = current_task_root()
    if task_root is not None:
        if task_root.is_symlink() or not task_root.is_dir():
            raise ValueError("Active task root is invalid.")
        return task_root.resolve()
    output = _workspace() / "artifacts"
    if output.is_symlink():
        raise ValueError("Artifact directory must not be a symlink.")
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    if output.resolve().parent != _workspace():
        raise ValueError("Artifact directory escaped the workspace.")
    return output.resolve()


def _write_final(directory: Path, state: dict) -> Path:
    name = _validated_output_name(state)
    output = _output_directory() / name
    if output.is_symlink():
        raise ValueError(f"Refusing to use a symlink dataset output: {output}")
    if output.exists():
        if output.stat().st_size > _MAX_JOB_BYTES:
            raise ValueError("Existing dataset output exceeds the 128 MiB validation limit.")
        if state.get("status") != "cleanup_failed":
            raise FileExistsError(f"Refusing to overwrite dataset output: {output}")
        if state["output_format"] == "jsonl":
            with output.open("r", encoding="utf-8") as stream:
                existing = [_validate_records([json.loads(line)], state["schema"])[0] for line in stream if line.strip()]
        else:
            with output.open("r", encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                existing = _validate_records(
                    [{field: _csv_value(value, state["schema"][field]) for field, value in row.items()}
                     for row in reader],
                    state["schema"],
                )
        if len(existing) != state["written"]:
            raise ValueError("Existing output does not match the dataset job; refusing to reuse it.")
        return output
    chunk_files = [_chunk_path(directory, i) for i in range(state["chunk_count"])]
    if state["output_format"] == "jsonl":
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", dir=output.parent, prefix=".dataset-", delete=False,
            ) as stream:
                for path in chunk_files:
                    chunk = json.loads(path.read_text(encoding="utf-8"))
                    for record in chunk["records"]:
                        stream.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
                temporary = Path(stream.name)
            os.replace(temporary, output)
        finally:
            if temporary and temporary.exists():
                temporary.unlink()
    else:
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", newline="", dir=output.parent,
                prefix=".dataset-", delete=False,
            ) as stream:
                writer = csv.DictWriter(stream, fieldnames=list(state["schema"]), extrasaction="raise")
                writer.writeheader()
                for path in chunk_files:
                    chunk = json.loads(path.read_text(encoding="utf-8"))
                    for record in chunk["records"]:
                        writer.writerow({
                            field: json.dumps(value, ensure_ascii=False, separators=(",", ":"))
                            if state["schema"][field] in {"object", "array", "any"}
                            else value
                            for field, value in record.items()
                        })
                stream.flush()
                os.fsync(stream.fileno())
                temporary = Path(stream.name)
            os.replace(temporary, output)
        finally:
            if temporary and temporary.exists():
                temporary.unlink()
    if not output.is_file() or output.stat().st_size <= 0:
        raise ValueError("Final dataset output is empty or missing.")
    if output.stat().st_size > _MAX_JOB_BYTES:
        output.unlink()
        raise ValueError("Final dataset output exceeds the 128 MiB validation limit.")
    return output


def _csv_value(value: str, kind: str):
    if kind == "integer":
        return int(value)
    if kind == "number":
        return float(value)
    if kind == "boolean":
        if value not in {"True", "False"}:
            raise ValueError(f"Invalid CSV boolean value: {value!r}")
        return value == "True"
    if kind in {"object", "array", "any"}:
        return json.loads(value)
    return value


@arac(
    "Validate target-or-source-exhaustion, publish only the final CSV/JSONL, and remove all resumable chunks.",
    grup="dataset",
    anahtar=("dataset finish", "dataset bitir", "dataset export", "veri setini tamamla"),
    parametreler={"job_id": "Stable job id returned by dataset_baslat"},
)
def dataset_bitir(job_id: str) -> str:
    with _LOCK:
        directory, state = _load_state(job_id)
        if state["written"] < state["target"] and not state.get("exhausted"):
            return _safe_result({
                "basarili": False,
                "job_id": job_id,
                "hata": "Target is not reached and the source is not exhausted.",
                "written": state["written"],
                "target": state["target"],
                "cursor": state["cursor"],
            })
        output = _write_final(directory, state)
        from ..task_context import current_task_root

        task_root = current_task_root()
        if task_root is not None:
            marker = task_root / ".super-agent-dataset-report.json"
            if marker.exists() or marker.is_symlink():
                raise FileExistsError("Dataset validation marker already exists in the task root.")
            _atomic_json(marker, {
                "schema_version": 1,
                "job_id": job_id,
                "target": state["target"],
                "records": state["written"],
                "source_exhausted": bool(state.get("exhausted")),
                "schema": state["schema"],
                "output_name": output.name,
            })
        try:
            from ..cleanup import _remove_entry

            _remove_entry(directory)
        except (OSError, ValueError) as exc:
            if directory.exists():
                state["status"] = "cleanup_failed"
                state["errors"] = (state.get("errors") or []) + [f"Job cleanup failed: {exc}"[:240]]
                _save_state(directory, state)
            return _safe_result({
                "basarili": False,
                "job_id": job_id,
                "final_path": str(output),
                "hata": f"Dataset was generated but resumable job cleanup failed: {exc}",
            })
        job_root = directory.parent
        try:
            if job_root.name == ".super_agent_datasets" and not any(job_root.iterdir()):
                job_root.rmdir()
        except OSError as exc:
            return _safe_result({
                "basarili": False,
                "job_id": job_id,
                "final_path": str(output),
                "hata": f"Dataset was generated but empty job-directory cleanup failed: {exc}",
            })
        return _safe_result({
            "basarili": True,
            "job_id": job_id,
            "final_path": str(output),
            "format": state["output_format"],
            "records": state["written"],
            "target": state["target"],
            "source_exhausted": state.get("exhausted", False),
            "temporary_state_removed": True,
        })
