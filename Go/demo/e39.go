package demo

import (
	"fmt"

	"github.com/JayceeWU/EWFC/Go/ea"
	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

const (
	e39Budget           = 1000
	e39SearchSeedStart  = 4000
	e39SearchSeedEnd    = 4030
	e39HeldOutSeedStart = 5000
	e39Attempts         = 100
)

// E39Result counts successful, connected levels from one elite on the fixed held-out panel.
// Attempts includes contradictions and other generation failures.
type E39Result struct {
	Arm       string `json:"arm"`
	Seed      uint64 `json:"seed"`
	Attempts  int    `json:"attempts"`
	Connected int    `json:"connected"`
	Path16    int    `json:"path_16"`
	Path32    int    `json:"path_32"`
}

// RunE39Seed runs one search from the report's Maze re-evaluation experiment, then tests the
// chosen input once per held-out seed. It does not collect playback frames or repair held-out maps.
func RunE39Seed(arm string, seed uint64) (E39Result, error) {
	return runE39Seed(arm, seed, nil, nil)
}

func runE39Seed(arm string, seed uint64, searchFrame func(int, ea.Elite), holdoutFrame func(uint64, ea.Evaluation, E39Result)) (E39Result, error) {
	if seed < e39SearchSeedStart || seed >= e39SearchSeedEnd {
		return E39Result{}, fmt.Errorf("E39 search seed must be between %d and %d", e39SearchSeedStart, e39SearchSeedEnd-1)
	}
	if arm != "single" && arm != "fixed5" && arm != "racing" {
		return E39Result{}, fmt.Errorf("unknown E39 strategy %q", arm)
	}
	domain, err := ea.MazeDomain(evaluation.PathTarget)
	if err != nil {
		return E39Result{}, err
	}

	cfg := ea.DefaultConfig()
	cfg.WFC = wfc.Config{PatternSize: 2, InputPeriodic: true, Symmetry: MainSymmetry, MaxSteps: -1}
	cfg.Population = 10
	cfg.Repeats = 1
	var elite ea.Genotype
	var evaluations int
	if arm == "racing" {
		var observe func(ea.AdaptiveSnapshot)
		if searchFrame != nil {
			observe = func(s ea.AdaptiveSnapshot) { searchFrame(s.Record.Evaluations, s.Incumbent) }
		}
		result, err := ea.RunAdaptiveObserved("racing", domain, seed, e39Budget, cfg.WFC, observe)
		if err != nil {
			return E39Result{}, err
		}
		elite, evaluations = result.Best.Genotype, result.Evaluations
	} else {
		if arm == "fixed5" {
			cfg.Repeats = 5
		}
		cfg.Generations = e39Budget / (cfg.Population * cfg.Repeats)
		var observe func(ea.Snapshot)
		if searchFrame != nil {
			observe = func(s ea.Snapshot) { searchFrame((s.Generation+1)*cfg.Population*cfg.Repeats, s.Best) }
		}
		result, err := ea.RunObserved("ea", domain, seed, cfg, observe)
		if err != nil {
			return E39Result{}, err
		}
		elite, evaluations = result.Best.Genotype, result.Evaluations
	}
	if evaluations != e39Budget {
		return E39Result{}, fmt.Errorf("E39 strategy %s used %d search evaluations, want %d", arm, evaluations, e39Budget)
	}

	result := E39Result{Arm: arm, Seed: seed}
	for i := range e39Attempts {
		generationSeed := uint64(e39HeldOutSeedStart + i)
		score, err := domain.Evaluate(elite, generationSeed, cfg.WFC)
		if err != nil {
			return E39Result{}, err
		}
		result.Attempts++
		if score.Status == wfc.Success {
			maze := score.Detail.(evaluation.MazeMetadata)
			if *maze.Regions == 1 {
				result.Connected++
				if *maze.Path >= 16 {
					result.Path16++
				}
				if *maze.Path >= 32 {
					result.Path32++
				}
			}
		}
		if holdoutFrame != nil {
			holdoutFrame(generationSeed, score, result)
		}
	}
	return result, nil
}
