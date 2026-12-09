// Package demo runs one EA or random search and records every generation for the browser demo.
// The search is ea.RunObserved itself, so the demo shows exactly the runs reported in the experiments.
package demo

import (
	"errors"
	"slices"

	"github.com/JayceeWU/EWFC/Go/ea"
	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/globalfix"
	"github.com/JayceeWU/EWFC/Go/numpy"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

// The final check regenerates the search's elite once per held-out WFC seed FinalSeedStart, ...,
// FinalSeedStart+FinalSeeds-1: seeds 30-59, the report's held-out panel (E17, E34).
const (
	FinalSeedStart = 30
	FinalSeeds     = 30
)

// MainSymmetry is the pattern symmetry of the main reproduction (E17): rotations and reflections.
const MainSymmetry = 8

type Params struct {
	Domain      string          `json:"domain"` // "maze" or "zelda"
	Method      string          `json:"method"` // "ea" or "random"
	Seed        uint64          `json:"seed"`
	Generations int             `json:"generations"`
	Pipeline    string          `json:"pipeline,omitempty"` // Zelda: standard, repair, or placement
	LockedTiles []ea.LockedTile `json:"locked_tiles,omitempty"`
	// WFC settings; omitted values give the main reproduction (E17): symmetry 8 with a wrapping input.
	Symmetry      int   `json:"symmetry,omitempty"`
	InputPeriodic *bool `json:"input_periodic,omitempty"`
	// Evaluation spends the WFC calls: "single" (default, one generation per input as in the paper),
	// "repeat" (each input generated Repeats times and scored by the mean, E13/E15) or "racing" (E27: each
	// generation evaluates the population once and re-evaluates the incumbent and up to two challengers with
	// ten more calls). Racing is EA-only, uses 20 calls per generation and supports neither locks nor processing.
	Evaluation string `json:"evaluation,omitempty"`
	Repeats    int    `json:"repeats,omitempty"`
}

type Individual struct {
	Genotype [][]int   `json:"genotype"`
	Origin   ea.Origin `json:"origin"`
	Status   string    `json:"status"`  // of the first WFC generation behind Fitness
	Fitness  float64   `json:"fitness"` // the mean of Samples generations
	Level    [][]int   `json:"level"`   // the first generation's level; nil when it failed
	Samples  int       `json:"samples,omitempty"`
}

type Best struct {
	Genotype   [][]int  `json:"genotype"`
	Fitness    float64  `json:"fitness"`
	Generation int      `json:"generation"`
	Level      [][]int  `json:"level"`
	Entity     *float64 `json:"entity,omitempty"` // Zelda's Rentity and Rplay for this generation
	Play       *float64 `json:"play,omitempty"`
}

// zeldaScore reads the score of the actual evaluated map, including repair or placement if used.
func zeldaScore(e ea.Evaluation) *evaluation.ZeldaScore {
	if m, ok := e.Detail.(evaluation.ZeldaMetadata); ok {
		return m.Score
	}
	_, score, _, _ := ea.ZeldaProcessing(e)
	return score
}

func zeldaTerms(e ea.Evaluation) (*float64, *float64) {
	if s := zeldaScore(e); s != nil {
		return &s.Entity, &s.Play
	}
	return nil, nil
}

type Generation struct {
	Generation  int          `json:"generation"`
	Record      ea.Record    `json:"record"`
	BestIndex   int          `json:"best_index"`
	Individuals []Individual `json:"individuals"`
	BestSoFar   Best         `json:"best_so_far"`
	Comparison  Comparison   `json:"comparison"`
}

// Comparison describes the current generation's winner. Nil qualification means WFC produced no map.
type Comparison struct {
	Original        [][]int  `json:"original"`
	Processed       [][]int  `json:"processed"`
	BeforeQualified *bool    `json:"before_qualified"`
	AfterQualified  *bool    `json:"after_qualified"`
	Status          string   `json:"status"`
	Changed         [][2]int `json:"changed"` // (row, col) in both maps
	RequiredEdits   *int     `json:"required_edits,omitempty"`
}

// Final is the search's final elite regenerated once per held-out WFC seed 30-59; failures score 0.
type Final struct {
	Scores         []float64      `json:"scores"`
	Mean           float64        `json:"mean"`
	Std            float64        `json:"std"`
	SuccessRate    float64        `json:"success_rate"`
	Qualifications map[string]int `json:"qualifications"` // one count per criterion, out of all attempts
}

type Run struct {
	Params        Params       `json:"params"`
	Symmetry      int          `json:"symmetry"` // WFC settings and evaluation actually used
	InputPeriodic bool         `json:"input_periodic"`
	Evaluation    string       `json:"evaluation"`
	Repeats       int          `json:"repeats,omitempty"`
	DomainName    string       `json:"domain_name"`
	Tiles         []int        `json:"tiles"`
	LevelSize     int          `json:"level_size"`
	Evaluations   int          `json:"evaluations"`
	Generations   []Generation `json:"generations"`
	Final         Final        `json:"final"`
}

// finalQuality never reselects: it only rescores the elite the search already chose.
func finalQuality(domain string, d ea.Domain, g ea.Genotype, cfg wfc.Config) (Final, error) {
	counts := map[string]int{"solvable": 0}
	if domain == "maze" {
		counts = map[string]int{"connected": 0, "path_32": 0}
	}
	f := Final{Scores: make([]float64, FinalSeeds), Qualifications: counts}
	successes := 0
	for i := range FinalSeeds {
		e, err := d.Evaluate(g, uint64(FinalSeedStart+i), cfg)
		if err != nil {
			return Final{}, err
		}
		f.Scores[i] = e.Fitness
		if e.Status != wfc.Success {
			continue
		}
		successes++
		if meta, ok := e.Detail.(evaluation.MazeMetadata); ok {
			if *meta.Regions == 1 {
				counts["connected"]++
				if *meta.Path >= evaluation.PathTarget {
					counts["path_32"]++
				}
			}
		} else if score := zeldaScore(e); score != nil && score.StaticallySolvable() {
			counts["solvable"]++
		}
	}
	f.Mean, f.Std = numpy.Mean(f.Scores), numpy.Std(f.Scores)
	f.SuccessRate = float64(successes) / FinalSeeds
	return f, nil
}

func grid(g []int) [][]int { return ea.Genotype(g).Grid() }

func domainFor(p Params) (d ea.Domain, size int, err error) {
	switch p.Domain {
	case "maze":
		if p.Pipeline != "" && p.Pipeline != "standard" {
			return d, 0, errors.New("Maze uses standard search with wall carving shown separately")
		}
		d, err = ea.MazeDomain(evaluation.PathTarget)
		return d, evaluation.MazeSize, err
	case "zelda":
		switch p.Pipeline {
		case "", "standard":
			d, err = ea.ZeldaDomain(evaluation.ZeldaTiles, evaluation.EnemyRange, evaluation.ZeldaPathTarget)
		case "repair":
			d, err = ea.ZeldaRepairDomain(evaluation.EnemyRange, evaluation.ZeldaPathTarget, 32, 0.01)
		case "placement":
			d, err = ea.ZeldaPlacementDomain(evaluation.EnemyRange, evaluation.ZeldaPathTarget)
		default:
			err = errors.New("Zelda pipeline must be standard, repair, or placement")
		}
		return d, evaluation.ZeldaSize, err
	default:
		return d, 0, errors.New(`domain must be "maze" or "zelda"`)
	}
}

func compareWinner(domain string, e ea.Evaluation) Comparison {
	c := Comparison{Original: e.Grid, Processed: e.Grid, Changed: [][2]int{}, Status: string(e.Status)}
	if e.Status != wfc.Success {
		return c
	}
	var before, after bool
	if domain == "maze" {
		m := e.Detail.(evaluation.MazeMetadata)
		before = *m.Regions == 1
		carved, cost := globalfix.CarveMaze(e.Grid)
		after = cost != nil
		if after {
			c.Processed = carved
			c.Status = "ok"
		} else {
			c.Status = "no_floor"
		}
	} else {
		raw, _, status, required := ea.ZeldaProcessing(e)
		c.Status = "standard"
		if raw != nil {
			c.Original = raw
			c.Status = status
			if status == "over_budget" {
				c.RequiredEdits = required
			}
		}
		before = globalfix.Solvable(c.Original)
		after = before
		if raw != nil && status == "ok" {
			after = globalfix.Solvable(c.Processed)
		}
	}
	c.BeforeQualified, c.AfterQualified = &before, &after
	for y, row := range c.Original {
		for x, tile := range row {
			if c.Processed[y][x] != tile {
				c.Changed = append(c.Changed, [2]int{y, x})
			}
		}
	}
	return c
}

// RacingCalls is the WFC calls per racing generation: the population of 10 plus 10 re-evaluations.
const RacingCalls = 20

func evaluationMode(p Params) (string, error) {
	if p.Method != "ea" && p.Method != "random" {
		return "", errors.New(`method must be "ea" or "random"`)
	}
	standard := p.Pipeline == "" || p.Pipeline == "standard"
	switch p.Evaluation {
	case "", "single":
		if p.Repeats > 1 {
			return "", errors.New(`repeats need evaluation "repeat"`)
		}
		return "single", nil
	case "repeat":
		if p.Repeats < 2 || p.Repeats > 20 || !standard {
			return "", errors.New("repeated evaluation needs 2-20 repeats and the standard pipeline")
		}
		return "repeat", nil
	case "racing":
		if p.Method != "ea" || !standard || len(p.LockedTiles) > 0 || p.Repeats > 1 {
			return "", errors.New("racing is EA-only, without locks, processing or fixed repeats")
		}
		return "racing", nil
	}
	return "", errors.New(`evaluation must be "single", "repeat" or "racing"`)
}

// Config is the search configuration of p: the experiments' defaults with p's generations, locks, WFC
// settings and repeats.
func Config(p Params) ea.Config {
	cfg := ea.DefaultConfig()
	cfg.Generations = p.Generations
	cfg.LockedTiles = slices.Clone(p.LockedTiles)
	if p.Evaluation == "repeat" {
		cfg.Repeats = p.Repeats
	}
	cfg.WFC.Symmetry = MainSymmetry
	if p.Symmetry != 0 {
		cfg.WFC.Symmetry = p.Symmetry
	}
	cfg.WFC.InputPeriodic = p.InputPeriodic == nil || *p.InputPeriodic
	return cfg
}

// ExecuteObserved runs one search, captures before/after maps from the evaluated generations, and passes each
// generation to observe as soon as it is recorded so the browser can replay a search while it runs.
// A nil observe is allowed.
func ExecuteObserved(p Params, observe func(Generation)) (Run, error) {
	d, size, err := domainFor(p)
	if err != nil {
		return Run{}, err
	}
	if p.Generations < 1 || p.Generations > 500 {
		return Run{}, errors.New("generations must be between 1 and 500")
	}
	cfg := Config(p)
	mode, err := evaluationMode(p)
	if err != nil {
		return Run{}, err
	}
	run := Run{Params: p, Symmetry: cfg.WFC.Symmetry, InputPeriodic: cfg.WFC.InputPeriodic, Evaluation: mode,
		Repeats: cfg.Repeats, DomainName: d.Name, Tiles: slices.Clone(d.Tiles), LevelSize: size}
	if mode == "racing" {
		return executeRacing(p, d, cfg, run, observe)
	}
	samples := 0 // one generation per score is the default and stays implicit
	if cfg.Repeats > 1 {
		samples = cfg.Repeats
	}
	result, err := ea.RunObserved(p.Method, d, p.Seed, cfg, func(s ea.Snapshot) {
		individuals := make([]Individual, len(s.Population))
		for k, g := range s.Population {
			e := s.Evaluations[k]
			individuals[k] = Individual{grid(g), s.Origins[k], string(ea.FirstEvaluation(e).Status), e.Fitness, e.Grid, samples}
		}
		entity, play := zeldaTerms(s.Best.Evaluation)
		best := Best{s.Best.Genotype.Grid(), s.Best.Fitness, s.Best.Generation, s.Best.Evaluation.Grid, entity, play}
		comparison := compareWinner(p.Domain, ea.FirstEvaluation(s.Evaluations[s.BestIndex]))
		gen := Generation{s.Generation, s.Record, s.BestIndex, individuals, best, comparison}
		run.Generations = append(run.Generations, gen)
		if observe != nil {
			observe(gen)
		}
	})
	if err != nil {
		return Run{}, err
	}
	run.Evaluations = result.Evaluations
	if run.Final, err = finalQuality(p.Domain, d, result.Best.Genotype, cfg.WFC); err != nil {
		return Run{}, err
	}
	return run, nil
}

// executeRacing runs ea.RunAdaptiveObserved("racing") with RacingCalls per generation. Each individual shows
// its first evaluation's level and its sample mean; the generation's winner and best so far are the incumbent,
// whose estimate can fall when re-evaluation corrects a lucky score.
func executeRacing(p Params, d ea.Domain, cfg ea.Config, run Run, observe func(Generation)) (Run, error) {
	result, err := ea.RunAdaptiveObserved("racing", d, p.Seed, RacingCalls*p.Generations, cfg.WFC, func(s ea.AdaptiveSnapshot) {
		individuals := make([]Individual, len(s.Population))
		best := s.Fitness[0]
		for k, g := range s.Population {
			e := s.First[k]
			individuals[k] = Individual{grid(g), s.Origins[k], string(e.Status), s.Fitness[k], e.Grid, s.Samples[k]}
			best = max(best, s.Fitness[k])
		}
		r := s.Record
		mutationP, mutations := r.MutationP, r.Mutations
		record := ea.Record{Generation: r.Generation, Best: best, Mean: r.PopulationMean, Std: r.PopulationStd,
			BestSoFar: r.IncumbentFitness, SuccessRate: r.SuccessRate, MutationP: &mutationP, Mutations: &mutations}
		inc := s.Incumbent
		gen := Generation{s.Generation, record, s.BestIndex, individuals,
			Best{inc.Genotype.Grid(), inc.Fitness, inc.Generation, inc.Evaluation.Grid, nil, nil},
			compareWinner(p.Domain, s.First[s.BestIndex])}
		run.Generations = append(run.Generations, gen)
		if observe != nil {
			observe(gen)
		}
	})
	if err != nil {
		return Run{}, err
	}
	run.Evaluations = result.Evaluations
	if run.Final, err = finalQuality(p.Domain, d, result.Best.Genotype, cfg.WFC); err != nil {
		return Run{}, err
	}
	return run, nil
}
