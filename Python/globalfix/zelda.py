"""Zelda requirements, constructive placement and bounded repair.

Requirement ("statically solvable"): exactly one player, key and door, a path from the player to the key that
does not cross the door, and a path from the key to the door. These are the Benchmark's own semantics:
ZeldaProblem.info measures player->key over tiles {empty, player, key, enemy} and key->door additionally over
the door, and Rplay's reachability is 1 exactly when both distances are positive. Enemies are passable
(no combat is simulated), so this is static solvability, not a win rate.

Tiles: 0 wall, 1 empty, 2 player, 3 key, 4 door, 5-7 enemies.
"""
from dataclasses import dataclass

import numpy as np

from Python.evaluation.zelda import zelda_info
from .grid import INF, bfs_steps, carve_search, components, flat, neighbour_lists, path_to

WALL, EMPTY, PLAYER, KEY, DOOR = 0, 1, 2, 3, 4
ENEMIES = (5, 6, 7)
ENTITIES = (PLAYER, KEY, DOOR)
PLACEMENT_TILES = (WALL, EMPTY) + ENEMIES  # genotype tiles when entities are placed after generation


def check(level):
    """Entity counts, the Benchmark's two distances, and whether the level is statically solvable."""
    info = zelda_info(np.asarray(level))
    solvable = info["players"] == info["keys"] == info["doors"] == 1 and info["player_key"] > 0 \
        and info["key_door"] > 0
    return {k: int(info[k]) for k in ("players", "keys", "doors", "enemies", "player_key", "key_door")} | \
        {"solvable": bool(solvable)}


@dataclass
class PlaceResult:
    status: str          # "ok" or "no_room" (no passable region with three empty cells)
    level: np.ndarray
    positions: tuple | None  # (player, key, door) cell indices
    cost: int            # cells changed

    def metadata(self):
        return {"status": self.status, "positions": None if self.positions is None else list(self.positions),
                "cost": self.cost}


@dataclass
class RepairResult:
    status: str          # "ok" (cost <= cap), "over_budget" or "no_room"
    level: np.ndarray    # repaired level when cost is known, else the input
    cost: int | None     # cells whose tile changed; None when the extra entities alone exceed the cap
    base: int            # entity fixes |players-1| + |keys-1| + |doors-1| (a placement may reuse a removed cell)
    removed: int         # extra entities turned into floor or into a missing entity
    placed: int          # missing entity types
    carved: int | None   # walls opened
    positions: tuple | None

    def metadata(self):
        return {"status": self.status, "cost": self.cost, "base": self.base, "removed": self.removed,
                "placed": self.placed, "carved": self.carved,
                "positions": None if self.positions is None else list(self.positions)}


def _choose(empty, excluded, cost, steps):
    """Empty cell outside `excluded` with the lowest carve cost, then the longest route, then the lowest index."""
    best = None
    for i, ok in enumerate(empty):
        if not ok or i in excluded or cost[i] >= INF:
            continue
        key = (cost[i], -steps[i], i)
        if best is None or key < best:
            best = key
    return None if best is None else best[2]


def place(level):
    """Put one player, key and door on empty cells of the largest open region of an entity-free level.

    Player and door take the two ends of a double-sweep longest shortest path; the key takes the cell that
    maximises player->key (avoiding the door) plus key->door. Exactly three cells change.
    """
    h, w, cells = flat(level)
    if any(c in ENTITIES for c in cells):
        raise ValueError("placement expects a level without players, keys or doors")
    nbrs = neighbour_lists(h, w)
    passable = [c == EMPTY or c in ENEMIES for c in cells]
    empty = [c == EMPTY for c in cells]
    labels, sizes = components(passable, nbrs)
    counts = [0] * len(sizes)
    for i, label in enumerate(labels):
        if label >= 0 and empty[i]:
            counts[label] += 1
    unchanged = PlaceResult("no_room", np.asarray(level).copy(), None, 0)
    if not counts or max(counts) < 3:
        return unchanged
    region = counts.index(max(counts))
    cells_in = [i for i in range(len(cells)) if labels[i] == region and empty[i]]
    d0 = bfs_steps(passable, cells_in[0], nbrs)
    a = max(cells_in, key=lambda i: (d0[i], -i))
    da = bfs_steps(passable, a, nbrs)
    b = max((i for i in cells_in if i != a), key=lambda i: (da[i], -i))
    from_player = bfs_steps(passable, a, nbrs, blocked=(b,))
    from_door = bfs_steps(passable, b, nbrs)
    keys = [i for i in cells_in if i not in (a, b) and from_player[i] > 0 and from_door[i] > 0]
    if not keys:
        return unchanged
    k = max(keys, key=lambda i: (from_player[i] + from_door[i], -i))
    out = list(cells)
    out[a], out[k], out[b] = PLAYER, KEY, DOOR
    return PlaceResult("ok", np.array(out).reshape(h, w), (a, k, b), 3)


