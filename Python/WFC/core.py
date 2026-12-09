"""Port of Maxim Gumin's Model.cs and OverlappingModel.cs (MIT).

Copyright (c) 2016 Maxim Gumin. See LICENSE.
Coordinates are (y, x); directions follow the original: left, down, right, up.
"""
from dataclasses import asdict, dataclass
from time import perf_counter
from typing import Literal

import numpy as np

DIRECTIONS = ((0, -1), (1, 0), (0, 1), (-1, 0))
OPPOSITE = (2, 3, 0, 1)


@dataclass(frozen=True)
class Config:
    pattern_size: int = 2
    input_periodic: bool = True
    output_periodic: bool = False
    symmetry: int = 1
    max_steps: int | None = None

    def __post_init__(self):
        if self.pattern_size < 1 or not 1 <= self.symmetry <= 8:
            raise ValueError("pattern_size must be positive and symmetry between 1 and 8")
        if self.max_steps is not None and self.max_steps < 0:
            raise ValueError("max_steps must be nonnegative or None")


@dataclass
class Result:
    status: Literal["success", "contradiction", "step_limit"]
    grid: np.ndarray | None
    seed: int
    config: Config
    pattern_count: int
    steps: int
    elapsed_seconds: float

    def metadata(self):
        return {"status": self.status, "seed": self.seed, "config": asdict(self.config),
                "pattern_count": self.pattern_count, "steps": self.steps,
                "elapsed_seconds": self.elapsed_seconds}


@dataclass
class Catalog:
    patterns: np.ndarray
    weights: np.ndarray
    allowed: tuple


def build_catalog(sample, config=Config()):
    grid = np.asarray(sample)
    n = config.pattern_size
    if grid.ndim != 2 or grid.dtype.kind not in "iu":
        raise ValueError("sample must be a 2D integer grid")
    h, w = grid.shape
    if min(h, w) < n:
        raise ValueError("sample dimensions must be at least pattern_size")
    patterns, weights, indices = [], [], {}
    for y in range(h if config.input_periodic else h - n + 1):
        for x in range(w if config.input_periodic else w - n + 1):
            p = grid[np.ix_((np.arange(n) + y) % h, (np.arange(n) + x) % w)]
            for i in range(config.symmetry):
                if i and i % 2 == 0:
                    p = np.rot90(p)
                variant = np.fliplr(p) if i % 2 else p
                key = tuple(int(v) for v in variant.flat)
                if key not in indices:
                    indices[key] = len(patterns)
                    patterns.append(variant.copy())
                    weights.append(0)
                weights[indices[key]] += 1
    patterns = np.asarray(patterns)
    allowed = []
    for dy, dx in DIRECTIONS:
        relations = []
        for p in patterns:
            neighbors = []
            for j, q in enumerate(patterns):
                if all(p[y, x] == q[y - dy, x - dx]
                       for y in range(max(0, dy), min(n, n + dy))
                       for x in range(max(0, dx), min(n, n + dx))):
                    neighbors.append(j)
            relations.append(np.asarray(neighbors, dtype=np.intp))
        allowed.append(tuple(relations))
    return Catalog(patterns, np.asarray(weights, dtype=float), tuple(allowed))


