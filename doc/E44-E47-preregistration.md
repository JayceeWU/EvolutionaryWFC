# E44 to E47 statistical audit and generator experiment protocol

In E38, Zelda single-evaluation EA plus placement was statically solvable in all 3,000 generations. In E39, each of the
three Maze groups generated 3,000 times, and none of the levels was both connected and reached 32 steps. E45 tests
directly optimizing the strict qualification rate, E46 tests the actual output rate of racing in the placement pipeline,
and E47 is only an SMB output-mask pilot. [E38 to E39 protocol](E38-E39-preregistration.md)

## E44 Historical-data sensitivity analysis

The original preregistered decisions are kept. Post hoc, directional p values are recomputed separately for each of the
following three families, and Holm correction is then applied within each family. The register of main conclusions
distinguishes the original criteria, post hoc sensitivity analyses and exploratory results.

- The 12 predictions of the six 4×4 settings of E31. For Binary and SMB, directional tests of a quality difference
  greater than 0.02 and a pass-rate difference greater than 0.05. For Sokoban, an EA native bounded solve rate below
  0.10 and a pass-rate difference below 0.05. For Lode Runner, a quality difference greater than 0.02 and a pass-rate
  difference below 0.05. The original thresholds that include equality are kept in the descriptive original
  interpretation.
- The four E32 predictions. For each symmetry, test that fixed five evaluations, relative to a single evaluation,
  increase the native pass-rate difference between EA and random search, and that 14×14, relative to 28×28, increases
  this difference. The 5-percentage-point practical threshold of fixed five evaluations is listed separately.
- The two E33 predictions. Under 4×4 EA, test separately that clearing the top four rows, relative to the original
  level, and full repair, relative to clearing only the top, raise the native simulation entry rate.

The sampling units and pairing structures of the original protocols are kept. E31 resamples elites separately for each
method, and the absolute Sokoban solve rate resamples EA only. E32 pairs the before and after conditions by seed within
each method and resamples the two methods independently. E33 pairs the three treatment outcomes by elite. Each
comparison is resampled 10,000 times, RNG 2026. The resampled statistic minus the original estimate forms a centered
distribution under the null hypothesis; the one-sided tail frequency `(1+number of extremes)/(1+10000)` is computed with
the original direction and threshold, and the original 95% intervals are listed separately as nominal intervals. A
comparison with a directional zero effect and all resamples identical is recorded as p=1. Historical results are
interpreted with respect to the fixed generation-seed panels.

## E45 Maze qualification-rate fitness

Fix E17's 4×4 input, 2×2 pattern, symmetry 8, periodic input, non-periodic output and 8×8 output. Use the same EA with
population 10, tournament size 3 and 20 generations; each candidate generates 5 times, for a cumulative 1,000 WFC runs
per search. Compare three per-level scores, the paper score, `I(qualified)` and `0.9*I(qualified)+0.1*paper score`, each
averaged over the 5 generations. Qualified means the raw level has one walkable region and a native path of at least 32.
A generation contradiction scores zero under each score. Python and Go are checked against each other on the same input,
seeds, diagnostics and per-generation trajectories. The serpentine-corridor positive control requires 1 walkable region
and path 34.

Search seeds are 13000 to 13059. Each search seed gets its own block of 200 generation seeds from 14000 to 25999. The three
objectives share the same block for each search seed. The primary comparison
is the mixed objective minus the paper score, measured by the difference in held-out strict qualification rate, with a
practical threshold of +1 percentage point. The pure qualification rate, lower path thresholds, connectivity rate, mean
paper score and generation success rate are secondary results. If all three groups are zero, report the counts of levels
and elite groups, and pause parameter sweeps under the same representation.

## E46 Zelda placement and racing

Lock the same E38 placement domain, scorer and static solvability criterion. Single evaluation, fixed five evaluations
and racing use 100, 20 and 50 generations, respectively, with 1,000 WFC runs per search. Uniform input and direct
construction follow E38 and serve only as descriptive references. Search seeds are 27000 to 27059, and each frozen elite is
deployed 100 times; on the same search seed all methods use the same panel, and generation seeds are allocated as
consecutive, independent blocks from 28000 to 33999. Native Go runs serially on the same machine, interleaving the method
order by block. Keep E38's D4 deduplication, search and generation costs, and failure handling.

The primary comparison is racing minus single-evaluation EA. A method's primary statistic is the sum over groups of
distinct passing finished levels divided by the total preparation and generation time. The practical threshold is a 10%
improvement relative to single evaluation. Also report the output rate given an existing example input, static
solvability, wall deduplication and differences, the lengths of the two path segments, the number of modified cells, and
search and generation time. Confirmation also checks the pipelines, scoring and budgets of Python and Go against each
other.

### E45 and E46 Primary statistical family

Two directional primary comparisons are fixed in advance and paired by search seed. Raw p values use 100,000
within-block paired swaps, RNG 2045, each swapping the observations of whole groups. E45 uses the difference in mean
qualification rate; E46 recomputes the difference between the ratios of totals of the two groups. The upper tail
including the observed value, `(1+number not smaller than the observed difference)/(1+100000)`, tests for a positive
improvement under the exchangeability hypothesis. A comparison in which all values are equal is recorded as p=1. Holm
correction is applied to the two p values, with familywise error rate 0.05. Nominal two-sided 95% intervals from 10,000
resamples paired by seed (RNG 2026) are reported separately. A primary conclusion requires a Holm p no higher than 0.05
and a point estimate that reaches the prespecified practical threshold. For all-zero groups, additionally give the
one-sided 95% upper bound for an independent elite block qualifying at least once within the specified number of
attempts.

## E47 SMB output-mask pilot

Fix the first ten 4×4 EA elites of E31 (search seeds 0 to 9); each elite gets 20 paired generations, in consecutive blocks
from 37000 to 37199. Using the Python reference WFC, the original E31 configuration and E33's full post-processing, compare
the original WFC with WFC with an output mask. The mask allows only empty in the top four rows and only ground in the
four cells at each end of the bottom row; the other bottom cells allow ground or empty. Record WFC status, simulation
entry, completion, the native limits of the top rows and of the other rows, and additional failure reasons. The
denominators of both groups include all attempts. Before propagation, the WFC mask constrains all overlapping windows
that cover the output cells.

Port to Go and run E48 only if the masked version meets all of the following conditions relative to the control. The net
entry rate rises by at least 5 percentage points, the net completion rate rises by at least 1 percentage point, the new
completions come from at least two independent elites, and the contradiction rate rises by at most 5 percentage points.
The pilot uses descriptive paired counts. If the thresholds pass, train 30 new elites with the E31 configuration on
search seeds 38000 to 38029, with paired generation seeds 39000 to 41999, 100 per group, and the native completion rate as the
sole primary metric. If the mask thresholds do not pass, record the locations and numbers of the remaining per-row
limits, and keep the E33 results.
