import json
import os
import re
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
from .config import SESSIONS_DIR, HISTORY_LIMIT, CONTEXT_TURNS, CONTEXT_CHARS_MAX
from . import learner


def _atomik_json_yaz(yol: Path, veri: dict) -> None:
    yol.parent.mkdir(parents=True, exist_ok=True)
    gecici = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=yol.parent,
            prefix=f".{yol.name}.", suffix=".tmp", delete=False,
        ) as dosya:
            json.dump(veri, dosya, ensure_ascii=False, indent=2)
            dosya.flush()
            os.fsync(dosya.fileno())
            gecici = Path(dosya.name)
        os.replace(gecici, yol)
    finally:
        if gecici and gecici.exists():
            gecici.unlink()


class SessionManager:
    def __init__(self):
        self.current_session_id: str | None = None
        self.history: list[dict] = []

    def create_session(self, ad: str = "Varsayılan") -> str:
        sid = str(uuid.uuid4())[:8]
        now = datetime.now().isoformat(timespec="seconds")
        data = {"ad": ad, "olusturma": now, "son_guncelleme": now, "history": []}
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        _atomik_json_yaz(SESSIONS_DIR / f"{sid}.json", data)
        self.current_session_id = sid
        self.history = []
        return sid

    def load_session(self, sid: str) -> bool:
        """Var olan bir oturumu diskten yükler."""
        path = SESSIONS_DIR / f"{sid}.json"
        if not path.exists():
            return False
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return False
        history = data.get("history", [])
        self.history = history if isinstance(history, list) else []
        self.current_session_id = sid
        return True

    def son_oturum_id(self) -> str | None:
        """En son güncellenen oturumun kimliğini döner (project_memory.json hariç)."""
        adaylar = [p for p in SESSIONS_DIR.glob("*.json") if re.fullmatch(r"[0-9a-f]{8}", p.stem)]  # aktif_proje.json vb. hariç
        if not adaylar:
            return None
        return max(adaylar, key=lambda p: p.stat().st_mtime).stem

    def devam_et_veya_olustur(self, ad: str = "Yeni Görev") -> str:
        """Önceki oturum varsa yükler (konuşmayı hatırlar), yoksa yenisini açar."""
        sid = self.son_oturum_id()
        if sid and self.load_session(sid):
            return sid
        return self.create_session(ad)

    def add_turn(self, role: str, content: str, meta: dict | None = None) -> dict:
        """Geçmişe bir tur ekler (diske yazmak için ayrıca save() çağrılmalı)."""
        tur = {
            "role": role,
            "content": content,
            "time": datetime.now().isoformat(timespec="seconds"),
        }
        if meta:
            tur["meta"] = meta
        self.history.append(tur)
        self._tam_kayit(tur)
        learner.tur_ogren(role, content, self.current_session_id, meta)
        return tur

    def _tam_kayit(self, tur: dict) -> None:
        """Sınırsız, append-only tam konuşma kaydı: sessions/<id>.log.jsonl (HISTORY_LIMIT'ten etkilenmez)."""
        if not self.current_session_id:
            return
        try:
            SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
            with open(SESSIONS_DIR / f"{self.current_session_id}.log.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(learner._redact_value(tur), ensure_ascii=False) + "\n")
        except Exception:
            pass

    def pencere_baslangic_zamani(self, limit: int = CONTEXT_TURNS) -> str | None:
        """Bağlama zaten dahil olan son turların en eskisinin zamanı (hafıza aramasında tekrarı önler)."""
        son = self.history[-limit:]
        return son[0].get("time") if son and isinstance(son[0], dict) else None

    def get_recent_context(self, limit: int = CONTEXT_TURNS) -> list[dict]:
        """Return recent messages within a bounded budget, compacting older turns first."""
        if limit <= 0:
            return []
        recent = [
            {"role": t.get("role", "user"), "content": str(t.get("content", ""))}
            for t in self.history[-limit:]
            if isinstance(t, dict)
        ]
        budget = max(512, CONTEXT_CHARS_MAX)
        if sum(len(item["content"]) for item in recent) <= budget:
            return recent

        older, latest = recent[:-2], recent[-2:]
        summary_lines = ["[Önceki konuşma özeti; eski içerik güncelliğini yitirmiş olabilir]"]
        for item in older:
            content = " ".join(item["content"].split())
            if not content:
                continue
            if len(content) > 220:
                content = f"{content[:150]} … {content[-55:]}"
            role = "Kullanıcı isteği" if item["role"] == "user" else "Önceki sonuç"
            summary_lines.append(f"- {role}: {content}")
        summary = "\n".join(summary_lines)
        if len(summary) > budget // 2:
            summary = summary[:max(128, budget // 2 - 1)] + "…"

        remaining = max(256, budget - len(summary))
        compact_latest = []
        for item in reversed(latest):
            if remaining <= 0:
                break
            content = item["content"]
            if len(content) > remaining:
                content = content[:max(0, remaining - 1)] + "…"
            compact_latest.append({"role": item["role"], "content": content})
            remaining -= len(content)
        return [{"role": "assistant", "content": summary}, *reversed(compact_latest)]

    def save(self):
        if not self.current_session_id:
            return
        path = SESSIONS_DIR / f"{self.current_session_id}.json"
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        now = datetime.now().isoformat(timespec="seconds")
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                data = {"ad": "Varsayılan", "olusturma": now}
        else:
            data = {"ad": "Varsayılan", "olusturma": now}
        data["history"] = learner._redact_value(self.history[-HISTORY_LIMIT:])
        data["son_guncelleme"] = now
        _atomik_json_yaz(path, data)

session_mgr = SessionManager()
