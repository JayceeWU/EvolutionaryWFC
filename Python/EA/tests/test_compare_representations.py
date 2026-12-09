import copy
from types import SimpleNamespace

import numpy as np

from Python.EA import SearchConfig, direct_maze_domain, run
from Python.EA.compare_representations import SEEDS, final_evaluation


def test_direct_final_quality_does_not_reselect():
    r = run("ea",direct_maze_domain(),seed=0,config=SearchConfig(population=4,generations=2))
    record=r.metadata()
    original=copy.deepcopy(record)
    result=final_evaluation(record,"maze","direct")
    assert result["scores"] == [r.best.fitness] and result["std"] == 0
    assert result["actual_scoring_calls"] == 1 and result["success_rate"] == 1
    assert record == original


def test_maze_lookup_uses_fixed_panel_and_keeps_search_elite():
    record={"best":{"genotype":[[0]*4 for _ in range(4)],"fitness":.99}}
    table={0:{"scores":np.arange(30)/30,"failed":[0]}}
    result=final_evaluation(record,"maze","wfc",table)
    assert result["mean"] == float(np.mean(np.arange(30)/30))
    assert result["actual_scoring_calls"] == 0 and result["mode"] == "enumeration_lookup"
    assert result["success_rate"] == 29/30 and record["best"]["fitness"] == .99


def test_zelda_rechecks_all_fixed_seeds_including_failures(monkeypatch):
    calls=[]
    def evaluate(g,*,seed,config):
        calls.append(seed)
        return SimpleNamespace(fitness=.5 if seed%2==0 else 0,
                               status="success" if seed%2==0 else "contradiction",
                               wfc=SimpleNamespace(grid=np.ones((16,16),dtype=int) if seed%2==0 else None))
    monkeypatch.setattr("Python.EA.compare_representations.evaluate_zelda",evaluate)
    record={"best":{"genotype":[[1]*4 for _ in range(4)],"fitness":.99},
            "config":SearchConfig().metadata()}
    result=final_evaluation(record,"zelda","wfc")
    assert calls == SEEDS and result["scores"] == [.5,0]*15
    assert result["mean"] == .25 and result["std"] == .25 and result["success_rate"] == .5
    assert result["actual_scoring_calls"] == 30 and record["best"]["fitness"] == .99
