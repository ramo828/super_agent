"""Safe agent tools for listing and creating declarative local skills."""
from __future__ import annotations

import json

from .. import skill_manager
from ..registry import arac


@arac(
    "List built-in and local declarative skills, including their triggers and available tool names.",
    grup="beceri",
    anahtar=("skill", "skills", "beceri", "yetenek"),
    parametreler={},
)
def skills_listesi() -> str:
    skills = skill_manager.all_skills()
    return json.dumps([
        {
            "name": item["name"],
            "description": item["description"],
            "triggers": item["triggers"],
            "tools": item.get("tools") or [],
            "source": item["source"],
        }
        for item in skills
    ], ensure_ascii=False)


@arac(
    "Create a validated local JSON skill. It stores declarative instructions only and never executes code.",
    grup="beceri",
    anahtar=("skill ekle", "skill oluştur", "skill olustur", "create skill"),
    parametreler={
        "ad": "Unique lowercase skill name (letters, digits, hyphens, underscores)",
        "aciklama": "One-sentence skill purpose",
        "tetikleyiciler": "Comma-separated trigger phrases (1-12)",
        "talimat": "Bounded plain-text instructions; no executable code",
    },
)
def skill_ekle(ad: str, aciklama: str, tetikleyiciler: str, talimat: str) -> str:
    triggers = [
        item.strip()
        for item in tetikleyiciler.replace("\n", ",").split(",")
        if item.strip()
    ]
    path = skill_manager.add_skill(ad, aciklama, triggers, talimat)
    return json.dumps({
        "basarili": True,
        "skill": ad,
        "dosya": str(path),
        "calistirilabilir_kod": False,
    }, ensure_ascii=False)
