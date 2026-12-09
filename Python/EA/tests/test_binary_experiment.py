from types import SimpleNamespace

import numpy as np
import pytest

from Python.EA.binary_experiment import BINARY_LARGE, Observations, genotype_id, inference, outcome, study_jobs


def test_saturation_uses_raw_calls_and_distinct_row_major_ids():
    recorded = Observations()
    g = np.zeros((4, 4), dtype=int)
    g[0, 0] = 1
    other = np.roll(g, 1, axis=1)
    full = SimpleNamespace(qualified=True, fitness=1.0)
    recorded.observe(g, SimpleNamespace(qualified=False, fitness=0.9))
    recorded.observe(g, full)
    recorded.observe(g, full)
    recorded.observe(other, full)
    assert recorded.first_hit == 2 and recorded.attempts == 4 and recorded.full_score_calls == 3
    assert recorded.ids == {32768, 16384} and genotype_id(g.tolist()) == 32768


def test_outcome_preserves_disconnection_and_short_path_overlap():
    for regions, path, expected in ((0, 0, "no_floor"), (1, 55, "connected_short"), (1, 56, "pass"),
                                    (2, 55, "disconnected_short"), (2, 56, "disconnected_long")):
        qualifies = expected == "pass"
        assert outcome({"status": "success", "fitness": 1.0 if qualifies else 0.8, "native_pass": qualifies,
                        "diagnostic": {"regions": regions, "path": path, "diagnostic_pass": qualifies}}, 56) == expected
    assert outcome({"status": "contradiction", "fitness": 0., "native_pass": False}, 56) == "wfc_contradiction"


def test_gap_changes_pair_conditions_within_methods_before_bootstrapping():
    groups = {}
    for job in study_jobs():
        point = .3 if job.seed % 2 else .5
        if job.strategy == "k5" or job.problem != BINARY_LARGE:
            point += .125 if job.method == "ea" else .0625
        groups.setdefault(job.group, []).append({"search_seed": job.seed, "quality": point, "native_pass": point})
    result = inference(groups)
    for contrast in (result["k5_gap_change_from_k1"], result["size_gap_change_from_28x28"]):
        for metrics in contrast.values():
            for interval in metrics.values():
                assert interval["difference"] == pytest.approx(.0625)
                assert interval["ci95"] == pytest.approx([.0625, .0625])
