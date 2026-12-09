# E35 Preregistration of the paper-curve compatibility confirmation

On search seeds 0 to 29, E34 found that with symmetry 8 both input boundaries put the start and end points of the paper's
Figures 2 and 3 within the 5th to 95th percentiles of the reproduction distribution, while neither boundary with symmetry 1
does. This criterion was set after seeing the Maze results and before seeing Zelda, and the main reproduction
configuration E17 was also chosen after seeing these data. This round reruns all four settings on never-used search
seeds 60 to 89 to test whether this conclusion replicates. [E34
log](../Python/EA/EXPERIMENTS.md#e34-non-periodic-input-and-symmetry-8)

## Setup

There are 8 groups in total: Maze and Zelda, symmetry 1 and 8, periodic and non-periodic input. Each group's
configuration is identical, item by item, to the corresponding source runs in E34, except that the search seeds become
60 to 89. The shared configuration is N=2, non-periodic output, population 10, 100 generations and 1,000 level generations
per search. The Maze path target is 32; Zelda uses 8 tile types, 1 to 25 enemies and path target 128. EA and random search
run 30 times each. The formal runs use Go. Each group also runs seeds 60 to 61 in Python, which must match Go value for
value.

## Readouts

The readouts are the same as in E34. Paper values are read by `paper_figures.read_curves`. Each domain has four
readouts: the best-so-far of EA and random search at paper generation 1 (our generation 0) and generation 100. The
percentile is the mid-rank percentile of the paper value among the 30 runs, with a tie tolerance of 0.0005. A setting is
"compatible" in a domain if all four readouts fall within [5, 95].

## Primary predictions

- **P1**: symmetry 8, periodic input: both domains are compatible.
- **P2**: symmetry 8, non-periodic input: both domains are compatible.
- **P3**: symmetry 1, periodic input: at least one domain is not compatible.
- **P4**: symmetry 1, non-periodic input: at least one domain is not compatible.

If all four predictions hold, record "symmetry 8 compatible, symmetry 1 not compatible." Otherwise, list the readouts
outside the range. If the paper's curves are single runs, individual readouts may fall outside the range even under the
same settings. Percentiles pooled across all 60 runs are descriptive.

## Secondary predictions

- **S1**: Under both symmetry 8 settings, the percentile of the paper's Maze EA endpoint is no higher than 15. In E34
  both are 6.7.
- **S2**: Under both symmetry 8 settings, the Zelda EA runs that reach 0.69 by paper generation 27 number no more
  than 4/30. In E34 they are 1/30 and 2/30.

## Single-run tests

An absolute difference greater than 0.001 between the best-so-far of two adjacent generations counts as one step. The
step counts of the paper's four curves are: Maze EA 3, Maze random 2, Zelda EA 9, Zelda random 6. This threshold and the
comparison below were set after seeing the results on seeds 0 to 29; this round tests them on the new seeds.

- **S3**: Uses only the new runs with symmetry 8 and periodic input. For the three curves Maze EA, Maze random and Zelda
  EA, the mid-rank percentile of the paper's step count among the step counts of our 30 single runs lies in [5, 95], and
  the paper's step count is also below the 10th percentile of the step counts of 3-run average curves. 3-run averages
  draw 3 of the 30 runs without replacement, repeated 10,000 times, RNG 2035. 2-run averages are reported with the same
  method. On the old seeds, Zelda random search cannot distinguish single runs from averages, so it is descriptive only.
- **Plateau grid**: List the distance between each plateau value of the paper's Maze curves and the nearest (1 +
  k/32)/2. This item does not depend on the new runs, and the inference of path target 32 already used it; it is
  descriptive only.

This round does not re-evaluate held-out quality.
