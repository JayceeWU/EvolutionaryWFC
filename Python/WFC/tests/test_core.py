import numpy as np
import pytest

from Python.WFC import Config, generate
from Python.WFC.core import DIRECTIONS, Solver, build_catalog


def test_invalid_inputs_do_not_become_wfc_outcomes():
    config = Config(output_periodic=True)
    sample = [[0, 0], [0, 0]]
    with pytest.raises(ValueError, match="output shape"):
        generate(sample, output_shape=(1, 3), seed=0, config=config)
    with pytest.raises(ValueError, match="output_mask"):
        generate(sample, output_shape=(3, 3), seed=0, config=config, output_mask={(-1, 0): {1}})
    with pytest.raises(ValueError, match="integer grid"):
        generate([[0., 0.], [0., 0.]], output_shape=(3, 3), seed=0)
    with pytest.raises(ValueError, match="symmetry"):
        Config(symmetry=9)


def assert_legal(sample, result):
    catalog = build_catalog(sample, result.config)
    keys = {tuple(p.flat) for p in catalog.patterns}
    grid, n = result.grid, result.config.pattern_size
    h, w = grid.shape
    for y in range(h if result.config.output_periodic else h - n + 1):
        for x in range(w if result.config.output_periodic else w - n + 1):
            p = grid[np.ix_((np.arange(n) + y) % h, (np.arange(n) + x) % w)]
            assert tuple(p.flat) in keys


def test_window_counts_and_frequencies():
    for periodic, total in ((False, 9), (True, 16)):
        cat = build_catalog(np.zeros((4, 4), dtype=int), Config(input_periodic=periodic))
        assert cat.weights.tolist() == [total]
        assert build_catalog(np.arange(16).reshape(4, 4), Config(input_periodic=periodic)).weights.sum() == total
    cat = build_catalog([[0, 0, 0], [0, 0, 0], [0, 0, 1]], Config(input_periodic=False))
    assert sorted(cat.weights.tolist()) == [1, 3]


def test_manual_adjacency():
    cat = build_catalog([[0, 1, 2], [3, 4, 5]], Config(input_periodic=False))
    assert cat.allowed[2][0].tolist() == [1]
    assert cat.allowed[0][1].tolist() == [0]
    assert not len(cat.allowed[2][1])


@pytest.mark.parametrize("symmetry", range(1, 9))
def test_symmetry_preserves_pattern_order(symmetry):
    cat = build_catalog([[0, 1], [2, 3]], Config(input_periodic=False, symmetry=symmetry))
    variants = [(0, 1, 2, 3), (1, 0, 3, 2), (1, 3, 0, 2), (3, 1, 2, 0),
                (3, 2, 1, 0), (2, 3, 0, 1), (2, 0, 3, 1), (0, 2, 1, 3)]
    assert [tuple(pattern.flat) for pattern in cat.patterns] == variants[:symmetry]
    assert cat.weights.tolist() == [1] * symmetry


def naive_propagate(wave, cat, periodic):
    wave = wave.copy()
    h, w, _ = wave.shape
    while True:
        before = wave.copy()
        for y, x in np.ndindex((h, w)):
            for d, (dy, dx) in enumerate(DIRECTIONS):
                yy, xx = y + dy, x + dx
                if periodic:
                    yy, xx = yy % h, xx % w
                elif not (0 <= yy < h and 0 <= xx < w):
                    continue
                for p in np.flatnonzero(wave[y, x]):
                    if not any(wave[yy, xx, q] for q in cat.allowed[d][p]):
                        wave[y, x, p] = False
        if np.array_equal(before, wave):
            return wave


@pytest.mark.parametrize("periodic", [False, True])
def test_stack_propagation_matches_independent_oracle(periodic):
    for seed in range(12):
        rng = np.random.default_rng(seed)
        cat = build_catalog(rng.integers(0, 2, (4, 4)))
        solver = Solver(cat, (3, 4), periodic, rng)
        solver.initialize()
        for _ in range(3):
            y, x = int(rng.integers(3)), int(rng.integers(4))
            solver.ban(y, x, int(rng.integers(len(cat.weights))))
        expected = naive_propagate(solver.wave, cat, periodic)
        solver.propagate()
        np.testing.assert_array_equal(solver.wave, expected)