class Solver:
    def __init__(self, catalog, shape, periodic, rng):
        self.catalog, self.periodic, self.rng = catalog, periodic, rng
        self.h, self.w = shape
        count = len(catalog.weights)
        self.wave = np.ones((self.h, self.w, count), dtype=bool)
        self.compatible = np.empty((self.h, self.w, count, 4), dtype=np.int64)
        for d in range(4):
            self.compatible[..., d] = [len(a) for a in catalog.allowed[OPPOSITE[d]]]
        self.counts = np.full(shape, count, dtype=np.int64)
        self.weight_sums = np.full(shape, catalog.weights.sum())
        self.weight_logs = catalog.weights * np.log(catalog.weights)
        self.log_sums = np.full(shape, self.weight_logs.sum())
        self.stack = []

    def neighbor(self, y, x, d):
        dy, dx = DIRECTIONS[d]
        yy, xx = y + dy, x + dx
        if self.periodic:
            return yy % self.h, xx % self.w
        if 0 <= yy < self.h and 0 <= xx < self.w:
            return yy, xx
        return None

    def ban(self, y, x, p):
        if not self.wave[y, x, p]:
            return
        self.wave[y, x, p] = False
        self.counts[y, x] -= 1
        self.weight_sums[y, x] -= self.catalog.weights[p]
        self.log_sums[y, x] -= self.weight_logs[p]
        self.stack.append((y, x, p))

    def propagate(self):
        while self.stack:
            y, x, p = self.stack.pop()
            for d in range(4):
                pos = self.neighbor(y, x, d)
                if pos is None:
                    continue
                yy, xx = pos
                for q in self.catalog.allowed[d][p]:
                    if self.wave[yy, xx, q]:
                        self.compatible[yy, xx, q, d] -= 1
                        if self.compatible[yy, xx, q, d] == 0:
                            self.ban(yy, xx, q)
        return bool(np.all(self.counts > 0))

    def initialize(self):
        for y in range(self.h):
            for x in range(self.w):
                for p in range(len(self.catalog.weights)):
                    if any(self.neighbor(y, x, d) is not None and
                           len(self.catalog.allowed[d][p]) == 0 for d in range(4)):
                        self.ban(y, x, p)
        return self.propagate()

    def restrict_output(self, mask):
        """Ban patterns in every window that overlaps a constrained output tile."""
        patterns = self.catalog.patterns
        n = patterns.shape[1]
        for y, x in sorted(mask):
            tiles = mask[y, x]
            for dy in range(n):
                for dx in range(n):
                    ay, ax = y - dy, x - dx
                    if self.periodic:
                        ay, ax = ay % self.h, ax % self.w
                    elif not (0 <= ay < self.h and 0 <= ax < self.w):
                        continue
                    for p, tile in enumerate(patterns[:, dy, dx]):
                        if int(tile) not in tiles:
                            self.ban(ay, ax, p)

    def select(self):
        best, pos = float("inf"), None
        for y in range(self.h):
            for x in range(self.w):
                if self.counts[y, x] <= 1:
                    continue
                total = self.weight_sums[y, x]
                entropy = np.log(total) - self.log_sums[y, x] / total
                if entropy <= best:
                    score = entropy + 1e-6 * self.rng.random()
                    if score < best:
                        best, pos = score, (y, x)
        return pos

    def solve(self, max_steps):
        steps = 0
        if not self.initialize():
            return "contradiction", steps
        while (pos := self.select()) is not None:
            if max_steps is not None and steps >= max_steps:
                return "step_limit", steps
            y, x = pos
            choices = np.flatnonzero(self.wave[y, x])
            weights = self.catalog.weights[choices]
            p = self.rng.choice(choices, p=weights / weights.sum())
            for q in choices:
                if p != q:
                    self.ban(y, x, q)
            steps += 1
            if not self.propagate():
                return "contradiction", steps
        return "success", steps


def generate(sample, *, output_shape, seed, config=Config(), output_mask=None):
    """Generate once, optionally restricting tiles at (row, column) coordinates in output_mask.

    The mask maps output cells to allowed integer tile IDs (used by E47); an unsatisfiable
    restriction returns a contradiction. Output cells absent from the mask keep their usual domain.
    """
    start = perf_counter()
    n = config.pattern_size
    h, w = output_shape
    if min(h, w) < n:
        raise ValueError(f"output shape ({h}, {w}) must be at least pattern_size {n}")
    if output_mask and any(not (0 <= y < h and 0 <= x < w) for y, x in output_mask):
        raise ValueError("output_mask coordinates must lie inside the output shape")
    catalog = build_catalog(sample, config)
    anchors = (h, w) if config.output_periodic else (h - n + 1, w - n + 1)
    solver = Solver(catalog, anchors, config.output_periodic, np.random.default_rng(seed))
    if output_mask:
        solver.restrict_output(output_mask)
    status, steps = solver.solve(config.max_steps)
    grid = None
    if status == "success":
        ids = solver.wave.argmax(axis=2)
        grid = np.empty((h, w), dtype=catalog.patterns.dtype)
        for y in range(h):
            for x in range(w):
                ay, ax = min(y, anchors[0] - 1), min(x, anchors[1] - 1)
                grid[y, x] = catalog.patterns[ids[ay, ax], y - ay, x - ax]
    return Result(status, grid, seed, config, len(catalog.weights), steps, perf_counter() - start)
