from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class DesignJournal:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path or os.getenv("SUPER_AGENT_RUNS_DIR", "runs")) / "algo" / "tasarim_defteri.jsonl"

    def record(self, insight: dict[str, Any]) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        row = {"timestamp": datetime.now(timezone.utc).isoformat(), **insight}
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
        return self.path

    def list(self, limit: int = 20) -> list[dict]:
        if not self.path.exists():
            return []
        rows = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return rows[-max(0, limit):]
