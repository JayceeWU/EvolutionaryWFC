# E38 and E39 preregistration

E38 tests what evolutionary search adds to Zelda entity placement. E39 tests whether re-evaluation improves the Maze
qualification rate. Both use new seeds and keep the selected input fixed for evaluation. [E20
placement](../Python/EA/EXPERIMENTS.md#e20-zelda-repair-and-placement) · [E27 adaptive
re-evaluation](../Python/EA/EXPERIMENTS.md#e27-adaptive-re-evaluation-with-racing)

## E38 Zelda evolutionary search and entity placement

The four methods share Go `globalfix.Place` and the Zelda static solvability check. Solvable requires exactly one
player, one key and one door, with both path segments reachable. Before placement, the level contains only walls, floor
and the three enemy types. WFC uses E17's 4×4 input, 2×2 pattern, symmetry 8, periodic input and non-periodic output,
with a 16×16 output. Search keeps E20's placement domain and selects elites by the paper score after placement, with
enemy range 1 to 25 and path target 128. One WFC evaluation generates only once, and a contradiction scores 0.

| Method | Preparation before generation | Held-out input |
|---|---|---|
| Uniform input | Use the group seed to draw one 4×4 input, each cell independently and with equal probability from five tile types | Fix that input |
| Random search | 1,000 evaluations, population 10, 100 generations | Fix the search elite |
| EA | 1,000 evaluations, population 10, 100 generations, E17 operators | Fix the search elite |
| Direct construction | No search; generate 16×16 terrain directly | Construct new terrain from each generation seed |

Direct construction divides the level into four 8×8 quadrants. Each quadrant gets a random rectangular room 3 to 6 cells
wide and 3 to 6 cells high, with at least one cell left on every side. The four rooms form a clockwise candidate connection
ring; one edge is removed with equal probability, and each of the remaining three edges connects the room centers with
an L-shaped corridor that randomly goes horizontal-first or vertical-first. Choose 1 to 25 distinct empty cells at random
and independently place one of the three enemy types in each. Rooms, corridors and enemies are all determined by that
generation's seed, and the three task entities are handed to the same placer.

The seeds of the 30 groups are 4100 to 4129. Each group uses its own 100 generation seeds, taken by group as consecutive
blocks from 5100 to 8099; the four methods in a group use the same generation seeds. The search budget is capped at 1,000
evaluations, and all four methods have a deployment budget of 100 generation attempts. Uniform input and direct
construction have no evaluation search cost; uniform input keeps the preparation cost of one draw. Failed attempts in
each group still count toward time and the denominator.

The primary metric, when deploying 100 generations, is the number of passing, distinct finished levels divided by the
total seconds of preparation and generation. Within each group, complete finished grids are deduplicated under rotation
and reflection; then the sum of the groups' deduplicated counts is divided by the sum of the groups' times. Timing uses
single-process, serial Go measurements on the same machine. Search time is the search-loop time; generation time covers
level generation, placement and scoring checks. Build, process startup, JSON, disk writes and offline statistics are
counted separately. Also report the output rate excluding preparation time, the pass rate, the deduplicated count of
wall grids, terrain differences among passing levels, the number of changed cells, and scores. Wall grids treat walkable
areas as a single class and are also deduplicated under rotation and reflection.

The one-time search cost is expected to lower EA's output rate within 100 deployments. Pairing by group seed, resample
the primary-metric differences of EA versus uniform input, random search and direct construction 10,000 times each, RNG
2026, and report two-sided 95% percentile intervals. An additional output-rate advantage at this deployment budget is
concluded only if both differences, EA versus uniform input and EA versus random search, have positive lower bounds.
Direct construction is reported as an independent baseline. Layout differences, the statically solvable rate and the
warm output rate are secondary results.

## E39 Equal-budget re-evaluation for Maze

Keep E17's 4×4 input, 2×2 pattern, symmetry 8, periodic input and non-periodic output. Maze output is 8×8 with path
target 32. On new search seeds 4000 to 4029, compare single-evaluation EA (100 generations), EA that generates each
candidate a fixed 5 times and averages the scores (20 generations), and E27 racing (50 generations). All groups share
population 10 and a budget of 1,000 raw generation evaluations. Fixed five evaluations was preselected based on its
held-out performance under the same setting in E27. Each frozen elite is re-evaluated on generation seeds 5000 to 5099,
3,000 attempts per group in total, and failures score 0.

The primary metric is the fraction of raw levels with one connected region and a path of at least 32 steps. The
primary comparison is racing minus single-evaluation EA, reported as a paired percentage-point difference. Resample the
30 paired search seeds 10,000 times, RNG 2026, and report the two-sided 95% percentile interval. The primary metric is
judged improved when the lower bound is greater than 0. The comparisons of fixed five evaluations with the other two are
secondary results. Record the number of qualified levels and how many elites produce at least one. When all paired
differences are identical, report the observed difference and the counts.

Secondary metrics are the score, generation success rate, single-region rate, the fraction that is a single region with
a path of at least 16 or 24 cells, and search time. Existing enumeration shows that joint qualification at 32 cells is
extremely rare. This primary metric is kept and full results are reported; the lower path thresholds serve to interpret
rare outcomes.
