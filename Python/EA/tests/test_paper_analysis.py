import csv

import numpy as np
import pytest

from Python.EA.paper_analysis import cross_domain, paper_curves, paper_hit, target_counts, trajectory_metrics
from Python.EA.common import RECORDS


def test_early_auc_uses_first_27_generations_including_the_initial_population():
    values = np.arange(100) / 100

    assert trajectory_metrics(values) == pytest.approx({
        "initial": 0.0, "early_auc": 0.13, "generation_27": 0.26, "terminal": 0.99,
    })


def test_published_hitting_times_respect_maze_score_lattice_and_zelda_readout():
    curves = paper_curves()

    assert paper_hit("maze", curves["maze"]["ea"]) == {
        "first_generation": 22, "digitization_range": [22, 22],
    }
    assert paper_hit("zelda", curves["zelda"]["ea"]) == {
        "first_generation": 27, "digitization_range": [20, 27],
    }
    for domain in ("maze", "zelda"):
        assert paper_hit(domain, curves[domain]["random"]) == {
            "first_generation": None, "digitization_range": [None, None],
        }


def test_time_to_target_includes_searches_that_never_hit():
    half_hit = target_counts([27, 22, None, None])

    assert half_hit["hits_by_generation"] == {"22": 1, "27": 2, "100": 2}
    assert half_hit["right_censored_at_100"] == 2
    assert half_hit["median_first_generation"] == 27
    assert target_counts([100, 22, None, None, None])["median_first_generation"] is None


def test_cross_domain_bootstrap_reproduces_archived_paired_effects():
    with (RECORDS / "e34_input_periodic/per_seed.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))

    results = cross_domain(reversed(rows))
    for boundary, difference, interval in (
        ("periodic", 0.038248467, [-0.00684841, 0.08532843]),
        ("open", 0.042576841, [-0.01734040, 0.10289092]),
    ):
        observed = results[boundary]["maze_minus_zelda"]
        assert observed["difference"] == pytest.approx(difference, abs=1e-8)
        assert observed["ci95"] == pytest.approx(interval, abs=1e-8)
