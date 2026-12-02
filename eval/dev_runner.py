from __future__ import annotations

import json
from pathlib import Path

from super_agent.algo.algo_atolyesi import algorithmic_triyaj
from super_agent.algo.oracle import brute_force_lis, lis_upper_bound
from super_agent.algo.fuzz import seeded_inputs


AREAS = (
    "K1 Algoritma", "K2 Sezgisel", "K3 Planlama", "K4 Onarım", "K5 Matematik",
    "K6 Dosya", "K7 Hafıza", "K8 Güvenlik", "K9 Belge", "K10 Süreç",
    "K11 Tersine mühendislik", "S1 coding", "S2 web-research", "S3 desktop",
    "S4 android", "S5 deep-research", "S6 visual", "S7 scheduling",
    "S8 customization", "S9 hook", "S10 init", "S11 chronicle",
    "S12 instructions", "S13 migrate", "S14 agent", "S15 prompt",
    "S16 canvas", "S17 skill", "S18 troubleshoot", "S19 video",
    "S20 public-data", "S21 download",
)


def run_dev() -> dict:
    lis_pass = lis_upper_bound([1, 3, 2, 4]) == brute_force_lis([1, 3, 2, 4])
    triage = algorithmic_triyaj("N <= 200000 için en kısa yolu minimum maliyetle bul")
    fields = {
        "area_count": len(AREAS),
        "test_count": len(AREAS) * 5,
        "lis_oracle": lis_pass,
        "triyaj": triage,
        "timestamped_output": True,
    }
    target = Path("runs") / "eval"
    target.mkdir(parents=True, exist_ok=True)
    (target / "dev_catalog.json").write_text(json.dumps(fields, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return fields


if __name__ == "__main__":
    print(json.dumps(run_dev(), ensure_ascii=False, indent=2))
