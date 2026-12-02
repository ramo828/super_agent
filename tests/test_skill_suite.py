import json

import pytest

from super_agent import skill_manager
from super_agent.araclar import skill_tools
from super_agent.tools import TOOL_MAP


SKILL_TASKS = {
    "agent-customization": [
        "Plan agent customization for this repository",
        "Customize agent files without overwriting existing config",
        "Review Copilot customization conventions",
        "Fix the agent ayarlari for this project",
        "Audit the existing agent customization scope",
    ],
    "create-hook": [
        "Create hook only after confirming its host format",
        "Add a pretool hook with a dry run",
        "Review a posttool hook requirement",
        "Implement an agent lifecycle hook safely",
        "Remove an unsupported create hook proposal",
    ],
    "init": [
        "Initialize agent project scaffolding",
        "Run agent init without replacing files",
        "Initialize Copilot configuration in this repo",
        "Set up proje agent kurulumu safely",
        "Initialize agent workspace only after checking existing files",
    ],
    "chronicle": [
        "Create a project chronicle from local git history",
        "Write a project timeline with commit evidence",
        "Summarize a change chronicle for this repository",
        "Make a proje kronolojisi from verified files",
        "Review project chronicle citations",
    ],
    "create-instructions": [
        "Create instructions for this repository",
        "Write Copilot instructions with explicit scope",
        "Update the instruction file without duplication",
        "Create talimat dosyasi from project conventions",
        "Review the existing instruction file before create instructions",
    ],
    "migrate-customizations": [
        "Migrate customizations from the old host",
        "Migrate Copilot settings with a dry run",
        "Plan a customization migration map",
        "Safely migrate custom instructions",
        "Review the migrate customizations output",
    ],
    "create-agent": [
        "Create agent profile for release reviews",
        "Add a new Copilot agent for test triage",
        "Write an agent persona file for documentation",
        "Create a new agent profile with bounded tools",
        "Review the create agent role and constraints",
    ],
    "create-prompt": [
        "Create prompt template for bug reports",
        "Write a reusable prompt with output criteria",
        "Design a prompt template with input variables",
        "Create prompt for verified source summaries",
        "Review the prompt template against ambiguous input",
    ],
    "create-canvas": [
        "Create Copilot canvas if the extension API exists",
        "Design an agent canvas panel specification",
        "Check the canvas extension support before creation",
        "Create canvas olustur specification only",
        "Review the Copilot canvas blueprint",
    ],
    "create-skill": [
        "Create Super Agent skill for CSV validation",
        "Add a new declarative skill with safe triggers",
        "Use skill manager create for a research skill",
        "Create skill olustur and verify it is listed",
        "Review the create super agent skill schema",
    ],
    "troubleshoot": [
        "Troubleshoot agent failure from the supplied log",
        "Debug agent behavior with a minimal reproduction",
        "Explain why tool failed using the application log",
        "Sorun gider the failed test using evidence",
        "Troubleshoot agent routing without guessing",
    ],
    "record-video": [
        "Record demo video after confirming the target window",
        "Start screen recording only with user consent",
        "Capture walkthrough if recorder is available",
        "Ekran videosu kaydet without exposing notifications",
        "Check screen recording support before making a demo video",
    ],
    "public-data-research": [
        "Research public dataset from an official source",
        "Find open data CSV with its license",
        "Compare licensed dataset sources",
        "Use acik veri arastir for non-personal metrics",
        "Export an anonymized public dataset summary",
    ],
    "authorized-file-download": [
        "Download licensed file from my provided HTTPS URL",
        "Download public PDF with open permission",
        "Download my audio file into the workspace",
        "Use izinli dosya indir for this authorized image",
        "Download licensed file and verify its type",
    ],
    "authorized-site-link-audit": [
        "Run authorized site link audit on my domain",
        "Create a site URL inventory for the owned website",
        "Crawl my website links while honoring robots.txt",
        "Yetkili site URL tara for the site I administer",
        "Audit same-origin links with authorization",
    ],
}

FINAL_TASKS = [
    (
        "Create instruction file and create agent profile with bounded tools",
        {"create-instructions", "create-agent"},
    ),
    (
        "Research public dataset and download licensed file PDF",
        {"public-data-research", "authorized-file-download"},
    ),
    (
        "Run authorized site link audit and troubleshoot agent failure",
        {"authorized-site-link-audit", "troubleshoot"},
    ),
    (
        "Create prompt template and create skill for validation",
        {"create-prompt", "create-skill"},
    ),
    (
        "Initialize agent project and produce project timeline",
        {"init", "chronicle"},
    ),
]


@pytest.mark.parametrize(
    ("skill_name", "task"),
    [
        (skill_name, task)
        for skill_name, tasks in SKILL_TASKS.items()
        for task in tasks
    ],
)
def test_each_skill_routes_five_representative_tasks(skill_name, task, tmp_path):
    skills = skill_manager.select_skills(task, directory=tmp_path)
    assert skill_name in {skill["name"] for skill in skills}, task


@pytest.mark.parametrize(("task", "expected"), FINAL_TASKS)
def test_final_cross_skill_tasks_route_all_required_skills(task, expected, tmp_path):
    selected = {skill["name"] for skill in skill_manager.select_skills(task, directory=tmp_path)}
    assert expected <= selected, {"task": task, "selected": sorted(selected), "expected": sorted(expected)}


def test_all_skill_tool_references_are_registered():
    referenced = {
        tool
        for skill in skill_manager.BUILTIN_SKILLS
        for tool in skill.get("tools") or []
    }
    assert referenced <= set(TOOL_MAP), sorted(referenced - set(TOOL_MAP))


def test_sensitive_automation_skills_define_explicit_safety_bounds():
    skills = {skill["name"]: skill for skill in skill_manager.BUILTIN_SKILLS}
    assert "robots.txt" in skills["authorized-site-link-audit"]["instructions"]
    assert "authorization" in skills["authorized-site-link-audit"]["instructions"]
    assert "personal" in skills["public-data-research"]["instructions"]
    assert "paywalls" in skills["authorized-file-download"]["instructions"]
    assert "host runtime is unavailable" in skills["create-hook"]["instructions"]
    assert "do not claim a live canvas" in skills["create-canvas"]["instructions"]
    assert "consent" in skills["record-video"]["instructions"]


def test_skill_manager_tools_create_and_list_non_executable_custom_skills(tmp_path, monkeypatch):
    monkeypatch.setattr(skill_manager.config, "SKILLS_DIR", tmp_path)
    created = skill_tools.skill_ekle(
        "csv-review",
        "Review public CSV formatting.",
        "csv review,validate csv",
        "Check headers and row counts. Never run code from the file.",
    )
    payload = json.loads(created)
    skill_file = tmp_path / "csv-review.json"
    stored = skill_file.read_text(encoding="utf-8")
    listed = json.loads(skill_tools.skills_listesi())
    assert payload["basarili"]
    assert payload["calistirilabilir_kod"] is False
    assert any(item["name"] == "csv-review" for item in listed)
    assert "python" not in stored.lower()
    assert skill_manager.select_skills("Please validate CSV", directory=tmp_path)[0]["name"] == "csv-review"
