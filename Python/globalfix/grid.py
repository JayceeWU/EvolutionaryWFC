"""Deterministic grid searches shared by the Zelda and Maze processing (mirrored exactly in Go).

Cells are row-major indices y * w + x. Neighbours follow the Benchmark's order: left, right, up, down.
"""
import heapq

import numpy as np

INF = 1 << 30


def neighbour_lists(h, w):
    out = []
    for y in range(h):
        for x in range(w):
            cells = []
            for dy, dx in ((0, -1), (0, 1), (-1, 0), (1, 0)):
                ny, nx = y + dy, x + dx
                if 0 <= ny < h and 0 <= nx < w:
                    cells.append(ny * w + nx)
            out.append(cells)
    return out


def bfs_steps(passable, start, nbrs, blocked=()):
    """Steps from start over passable cells (start included even if impassable); -1 = unreachable."""
    dist = [-1] * len(passable)
    blocked = set(blocked)
    if start in blocked:
        return dist
    dist[start] = 0
    queue, head = [start], 0
    while head < len(queue):
        c = queue[head]
        head += 1
        for n in nbrs[c]:
            if dist[n] < 0 and passable[n] and n not in blocked:
                dist[n] = dist[c] + 1
                queue.append(n)
    return dist


def carve_search(passable, wall, start, nbrs, blocked=()):
    """Lexicographic shortest paths from start: fewest walls entered (each costs 1 to carve), then fewest steps.

    Passable cells cost 0, walls cost 1, blocked and other cells cannot be entered. Ties pop by cell index,
    so parents are deterministic. Returns (cost, steps, parent) lists; cost INF when unreachable.
    """
    size = len(passable)
    cost, steps, parent = [INF] * size, [INF] * size, [-1] * size
    blocked = set(blocked)
    cost[start], steps[start] = 0, 0
    heap = [(0, 0, start)]
    done = [False] * size
    while heap:
        c_cost, c_steps, c = heapq.heappop(heap)
        if done[c]:
            continue
        done[c] = True
        for n in nbrs[c]:
            if done[n] or n in blocked or not (passable[n] or wall[n]):
                continue
            key = (c_cost + (1 if wall[n] else 0), c_steps + 1)
            if key < (cost[n], steps[n]):
                cost[n], steps[n], parent[n] = key[0], key[1], c
                heapq.heappush(heap, (key[0], key[1], n))
    return cost, steps, parent


def path_to(parent, start, end):
    """Cells from start to end (inclusive) along parent links."""
    path = [end]
    while path[-1] != start:
        path.append(parent[path[-1]])
    return path[::-1]


def components(mask, nbrs):
    """Component label per cell (-1 outside mask), labelled in row-major order of first cell; and sizes."""
    labels = [-1] * len(mask)
    sizes = []
    for s in range(len(mask)):
        if not mask[s] or labels[s] >= 0:
            continue
        label = len(sizes)
        labels[s] = label
        queue, head = [s], 0
        while head < len(queue):
            c = queue[head]
            head += 1
            for n in nbrs[c]:
                if mask[n] and labels[n] < 0:
                    labels[n] = label
                    queue.append(n)
        sizes.append(len(queue))
    return labels, sizes


def flat(level):
    level = np.asarray(level)
    return level.shape[0], level.shape[1], [int(v) for v in level.ravel()]