def test_weighted_entropy_selects_three_candidates_before_two():
    cat = build_catalog(np.arange(16).reshape(4, 4))
    cat.weights[:5] = [100, 1, 1, 10, 10]
    solver = Solver(cat, (1, 2), False, np.random.default_rng(0))
    for p in range(len(cat.weights)):
        if p not in (0, 1, 2):
            solver.ban(0, 0, p)
        if p not in (3, 4):
            solver.ban(0, 1, p)
    assert solver.select() == (0, 0)


@pytest.mark.parametrize("periodic", [False, True])
@pytest.mark.parametrize("shape", [(8, 8), (16, 16), (5, 9)])
def test_generation_legality_repeatability(shape, periodic):
    sample = [[0, 0, 0, 0], [0, 1, 1, 0], [0, 1, 0, 0], [0, 1, 1, 1]]
    config = Config(output_periodic=periodic)
    a = generate(sample, output_shape=shape, seed=3, config=config)
    b = generate(sample, output_shape=shape, seed=3, config=config)
    assert a.status == b.status == "success"
    assert a.grid.shape == shape
    np.testing.assert_array_equal(a.grid, b.grid)
    assert a.steps == b.steps
    assert_legal(sample, a)


def test_uniform_and_limits_and_contradiction():
    result = generate([[17, 17], [17, 17]], output_shape=(3, 5), seed=0, config=Config(max_steps=0))
    assert result.status == "success" and result.steps == 0
    assert np.all(result.grid == 17)
    result = generate([[0, 1], [1, 0]], output_shape=(8, 8), seed=0, config=Config(max_steps=0))
    assert result.status == "step_limit" and result.grid is None
    # An odd toroidal checkerboard is unsatisfiable.
    result = generate([[0, 1], [1, 0]], output_shape=(3, 3), seed=0, config=Config(output_periodic=True))
    assert result.status == "contradiction" and result.grid is None
    result = generate([[0, 1], [2, 3]], output_shape=(4, 4), seed=0, config=Config(input_periodic=False))
    assert result.status == "contradiction" and result.steps == 0


@pytest.mark.parametrize("periodic", [False, True])
def test_output_mask_constrains_overlapping_windows(periodic):
    sample = [[0, 1], [1, 0]]
    config = Config(output_periodic=periodic, max_steps=0)
    mask = {(0, 4): {1}, (0, 5): {0}, (3, 4): {0, 1}}
    result = generate(sample, output_shape=(4, 6), seed=4, config=config, output_mask=mask)
    assert result.status == "success" and result.steps == 0
    expected = 1 - np.indices((4, 6)).sum(axis=0) % 2
    np.testing.assert_array_equal(result.grid, expected)
    assert_legal(sample, result)
    impossible = generate(sample, output_shape=(4, 6), seed=4, config=config,
                          output_mask=mask | {(0, 0): {0}})
    assert impossible.status == "contradiction" and impossible.grid is None and impossible.steps == 0


def test_empty_output_mask_preserves_unconstrained_result():
    sample = [[0, 0, 1], [0, 1, 0], [1, 0, 1]]
    args = {"output_shape": (4, 6), "seed": 32}
    result, empty = generate(sample, **args), generate(sample, **args, output_mask={})
    assert (result.status, result.steps) == (empty.status, empty.steps)
    np.testing.assert_array_equal(result.grid, empty.grid)


@pytest.mark.parametrize("periodic", [False, True])
def test_random_inputs_preserve_patterns_and_tile_ids(periodic):
    for seed in range(20):
        sample = np.random.default_rng(seed).choice([-7, 12, 999], (4, 4))
        result = generate(sample, output_shape=(5, 7), seed=seed,
                          config=Config(output_periodic=periodic))
        if result.status == "success":
            assert_legal(sample, result)
            assert set(np.unique(result.grid)) <= set(np.unique(sample))
        else:
            assert result.status == "contradiction" and result.grid is None


@pytest.mark.parametrize("periodic", [False, True])
def test_larger_patterns_and_global_rng_isolation(periodic):
    np.random.seed(123)
    before = np.random.get_state()
    sample = [[0, 1, 0, 1], [1, 0, 1, 0], [0, 1, 0, 1], [1, 0, 1, 0]]
    result = generate(sample, output_shape=(6, 8), seed=42,
                      config=Config(pattern_size=3, output_periodic=periodic))
    assert result.status == "success"
    assert_legal(sample, result)
    after = np.random.get_state()
    assert before[0] == after[0] and before[2:] == after[2:]
    np.testing.assert_array_equal(before[1], after[1])