def _complete(cleared, nbrs, search, p, k, d):
    """Fill in missing entities next to the kept ones, then open walls along both legs.

    `search(start, blocked)` is carve_search on the cleared level (cached). Returns
    (level, positions, carved, steps) or None when no placement exists.
    """
    empty = [c == EMPTY for c in cleared]
    taken = {x for x in (p, k, d) if x is not None}
    door_block = () if d is None else (d,)
    if k is None:
        if p is None:
            cost, steps, _ = search(d, ())
        else:
            cost, steps, _ = search(p, door_block)
            if d is not None:
                c2, s2, _ = search(d, ())
                cost = [min(a + b, INF) for a, b in zip(cost, c2)]
                steps = [a + b for a, b in zip(steps, s2)]
        k = _choose(empty, taken, cost, steps)
        if k is None:
            return None
        taken.add(k)
    if p is None:
        cost, steps, _ = search(k, door_block)
        p = _choose(empty, taken, cost, steps)
        if p is None:
            return None
        taken.add(p)
    c1, s1, parent = search(p, door_block)
    if c1[k] >= INF:
        return None
    route1 = path_to(parent, p, k)
    if d is None:
        cost, steps, _ = search(k, ())
        d = _choose(empty, taken | set(route1), cost, steps)
        if d is None:
            return None
    out = list(cleared)
    out[p], out[k], out[d] = PLAYER, KEY, DOOR
    carved = 0
    for c in route1:
        if out[c] == WALL:
            out[c], carved = EMPTY, carved + 1
    # Entities are passable for the key->door leg, so with no wall opened the cleared level's search applies.
    c2, s2, parent = search(k, ()) if carved == 0 else \
        carve_search([c != WALL for c in out], [c == WALL for c in out], k, nbrs)
    for c in path_to(parent, k, d):
        if out[c] == WALL:
            out[c], carved = EMPTY, carved + 1
    return out, (p, k, d), carved, s1[k] + s2[d]


def repair(level, cap=32, *, prune=True):
    """Fewest-change fix of a generated level, reported up to `cap` changed cells.

    Extra players, keys and doors become empty floor and missing ones are added; which existing entity of
    each type to keep is searched exhaustively, missing ones go on the empty cell that is cheapest to connect,
    and walls on the cheapest player->key (door-avoiding) and key->door routes are opened. The cost is the
    number of cells whose tile changed; the best choice minimises it, then maximises the route length, then
    takes the lowest cell indices. Every extra entity must change, so the extra count is a lower bound.
    `prune=False` evaluates every choice (same result, slower; used by the tests).
    """
    h, w, cells = flat(level)
    nbrs = neighbour_lists(h, w)
    players, keys, doors = ([i for i, c in enumerate(cells) if c == t] for t in ENTITIES)
    removed = sum(max(len(x) - 1, 0) for x in (players, keys, doors))
    placed = sum(len(x) == 0 for x in (players, keys, doors))
    base = removed + placed
    original = np.asarray(level).copy()
    if max(removed, placed) > cap:
        return RepairResult("over_budget", original, None, base, removed, placed, None, None)
    cleared = [EMPTY if c in ENTITIES else c for c in cells]
    if not (players or keys or doors):
        result = place(np.array(cleared).reshape(h, w))
        if result.status != "ok":
            return RepairResult("no_room", original, None, base, removed, placed, None, None)
        return RepairResult("ok" if base <= cap else "over_budget", result.level, base, base, removed, placed, 0,
                            result.positions)
    wall, open_ = [c == WALL for c in cleared], [c != WALL for c in cleared]
    cache = {}

    def search(start, blocked):
        if (start, blocked) not in cache:
            cache[(start, blocked)] = carve_search(open_, wall, start, nbrs, blocked)
        return cache[(start, blocked)]

    combos = [(p, k, d) for p in players or [None] for k in keys or [None] for d in doors or [None]]
    if prune and players and keys and doors:
        # With every type present the cost is removals plus opened walls, and the walls opened are at least
        # max(leg-1 walls, leg-2 walls) on the cleared level. Evaluating in order of that bound and stopping
        # once it exceeds the best cost keeps the exhaustive optimum (ties are never pruned).
        bound = {c: max(search(c[0], (c[2],))[0][c[1]], search(c[2], ())[0][c[1]]) for c in combos}
        combos = sorted((c for c in combos if bound[c] < INF), key=lambda c: (bound[c], c))
    best, best_key = None, None
    for p, k, d in combos:
        if prune and best_key is not None and players and keys and doors and removed + bound[(p, k, d)] > best_key[0]:
            break
        done = _complete(cleared, nbrs, search, p, k, d)
        if done is None:
            continue
        changed = sum(a != b for a, b in zip(done[0], cells))
        key = (changed, -done[3], done[1])
        if best_key is None or key < best_key:
            best, best_key = done + (changed,), key
    if best is None:
        return RepairResult("no_room", original, None, base, removed, placed, None, None)
    out, positions, carved, _, cost = best
    return RepairResult("ok" if cost <= cap else "over_budget", np.array(out).reshape(h, w), cost, base, removed,
                        placed, carved, positions)
