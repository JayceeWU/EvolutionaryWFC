package ea

import (
	"errors"
	"math"
	"slices"
	"sort"
	"time"

	"github.com/JayceeWU/EWFC/Go/numpy"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

// BaselineCheckpoint is how often (in evaluations) a baseline run records its best so far.
const BaselineCheckpoint = 100

// BaselineConfig is Python's BaselineConfig: the PCG Benchmark authors' ES and GA settings.
type BaselineConfig struct {
	Population    int        `json:"population"`
	Offspring     int        `json:"offspring"`
	Budget        int        `json:"budget"`
	MutationRate  float64    `json:"mutation_rate"`
	CrossoverRate float64    `json:"crossover_rate"`
	Tournament    int        `json:"tournament"`
	Elitism       float64    `json:"elitism"`
	WFC           wfc.Config `json:"wfc"`
}

// DefaultBaselineConfig matches Python's BaselineConfig().
func DefaultBaselineConfig() BaselineConfig {
	return BaselineConfig{100, 100, 1000, 0.05, 0.5, 7, 0.1, wfc.DefaultConfig()}
}

// Validate checks the work budget and operator settings for method "es" or "ga".
func (c BaselineConfig) Validate(method string) error {
	switch {
	case c.Population < 1 || c.Offspring < 1 || c.Budget < 1 || c.Tournament < 1:
		return errors.New("population, offspring, budget and tournament must be positive integers")
	case c.Budget < c.Population:
		return errors.New("budget must cover the initial population")
	case !(0 <= c.MutationRate && c.MutationRate <= 1) || !(0 <= c.CrossoverRate && c.CrossoverRate <= 1) ||
		!(0 <= c.Elitism && c.Elitism < 1):
		return errors.New("rates must lie in [0, 1] and elitism in [0, 1)")
	case method != "es" && method != "ga":
		return errors.New(`method must be "es" or "ga"`)
	case method == "ga" && c.Tournament > c.Population:
		return errors.New("tournament must not exceed population")
	case method == "ga" && c.Budget > c.Population && int(math.Ceil(float64(c.Population)*c.Elitism)) == c.Population:
		return errors.New("elitism must leave at least one slot for newly evaluated children")
	}
	return nil
}

type BaselineEntry struct {
	Evaluations int     `json:"evaluations"`
	BestSoFar   float64 `json:"best_so_far"`
}

// BaselineElite is the first best individual; Generation holds its evaluation index, as in Python.
type BaselineElite struct {
	Genotype   [][]int    `json:"genotype"`
	Fitness    float64    `json:"fitness"`
	Generation int        `json:"generation"`
	Evaluation Evaluation `json:"evaluation"`
}

// BaselineResult is an ES or GA run (E24).
type BaselineResult = RunResult[BaselineConfig, BaselineElite, BaselineEntry]

func baselineMutate(g []int, rate float64, d searchDomain, rng *numpy.Generator) []int {
	take := make([]bool, len(g)) // rng.random(level.shape) < rate
	for i := range take {
		take[i] = rng.Float64() < rate
	}
	out := slices.Clone(g) // then rng.choice(tiles, size=level.shape)
	for i := range out {
		if fresh := pick(d, rng); take[i] {
			out[i] = fresh
		}
	}
	return out
}

func baselineCrossover(first, second []int, rng *numpy.Generator) []int {
	out := slices.Clone(first)
	for i := range out {
		if rng.Float64() < 0.5 {
			out[i] = second[i]
		}
	}
	return out
}

type baselineTracker struct {
	d           searchDomain
	c           BaselineConfig
	rng         *numpy.Generator
	evaluations int
	best        *searchElite
	history     []BaselineEntry
	observe     func(BaselineEntry, searchElite)
}

func (t *baselineTracker) evaluate(population [][]int) ([]float64, error) {
	seeds := make([]uint64, len(population))
	for i := range seeds {
		seeds[i] = t.rng.Integers(1 << 63)
	}
	fitness := make([]float64, len(population))
	for i, g := range population {
		e, err := t.d.Evaluate(g, seeds[i], t.c.WFC)
		if err != nil {
			return nil, err
		}
		t.evaluations++
		if t.best == nil || e.Fitness > t.best.Fitness {
			t.best = &searchElite{slices.Clone(g), e.Fitness, t.evaluations, e}
		}
		if t.evaluations%BaselineCheckpoint == 0 || t.evaluations == t.c.Budget {
			checkpoint := BaselineEntry{t.evaluations, t.best.Fitness}
			t.history = append(t.history, checkpoint)
			if t.observe != nil {
				t.observe(checkpoint, *t.best)
			}
		}
		fitness[i] = e.Fitness
	}
	return fitness, nil
}

// stableDescending is np.argsort(-fitness, kind="stable").
func stableDescending(fitness []float64) []int {
	order := make([]int, len(fitness))
	for i := range order {
		order[i] = i
	}
	sort.SliceStable(order, func(a, b int) bool { return fitness[order[a]] > fitness[order[b]] })
	return order
}

func runBaseline(method string, d searchDomain, seed uint64, c BaselineConfig, observe func(BaselineEntry, searchElite)) (searchElite, []BaselineEntry, int, time.Duration, error) {
	if err := c.Validate(method); err != nil {
		return searchElite{}, nil, 0, 0, err
	}
	if len(d.Tiles) == 0 || d.Cells < 1 {
		return searchElite{}, nil, 0, 0, errors.New("search requires genotype cells and a nonempty tileset")
	}
	start := time.Now()
	rng := numpy.NewGenerator(seed)
	t := &baselineTracker{d: d, c: c, rng: rng, observe: observe}
	population := randomPopulation(d, c.Population, rng)
	fitness, err := t.evaluate(population)
	if err != nil {
		return searchElite{}, nil, 0, 0, err
	}
	eliteN := int(math.Ceil(float64(c.Population) * c.Elitism))
	for t.evaluations < c.Budget {
		if method == "es" {
			n := min(c.Offspring, c.Budget-t.evaluations)
			parents := make([]int, n)
			for i := range parents {
				parents[i] = int(rng.Integers(uint64(c.Population)))
			}
			children := make([][]int, n)
			for i, p := range parents {
				children[i] = baselineMutate(population[p], c.MutationRate, d, rng)
			}
			childFitness, err := t.evaluate(children)
			if err != nil {
				return searchElite{}, nil, 0, 0, err
			}
			merged, mergedFitness := append(slices.Clone(population), children...), append(slices.Clone(fitness), childFitness...)
			keep := stableDescending(mergedFitness)[:c.Population]
			population, fitness = make([][]int, c.Population), make([]float64, c.Population)
			for i, k := range keep {
				population[i], fitness[i] = merged[k], mergedFitness[k]
			}
			continue
		}
		order := stableDescending(fitness)
		n := min(c.Population-eliteN, c.Budget-t.evaluations)
		children := make([][]int, 0, n)
		for range n {
			first := population[tournament(fitness, c.Tournament, rng)]
			var child []int
			if rng.Float64() < c.CrossoverRate {
				child = baselineCrossover(first, population[tournament(fitness, c.Tournament, rng)], rng)
			} else {
				child = slices.Clone(first)
			}
			children = append(children, baselineMutate(child, c.MutationRate, d, rng))
		}
		childFitness, err := t.evaluate(children)
		if err != nil {
			return searchElite{}, nil, 0, 0, err
		}
		next, nextFitness := make([][]int, 0, c.Population), make([]float64, 0, c.Population)
		for _, k := range order[:eliteN] {
			next, nextFitness = append(next, population[k]), append(nextFitness, fitness[k])
		}
		population, fitness = append(next, children...), append(nextFitness, childFitness...)
	}
	return *t.best, t.history, t.evaluations, time.Since(start), nil
}

// RunBaseline runs Python's run_baseline on 4x4 WFC inputs.
func RunBaseline(method string, d Domain, seed uint64, c BaselineConfig) (BaselineResult, error) {
	return RunBaselineObserved(method, d, seed, c, nil)
}

// RunBaselineObserved additionally reports the read-only best input and its evaluated
// level at each scoring checkpoint, without running additional evaluations.
func RunBaselineObserved(method string, d Domain, seed uint64, c BaselineConfig, observe func(BaselineEntry, BaselineElite)) (BaselineResult, error) {
	evaluate := func(g []int, s uint64, cfg wfc.Config) (Evaluation, error) {
		var fixed Genotype
		copy(fixed[:], g)
		return d.Evaluate(fixed, s, cfg)
	}
	return baselineResult(method, searchDomain{d.Name, d.Tiles, 16, evaluate}, [2]int{4, 4}, seed, c, observe)
}

// RunBaselineDirect runs Python's run_baseline on full levels.
func RunBaselineDirect(method string, d DirectDomain, seed uint64, c BaselineConfig) (BaselineResult, error) {
	return RunBaselineDirectObserved(method, d, seed, c, nil)
}

// RunBaselineDirectObserved is RunBaselineObserved for routines that search full maps.
func RunBaselineDirectObserved(method string, d DirectDomain, seed uint64, c BaselineConfig, observe func(BaselineEntry, BaselineElite)) (BaselineResult, error) {
	evaluate := func(g []int, _ uint64, _ wfc.Config) (Evaluation, error) {
		return d.Evaluate(levelGrid(g, d.Shape)), nil
	}
	return baselineResult(method, searchDomain{d.Name, d.Tiles, d.Shape[0] * d.Shape[1], evaluate}, d.Shape, seed, c, observe)
}

func baselineResult(method string, d searchDomain, shape [2]int, seed uint64, c BaselineConfig, observe func(BaselineEntry, BaselineElite)) (BaselineResult, error) {
	elite := func(e searchElite) BaselineElite {
		return BaselineElite{levelGrid(e.Genotype, shape), e.Fitness, e.Generation, e.Evaluation}
	}
	var hook func(BaselineEntry, searchElite)
	if observe != nil {
		hook = func(step BaselineEntry, e searchElite) { observe(step, elite(e)) }
	}
	best, history, n, elapsed, err := runBaseline(method, d, seed, c, hook)
	if err != nil {
		return BaselineResult{}, err
	}
	return BaselineResult{method, d.Name, seed, c, n, elapsed, elite(best), history}, nil
}
