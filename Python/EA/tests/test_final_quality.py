import json
import subprocess
import sys
from unittest.mock import patch

import numpy as np
import pytest

from Python.WFC import Config
from Python.EA import final_quality as fq
from Python.evaluation import evaluate_maze, evaluate_zelda
from Python.EA.common import ROOT


def make_source(tmp_path, domain, *extra):
    out = tmp_path / f"{domain}{'_'.join(extra)}"
    done = subprocess.run([sys.executable, "-m", "Python.EA", "--domain", domain, "--seed-range", "0", "2",
                           "--population", "4", "--generations", "2", *extra, "--output", str(out),
                           "--record-dir", str(tmp_path / "source_records")], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return out


def test_end_to_end(tmp_path):
    sources = {"maze": make_source(tmp_path, "maze"), "maze_sym8": make_source(tmp_path, "maze", "--symmetry", "8"),
               "zelda": make_source(tmp_path, "zelda")}
    with patch.object(fq, "load_source", wraps=fq.load_source) as load_source:
        summary = fq.final_quality(sources, [3, 4, 5], tmp_path / "out", record_dir=tmp_path / "records", name="fq_test")
    assert [call.args for call in load_source.call_args_list] == [(folder,) for folder in sources.values()]
    rows = (tmp_path / "out" / "per_seed.csv").read_text().splitlines()
    assert len(rows) == 1 + 3 * 2 * 2  # header + label x method x seed
    run = json.loads((sources["maze_sym8"] / "random" / "seed_1" / "run.json").read_text())
    genotype, config = np.asarray(run["best"]["genotype"]), Config(**run["config"]["wfc"])
    assert config.symmetry == 8
    expected = np.mean([evaluate_maze(genotype, seed=s, config=config).fitness for s in (3, 4, 5)])
    row = [r.split(",") for r in rows[1:] if r.startswith("maze_sym8,maze-path32,random,1,")][0]
    assert float(row[6]) == pytest.approx(expected) and float(row[9]) == pytest.approx(run["best"]["fitness"] - expected)
    run = json.loads((sources["zelda"] / "ea" / "seed_0" / "run.json").read_text())
    zelda = np.mean([evaluate_zelda(np.asarray(run["best"]["genotype"]), seed=s).fitness for s in (3, 4, 5)])
    row = [r.split(",") for r in rows[1:] if r.startswith("zelda,zelda-8tiles-enemies1to25-path128,ea,0,")][0]
    assert float(row[6]) == pytest.approx(zelda)
    group = summary["groups"]["maze"]
    assert group["ea"]["runs"] == 2 and len(group["ea_minus_random"]["ci95"]) == 2
    assert summary["generation_seeds"] == [3, 4, 5]
    assert (tmp_path / "records" / "fq_test" / "per_seed.csv").exists()
    with pytest.raises(FileExistsError):
        fq.final_quality(sources, [3], tmp_path / "out", record_dir=tmp_path / "records", name="fq_test")


def test_rejects_unknown_domains():
    with pytest.raises(ValueError, match="unsupported domain"):
        fq.scorer("direct-maze-path32")
    with pytest.raises(ValueError, match="unsupported domain"):
        fq.scorer("binary-v0")


def test_panel_caches_repeated_elites():
    panel = fq.Panel([0, 1])
    genotype, wfc = np.zeros((4, 4), dtype=int), {"pattern_size": 2, "input_periodic": True,
                                                   "output_periodic": False, "symmetry": 1, "max_steps": None}
    first = panel.quality("maze-path32", genotype, wfc)
    assert panel.quality("maze-path32", genotype.copy(), dict(wfc)) is first and len(panel.cache) == 1
    assert first["scores"] == [0.0, 0.0] and first["success_rate"] == 1.0
