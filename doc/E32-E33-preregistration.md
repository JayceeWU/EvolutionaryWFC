# Preregistration of E32 Binary perfect-score saturation and E33 SMB completion diagnostics

This protocol takes E31's fixed elites and original searches as the baseline. E32 tests whether, after the native score
reaches 1.0 very early, a single evaluation can select inputs that pass reliably. E33 separately measures how hard it is
for a level to enter the native simulation and how hard it is to complete after entering. [E31
log](../Python/EA/EXPERIMENTS.md#e31-four-native-benchmark-domains)

## E32 Binary

E31's 28×28 Binary has four WFC search groups. Under symmetry 1, the median generation of the first perfect score is 3
for EA and 7 for random search, and the held-out pass rates are 176/900 and 218/900. Under symmetry 8, the median
generation over the runs that reached a perfect score is 7 and 15, and the held-out pass rates are 49/900 and 55/900.
E31 counts generations from 0. All 120 audit replays of the original configuration passed the re-check. The median
numbers of distinct perfect-score inputs seen per search are 31, 12.5, 9 and 2, respectively. The E31 pilot draws 32
uniform 4×4 inputs with RNG 2060 and scores them on seeds 60 to 64; the no-search pass rates of the two symmetries are
3/160 and 0/160.

- **Enumeration prediction.** Under at least one symmetry, the input selected by its pass count on seeds 0 to 29 reaches a
  pass rate of 30% on seeds 30 to 59. If the training-selected input reaches at most 25% on the held-out set under both
  symmetries, this weakens the explanation that score saturation masks a large search gain. The highest observed value
  on the held-out panel is reported together with the performance of the selected input.
- **Multiple-evaluation prediction.** Fixed five evaluations should widen the held-out pass-rate difference of EA over
  random search. A widening of at least 5 percentage points is prespecified as a practically meaningful effect, reported
  separately for the two symmetries. The E27 racing EA serves as a budget-allocation control and is compared with
  single-evaluation and fixed-five-evaluation EA.
- **Size prediction.** Relative to 28×28, single-evaluation EA at 14×14 should achieve a larger held-out pass-rate
  advantage. 28 columns × 14 rows is an intermediate condition; report whether it changes in the same direction.

The enumeration covers 65,536 binary 4×4 inputs, symmetry 1 and 8, and generation seeds 0 to 29 and 30 to 59. The
configuration is N=2, periodic input and non-periodic output. The Go enumeration uses the native path target 56.
Training-side selection decides by pass count, then exact total quality, then input ID, where the last takes the
smallest ID. Report for both panels the pass counts, quality ranks, and the numbers of inputs that ever scored perfectly
and that always scored perfectly. The path targets at 14×14, 14 rows × 28 columns and 28×28 are 28, 42 and 56,
respectively. The three sizes represent the corresponding native tasks; size and path target change together.

New searches keep seeds 0 to 29 and 1,000 level generations per search. Fixed five evaluations use 20 generations of 10
candidates each; racing uses 50 generations, each with 10 initial evaluations and 10 additional ones; single evaluation
and direct-level search keep E31's 100 generations. Searches optimize native quality. For the fixed elites, report the
native pass rate and mean quality on seeds 30 to 59; WFC failures count in the denominator with quality zero. The
EA-minus-random difference uses E31's unpaired percentile bootstrap, 10,000 resamples, RNG 2026, with the search elite
as the resampling unit. When computing how much the multiple-evaluation or size comparison changes this difference, pair
by search seed within the same algorithm.

## E33 SMB

The native thresholds are: more than half of the tiles empty, every contiguous pipe segment of even length, per-row
tile-change counts within the native limits, and a floating-enemy fraction below 10%. The change limit for the top four
rows is zero. The per-level replay uses each E31 group's fixed elites and original seeds, and also runs each direct-EA
level once. The native engine records simulation entry, completion, termination state, remaining time and end
coordinates.

The prior diagnosis re-checked 3,630 E31 held-out records. For 4×4 EA, 899 levels were generated successfully, and 879
of them fail the native row-change threshold. Of these, 146 violate only this threshold, 15 violate only the top-row
limit, and 131 violate both the top-row and the other-row limits. Among the other independent thresholds, only the empty
fraction blocks levels on its own, 4 in total. Of the 16 levels that entered, 4 complete, 11 fall off the bottom of the
level and 1 times out. Single-threshold comparisons list the top rows and the other rows separately, and keep the full
statistics of the four native thresholds.

- **Repair prediction.** Clearing the top four rows should raise the native simulation entry rate of 4×4 EA, and full
  repair, by additionally resolving the pipe and floating-enemy problems, should raise the entry rate further. The gain
  in absolute completion rate is expected to be smaller than the gain in entry rate. Report for each group both rates,
  the number of changed cells, gained and lost passes, and the remaining thresholds and simulation termination states.
- **Fixed-output-cell decision.** The threshold set before work began is that the top four rows alone block at least 45
  of the 900 held-out attempts of 4×4 EA, and strictly more than any other single blocker. The replay observed 15; this
  round moves to the post-generation repair stage.

Post-processing has three conditions: the original level, clearing only the top four rows, and full repair. After
clearing the top, full repair removes the rightmost cell of every odd-length pipe segment, then removes floating enemies
by the native support rule. The cost is the number of cells in which the final level differs from the original.
Generation failures count in the denominators of the entry and completion rates. Threshold failure rates use the actual
levels as the denominator. Held-out levels are aggregated by original search elite, and repair comparisons are paired on
the same elite and generation seed.
