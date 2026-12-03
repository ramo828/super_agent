"""Safe agent tools for listing and creating declarative local skills."""
from __future__ import annotations

import json

from .. import skill_manager
from ..registry import arac


@arac(
    "List the skill catalog with names and descriptions only; load a selected playbook with skill_detayi.",
    grup="beceri",
    anahtar=("skill", "skills", "beceri", "yetenek"),
    parametreler={},
)
def skills_listesi() -> str:
    return json.dumps(skill_manager.skill_catalog(), ensure_ascii=False)


@arac(
    "Load one selected skill's detailed playbook and only its relevant tools and criteria.",
    grup="beceri",
    anahtar=("skill details", "skill detail", "beceri detayi", "skill yükle", "load skill"),
    parametreler={"name": "Exact skill name from skills_listesi"},
)
def skill_detayi(name: str) -> str:
    skill = skill_manager.load_skill(name)
    if not skill:
        return json.dumps({"basarili": False, "hata": f"Unknown skill: {name}"}, ensure_ascii=False)
    return json.dumps(
        {key: skill.get(key) for key in (
            "name", "description", "triggers", "tools", "success_criteria",
            "instructions", "anti_patterns", "cleanup_rules", "examples", "source",
        )},
        ensure_ascii=False,
    )


@arac(
    "Create a validated local SKILL.md playbook. It stores declarative instructions only and never executes code.",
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
        "anti_patterns": "Optional semicolon-separated actions this skill must avoid",
        "cleanup_rules": "Optional semicolon-separated cleanup requirements",
        "examples": "Optional input -> expected behavior examples",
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
    anti_patterns: str = "",
    cleanup_rules: str = "",
    oncelik: int = 0,
    examples: str = "",
) -> str:
    triggers = [
        item.strip()
        for item in tetikleyiciler.replace("\n", ",").split(",")
        if item.strip()
    ]
    tools = [item.strip() for item in araclar.replace("\n", ",").split(",") if item.strip()]
    criteria = [item.strip() for item in basari_kriterleri.replace("\n", ";").split(";") if item.strip()]
    excludes = [item.strip() for item in haric_tetikleyiciler.replace("\n", ",").split(",") if item.strip()]
    anti = [item.strip() for item in anti_patterns.replace("\n", ";").split(";") if item.strip()]
    cleanup = [item.strip() for item in cleanup_rules.replace("\n", ";").split(";") if item.strip()]
    example_items = [item.strip() for item in examples.replace("\n", ";").split(";") if item.strip()]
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
        anti_patterns=anti or None,
        cleanup_rules=cleanup or None,
        examples=example_items or None,
    )
    return json.dumps({
        "basarili": True,
        "skill": ad,
        "dosya": str(path),
        "calistirilabilir_kod": False,
        "format": "SKILL.md",
        "executable_code": False,
    }, ensure_ascii=False)
