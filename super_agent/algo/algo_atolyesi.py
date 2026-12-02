from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .formalize import formalize_problem
from .adaylar import candidate_production
from .hakem import referee_candidates
from .tasarim_defteri import DesignJournal


ALGORITHMIC_SIGNALS = (
    "en küçük", "en buyuk", "kaç farklı", "kac farkli", "en kısa", "en kisa",
    "minimum maliyet", "optimize et", "algoritma", "yarışma", "yarisma",
    "n <=", "n <=", "1e5", "1e6", "performans şartı", "performans sarti",
)


def algorithmic_triyaj(problem: str) -> dict[str, Any]:
    text = (problem or "").lower()
    score = sum(1 for signal in ALGORITHMIC_SIGNALS if signal in text)
    constraint = bool(re.search(r"(n\s*(<=|≤|=)|1e[45-9]|zaman limiti|time limit)", text, re.I))
    algorithmic = score >= 2 or constraint
    if re.search(r"n\s*(<=|≤)\s*(12|25)|fib|fibonacci", text, re.I):
        difficulty = "kolay"
    elif re.search(r"(n\s*(<=|≤)\s*(1e5|200000|100000)|dijkstra|dinamik|dp)", text, re.I):
        difficulty = "zor"
    else:
        difficulty = "orta"
    return {
        "algoritmik": algorithmic,
        "sinif_adaylari": ["veri yapısı", "dinamik programlama", "açgözlü", "graf"],
        "zorluk": difficulty,
    }


def algoritmik_mi(problem: str) -> bool:
    return algorithmic_triyaj(problem)["algoritmik"]


def run_algorithm_workshop(problem: str, *, force: bool = False, run_dir: str | Path | None = None) -> dict[str, Any]:
    triage = algorithmic_triyaj(problem)
    if not force and not triage["algoritmik"]:
        return {
            "aktif": False,
            "triyaj": triage,
            "ozet": "Hızlı yolda; bu görev algoritmik atölye sinyali vermedi.",
        }
    formal = formalize_problem(problem)
    candidates = candidate_production(problem, minimum=3)
    referee = referee_candidates(candidates, formal["kisitlar"])
    result = {
        "aktif": True,
        "triyaj": triage,
        "formalizasyon": formal,
        "adaylar": candidates,
        "hakem": referee,
        "ozet": {
            "problem_sinifi": triage["sinif_adaylari"][0],
            "secilen_approach": referee["secilen"]["family"] if referee["secilen"] else None,
        },
    }
    if run_dir:
        target = Path(run_dir) / "algo"
        target.mkdir(parents=True, exist_ok=True)
        (target / "sonuc.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        DesignJournal(target / "tasarim_defteri.jsonl").record({
            "problem_sinifi": result["ozet"]["problem_sinifi"],
            "secilen_approach": result["ozet"]["secilen_approach"],
            "zorluk": triage["zorluk"],
        })
    return result
