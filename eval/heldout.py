from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path

from super_agent.algo.oracle import brute_force_lis, lis_upper_bound
from super_agent.algo.fuzz import seeded_inputs


def heldout_seed() -> int:
    secret = os.getenv("SUPER_AGENT_EVAL_SECRET")
    if not secret:
        raise RuntimeError("SUPER_AGENT_EVAL_SECRET gerekli; held-out seed deposunda saklanmaz")
    return int.from_bytes(hashlib.sha256(secret.encode("utf-8")).digest()[:8], "big")


def run_heldout() -> dict:
    seed = heldout_seed()
    rng_seed = seed % (2**32)
    import random
    rng = random.Random(rng_seed)
    lis_passed = 0
    lis_count = 100
    for _ in range(lis_count):
        values = [rng.randint(-20, 20) for _ in range(rng.randint(0, 11))]
        lis_passed += lis_upper_bound(values) == brute_force_lis(values)
    report = {
        "heldout": True,
        "seed_fingerprint": hashlib.sha256(str(seed).encode()).hexdigest()[:12],
        "lis": {"skor": 100 * lis_passed / lis_count, "dogru": lis_passed, "toplam": lis_count},
        "timestamp": datetime.now().isoformat(timespec="seconds"),
    }
    target = Path("runs") / "eval" / datetime.now().strftime("%Y%m%d")
    target.mkdir(parents=True, exist_ok=True)
    (target / "heldout.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(run_heldout(), ensure_ascii=False, indent=2))
