import pytest

from Python.EA.placement_racing import METHODS, SEARCH_METHODS, comparisons, tasks


def test_deployment_reuses_the_same_seeds_within_block_only():
    seeds = (27000, 27001)
    blocks = {seed: {"searches": [{"method": method, "run": {"best": {"genotype": [[1] * 4] * 4, "fitness": .9},
                                                           "elapsed_seconds": 1, "evaluations": 1000}}
                                 for method in SEARCH_METHODS]} for seed in seeds}
    panel = list(tasks(blocks, seeds, 28000, 100))
    assert [method for (method, _), _, _ in panel] == list(METHODS + METHODS[1:] + METHODS[:1])
    for (method, seed), task, selection in panel:
        first = 28000 + (seed - 27000) * 100
        assert task["seeds"] == list(range(first, first + 100))
        if method == "uniform":
            assert task["uniform_seed"] == seed
        if method in SEARCH_METHODS:
            assert selection["search_evaluations"] == 1000


def test_comparison_uses_pooled_rates_not_mean_of_group_rates():
    def rows(counts, times):
        return [{"distinct_qualified": q, "total_seconds": t} for q, t in zip(counts, times, strict=True)]

    groups = {"single": rows([10, 80], [1, 9]), "fixed5": rows([10, 80], [1, 9]),
              "racing": rows([10, 80], [1, 3])}
    methods = {name: {"unique_per_second": sum(row["distinct_qualified"] for row in runs) /
                      sum(row["total_seconds"] for row in runs)} for name, runs in groups.items()}
    result = comparisons(groups, methods)
    assert result["racing"]["difference"] == pytest.approx(13.5)
    assert result["racing"]["relative_improvement"] == pytest.approx(1.5)
    assert result["fixed5"]["ci95"] == [0.0, 0.0]
