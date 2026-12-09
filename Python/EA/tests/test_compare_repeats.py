import json
import subprocess
import sys

import numpy as np
import pytest

from Python.WFC import Config
from Python.EA import compare_repeats as cr
from Python.evaluation import evaluate_maze
from Python.EA.common import ROOT


def make_sources(tmp_path, monkeypatch):
    """Tiny protocol: budget 40, k in (1, 2), seeds 0-1, both domains."""
    monkeypatch.setattr(cr, "REPEATS", (1, 2))
    monkeypatch.setattr(cr, "BUDGET", 40)
    monkeypatch.setattr(cr, "SEEDS", [0, 1])
    sources = {}
    for domain in ("maze", "zelda"):
        sources[domain] = {}
        for k in (1, 2):
            out = tmp_path / f"{domain}{k}"
            done = subprocess.run([sys.executable, "-m", "Python.EA", "--domain", domain, "--seed-range", "0", "2",
                                   "--repeats", str(k), "--generations", str(4 // k), "--output", str(out),
                                   "--record-dir", str(tmp_path / "source_records")],
                                  cwd=ROOT, capture_output=True, text=True)
            assert done.returncode == 0, done.stderr
            sources[domain][k] = out
    return sources


def test_end_to_end(tmp_path, monkeypatch):
    sources = make_sources(tmp_path, monkeypatch)
    summary = cr.compare_repeats(sources, tmp_path / "out", record_dir=tmp_path / "records", name="e15_test")
    rows = list((tmp_path / "out" / "per_seed.csv").read_text().splitlines())
    assert len(rows) == 1 + 2 * 2 * 2 * 2  # header + domain x k x method x seed
    maze = summary["results"]["maze"]["groups"]
    assert maze["k1_ea"]["vs_k1"] is None and len(maze["k2_ea"]["vs_k1"]["ci95"]) == 2
    run = json.loads((sources["maze"][2] / "ea" / "seed_0" / "run.json").read_text())
    expected = np.mean([evaluate_maze(np.asarray(run["best"]["genotype"]), seed=s, config=Config()).fitness
                        for s in (0, 1)])
    first = [r for r in rows[1:] if r.startswith("maze,2,2,ea,0,")][0].split(",")
    assert float(first[6]) == pytest.approx(expected) and float(first[9]) == pytest.approx(run["best"]["fitness"] - expected)
    assert (tmp_path / "records" / "e15_test" / "final_quality.png").exists()


def test_bootstrap_difference():
    result = cr.bootstrap_mean_difference([1.0] * 30, [0.0] * 30)
    assert result == {"difference": 1.0, "ci95": [1.0, 1.0]}
    noisy = cr.bootstrap_mean_difference(list(np.linspace(0, 1, 30)), list(np.linspace(0, 1, 30)))
    assert noisy["difference"] == 0 and noisy["ci95"][0] < 0 < noisy["ci95"][1]
