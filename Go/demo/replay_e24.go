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
	var history []ea.Record
	var checkpoints []ea.BaselineEntry
	var calls int
	switch {
	case algorithm == "ga" || algorithm == "es":
		baseline := ea.DefaultBaselineConfig()
		baseline.Population, baseline.Offspring, baseline.Budget = e24Population, e24Population, e24Budget
		baseline.WFC = cfg.WFC
		var result ea.BaselineResult
		if direct {
			result, err = ea.RunBaselineDirect(algorithm, directDomain, seed, baseline)
		} else {
			result, err = ea.RunBaseline(algorithm, d, seed, baseline)
			if err == nil {
				for i := range input {
					input[i] = result.Best.Genotype[i/4][i%4]
				}
			}
		}
		selected, checkpoints, calls = result.Best.Evaluation, result.History, result.Evaluations
	case direct:
		result, e := ea.RunDirect(algorithm, directDomain, seed, cfg)
		selected, history, calls, err = result.Best.Evaluation, result.History, result.Evaluations, e
	default:
		result, e := ea.Run(algorithm, d, seed, cfg)
		input, selected, history, calls, err = result.Best.Genotype, result.Best.Evaluation, result.History, result.Evaluations, e
	}
	if err != nil {
		return ReplayRun{}, err
	}
	if calls != e24Budget {
		return ReplayRun{}, fmt.Errorf("E24 %s spent %d evaluations, expected %d", condition, calls, e24Budget)
	}

	record := ReplayRun{Condition: condition, Seed: seed, SearchCalls: calls}
	if detail {
		record.Level = selected.Grid
		if !direct {
			record.Input = input.Grid()
		}
		for _, step := range checkpoints {
			record.Search = append(record.Search, ReplayPoint{Calls: step.Evaluations, Score: step.BestSoFar})
		}
		for i, step := range history {
			if evaluations := (i + 1) * e24Population; evaluations%ea.BaselineCheckpoint == 0 {
				record.Search = append(record.Search, ReplayPoint{Calls: evaluations, Score: step.BestSoFar})
			}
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
		if at := i + 1; detail && (at == 1 || at%10 == 0) {
			record.Samples = append(record.Samples, ReplaySample{
				At: at, Seed: generationSeed, Score: level.Fitness, Status: string(level.Status), Level: level.Grid,
			})
		}
	}
	record.Attempts = len(scores)
	record.ScoreSum = numpy.PairwiseSum(scores[:])
	return record, nil
}
