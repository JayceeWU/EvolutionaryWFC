package demo

import (
	"bytes"
	"fmt"

	"github.com/JayceeWU/EWFC/Go/ea"
	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/globalfix"
	"github.com/JayceeWU/EWFC/Go/numpy"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

// RecordE39 records one report search and its 100 holdouts without altering the search or reevaluation.
func RecordE39(condition string, seed uint64, detail bool) (ReplayRun, error) {
	r := ReplayRun{Condition: condition, Seed: seed, SearchCalls: e39Budget}
	var searchFrame func(int, ea.Elite)
	if detail {
		searchFrame = func(calls int, best ea.Elite) {
			if calls%100 == 0 {
				r.Search = append(r.Search, ReplayPoint{Calls: calls, Score: best.Fitness})
			}
			if calls == e39Budget {
				r.Input, r.Level = best.Genotype.Grid(), best.Evaluation.Grid
			}
		}
	}
	result, err := runE39Seed(condition, seed, searchFrame, func(s uint64, score ea.Evaluation, tally E39Result) {
		r.ScoreSum += score.Fitness
		if detail && replayPanelCheckpoint(tally.Attempts) {
			r.Samples = append(r.Samples, ReplaySample{
				At: tally.Attempts, Seed: s, Score: score.Fitness, Status: string(score.Status), Level: score.Grid,
			})
		}
	})
	if err != nil {
		return ReplayRun{}, err
	}
	r.Attempts, r.Connected, r.Path16, r.Path32 = result.Attempts, result.Connected, result.Path16, result.Path32
	return r, nil
}

const (
	e38SeedStart  = 4100
	e38SeedEnd    = 4130
	e38PanelStart = 5100
	e38Attempts   = 100
	e38Budget     = 1000
)

func replayPanelCheckpoint(at int) bool { return at == 1 || at%10 == 0 }

// RecordE38 records one of Table 2's WFC arms (no search, random search or EA) on a single group seed and its
// matching holdout panel.
func RecordE38(condition string, seed uint64, detail bool) (ReplayRun, error) {
	if seed < e38SeedStart || seed >= e38SeedEnd {
		return ReplayRun{}, fmt.Errorf("E38 group seed must be between %d and %d", e38SeedStart, e38SeedEnd-1)
	}
	if condition != "uniform" && condition != "random" && condition != "ea" {
		return ReplayRun{}, fmt.Errorf("unknown E38 condition %q", condition)
	}
	r := ReplayRun{Condition: condition, Seed: seed}
	domain, err := ea.ZeldaPlacementDomain(evaluation.EnemyRange, evaluation.ZeldaPathTarget)
	if err != nil {
		return ReplayRun{}, err
	}
	cfg := ea.DefaultConfig()
	cfg.WFC = wfc.Config{PatternSize: 2, InputPeriodic: true, Symmetry: MainSymmetry, MaxSteps: -1}
	var input ea.Genotype
	if condition != "uniform" {
		result, err := ea.Run(condition, domain, seed, cfg)
		if err != nil {
			return ReplayRun{}, err
		}
		if result.Evaluations != e38Budget {
			return ReplayRun{}, fmt.Errorf("E38 %s used %d search evaluations, want %d", condition, result.Evaluations, e38Budget)
		}
		input, r.SearchCalls = result.Best.Genotype, result.Evaluations
		if detail {
			for _, record := range result.History {
				if calls := (record.Generation + 1) * cfg.Population * cfg.Repeats; calls%100 == 0 {
					r.Search = append(r.Search, ReplayPoint{Calls: calls, Score: record.BestSoFar})
				}
			}
			r.Level = result.Best.Evaluation.Grid
		}
	} else {
		// Match placementpanel's single uniform draw, in row-major order on the five terrain tiles.
		rng := numpy.NewGenerator(seed)
		for i := range input {
			input[i] = domain.Tiles[rng.Integers(uint64(len(domain.Tiles)))]
		}
	}
	if detail {
		r.Input = input.Grid()
	}
	distinct := make(map[zeldaReplayGrid]struct{})
	var wallCount [evaluation.ZeldaSize * evaluation.ZeldaSize]int
	first := e38PanelStart + (seed-e38SeedStart)*e38Attempts
	for i := range e38Attempts {
		generationSeed := first + uint64(i)
		level, err := domain.Evaluate(input, generationSeed, cfg.WFC)
		if err != nil {
			return ReplayRun{}, err
		}
		r.Attempts++
		r.ScoreSum += level.Fitness
		raw, score, placement, _ := ea.ZeldaProcessing(level)
		if score != nil && score.StaticallySolvable() {
			r.Solvable++
			distinct[canonicalZeldaReplayGrid(level.Grid, false)] = struct{}{}
			for k, wall := range canonicalZeldaReplayGrid(level.Grid, true) {
				wallCount[k] += int(wall)
			}
		}
		if detail && replayPanelCheckpoint(r.Attempts) {
			r.Samples = append(r.Samples, ReplaySample{
				At: r.Attempts, Seed: generationSeed, Score: level.Fitness, Status: string(level.Status),
				Placement: placement, Raw: raw, Level: level.Grid,
			})
		}
	}
	r.Distinct = len(distinct)
	if n := r.Solvable; n >= 2 {
		// At each cell k, 2*c_k*(n-c_k) ordered pairs of qualifying maps disagree. As in
		// placement_increment.py, duplicates participate in diversity but not the distinct count.
		var differences int
		for _, c := range wallCount {
			differences += 2 * c * (n - c)
		}
		variety := float64(differences) / float64(len(wallCount)*n*(n-1))
		r.WallVariety = &variety
	}
	return r, nil
}

type zeldaReplayGrid [evaluation.ZeldaSize * evaluation.ZeldaSize]byte

// canonicalZeldaReplayGrid uses the same lexicographic minimum over the eight square
// orientations as the report. Wall masks are normalized separately from full tile grids.
func canonicalZeldaReplayGrid(grid [][]int, wallsOnly bool) zeldaReplayGrid {
	const size = evaluation.ZeldaSize
	var best zeldaReplayGrid
	for orientation := range 8 {
		var transformed zeldaReplayGrid
		for y, row := range grid {
			for x, tile := range row {
				ty, tx := y, x
				if orientation >= 4 {
					tx = size - 1 - tx
				}
				for range orientation % 4 {
					ty, tx = size-1-tx, ty
				}
				v := byte(tile)
				if wallsOnly {
					v = 0
					if tile == globalfix.Wall {
						v = 1
					}
				}
				transformed[ty*size+tx] = v
			}
		}
		if orientation == 0 || bytes.Compare(transformed[:], best[:]) < 0 {
			best = transformed
		}
	}
	return best
}
