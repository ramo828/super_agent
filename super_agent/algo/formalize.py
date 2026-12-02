from __future__ import annotations

from typing import Any


EDGE_CASES = (
    "bos",
    "tek eleman",
    "maksimum sinir",
    "tekrarlar",
    "negatif degerler",
    "sirali",
    "ters sirali",
    "hepsi ayni",
    "tasma",
)


def formalize_problem(problem: str, constraints: dict[str, Any] | None = None) -> dict[str, Any]:
    """Create a bounded, implementation-neutral problem specification."""
    text = " ".join((problem or "").split())
    limits = dict(constraints or {})
    n_hint = limits.get("n") or limits.get("N")
    if n_hint is None:
        import re
        match = re.search(r"(?:n\s*(?:<=|=|≤)\s*|1e)([\d\s]+)", text, re.I)
        if match:
            n_hint = match.group(1).strip().replace(" ", "")
    return {
        "girdi_tanimi": text,
        "cikti_tanimi": "Problemin amacina uygun, dogrulanabilir sonuc",
        "kisitlar": limits,
        "belirsizlikler": [] if n_hint is not None else ["N uzeri ust sinir verilmedigi icin makul bir ust sinir varsayiliyor"],
        "kenar_durumlar": list(EDGE_CASES),
        "el_ile_ornekler": [],
        "problem_sinifi_etiketleri": [],
        "hedef_karmasiklik": "N<=12: üstel; N<=25: meet-in-the-middle/bitmask; "
                             "N<=500: O(N^3); N<=5000: O(N^2); "
                             "N<=200000: O(N log N); N<=10000000: O(N)",
    }
