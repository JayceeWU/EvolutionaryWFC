import numpy as np

from Python.EA.figure1_forensics import canonical, maze_level, pattern_set, windows
from Python.EA.robustness import advantage_gap
from Python.WFC import Config
from Python.WFC.core import build_catalog
from Python.evaluation import score_maze
from Python.EA.common import RECORDS


def test_canonical_is_invariant_under_rotation_and_reflection():
    w = (1, 2, 3, 4)
    p = np.array(w).reshape(2, 2)
    for q in (np.rot90(p), np.fliplr(p), np.rot90(np.fliplr(p), 3)):
        assert canonical(tuple(int(v) for v in q.flat)) == canonical(w)


def test_fast_patterns_match_the_wfc_catalog():
    rng = np.random.default_rng(1)
    for _ in range(12):
        sample = rng.integers(0, 3, (4, 4))
        for symmetry in (1, 8):
            for periodic in (True, False):
                catalog = build_catalog(sample, Config(pattern_size=2, input_periodic=periodic, symmetry=symmetry))
                assert pattern_set(sample, symmetry, periodic) == {tuple(int(v) for v in p.flat) for p in catalog.patterns}


def test_fig1a_maze_reads_and_scores_as_recorded():
    level = maze_level(RECORDS / "paper_fig1a_maze_ea.png")
    score = score_maze(level, path_target=32)
    assert level.shape == (8, 8) and score.regions == 2 and score.path == 17
    assert len(windows(level)) == 13


def test_advantage_gap_pairs_seeds_within_domains():
    runs = lambda vals: [{"seed": s, "heldout": v} for s, v in enumerate(vals)]
    groups = {("maze", "ea"): runs([0.9, 0.8]), ("maze", "random"): runs([0.5, 0.4]),
              ("zelda", "ea"): runs([0.6, 0.6]), ("zelda", "random"): runs([0.5, 0.5])}
    gap = advantage_gap(groups)
    assert abs(gap["difference"] - 0.3) < 1e-12 and np.allclose(gap["ci95"], [0.3, 0.3])  # constant advantages
