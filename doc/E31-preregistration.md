# E31 · Preregistration of four Benchmark domains

This experiment tests how the gain from evolutionary search varies across domains. Binary has few tile types, but a
perfect score still requires one connected region and a sufficiently long path. Sokoban's constraints involve
entity counts and bounded solving, Lode Runner Tile combines local platform structure with global reachability, and SMB
Tile is scored jointly by local structure and an end-to-end simulation.

| Benchmark domain | Rows×columns | WFC symmetry | Prior prediction |
|---|---:|---|---|
| `binary-large-v0` | 28×28 | 1, 8 | EA improves held-out quality over random search by at least 0.02 and the native pass rate by at least 5 percentage points |
| `sokoban-v0` | 5×5 | 1, 8 | The bounded-solver solve rate of WFC EA is at most 10%, and the native pass-rate gain is below 5 percentage points |
| `loderunnertile-v0` | 21×32 | 1 | EA improves held-out quality by at least 0.02, and the native pass-rate gain is below 5 percentage points |
| `smbtile-small-v0` | 16×50 | 1 | EA improves held-out quality over random search by at least 0.02 and the native pass rate by at least 5 percentage points |

Each setting runs WFC EA and WFC random search. Each domain also runs one equal-budget direct-level EA condition. Each
group uses search seeds 0 to 29, population 10, 100 generations and a budget of 1,000 raw evaluations. WFC uses a 4×4
input, N=2, periodic input and non-periodic output. The elite selected by each search stays fixed: WFC elites generate
once on each of generation seeds 30 to 59, and direct-level elites are scored once with the native score. A WFC failure
scores zero and counts in the denominators of the pass rate and the success rate.

The primary metrics are each elite's mean native quality and native pass frequency. Native passing is judged by
`env.quality` of the locked version. Group differences are resampled by search elite with an unpaired percentile
bootstrap, 10,000 resamples, random seed 2026. For each domain and fixed symmetry, report the mean difference of EA over
random search, its 95% interval and the preregistered threshold. Direct EA is the representation baseline. Also record:
for Binary, a single region with a path of at least 56; for Sokoban, the solved status and step count; for Lode Runner,
a single player and at least 6 gold pieces, all reachable; for SMB, the simulation entry rate and completion rate.

The feasibility trial outside the formal comparison uses NumPy RNG 2060 to draw 32 uniformly random 4×4 inputs per
domain; the two applicable symmetries use the same inputs. Each input uses generation seeds 60 to 64. If any symmetry of a
domain has a success rate of at most 20%, or no SMB level enters the native simulation, add equal-budget 6×6, N=2 WFC EA
and random search for that domain. Keep the full 4×4 matrix. The 6×6 setting keeps 1 to 5 candidate mutation positions.
Use the pinned Benchmark's solver limits and record time and failure reasons.
