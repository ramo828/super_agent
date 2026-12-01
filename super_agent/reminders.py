"""Persistent local one-time reminders with optional desktop notifications."""
from __future__ import annotations

import sqlite3
import subprocess
import threading
import time
import shutil
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import config

DB_PATH = config.SESSIONS_DIR / "reminders.db"


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = Path(db_path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute(
        """CREATE TABLE IF NOT EXISTS reminders(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            message TEXT NOT NULL,
            due_at REAL NOT NULL,
            created_at TEXT NOT NULL,
            delivered_at REAL
        )"""
    )
    return connection


def add_reminder(message: str, due_at: str, db_path: Path | None = None) -> dict:
    text = " ".join((message or "").split())
    if not text or len(text) > 1000:
        raise ValueError("Hatırlatıcı metni 1-1000 karakter olmalı.")
    value = (due_at or "").strip()
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("Zaman ISO biçiminde olmalı (ör. 2026-06-18T09:30).") from exc
    epoch = moment.astimezone().timestamp()
    connection = _connect(db_path)
    try:
        cursor = connection.execute(
            "INSERT INTO reminders(message, due_at, created_at) VALUES(?,?,?)",
            (text, epoch, datetime.now().astimezone().isoformat(timespec="seconds")),
        )
        connection.commit()
        return {
            "id": int(cursor.lastrowid),
            "message": text,
            "due_at": datetime.fromtimestamp(epoch).astimezone().isoformat(timespec="minutes"),
            "delivered": False,
        }
    finally:
        connection.close()


def list_reminders(include_delivered: bool = False, db_path: Path | None = None) -> list[dict]:
    connection = _connect(db_path)
    try:
        query = "SELECT id, message, due_at, delivered_at FROM reminders"
        if not include_delivered:
            query += " WHERE delivered_at IS NULL"
        rows = connection.execute(query + " ORDER BY due_at, id LIMIT 100").fetchall()
        return [
            {
                "id": row["id"],
                "message": row["message"],
                "due_at": datetime.fromtimestamp(row["due_at"]).astimezone().isoformat(timespec="minutes"),
                "delivered": row["delivered_at"] is not None,
            }
            for row in rows
        ]
    finally:
        connection.close()


def delete_reminder(reminder_id: int, db_path: Path | None = None) -> bool:
    if int(reminder_id) <= 0:
        raise ValueError("Hatırlatıcı kimliği pozitif olmalı.")
    connection = _connect(db_path)
    try:
        cursor = connection.execute("DELETE FROM reminders WHERE id=?", (int(reminder_id),))
        connection.commit()
        return cursor.rowcount > 0
    finally:
        connection.close()


def claim_due(now: float | None = None, db_path: Path | None = None) -> list[dict]:
    connection = _connect(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        current = time.time() if now is None else now
        rows = connection.execute(
            "SELECT id, message, due_at FROM reminders WHERE delivered_at IS NULL AND due_at<=? ORDER BY due_at, id",
            (current,),
        ).fetchall()
        if rows:
            connection.executemany(
                "UPDATE reminders SET delivered_at=? WHERE id=? AND delivered_at IS NULL",
                [(current, row["id"]) for row in rows],
            )
        connection.commit()
        return [
            {
                "id": row["id"],
                "message": row["message"],
                "due_at": datetime.fromtimestamp(row["due_at"]).astimezone().isoformat(timespec="minutes"),
            }
            for row in rows
        ]
    except sqlite3.Error:
        connection.rollback()
        raise
    finally:
        connection.close()


def _notify(reminder: dict, on_notice: Callable[[str], None]) -> None:
    notifier = shutil.which("notify-send")
    if notifier:
        try:
            result = subprocess.run(
                [notifier, "Super Agent hatırlatıcısı", reminder["message"]],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode == 0:
                return
            on_notice(f"Hatırlatıcı bildirimi gönderilemedi; terminale yazılıyor: {result.stderr[:160]}")
        except (OSError, subprocess.SubprocessError) as exc:
            on_notice(f"Hatırlatıcı bildirimi gönderilemedi; terminale yazılıyor: {exc}")
    on_notice(f"⏰ Hatırlatıcı #{reminder['id']}: {reminder['message']}")


def run_service(stop: threading.Event, on_notice: Callable[[str], None], interval: float = 10) -> None:
    while not stop.is_set():
        try:
            for reminder in claim_due():
                _notify(reminder, on_notice)
        except sqlite3.Error as exc:
            on_notice(f"Hatırlatıcı veritabanı hatası: {exc}")
        stop.wait(max(1.0, interval))
