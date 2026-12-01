"""User-curated verified examples for local fine-tuning dataset export."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from . import config


@contextmanager
def _connect(db_path: Path | None = None):
    path = Path(db_path or config.KNOWLEDGE_DB)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    try:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS finetune_examples(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                prompt TEXT NOT NULL,
                completion TEXT NOT NULL,
                source TEXT NOT NULL,
                verified INTEGER NOT NULL CHECK(verified = 1),
                created TEXT NOT NULL,
                UNIQUE(prompt, completion)
            )"""
        )
        yield connection
        connection.commit()
    finally:
        connection.close()


def add_verified_example(
    prompt: str,
    completion: str,
    source: str,
    *,
    verified: bool = False,
    db_path: Path | None = None,
) -> int | None:
    prompt, completion, source = tuple((value or "").strip() for value in (prompt, completion, source))
    if verified is not True:
        raise ValueError("Fine-tuning examples require explicit user verification.")
    if not prompt or not completion or not source:
        raise ValueError("Question, answer, and source are required.")
    if len(prompt) > 8000 or len(completion) > 12000 or len(source) > 1000:
        raise ValueError("Example exceeds the allowed size.")
    with _connect(db_path) as connection:
        cursor = connection.execute(
            "INSERT OR IGNORE INTO finetune_examples(prompt, completion, source, verified, created) VALUES(?,?,?,?,?)",
            (prompt, completion, source, 1, datetime.now().isoformat(timespec="seconds")),
        )
        if cursor.rowcount == 0:
            return None
        return int(cursor.lastrowid)


def verified_count(db_path: Path | None = None) -> int:
    with _connect(db_path) as connection:
        row = connection.execute("SELECT COUNT(*) FROM finetune_examples WHERE verified=1").fetchone()
        return int(row[0])


def export_jsonl(path: Path | None = None, db_path: Path | None = None) -> tuple[Path, int]:
    target = Path(path or (config.SESSIONS_DIR / "finetune.jsonl")).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    with _connect(db_path) as connection:
        rows = connection.execute(
            "SELECT prompt, completion FROM finetune_examples WHERE verified=1 ORDER BY id"
        ).fetchall()
    temporary = target.with_name(target.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as output:
        for prompt, completion in rows:
            record = {
                "messages": [
                    {"role": "user", "content": prompt},
                    {"role": "assistant", "content": completion},
                ]
            }
            output.write(json.dumps(record, ensure_ascii=False) + "\n")
    temporary.replace(target)
    return target, len(rows)
