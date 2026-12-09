package ea

import (
	"fmt"
	"math"
	"slices"
	"time"

	"github.com/JayceeWU/EWFC/Go/numpy"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

const adaptivePopulation = 10
const adaptiveExtra = 10
const adaptiveCalls = adaptivePopulation + adaptiveExtra

// AdaptiveConfig holds the paper EA defaults and the generation count used by both adaptive strategies.
func AdaptiveConfig(budget int, wfcConfig wfc.Config) (Config, error) {
	c := DefaultConfig()
	c.Population, c.Generations, c.WFC = adaptivePopulation, budget/adaptiveCalls, wfcConfig
	if budget < adaptiveCalls || budget%adaptiveCalls != 0 {
		return c, fmt.Errorf("budget must be a positive multiple of %d", adaptiveCalls)
	}
	return c, nil
}

type adaptiveSamples struct {
	total float64
	count int
	first Evaluation
}

func (s *adaptiveSamples) add(e Evaluation) {
	if s.count == 0 {
		s.first = e
	}
	s.total += e.Fitness
	s.count++
}

func (s *adaptiveSamples) mean() float64 { return s.total / float64(s.count) }

func (s *adaptiveSamples) priority() float64 {
	return s.mean() + math.Sqrt(math.Log(20)/(2*float64(s.count)))
}

type AdaptiveAllocation struct {
	Genotype       Genotype `json:"genotype"`
	InitialSamples int      `json:"initial_samples"`
	ExtraCalls     int      `json:"extra_calls"`
	Fitness        float64  `json:"fitness"`
}

type AdaptiveRecord struct {
	Generation       int                  `json:"generation"`
	Evaluations      int                  `json:"evaluations"`
	InitialCalls     int                  `json:"initial_calls"`
	ExtraCalls       int                  `json:"extra_calls"`
	SuccessRate      float64              `json:"success_rate"`
	IncumbentFitness float64              `json:"incumbent_fitness"`
	IncumbentSamples int                  `json:"incumbent_samples"`
	PopulationMean   float64              `json:"population_mean"`
	PopulationStd    float64              `json:"population_std"`
	MutationP        float64              `json:"mutation_p"`
	Mutations        int                  `json:"mutations"`
	ExtraAllocations []AdaptiveAllocation `json:"extra_allocations"`
}

// AdaptiveResult is a cumulative-mean or racing run (E27).
type AdaptiveResult = RunResult[Config, Elite, AdaptiveRecord]

type adaptiveDetail struct {
	Fitness         float64    `json:"fitness"`
	Samples         int        `json:"samples"`
	FirstEvaluation Evaluation `json:"first_evaluation"`
}

// AdaptiveSnapshot is one generation of an adaptive search after its extra calls, handed to an observer
// before selection. For each individual, First is its first evaluation in this generation, Fitness its
// sample mean and Samples its sample count (shared by duplicate genotypes). BestIndex is the incumbent's
// first position in Population; Incumbent.Generation is the generation in which it last became incumbent.
// Observers must not modify it.
type AdaptiveSnapshot struct {
	Generation int
	Population [][]int
	Origins    []Origin
	First      []Evaluation
	Fitness    []float64
	Samples    []int
	BestIndex  int
	Record     AdaptiveRecord
	Incumbent  Elite
}

// RunAdaptive keeps the paper's selection and mutation rules. Cumulative resampling pools all observed
// samples by genotype across generations. Racing reestimates the incumbent and up to two challengers
// within each generation, spending ten extra calls according to their upper confidence scores.
func RunAdaptive(method string, d Domain, seed uint64, budget int, wfcConfig wfc.Config) (AdaptiveResult, error) {
	return RunAdaptiveObserved(method, d, seed, budget, wfcConfig, nil)
}

// RunAdaptiveObserved is RunAdaptive with an observer called once per generation (nil for none). Observing
// draws no random numbers, so the run is the same with or without it. method is "cumulative" or "racing".
func RunAdaptiveObserved(method string, d Domain, seed uint64, budget int, wfcConfig wfc.Config,
	observe func(AdaptiveSnapshot)) (AdaptiveResult, error) {
	if method != "cumulative" && method != "racing" {
		return AdaptiveResult{}, fmt.Errorf("unknown adaptive strategy %q", method)
	}
	if d.Evaluate == nil || len(d.Tiles) == 0 {
		return AdaptiveResult{}, fmt.Errorf("adaptive search requires a WFC domain")
	}
	start := time.Now()
	c, err := AdaptiveConfig(budget, wfcConfig)
	if err != nil {
		return AdaptiveResult{}, err
	}
	search := searchDomain{Name: d.Name, Tiles: d.Tiles, Cells: 16}
	rng := numpy.NewGenerator(seed)
	population := randomPopulation(search, adaptivePopulation, rng)
	origins := make([]Origin, adaptivePopulation)
	for i := range origins {
		origins[i] = Origin{"random", -1}
	}
	since := 0
	archive := map[Genotype]*adaptiveSamples{}
	history := make([]AdaptiveRecord, 0, c.Generations)
	var incumbent Genotype
	var selected *adaptiveSamples
	previousMean, p := 0.0, c.InitialP
	totalCalls := 0
	for gen := range c.Generations {
		samples := archive
		if method == "racing" {
			samples = map[Genotype]*adaptiveSamples{}
		}
		calls, successes := 0, 0
		evaluate := func(genotype Genotype, evalSeed uint64) (Evaluation, error) {
			result, err := d.Evaluate(genotype, evalSeed, c.WFC)
			if err != nil {
				return result, err
			}
			if samples[genotype] == nil {
				samples[genotype] = &adaptiveSamples{}
			}
			samples[genotype].add(result)
			calls++
			if result.Status == wfc.Success {
				successes++
			}
			return result, nil
		}
		seeds := make([]uint64, adaptiveCalls)
		for i := range seeds {
			seeds[i] = rng.Integers(1 << 63)
		}
		genotypes := make([]Genotype, len(population))
		first := make([]Evaluation, len(population))
		var ranked []Genotype
		for i, individual := range population {
			copy(genotypes[i][:], individual)
			var err error
			if first[i], err = evaluate(genotypes[i], seeds[i]); err != nil {
				return AdaptiveResult{}, err
			}
			if !slices.Contains(ranked, genotypes[i]) {
				ranked = append(ranked, genotypes[i])
			}
		}
		slices.SortStableFunc(ranked, func(a, b Genotype) int {
			if x, y := samples[a].mean(), samples[b].mean(); x > y {
				return -1
			} else if x < y {
				return 1
			}
			return 0
		})
		if gen == 0 {
			incumbent = ranked[0]
		}
		eligible := []Genotype{incumbent}
		for _, g := range ranked {
			if g != incumbent {
				eligible = append(eligible, g)
			}
		}
		candidates := eligible[:1]
		if method == "racing" {
			eligible = eligible[:min(3, len(eligible))]
			candidates = eligible
		}
		before := make([]int, len(candidates))
		for i, g := range candidates {
			before[i] = samples[g].count
		}
		for i, evalSeed := range seeds[adaptivePopulation:] {
			chosen := candidates[0]
			if i < len(candidates) {
				chosen = candidates[i]
			} else {
				for _, g := range candidates[1:] {
					if samples[g].priority() > samples[chosen].priority() {
						chosen = g
					}
				}
			}
			if _, err := evaluate(chosen, evalSeed); err != nil {
				return AdaptiveResult{}, err
			}
		}
		previous := incumbent
		for _, g := range eligible {
			if samples[g].mean() > samples[incumbent].mean() {
				incumbent = g
			}
		}
		if incumbent != previous {
			since = gen
		}
		selected = samples[incumbent]
		fitness := make([]float64, len(genotypes))
		for i, g := range genotypes {
			fitness[i] = samples[g].mean()
		}
		if gen != 0 {
			p = adaptP(p, selected.mean() > previousMean, c)
		}
		previousMean = selected.mean()
		std := numpy.Std(fitness)
		count := mutationCount(std, c)
		allocations := make([]AdaptiveAllocation, len(candidates))
		for i, g := range candidates {
			allocations[i] = AdaptiveAllocation{g, before[i], samples[g].count - before[i], samples[g].mean()}
		}
		totalCalls += calls
		history = append(history, AdaptiveRecord{gen, totalCalls, adaptivePopulation, adaptiveExtra,
			float64(successes) / float64(calls), selected.mean(), selected.count, numpy.Mean(fitness), std, p, count, allocations})
		if observe != nil {
			counts := make([]int, len(genotypes))
			for i, g := range genotypes {
				counts[i] = samples[g].count
			}
			estimate := selected.mean()
			observe(AdaptiveSnapshot{gen, population, origins, first, fitness, counts, slices.Index(genotypes, incumbent),
				history[len(history)-1], Elite{incumbent, estimate, since, Evaluation{selected.first.Status, estimate,
					selected.first.Grid, adaptiveDetail{estimate, selected.count, selected.first}}}})
		}
		if gen == c.Generations-1 {
			break
		}
		children := make([][]int, 0, adaptivePopulation)
		childOrigins := make([]Origin, 0, adaptivePopulation)
		for range adaptivePopulation / 2 {
			j := tournament(fitness, c.Tournament, rng)
			children = append(children, slices.Clone(population[j]), mutate(population[j], count, p, search, rng))
			childOrigins = append(childOrigins, Origin{"copy", j}, Origin{"mutant", j})
		}
		if !slices.ContainsFunc(children, func(g []int) bool { return slices.Equal(g, incumbent[:]) }) {
			children[len(children)-1] = slices.Clone(incumbent[:])
			childOrigins[len(childOrigins)-1] = Origin{"elite", slices.Index(genotypes, incumbent)}
		}
		population, origins = children, childOrigins
	}
	estimate := selected.mean()
	best := Elite{incumbent, estimate, c.Generations - 1, Evaluation{selected.first.Status, estimate, selected.first.Grid,
		adaptiveDetail{estimate, selected.count, selected.first}}}
	return AdaptiveResult{method, d.Name, seed, c, totalCalls, time.Since(start), best, history}, nil
}
