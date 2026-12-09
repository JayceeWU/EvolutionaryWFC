from dataclasses import dataclass

import pytest

from Python.EA.adaptive import run_adaptive
from Python.EA.domains import Domain


@dataclass
class Score:
    seed: int
    fitness: float = 0.5
    status: str = "success"

    def metadata(self):
        return {"seed": self.seed, "fitness": self.fitness, "status": self.status}


@pytest.mark.parametrize("method,samples", [("cumulative", 40), ("racing", 20)])
def test_adaptive_budget_includes_every_repeat_and_handles_duplicate_genotypes(method, samples):
    calls = []

    def evaluate(genotype, seed, config):
        calls.append(seed)
        return Score(seed)

    result = run_adaptive(method, Domain("constant", (0,), evaluate), seed=4, budget=40)
    assert result["evaluations"] == len(set(calls)) == 40
    assert [r["evaluations"] for r in result["history"]] == [20, 40]
    assert result["best"]["evaluation"]["samples"] == samples
    for row in result["history"]:
        assert row["initial_calls"] == row["extra_calls"] == 10
        assert [a["extra_calls"] for a in row["extra_allocations"]] == [10]


def test_racing_evaluates_distinct_challengers_and_breaks_ties_by_candidate_order():
    domain = Domain("flat", (0, 1), lambda genotype, seed, config: Score(seed))
    result = run_adaptive("racing", domain, seed=0, budget=20)
    allocations = result["history"][0]["extra_allocations"]
    assert len({tuple(map(tuple, a["genotype"])) for a in allocations}) == 3
    assert [a["extra_calls"] for a in allocations] == [4, 3, 3]
    assert result["best"]["genotype"] == allocations[0]["genotype"]


def test_invalid_budget_does_not_evaluate_any_candidates():
    def evaluate(genotype, seed, config):
        pytest.fail("invalid budget reached the evaluator")

    with pytest.raises(ValueError, match="multiple of 20"):
        run_adaptive("cumulative", Domain("flat", (0, 1), evaluate), seed=0, budget=99)
