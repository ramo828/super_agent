import json
import os
import re
import uuid
from datetime import datetime
from .config import SESSIONS_DIR, HISTORY_LIMIT, CONTEXT_TURNS
from . import learner

class SessionManager:
    def __init__(self):
        self.current_session_id: str | None = None
        self.history: list[dict] = []

    def create_session(self, ad: str = "Varsayılan") -> str:
        sid = str(uuid.uuid4())[:8]
        now = datetime.now().isoformat(timespec="seconds")
        data = {"ad": ad, "olusturma": now, "son_guncelleme": now, "history": []}
        (SESSIONS_DIR / f"{sid}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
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
            with open(SESSIONS_DIR / f"{self.current_session_id}.log.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(tur, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def pencere_baslangic_zamani(self, limit: int = CONTEXT_TURNS) -> str | None:
        """Bağlama zaten dahil olan son turların en eskisinin zamanı (hafıza aramasında tekrarı önler)."""
        son = self.history[-limit:]
        return son[0].get("time") if son and isinstance(son[0], dict) else None

    def get_recent_context(self, limit: int = CONTEXT_TURNS) -> list[dict]:
        """Son `limit` turu [{'role':..., 'content':...}] mesaj formatında döner."""
        if limit <= 0:
            return []
        return [
            {"role": t.get("role", "user"), "content": str(t.get("content", ""))}
            for t in self.history[-limit:]
            if isinstance(t, dict)
        ]

    def save(self):
        if not self.current_session_id:
            return
        path = SESSIONS_DIR / f"{self.current_session_id}.json"
        now = datetime.now().isoformat(timespec="seconds")
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                data = {"ad": "Varsayılan", "olusturma": now}
        else:
            data = {"ad": "Varsayılan", "olusturma": now}
        data["history"] = self.history[-HISTORY_LIMIT:]
        data["son_guncelleme"] = now
        gecici = path.with_name(path.name + ".tmp")  # atomik yazım: yarım dosya oturumu bozmasın
        gecici.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(gecici, path)

session_mgr = SessionManager()
