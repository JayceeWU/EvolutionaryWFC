import numpy as np
import pytest

from Python.EA import global_processing as gp
from Python.EA.cost import amortize, per_success
from Python.EA.global_replay import read_levels, reliability
from Python.globalfix import pattern_set
from Python.WFC import Config
from Python.EA.common import write_csv


def test_quantiles_and_retries():
    q = gp.quantiles([0, 1, 2, None])
    assert q["median"] == 1 and q["q90"] == 2 and q["over_cap_share"] == 0.25
    over = gp.quantiles([0, None, None, None])
    assert over["median"] is None and over["over_cap_share"] == 0.75
    r = gp.retries([1.0, 0.5, 0.0, 0.25])
    assert r["share_never"] == 0.25 and r["median_expected_tries"] == 3.0  # median of 1, 2, 4, inf
    assert r["mean_expected_tries_finite"] == pytest.approx(7 / 3)


def test_per_exemplar_rates():
    rows = [{"group": "E", "index": 0, "ok": True}, {"group": "E", "index": 0, "ok": False},
            {"group": "U", "index": 3, "ok": True}]
    assert gp.per_exemplar(rows, lambda r: r["ok"]) == {("E", 0): 0.5, ("U", 3): 1.0}


def test_zelda_rows_for_both_pipelines():
    level = np.zeros((16, 16), int)
    level[1, :6] = [2, 1, 3, 0, 1, 4]                    # one wall between key and door
    ex = {"pipeline": "standard", "symmetry": 1, "group": "E", "index": 0, "_patterns": None}
    row = gp.zelda_row(ex, 30, level, "success")
    assert not row["raw_solvable"] and row["cost"] == 1 and row["solvable"] and row["play"] > 0
    layout = np.zeros((16, 16), int)
    layout[2, :10] = 1
    ex = {"pipeline": "placement", "symmetry": 1, "group": "U", "index": 0,
          "_patterns": pattern_set(np.ones((4, 4), int) * 0, Config())}
    row = gp.zelda_row(ex, 30, layout, "success")
    assert row["cost"] == 3 and row["solvable"] and row["violations"] > 0
    failed = gp.zelda_row(ex, 31, None, "contradiction")
    assert failed["score"] == 0.0 and failed["cost"] is None and not failed["solvable"]


def test_maze_row():
    level = np.zeros((8, 8), int)
    level[0, :3] = 1
    level[0, 4:] = 1
    ex = {"pipeline": "maze", "symmetry": 1, "group": "U", "index": 0}
    row = gp.maze_row(ex, 30, level, "success", None)
    assert row["regions"] == 2 and not row["raw_pass"] and row["carve_cost"] == 1 and row["fill_cost"] == 3


def test_exemplar_evaluation_is_deterministic():
    ex = gp.uniform("maze", 8, (0, 1), 5, 1)[0]
    a, b = gp.evaluate_maze_exemplar(ex), gp.evaluate_maze_exemplar(ex)
    assert a == b and len(a) == len(gp.SEEDS) and {r["gen_seed"] for r in a} == set(gp.SEEDS)
    z = gp.uniform("placement", 1, gp.PLACEMENT_TILES, 5, 1)[0]
    rows = gp.evaluate_zelda_exemplar(z)
    assert all(r["process"] in ("ok", "no_room", "failed") for r in rows)
    assert all(r["solvable"] for r in rows if r["process"] == "ok")


def test_reliability_keeps_failed_and_zero_pass_exemplars(tmp_path):
    rows = [{"pipeline": "maze", "symmetry": 8, "group": "E", "index": i, "gen_seed": seed,
             "raw_pass": raw, "path": path, "carve_cost": count, "fill_cost": count,
             "carve_path": repaired, "fill_path": repaired}
            for i, seed, raw, path, count, repaired in (
                (0, 30, False, 0, None, None), (0, 31, False, 0, None, None),
                (1, 30, True, 17, 0, 17), (1, 31, False, 12, 1, 25),
            )]
    path = tmp_path / "per_level.csv"
    write_csv(path, rows)
    assert read_levels(path) == rows
    summary, per_exemplar = reliability(rows)
    connected = summary["groups"]["maze/8/connected"]["groups"]["E"]
    assert connected["share_never"] == 0.5 and connected["median_expected_tries"] is None
    path_24 = [r for r in per_exemplar if r["metric"] == "carve_path_24"]
    assert [(r["p"], r["expected_attempts"]) for r in path_24] == [(0.0, None), (0.5, 2.0)]


def test_amortization_needs_a_finite_marginal_advantage():
    assert per_success(0.1, 0.25) == 0.4
    costs, first = amortize(2, 0.4, 0.9)
    assert first == 4 and costs["10"] == pytest.approx(0.6)
    assert amortize(1, per_success(0.1, 0), 0.9)[1] is None
    assert amortize(1, 0.4, 0.4)[1] is None
    assert amortize(1, 0.4, None)[1] is None
