package demo

import (
	"fmt"
	"strings"

	"github.com/JayceeWU/EWFC/Go/ea"
	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/numpy"
)

const (
	e24Population = 10
	e24Budget     = 1000
	e24Seeds      = 30
)

// RecordE24 reruns one of the report's Table 3 searches. A condition is
// domain/representation/algorithm. Detailed runs retain the measured search checkpoints
// and held-out samples from the run, without any extra evaluations.
func RecordE24(condition string, seed uint64, detail bool) (ReplayRun, error) {
	parts := strings.Split(condition, "/")
	if len(parts) != 3 || (parts[0] != "maze" && parts[0] != "zelda") {
		return ReplayRun{}, fmt.Errorf("invalid E24 condition %q", condition)
	}
	domain, representation, algorithm := parts[0], parts[1], parts[2]
	if seed >= e24Seeds {
		return ReplayRun{}, fmt.Errorf("E24 search seed must be between 0 and %d", e24Seeds-1)
	}
	direct := representation == "direct"
	symmetry := 1
	switch representation {
	case "direct", "wfc_symmetry1":
	case "wfc_symmetry8":
		symmetry = 8
	default:
		return ReplayRun{}, fmt.Errorf("invalid E24 representation %q", representation)
	}
	if algorithm != "ea" && algorithm != "random" && algorithm != "ga" && algorithm != "es" {
		return ReplayRun{}, fmt.Errorf("invalid E24 algorithm %q", algorithm)
	}

	var d ea.Domain
	var directDomain ea.DirectDomain
	var err error
	switch {
	case direct && domain == "maze":
		directDomain, err = ea.DirectMazeDomain(evaluation.PathTarget)
	case direct:
		directDomain, err = ea.DirectZeldaDomain(evaluation.ZeldaTiles, evaluation.EnemyRange, evaluation.ZeldaPathTarget)
	case domain == "maze":
		d, err = ea.MazeDomain(evaluation.PathTarget)
	default:
		d, err = ea.ZeldaDomain(evaluation.ZeldaTiles, evaluation.EnemyRange, evaluation.ZeldaPathTarget)
	}
	if err != nil {
		return ReplayRun{}, err
	}
	cfg := ea.DefaultConfig()
	cfg.Population = e24Population
	cfg.Generations = e24Budget / e24Population
	cfg.WFC.Symmetry = symmetry
	var input ea.Genotype
	var selected ea.Evaluation
	var calls int
	record := ReplayRun{Condition: condition, Seed: seed}
	switch {
	case algorithm == "ga" || algorithm == "es":
		baseline := ea.DefaultBaselineConfig()
		baseline.Population, baseline.Offspring, baseline.Budget = e24Population, e24Population, e24Budget
		baseline.WFC = cfg.WFC
		var result ea.BaselineResult
		var observe func(ea.BaselineEntry, ea.BaselineElite)
		if detail {
			observe = func(step ea.BaselineEntry, best ea.BaselineElite) {
				point := ReplayPoint{Calls: step.Evaluations, Score: step.BestSoFar, Level: best.Evaluation.Grid}
				if !direct {
					point.Input = best.Genotype
				}
				record.Search = append(record.Search, point)
			}
		}
		if direct {
			result, err = ea.RunBaselineDirectObserved(algorithm, directDomain, seed, baseline, observe)
		} else {
			result, err = ea.RunBaselineObserved(algorithm, d, seed, baseline, observe)
			if err == nil {
				for i := range input {
					input[i] = result.Best.Genotype[i/4][i%4]
				}
			}
		}
		selected, calls = result.Best.Evaluation, result.Evaluations
	case direct:
		var observe func(ea.Record, ea.Evaluation)
		if detail {
			observe = func(step ea.Record, best ea.Evaluation) {
				if n := (step.Generation + 1) * e24Population; n%ea.BaselineCheckpoint == 0 {
					record.Search = append(record.Search, ReplayPoint{Calls: n, Score: step.BestSoFar, Level: best.Grid})
				}
			}
		}
		result, e := ea.RunDirectObserved(algorithm, directDomain, seed, cfg, observe)
		selected, calls, err = result.Best.Evaluation, result.Evaluations, e
	default:
		var observe func(ea.Snapshot)
		if detail {
			observe = func(s ea.Snapshot) {
				if n := (s.Generation + 1) * e24Population; n%ea.BaselineCheckpoint == 0 {
					record.Search = append(record.Search, ReplayPoint{
						Calls: n, Score: s.Record.BestSoFar, Input: s.Best.Genotype.Grid(), Level: s.Best.Evaluation.Grid,
					})
				}
			}
		}
		result, e := ea.RunObserved(algorithm, d, seed, cfg, observe)
		input, selected, calls, err = result.Best.Genotype, result.Best.Evaluation, result.Evaluations, e
	}
	if err != nil {
		return ReplayRun{}, err
	}
	if calls != e24Budget {
		return ReplayRun{}, fmt.Errorf("E24 %s spent %d evaluations, expected %d", condition, calls, e24Budget)
	}

	record.SearchCalls = calls
	if detail {
		record.Level = selected.Grid
		if !direct {
			record.Input = input.Grid()
		}
	}
	if direct {
		record.ScoreSum = selected.Fitness // Direct-map search scores are deterministic, with no WFC holdout.
		return record, nil
	}

	var scores [FinalSeeds]float64
	for i := range scores {
		generationSeed := uint64(FinalSeedStart + i)
		level, err := d.Evaluate(input, generationSeed, cfg.WFC)
		if err != nil {
			return ReplayRun{}, err
		}
		scores[i] = level.Fitness // WFC failures score zero and still count as attempts.
		if detail {
			record.Samples = append(record.Samples, ReplaySample{
				At: i + 1, Seed: generationSeed, Score: level.Fitness, Status: string(level.Status), Level: level.Grid,
			})
		}
	}
	record.Attempts = len(scores)
	record.ScoreSum = numpy.PairwiseSum(scores[:])
	return record, nil
}
