# E40 to E43 preregistration: author-independent analysis of the remaining differences

After E35 and E36, the paper's Maze EA endpoint remains near the bottom of the reproduction distribution, and Zelda EA
rarely reaches 0.690 by generation 27. E40 compares whole curves, E41 checks claims across settings, E42 tests search
implementation choices, and E43 analyzes the paper's example levels.
[E35](../Python/EA/EXPERIMENTS.md#e35-preregistered-confirmation-of-curve-compatibility) ·
[E36](../Python/EA/EXPERIMENTS.md#e36-mutation-rule-sweep)

Shared conventions: paper curves are read by `paper_figures.read_curves`, and paper generations 1 to 100 correspond to our
generations 0 to 99. If a Maze paper readout differs from the nearest (1 + k/32)/2 by at most 0.002 (the reading error of
the first point), that grid value is used. Percentiles are mid-ranks with a tie tolerance of 0.0005. All bootstraps use
10,000 resamples.

## E40 Curve-level consistency test

For a curve c (domain and method) and a pool of runs, compute at each generation the percentile u(g) of the paper
readout within the pool, and define the discrepancy D = Σ|u(g) − 50| / (50 × 100), with values in 0 to 1. The null
distribution uses leave-one-out: each run in the pool takes a turn as the "paper" and computes the same D against the
remaining runs. The single-curve p = (1 + number of runs whose D is not smaller than the paper's D) / (N + 1). Within a
domain, the D of EA and of random search are summed, and the null distribution enumerates all pairings of runs from the
two pools. The total discrepancy of the four curves sums the four D, and its null distribution draws one run
independently from each of the four pools, Monte Carlo 200,000 times, RNG 2040.

Run pools: for symmetry 8 with periodic input, E17 (seeds 0 to 29), E35 (60 to 89) and the default EA and random search of the
E36 confirmation stage (2000 to 2099), 160 runs per curve; for symmetry 8 non-periodic, E34 and E35; for both boundaries of
symmetry 1, E02 to E07 and E35; 60 runs each. Before the analysis, check that each pool's configuration matches the E17 and
E34 sources.

- **P1 (power)**: For both symmetry 1 settings, the four-curve total p is below 0.05. If this does not hold, the test
  lacks discriminating power, and E40's conclusion on symmetry 8 is descriptive only.
- **P2**: Among the four settings, the one with the largest total p is a symmetry 8 setting.
- **Interpretation**: If the symmetry 8 total p is not smaller than 0.05, record "the paper's four curves are compatible
  with single runs of our implementation"; if it is smaller than 0.05, record incompatible and identify the responsible
  curves by their Holm-corrected single-curve p. Also report the per-generation u(g) with the leave-one-out 5% to 95% band,
  and the maximum deviation max|u − 50| as a secondary statistic.

## E41 Robustness summary of the conclusions

This is a summary of existing records, not a confirmatory test. The criteria are fixed as follows before the summary.
The settings are: both input boundaries for each of symmetry 1 and 8 (E34 log), periodic output with symmetry 1 and 8
(E28), and the default rule and frozen candidate of the E36 confirmation stage (seeds 2000 to 2099, held-out 3000 to 3029).
Zelda variants that have only search curves (E05 enemies 15 to 25, E06 six tile types) enter only item 1.

| Claim | Metric | Criterion for "holds" |
|---|---|---|
| 1. EA beats random search | Difference in mean held-out quality, EA − random, unpaired percentile bootstrap, RNG 2026; E05/E06 use the median search endpoint | Interval lower bound greater than 0; for E05/E06, median difference greater than 0 |
| 2. EA's advantage is smaller on Zelda than on Maze | Difference between the two domains' advantages, paired by seed within a domain and resampled independently across domains | Point estimate greater than 0 counts as directional support; lower bound greater than 0 counts as holds |
| 3. Maze inputs reliably generate connected layouts | Held-out single-region rate, EA absolute value and EA − random | Lower bound of the difference greater than 0 counts as "better than random"; EA at least 90% counts as "reliable" |
| 5. Random search relies on luck | Mean of search endpoint minus held-out quality, reported for each method | Interval lower bound for random search greater than 0 |
| 6. Exactly one is hard in Zelda | Statically solvable rate of the raw levels of EA elites | At most 5% |
| 8. Multiple evaluations are more stable (E27) | Held-out quality difference of racing minus single evaluation, symmetry 1 and 8 | Lower bound greater than 0 |
| 9. Adding global constraints (E20) | Statically solvable rate of EA elites in the placement pipeline | At least 90% |

Claims 4 (local optima, E19) and 7 (rooms and corridors, E37) have evidence from a single setting only; the table cites
their original conclusions.

## E42 Search implementation details

E36 already swept mutation rules. This experiment tests search details the paper does not state. It inherits all E17
settings (symmetry 8, periodic input), is implemented in both Python and Go, and runs a value-by-value comparison on
Maze and Zelda with seeds 9000 to 9001 for each candidate.

| Candidate | Content |
|---|---|
| A Fitness cache | Offspring identical to a parent (copies, elites, unchanged mutants) reuse the parent's evaluation and are not generated again. The RNG still draws a seed for every individual as usual; cached individuals do not use it |
| C Tournament with replacement | The 3 tournament entrants are chosen by 3 independent uniform draws (the current implementation draws without replacement) |
| AC | A and C together |
| D1 Random search keeps the best (score reused) | The next generation is 9 new random inputs plus the input with the highest score so far in the run, which keeps its original score |
| D2 Random search keeps the best (regenerated) | As D1, but the carried-over input is regenerated once per generation |

Candidate A performs fewer than 1,000 actual generations per search, and the actual count is reported; the paper states
1,000 evaluations per run, which is prior evidence against A.

Screening uses search seeds 9000 to 9029; each candidate and the default implementation run 30 times in each domain. The
screening statistic S_EA of an EA candidate is the sum of the E40 discrepancies D of the two curves Maze EA and Zelda EA
(the paper against that candidate's 30 runs). The candidate whose S_EA is the smallest and also smaller than that of the
default EA on the same seeds goes to confirmation; if there is none, no candidate goes to confirmation for the EA part.
Random-search candidates use S_R of the two random-search curves for Maze and Zelda, with the same rule.

Confirmation uses search seeds 10000 to 10099; the frozen candidate and the default implementation run 100 times each. The
primary criterion is ΔS = S(candidate) − S(default): resample paired by seed, RNG 2026, and if the one-sided 95% upper
bound is below 0, record "the candidate reduces the curve differences". Also report the E40 single-curve p of each curve
on the candidate pool, and the E36 metrics: the fractions of Zelda runs reaching 0.6942 and 0.690 by generation 27, the
Maze paper-endpoint percentile, and the area error over the first 27 generations. On this basis, if the single-curve p
of Maze EA and of Zelda EA are both not smaller than 0.05, record "the candidate can explain the remaining differences";
a random-search candidate is judged on the two corresponding random curves. The frozen elites are re-evaluated on
generation seeds 12000 to 12029, reporting held-out quality, generation success rate, Maze single-region rate and Zelda
statically solvable rate.

## E43 Paper Figure 1 forensics

The Maze levels in Figure 1(a)(b) are taken from `binary_ea.png` and `binary_random.png` in the arXiv source files. The
Zelda images in Figure 1(c)(d) are pixel-identical to the versions previously extracted from the PDF. Images are cut
into 16-pixel cells, and Maze cells are classified by brightness as wall or floor. Zelda cells are first clustered by
appearance, then each cluster is visually identified as wall, floor, player, key, door or one of the three enemies, and
the mapping is archived; clusters that cannot be identified are reported separately.

- **F1 (scoring)**: Score the four images with the reproduced scoring function (Maze path target 32; Zelda 8 tile types,
  enemies 1 to 25, path target 128) and compare with the endpoint readouts of the paper's curves (Maze EA 0.875, random
  0.859; Zelda EA 0.6947, random 0.662). If they differ by at most 0.0005, record "Figure 1 shows each method's
  highest-scoring output, and the reproduced scoring agrees with the paper"; otherwise report the differences and each
  score component.
- **F2 (possible inputs)**: Keep candidate inputs whose pattern sets contain every 2×2 window in the level. For Maze,
  enumerate all 65,536 inputs under the four WFC
  settings, report the number of inputs that satisfy the condition and the distribution of their held-out quality on
  seeds 30 to 59, and compare it with the distributions of our EA and random-search elites. For Zelda, under symmetry 8
  with periodic input, backtracking search finds the inputs among the 8^16 that satisfy the condition. The result is
  capped at 100,000; beyond that, report "at least 100,000". Draw at most 200 of them at random (RNG 2043) and
  re-evaluate them on seeds 30 to 59 with the Go scorer.

E41 and E43 are descriptive analyses. E40's P1, P2 and interpretation rule, and E42's screening, freezing and
confirmation criteria, are committed before running.
