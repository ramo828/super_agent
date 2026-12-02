from __future__ import annotations

import random

from super_agent.algo.algo_atolyesi import algorithmic_triyaj, run_algorithm_workshop
from super_agent.algo.benzerlik import trigram_jaccard
from super_agent.algo.fuzz import differential_check, seeded_inputs
from super_agent.algo.karmasiklik import complexity_table
from super_agent.algo.oracle import brute_force_lis, lis_upper_bound, edit_distance_with_operations
from super_agent.algo.onar_strateji import strategy_for_failure
from super_agent.algo.tasarim_defteri import DesignJournal


def test_triyaj_and_workshop_have_distinct_candidates():
    triage = algorithmic_triyaj("N <= 200000 için en küçük maliyetli en kısa yolu bul")
    assert triage["algoritmik"] is True
    result = run_algorithm_workshop("N <= 200000 için en küçük maliyetli en kısa yolu bul")
    assert result["aktif"] is True
    assert len(result["adaylar"]) >= 3
    assert len({candidate["family"] for candidate in result["adaylar"]}) >= 3


def test_lis_oracle_matches_optimized_solution_for_fuzzed_lists():
    def generate(rng: random.Random):
        return [rng.randint(-20, 20) for _ in range(rng.randint(0, 12))]

    inputs = seeded_inputs(generate, seed=17, count=300)
    ok, mismatch, details = differential_check(lis_upper_bound, brute_force_lis, inputs)
    assert ok is True
    assert mismatch is None
    assert details is None


def test_edit_distance_round_trips_operations():
    distance, operations = edit_distance_with_operations("kitap", "kita")
    assert distance == 1
    assert isinstance(operations, list)


def test_complexity_table_and_repair_strategy():
    table = complexity_table()
    assert table["200000"] == "O(N log N)"
    strategy = strategy_for_failure("tle", repeated_signature_count=2)
    assert "ZORUNLU yaklaşım değişikliği" in strategy["action"]
    assert strategy["phase"] == 3


def test_design_journal_and_similarity(tmp_path):
    journal = DesignJournal(tmp_path)
    path = journal.record({"problem_sinifi": "DP", "secilen_approach": "DP"})
    assert path.exists()
    assert journal.list(limit=1)[0]["problem_sinifi"] == "DP"
    assert 0.0 <= trigram_jaccard("def a(x): return x + 1", "def b(y): return y + 2") <= 1.0
