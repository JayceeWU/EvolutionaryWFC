import numpy as np
import pytest

from Python.EA import heldout as ho


def test_average_ranks_and_spearman():
    assert ho.average_ranks([10, 30, 20, 30]).tolist() == [1.0, 3.5, 2.0, 3.5]
    x = np.arange(20.0)
    assert ho.spearman(x, x ** 3) == pytest.approx(1.0)
    assert ho.spearman(x, -x) == pytest.approx(-1.0)


def test_paired_bootstrap():
    assert ho.paired_bootstrap([0.25] * 10) == {"difference": 0.25, "ci95": [0.25, 0.25]}
    noisy = ho.paired_bootstrap(list(np.linspace(-1, 1, 21)))
    assert noisy["difference"] == pytest.approx(0) and noisy["ci95"][0] < 0 < noisy["ci95"][1]


def table(totals, seeds):
    totals = np.asarray(totals, dtype=float)
    return {"ids": np.arange(len(totals)), "total": totals, "mean": totals / len(seeds), "seeds": seeds}


def test_compare_enumerations_tracks_the_panel_optimum():
    a = table([3, 9, 6, 0, 9 - 1e-9], list(range(30)))  # id 1 is the unique panel-A optimum
    b = table([6, 3, 9, 0, 6], list(range(30, 60)))     # it falls to rank 4 on panel B; ids 0 and 4 tie
    result = ho.compare_enumerations(a, b)
    best_a, best_b = result["best_a"][0], result["best_b"][0]
    assert [r["id"] for r in result["best_a"]] == [1] and best_a["rank_b"] == 4 and best_a["mean_b"] == 0.1
    assert best_b["id"] == 2 and best_b["rank_a"] == 3
    assert result["best_60"][0]["id"] == 2 and result["best_60"][0]["mean_60"] == pytest.approx(15 / 60)
    assert ho.rank_of(b["total"], 4) == 2 and ho.rank_of(b["total"], 0) == 2  # ties share the better rank
    assert result["top_overlap"]["10"] == 5 and -1 <= result["spearman_mean_a_vs_b"] <= 1


def test_read_enumeration(tmp_path):
    folder = tmp_path / "enum"
    folder.mkdir()
    (folder / "summary.json").write_text('{"seeds": [30, 31], "config": {"input_periodic": true}}')
    (folder / "scores.csv").write_text("id,genotype,total,mean\n0,0000000000000000,0.5,0.25\n1,0000000000000001,1,0.5\n")
    data = ho.read_enumeration(folder)
    assert data["config"] == {"input_periodic": True}
    assert data["total"].tolist() == [0.5, 1.0] and data["mean"].tolist() == [0.25, 0.5]


def test_maze_ids_match_enumeration_encoding():
    genotype = [[0, 1, 0, 1], [0, 1, 1, 1], [0, 1, 0, 1], [0, 1, 0, 1]]  # E08's optimum
    assert ho.maze_id(genotype) == 22357 and format(22357, "016b") == "0101011101010101"
