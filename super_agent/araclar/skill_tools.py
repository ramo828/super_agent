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
    from .. import knowledge
    return json.dumps([
        {
            "name": item["name"],
            "description": item["description"],
            "triggers": item["triggers"],
            "tools": item.get("tools") or [],
            "success_criteria": item.get("success_criteria") or [],
            "excludes": item.get("excludes") or [],
            "priority": item.get("priority", 0),
            "outcome_metrics": knowledge.olcum_ozeti(f"skill:{item['name']}"),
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
        "araclar": "Optional comma-separated tool names from the registered tool catalog",
        "basari_kriterleri": "Optional semicolon-separated measurable success criteria",
        "haric_tetikleyiciler": "Optional comma-separated phrases that suppress this skill",
        "oncelik": "Selection priority from 0 to 100",
    },
)
def skill_ekle(
    ad: str,
    aciklama: str,
    tetikleyiciler: str,
    talimat: str,
    araclar: str = "",
    basari_kriterleri: str = "",
    haric_tetikleyiciler: str = "",
    oncelik: int = 0,
) -> str:
    triggers = [
        item.strip()
        for item in tetikleyiciler.replace("\n", ",").split(",")
        if item.strip()
    ]
    tools = [item.strip() for item in araclar.replace("\n", ",").split(",") if item.strip()]
    criteria = [item.strip() for item in basari_kriterleri.replace("\n", ";").split(";") if item.strip()]
    excludes = [item.strip() for item in haric_tetikleyiciler.replace("\n", ",").split(",") if item.strip()]
    if tools:
        from ..tools import TOOL_MAP
        unknown = sorted(set(tools) - TOOL_MAP.keys())
        if unknown:
            return json.dumps({"basarili": False, "hata": f"Kayıtsız araç adları: {', '.join(unknown)}"}, ensure_ascii=False)
    path = skill_manager.add_skill(
        ad,
        aciklama,
        triggers,
        talimat,
        tools=tools,
        success_criteria=criteria or None,
        excludes=excludes,
        priority=oncelik,
    )
    return json.dumps({
        "basarili": True,
        "skill": ad,
        "dosya": str(path),
        "calistirilabilir_kod": False,
    }, ensure_ascii=False)
