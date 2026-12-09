# E36 Preregistration of the mutation-rule sweep

E35 re-checked E17 and E34 on search seeds 60 to 89. Under both symmetry 8 settings the percentile of the Maze EA endpoint
is still low, and Zelda EA runs that reach 0.690 at generation 27 are still rare. This experiment tests whether one
mutation rule shared by both domains can make Zelda reach the paper's early level more often while keeping the Maze
curve compatible. [E35 preregistration and
results](../Python/EA/EXPERIMENTS.md#e35-preregistered-confirmation-of-curve-compatibility)

## Fixed conditions and candidate matrix

Search and scoring are inherited from E17. Input 4×4, pattern 2×2, symmetry 8, periodic input, non-periodic output. Each
search uses population 10, tournament size 3, 100 generations and one generation per candidate, 1,000 evaluations in
total. Maze is 8×8 with path target 32. Zelda is 16×16 with 8 tile types, enemy range 1 to 25 and path target 128. A
generation failure scores 0. WFC, the elite rule, initialization and the assignment of random generation seeds all
follow E17.

Combine the 5 candidate cell-count rules and the 6 probability rules below. The cell-count mapping uses the standard
deviation `SD` of the population's scores, with `r = min(SD / reference, 1)`; integer rounding resolves midpoints to the
nearest even number. The decreasing rule is `5 - round(4r)` and the increasing rule is `1 + round(4r)`.

| Cell-count rule (in order) | Probability rule (in order) |
|---|---|
| Decreasing, reference 0.10 | Cumulative-best comparison, factor 0.80 |
| Decreasing, reference 0.25 (default) | Cumulative-best comparison, factor 0.90 (default) |
| Decreasing, reference 0.50 | Cumulative-best comparison, factor 0.97 |
| Increasing, reference 0.25 | Adjacent-generation-best comparison, factor 0.90 |
| Fixed 3 cells | Cumulative-best comparison, reversed update, factor 0.90 |
| | Fixed probability 0.50 |

The adaptive update starts at 0.50 and is clipped to [0.10, 1.00]. Generation 1 keeps the initial value. From generation
2 on, the default direction multiplies by the factor on a strict improvement and divides by the factor in all other
cases. The reversed update swaps these two operations. Cumulative best compares the current generation's best with the
best over the whole run before it; adjacent-generation best compares only with the previous generation. The fixed cell
count and the fixed probability are for diagnosis. Screening candidates are restricted to non-default combinations in
which both rules are adaptive.

## Data separation and the selected candidate

Screening search seeds are 1000 to 1029. Each domain completes 30 groups of 30 EA runs each. Random search runs the same
seed panel once per domain. Confirmation search seeds are 2000 to 2099; both domains compare the default with the same
pre-frozen candidate, and random search runs once per domain. The confirmation stage re-evaluates the fixed elites on
generation seeds 3000 to 3029. A generation failure scores 0 and counts in the pass-rate denominator.

The Zelda primary metric is the fraction of runs whose best-so-far through paper generation 27 is at least **0.6942**.
It corresponds to the lower bound of the paper figure readout of about 0.6947 under a 0.0005 error. Also report the
0.690 qualification rate, the mean best-so-far over the first 27 generations, the score at generation 27 and the score
at generation 100. The primary Maze check is the empirical mid-rank of the paper endpoint in the run distribution, with
a tie tolerance of 0.0005. Early compatibility is also measured as the absolute difference between the paper's area and
the median, over the 30 or 100 runs, of the area over the first 27 generations. The paper counts generations from 1.

A rule passes screening if the Zelda primary metric is at least 10% and higher than the default rule on the same panel,
the Maze paper-endpoint percentile is in [5, 95] and drops by at most 5 percentage points relative to the default, and
the Maze early-area error increases by at most 0.010 relative to the default. The winner is decided, in order, by higher
Zelda primary qualification rate, higher 0.690 qualification rate, a generation-27 median closer to the paper readout,
and the fixed rule number from small to large. Numbering follows the row order of the cell-count column first and the
row order of the probability column second. If no rule passes, nominate one, in the same order, from the adaptive rules
whose primary qualification rate is higher than the default's, to check whether a trade-off between the two domains
exists. If no adaptive rule raises the primary qualification rate, the confirmation stage compares the default rule with
random search. The freeze record is created before the confirmation jobs start.

## Confirmation criteria

Pairing by search seed within the same domain, resample the Zelda qualification indicators and the Maze mid-rank
contributions 10,000 times each, RNG 2026. A reproduction that serves both domains requires both of the following to
hold.

- The Zelda primary metric is at least 10%, and the paired gain of candidate minus default has a positive one-sided 95%
  bootstrap lower bound.
- The Maze paper-endpoint percentile is in [5, 95], its point estimate is at least equal to the default's, and the
  one-sided 95% lower bound of the paired percentile difference, candidate minus default, is no lower than −5 percentage
  points. The Maze early-area error increases by at most 0.010 relative to the default.

Report the full results of each stage, the frozen rule, the paired effects and the criteria. The confirmation results
are used to evaluate the frozen rule, and all screening groups are kept whatever the outcome. On the held-out set,
report quality, WFC success rate, Maze single-region rate and Zelda statically solvable rate. Record the number of
mutated cells, `p` and the population standard deviation to explain the changes in strength the rules bring. The
conclusions of the experiment apply to the settings and candidate range above.
