import numpy as np
import pytest

from Python.EA import benchmark_domains as e31
from Python.WFC import Config


@pytest.mark.parametrize("problem", tuple(e31.SPECS))
def test_e31_scores_native_grid(problem):
    level = np.zeros(e31.SPECS[problem].shape, dtype=int)
    if problem == "smbtile-small-v0":
        level[-2:] = 1
    cfg = Config()
    expected_pass, expected_quality, _ = e31.environment(problem).quality(level)
    got = e31.evaluate(problem, level, 0, cfg, direct=True)
    assert got.qualified == bool(expected_pass)
    assert got.fitness == expected_quality
    assert got.status == "success" and got.grid is level


def test_e31_expansion_keeps_all_primary_conditions():
    rows = []
    for name, spec in e31.SPECS.items():
        for sym in spec.symmetries:
            rows.append({"problem": name, "symmetry": sym, "generation_success_rate": 1,
                         "simulator_entries": 0 if name == "smbtile-small-v0" else 1})
    jobs = list(e31.jobs_for(rows))
    assert len(jobs) == 540
    assert len({job.key for job in jobs}) == len(jobs)
    assert {job.problem for job in jobs if job.input_size == 6} == {"smbtile-small-v0"}
    assert len([job for job in jobs if job.direct]) == 120
    assert all(job.symmetry == 1 for job in jobs if job.problem == "smbtile-small-v0" and not job.direct)


def test_e31_wfc_failure_consumes_candidate_without_scoring(monkeypatch):
    class Contradiction:
        status = "contradiction"

    monkeypatch.setattr(e31, "generate", lambda *args, **kwargs: Contradiction())

    def unexpected_score(*args):
        pytest.fail("a contradictory candidate has no native map to score")

    monkeypatch.setattr(e31, "score_tiles", unexpected_score)
    result = e31.evaluate("sokoban-v0", np.zeros((4, 4), int), 30, Config())
    assert result.status == "contradiction"
    assert result.grid is None and result.fitness == 0 and not result.qualified
