"""Kalıcı çalışma deposu (2.12.0). runs/<run_id>/ altında brief, graph, notes, drafts, assets, out, log."""
from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

from . import config

RUNS_ROOT = getattr(config, "RUNS_DIR", Path("runs"))


def _atomik_yaz(yol: Path, veri: str | bytes, binary: bool = False) -> None:
    yol.parent.mkdir(parents=True, exist_ok=True)
    tmp = yol.with_suffix(yol.suffix + f".tmp.{os.getpid()}")
    mode = "wb" if binary else "w"
    with open(tmp, mode, encoding=None if binary else "utf-8") as f:
        f.write(veri)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, yol)


def _atomik_json(yol: Path, obj: Any) -> None:
    _atomik_yaz(yol, json.dumps(obj, ensure_ascii=False, indent=2, default=str))


class RunStore:
    """Tek bir görev çalıştırmasının kalıcı durumu."""

    def __init__(self, run_id: str | None = None, kok: Path | None = None):
        self.run_id = run_id or time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
        self.root = Path(kok) if kok else (RUNS_ROOT / self.run_id)
        for alt in ("notes", "drafts", "assets", "out"):
            (self.root / alt).mkdir(parents=True, exist_ok=True)
        self.log_yolu = self.root / "log.jsonl"
        if not self.log_yolu.exists():
            _atomik_yaz(self.log_yolu, "")

    # --- brief / graph ---
    def brief_yaz(self, brief: dict) -> Path:
        yol = self.root / "brief.json"
        _atomik_json(yol, brief)
        self.log("brief_yazildi", {"anahtarlar": list(brief.keys())})
        return yol

    def brief_oku(self) -> dict | None:
        yol = self.root / "brief.json"
        if not yol.exists():
            return None
        return json.loads(yol.read_text(encoding="utf-8"))

    def graph_yaz(self, graph: dict) -> Path:
        yol = self.root / "graph.json"
        _atomik_json(yol, graph)
        self.log("graph_yazildi", {"dugum": len(graph.get("dugumler") or [])})
        return yol

    def graph_oku(self) -> dict | None:
        yol = self.root / "graph.json"
        if not yol.exists():
            return None
        return json.loads(yol.read_text(encoding="utf-8"))

    def task_state_yaz(self, state: dict) -> Path:
        if not isinstance(state, dict):
            raise TypeError("Task state must be a JSON object.")
        yol = self.root / "task_state.json"
        _atomik_json(yol, state)
        self.log("task_state", {
            "status": state.get("status"),
            "phase": state.get("phase"),
            "updated_at": state.get("updated_at"),
        })
        return yol

    def task_state_oku(self) -> dict | None:
        yol = self.root / "task_state.json"
        if not yol.exists():
            return None
        data = json.loads(yol.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Invalid task state in {yol}")
        return data

    def progress_yaz(self, progress: dict) -> Path:
        yol = self.root / "progress.json"
        _atomik_json(yol, progress)
        self.log("progress", {
            "phase": progress.get("phase"),
            "completed": progress.get("completed"),
            "open_tasks": len(progress.get("open_tasks") or []),
        })
        return yol

    def artifact_manifest_yaz(self, manifest: dict) -> Path:
        yol = self.root / "artifact_manifest.json"
        _atomik_json(yol, manifest)
        self.log("artifact_manifest", {
            "basarili": manifest.get("basarili"),
            "adet": len(manifest.get("artifacts") or []),
        })
        return yol

    # --- notes / drafts / assets / out ---
    def not_yaz(self, ad: str, veri: dict) -> Path:
        yol = self.root / "notes" / f"{ad}.json"
        _atomik_json(yol, veri)
        return yol

    def notlari_listele(self) -> list[Path]:
        return sorted((self.root / "notes").glob("*.json"))

    def draft_yaz(self, ad: str, markdown: str) -> Path:
        yol = self.root / "drafts" / f"{ad}.md"
        _atomik_yaz(yol, markdown)
        return yol

    def draftlari_listele(self) -> list[Path]:
        return sorted((self.root / "drafts").glob("*.md"))

    def asset_kaydet(self, ad: str, veri: bytes) -> Path:
        yol = self.root / "assets" / ad
        _atomik_yaz(yol, veri, binary=True)
        return yol

    def cikti_yaz(self, ad: str, veri: str | bytes, binary: bool = False) -> Path:
        yol = self.root / "out" / ad
        _atomik_yaz(yol, veri, binary=binary)
        return yol

    def dugum_durum_guncelle(self, dugum_id: str, durum: str, meta: dict | None = None) -> None:
        g = self.graph_oku() or {"dugumler": []}
        for d in g.get("dugumler") or []:
            if d.get("id") == dugum_id:
                d["durum"] = durum
                if meta:
                    d.setdefault("meta", {}).update(meta)
                break
        self.graph_yaz(g)
        self.log("dugum_durum", {"id": dugum_id, "durum": durum})

    def log(self, olay: str, veri: dict | None = None) -> None:
        satir = json.dumps({"ts": time.time(), "olay": olay, **(veri or {})}, ensure_ascii=False, default=str)
        with open(self.log_yolu, "a", encoding="utf-8") as f:
            f.write(satir + "\n")

    def ozet(self) -> dict:
        g = self.graph_oku() or {}
        dugumler = g.get("dugumler") or []
        return {
            "run_id": self.run_id,
            "root": str(self.root),
            "brief_var": (self.root / "brief.json").exists(),
            "dugum_adet": len(dugumler),
            "done": sum(1 for d in dugumler if d.get("durum") == "done"),
            "bloke": sum(1 for d in dugumler if d.get("durum") == "bloke"),
            "bekliyor": sum(1 for d in dugumler if d.get("durum") in (None, "bekliyor", "hazir")),
            "notes": len(list((self.root / "notes").glob("*.json"))),
            "drafts": len(list((self.root / "drafts").glob("*.md"))),
        }


def aktif_runlari_listele() -> list[dict]:
    root = RUNS_ROOT
    if not root.is_dir():
        return []
    sonuc = []
    for p in sorted(root.iterdir()):
        if p.is_dir() and (p / "brief.json").exists() or (p / "graph.json").exists():
            try:
                sonuc.append(RunStore(p.name, kok=p).ozet())
            except Exception:
                sonuc.append({"run_id": p.name, "root": str(p)})
    return sonuc
