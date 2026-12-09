import csv

import numpy as np

from Python.EA import native_binary
from Python.EA.native_binary import PANEL_SIZE, Table, ceiling, native_metrics, read_native_table


def table(totals, passes):
    samples = np.ones((len(totals), PANEL_SIZE), dtype=bool)
    return Table(samples.astype(float), np.array(totals), samples, np.ones(len(totals)), np.array(passes))


def test_native_binary_pass_requires_both_connected_and_path_target():
    assert native_metrics(1, 55)[0] is False
    assert native_metrics(1, 56) == (True, 1.0)
    assert native_metrics(1, 57) == (True, 1.0)
    assert native_metrics(2, 56)[0] is False


def test_ceiling_breaks_training_ties_without_reselecting_on_holdout():
    train = table([20, 21, 23, 23, 4], [15, 20, 20, 20, 0])
    test = table([13, 10, 10, 9, 11], [0, 3, 1, 0, 4])
    result = ceiling(train, test)
    assert result["training_qualification_tied_ids"] == [1, 2, 3]
    assert result["train"]["genotype_id"] == result["heldout"]["genotype_id"] == 2
    assert result["train"]["qualification_tie_count"] == 3
    assert result["train"]["quality_tie_count"] == 2
    assert result["heldout"]["quality_rank"] == result["heldout"]["qualification_rank"] == 3
    assert result["heldout_observed_maximum"]["qualification_tied_ids"] == [4]
    assert result["heldout_observed_maximum"]["representative"]["genotype_id"] == 4
    assert result["ever_native_pass_across_both_panels"] == 5
    assert result["always_native_pass_across_both_panels"] == 0


def write_panel(folder, metric_ids):
    start = 30
    seeds = range(start, start + PANEL_SIZE)
    scores = ["id", "genotype", "rank", "class", "class_size", "mean", "std", "total", "success_rate",
              "failed_seeds", *(f"seed_{seed}" for seed in seeds)]
    metrics = ["id", *(f"{field}_{seed}" for seed in seeds for field in ("regions", "path"))]
    with (folder / "scores.csv").open("w", newline="", encoding="utf-8") as stream:
        csv.writer(stream).writerows([scores, *[[i, format(i, "016b"), 1, i, 1, 1, 0, PANEL_SIZE,
                                               1, "", *([1] * PANEL_SIZE)] for i in metric_ids]])
    with (folder / "metrics.csv").open("w", newline="", encoding="utf-8") as stream:
        csv.writer(stream).writerows([metrics, *[[i, *([1, 56] * PANEL_SIZE)] for i in metric_ids]])


def test_native_table_counts_passes(tmp_path, monkeypatch):
    monkeypatch.setattr(native_binary, "GENOTYPES", 2)
    write_panel(tmp_path, [0, 1])
    assert read_native_table(tmp_path, 30).passes.tolist() == [PANEL_SIZE, PANEL_SIZE]
