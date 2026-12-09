# Talk script: Reproducing and Extending Evolutionary WFC

Speaker notes from `EWFC_demo_extensions_slides.pptx`, one section per slide. 760 words, about 5.6 minutes at 135 words per minute.

## Slide 1. Reproducing and Extending Evolutionary WFC

*About 13 s*

We reproduced Evolutionary Wave Function Collapse, which evolves WFC's small input example instead of the level itself, and then tested six follow-up questions. I'll start with our web demo.

## Slide 2. Web demo · Cases 1–2: EA vs. random search

*About 33 s*

Our web demo runs the paper's comparison live in the browser: Cases 1 and 2 evolve a 4-by-4 example for Maze and Zelda, with the EA and random search at the same budget of 1,000 WFC runs. The chart compares each run with the median of our 30 runs and the curves read from the paper, and the final check generates new levels from unseen seeds, that is, random seeds never used during search.

## Slide 3. Extension 1 · Selection bias

*About 51 s*

Each evaluation uses a single random WFC output, so a search's best score may come from a lucky output. In the main comparison, we generate 30 levels from unseen seeds per selected example. Extensions use their own budgets.

First, selection bias. The EA still beats random search on unseen seeds: 0.630 against 0.560 on Maze. But search scores overstate quality: on Maze, the EA's search scores exceed its scores on unseen seeds by 0.29 on average.

The cause is noise, not a hard landscape. We scored every possible 4-by-4 Maze input on two sets of 30 seeds. The rankings correlate at 0.99, yet the best input on one set drops thousands of places on the other.

## Slide 4. Extension 2 · Re-evaluation (Table 1, demo Case 3)

*About 49 s*

Second, re-evaluation. To reduce this noise at the same budget, we use repeated scoring, which scores every candidate five times, or racing, which scores each candidate once and spends the remaining runs re-scoring the most promising ones. Both raise the share of connected Maze levels, from 57 to 77 and 85 percent. But long paths still never appear: paths of at least 16 stay near 23 percent, and none reaches 32. On Zelda, neither method clearly helps.

Case 3 of the demo reruns any of Table 1's 30 search seeds, picked from a dropdown. Each best input generates 100 levels from new seeds, and the connected ones are framed in green.

## Slide 5. Extension 3 · Post-processing (Table 2, demo Case 4)

*About 47 s*

Third, post-processing. None of the Zelda levels from EA examples is solvable. Repair needs too many edits: WFC copies the player, key and door across the level, so removing the extras changes 34 to 41 of its 256 cells.

Placement works, even without search: WFC generates only the terrain, then we place the player, key and door, and almost every level is solvable. Search still adds score and wall variety, but each level takes about 8 times as long, counting the search.

Case 4 does the same for Table 2's search seeds, with placement: here all 100 new levels from each best input are solvable.

## Slide 6. Extension 4 · Representation and cost (Table 3, demo Case 5)

*About 62 s*

Fourth, representation and cost. We compare evolving a WFC example with evolving the level directly, and add the PCG Benchmark's GA and ES. Direct search scores higher on Maze. WFC wins on Zelda, but none of the directly evolved levels was solvable either.

Reuse makes WFC cheaper, but its levels are worse. If a Maze only needs to be connected, WFC breaks even after about 10 levels. That's 97 milliseconds for one WFC search versus 10 milliseconds per direct search. All direct EA levels are connected with paths of at least 24, but fewer than 1 percent of WFC levels meet both criteria.

Case 5 shows the four algorithms' best maps for one Table 3 search seed: pick a domain, a representation and a seed. Seed 0 loads our recorded maps, and other seeds rerun in the browser.

## Slide 7. Extension 5 · Generality

*About 25 s*

Fifth, generality. Larger settings do not help levels meet the rules: 6-by-6 inputs lowered Maze scores, larger Maze outputs were harder to connect, and 3-by-3 patterns raised Zelda scores without producing a solvable level. And in Binary, Sokoban, Lode Runner and Super Mario Bros, the EA did not meaningfully raise the pass rate over random search.

## Slide 8. Extension 6 · Quantifying the paper’s Zelda claims

*About 33 s*

Last, the paper's Zelda claims. The paper says the EA's advantage is smaller on Zelda, yet its own curves show a larger final gap on Zelda. On unseen seeds, over 100 runs per method, the EA leads by 0.092 on Maze and only 0.025 on Zelda, which supports the claim. The paper also suggests evolved Zelda levels have more rooms and corridors. We measured open areas and narrow corridors and found no clear difference.

## Slide 9. Conclusion

*About 25 s*

To conclude: EWFC is useful when many varied levels in one local style are needed and global rules can be met after generation, as placement does for Zelda. It is not suited to rules that depend on the whole layout, such as a long Maze path: WFC rarely meets them, and direct search does better. Thank you.
