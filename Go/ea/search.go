// Package ea ports Python/EA/search.py: the paper's EA (Sec. III-D) and random-search baseline
// (Sec. III-E) over WFC inputs or full levels. Every random draw goes through package numpy in Python's
// order, so a run with the same domain, config and seed reproduces Python's history exactly.
package ea

import (
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"slices"
	"time"

	"github.com/JayceeWU/EWFC/Go/numpy"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

// Genotype is a 4x4 tile grid in row-major order, like Python's genotype.flat.
type Genotype [16]int

func (g Genotype) Grid() [][]int {
	grid := make([][]int, 4)
	for y := range grid {
		grid[y] = slices.Clone(g[y*4 : y*4+4])
	}
	return grid
}

func (g Genotype) MarshalJSON() ([]byte, error) { return json.Marshal(g.Grid()) }

// Evaluation is one generate-once evaluation; Detail is the domain's JSON record.
type Evaluation struct {
	Status  wfc.Status
	Fitness float64
	Grid    [][]int // nil unless Status is Success
	Detail  any
}

func (e Evaluation) MarshalJSON() ([]byte, error) { return json.Marshal(e.Detail) }

type Domain struct {
	Name     string
	Tiles    []int
	Evaluate func(g Genotype, seed uint64, cfg wfc.Config) (Evaluation, error)
}

const (
	MutationCountInverseStd = "inverse-std"
	MutationCountDirectStd  = "direct-std"
	PAdaptBestSoFar         = "best-so-far"
	PAdaptGenerationBest    = "generation-best"
	PAdaptReverseBestSoFar  = "reverse-best-so-far"
)

type Config struct {
	Population   int        `json:"population"`
	Generations  int        `json:"generations"`
	Tournament   int        `json:"tournament"`
	MinMutations int        `json:"min_mutations"`
	MaxMutations int        `json:"max_mutations"`
	StdReference float64    `json:"std_reference"`
	InitialP     float64    `json:"initial_p"`
	PDecay       float64    `json:"p_decay"`
	PMin         float64    `json:"p_min"`
	PMax         float64    `json:"p_max"`
	WFC          wfc.Config `json:"wfc"`
	// Repeats is Python's SearchConfig.repeats: evaluations averaged per individual and generation
	// (the paper's future work). 0 and 1 both mean one evaluation, so configs decoded from
	// single-evaluation Python records, which omit the field, run as recorded.
	Repeats           int          `json:"repeats,omitempty"`
	LockedTiles       []LockedTile `json:"locked_tiles,omitempty"`
	MutationCountRule string       `json:"mutation_count_rule,omitempty"`
	PAdaptationRule   string       `json:"p_adaptation_rule,omitempty"`
	// E42 implementation variants (Python's SearchConfig fields); the zero values are the reproduction's choices.
	CacheUnchanged        bool   `json:"cache_unchanged,omitempty"`        // children identical to their parent reuse its evaluation
	TournamentReplacement bool   `json:"tournament_replacement,omitempty"` // tournament entrants drawn with replacement
	RandomKeepBest        string `json:"random_keep_best,omitempty"`       // "", "none", "cached" or "reevaluate"
}

// MarshalJSON writes Python's SearchConfig.metadata(), omitting default mutation rules and single evaluation.
func (c Config) MarshalJSON() ([]byte, error) {
	type plain Config
	var repeats *int
	if c.Repeats > 1 {
		repeats = &c.Repeats
	}
	if c.MutationCountRule == MutationCountInverseStd {
		c.MutationCountRule = ""
	}
	if c.PAdaptationRule == PAdaptBestSoFar {
		c.PAdaptationRule = ""
	}
	if c.RandomKeepBest == RandomKeepNone {
		c.RandomKeepBest = ""
	}
	return json.Marshal(struct {
		plain
		Repeats *int `json:"repeats,omitempty"`
	}{plain(c), repeats})
}

// DefaultConfig matches Python's SearchConfig().
func DefaultConfig() Config {
	return Config{Population: 10, Generations: 100, Tournament: 3, MinMutations: 1, MaxMutations: 5,
		StdReference: 0.25, InitialP: 0.5, PDecay: 0.9, PMin: 0.1, PMax: 1.0, WFC: wfc.DefaultConfig(), Repeats: 1,
		MutationCountRule: MutationCountInverseStd, PAdaptationRule: PAdaptBestSoFar}
}

// repeats is the number of evaluations per individual and generation.
func (c Config) repeats() int { return max(c.Repeats, 1) }

// Validate checks work budgets and operator settings. The genotype sets the upper mutation count.
func (c Config) Validate() error {
	for name, v := range map[string]int{"population": c.Population, "generations": c.Generations,
		"tournament": c.Tournament, "min_mutations": c.MinMutations, "max_mutations": c.MaxMutations} {
		if v < 1 {
			return fmt.Errorf("%s must be a positive integer", name)
		}
	}
	switch {
	case c.Repeats < 0:
		return errors.New("repeats must not be negative")
	case c.Population%2 != 0:
		return errors.New("population must be even: each parent yields a copy and a mutant")
	case c.Tournament > c.Population && !c.TournamentReplacement:
		return errors.New("tournament must not exceed population without replacement")
	case c.MinMutations > c.MaxMutations:
		return errors.New("min_mutations must not exceed max_mutations")
	case math.IsNaN(c.StdReference) || math.IsInf(c.StdReference, 0) || c.StdReference <= 0:
		return errors.New("std_reference must be finite and positive")
	case !(0 < c.PDecay && c.PDecay < 1) || !(0 <= c.PMin && c.PMin <= c.InitialP && c.InitialP <= c.PMax && c.PMax <= 1):
		return errors.New("need 0 < p_decay < 1 and 0 <= p_min <= initial_p <= p_max <= 1")
	case c.MutationCountRule != "" && c.MutationCountRule != MutationCountInverseStd &&
		c.MutationCountRule != MutationCountDirectStd:
		return errors.New("mutation_count_rule must be inverse-std or direct-std")
	case c.RandomKeepBest != "" && c.RandomKeepBest != RandomKeepNone && c.RandomKeepBest != RandomKeepCached &&
		c.RandomKeepBest != RandomKeepReevaluate:
		return errors.New("random_keep_best must be none, cached or reevaluate")
	case c.PAdaptationRule != "" && c.PAdaptationRule != PAdaptBestSoFar &&
		c.PAdaptationRule != PAdaptGenerationBest && c.PAdaptationRule != PAdaptReverseBestSoFar:
		return errors.New("p_adaptation_rule must be best-so-far, generation-best or reverse-best-so-far")
	}
	return nil
}

// Record is one generation; MutationP and Mutations are set for the EA only.
type Record struct {
	Generation  int      `json:"generation"`
	Best        float64  `json:"best"`
	Mean        float64  `json:"mean"`
	Std         float64  `json:"std"`
	BestSoFar   float64  `json:"best_so_far"`
	SuccessRate float64  `json:"success_rate"`
	MutationP   *float64 `json:"mutation_p,omitempty"`
	Mutations   *int     `json:"mutations,omitempty"`
}

type Elite struct {
	Genotype   Genotype   `json:"genotype"`
	Fitness    float64    `json:"fitness"`
	Generation int        `json:"generation"`
	Evaluation Evaluation `json:"evaluation"`
}

// RunResult is one search run. Its JSON has the layout of Python's SearchResult.metadata(), with the run time
// written as elapsed_seconds; the type parameters are the search configuration, the elite and the per-generation record.
type RunResult[C, E, H any] struct {
	Method      string        `json:"method"`
	Domain      string        `json:"domain"`
	Seed        uint64        `json:"seed"`
	Config      C             `json:"config"`
	Evaluations int           `json:"evaluations"`
	Elapsed     time.Duration `json:"-"`
	Best        E             `json:"best"`
	History     []H           `json:"history"`
}

func (r RunResult[C, E, H]) MarshalJSON() ([]byte, error) {
	type plain RunResult[C, E, H]
	return json.Marshal(struct {
		plain
		ElapsedSeconds float64 `json:"elapsed_seconds"`
	}{plain(r), r.Elapsed.Seconds()})
}

// Result is a run over 4×4 WFC inputs.
type Result = RunResult[Config, Elite, Record]

// mutationCount scales the candidate mutation count by the current generation's fitness spread.
func mutationCount(std float64, c Config) int {
	span := c.MaxMutations - c.MinMutations
	scaled := int(math.RoundToEven(float64(span) * math.Min(std/c.StdReference, 1.0)))
	if c.MutationCountRule == MutationCountDirectStd {
		return c.MinMutations + scaled
	}
	return c.MaxMutations - scaled
}

// adaptP changes the mutation probability based on the selected improvement signal.
func adaptP(p float64, improved bool, c Config) float64 {
	if c.PAdaptationRule == PAdaptReverseBestSoFar {
		improved = !improved
	}
	if improved {
		p *= c.PDecay
	} else {
		p /= c.PDecay
	}
	return math.Min(math.Max(p, c.PMin), c.PMax)
}

func pick(d searchDomain, rng *numpy.Generator) int { // rng.choice(np.asarray(domain.tiles))
	return d.Tiles[rng.Integers(uint64(len(d.Tiles)))]
}

func randomPopulation(d searchDomain, size int, rng *numpy.Generator) [][]int {
	population := make([][]int, size)
	for i := range population {
		population[i] = make([]int, d.Cells)
		for j := range population[i] {
			population[i][j] = pick(d, rng)
		}
	}
	return population
}

// RandomKeepBest values: random search carries its best input into the next population (E42).
const (
	RandomKeepNone       = "none"
	RandomKeepCached     = "cached"     // with its recorded evaluation
	RandomKeepReevaluate = "reevaluate" // generated again with a fresh seed
)

func tournament(fitness []float64, size int, rng *numpy.Generator) int {
	return tournamentDraw(fitness, size, false, rng)
}

// tournamentDraw picks entrants without replacement (numpy's choice(replace=False)) or, for E42, with
// replacement as one scalar draw per entrant; the first entrant with the highest fitness wins.
func tournamentDraw(fitness []float64, size int, replacement bool, rng *numpy.Generator) int {
	var entrants []int
	if replacement {
		entrants = make([]int, size)
		for k := range entrants {
			entrants[k] = int(rng.Integers(uint64(len(fitness))))
		}
	} else {
		entrants = rng.Choice(len(fitness), size)
	}
	best := entrants[0]
	for _, e := range entrants[1:] {
		if fitness[e] > fitness[best] {
			best = e
		}
	}
	return best
}

func mutate(g []int, count int, p float64, d searchDomain, rng *numpy.Generator) []int {
	return mutatePositions(g, count, p, d, rng, nil)
}

func mutatePositions(g []int, count int, p float64, d searchDomain, rng *numpy.Generator, free []int) []int {
	g = slices.Clone(g)
	n := len(g)
	if free != nil {
		n = len(free)
	}
	for _, pos := range rng.Choice(n, count) {
		if free != nil {
			pos = free[pos]
		}
		if rng.Float64() < p {
			g[pos] = pick(d, rng)
		}
	}
	return g
}

// PartialFailure is the status of a repeated evaluation in which at least one generation failed.
const PartialFailure wfc.Status = "partial_failure"

// repeatedDetail is Python's RepeatedEvaluation.metadata().
type repeatedDetail struct {
	Repeats     int          `json:"repeats"`
	Fitness     float64      `json:"fitness"`
	Fitnesses   []float64    `json:"fitnesses"`
	Evaluations []Evaluation `json:"evaluations"`
}

// FirstEvaluation is the first WFC generation behind e: e itself, or the first repeat of an averaged
// evaluation (whose grid e already shows), e.g. to draw or check the level an averaged score came from.
func FirstEvaluation(e Evaluation) Evaluation {
	if r, ok := e.Detail.(repeatedDetail); ok {
		return r.Evaluations[0]
	}
	return e
}

// evaluatePopulation evaluates every individual Repeats times with independent seeds; with several repeats
// an individual's fitness is the mean, its grid the first repeat's output, and its status success only if
// every repeat succeeded. It also returns how many of the raw evaluations succeeded and how many WFC
// generations ran. Seeds are drawn for every individual; one with a cached evaluation (E42) keeps it.
func evaluatePopulation(population [][]int, d searchDomain, c Config, rng *numpy.Generator, cached []*Evaluation) ([]Evaluation, int, int, error) {
	k := c.repeats()
	// rng.integers(2**63, size=len(population) * repeats), row-major per individual; with one repeat these
	// are exactly the seeds of the original protocol, so earlier runs reproduce.
	seeds := make([]uint64, len(population)*k)
	for i := range seeds {
		seeds[i] = rng.Integers(1 << 63)
	}
	evals, successes, calls := make([]Evaluation, len(population)), 0, 0
	for i, g := range population {
		if cached != nil && cached[i] != nil {
			evals[i] = *cached[i]
			for _, r := range rawEvaluations(evals[i]) {
				if r.Status == wfc.Success {
					successes++
				}
			}
			continue
		}
		calls += k
		raw := make([]Evaluation, k)
		fitnesses := make([]float64, k)
		status := wfc.Success
		for j := range raw {
			var err error
			if raw[j], err = d.Evaluate(g, seeds[i*k+j], c.WFC); err != nil {
				return nil, 0, 0, err
			}
			fitnesses[j] = raw[j].Fitness
			if raw[j].Status == wfc.Success {
				successes++
			} else {
				status = PartialFailure
			}
		}
		if k == 1 {
			evals[i] = raw[0]
			continue
		}
		fitness := numpy.Mean(fitnesses)
		evals[i] = Evaluation{status, fitness, raw[0].Grid, repeatedDetail{k, fitness, fitnesses, raw}}
	}
	return evals, successes, calls, nil
}

func rawEvaluations(e Evaluation) []Evaluation {
	if r, ok := e.Detail.(repeatedDetail); ok {
		return r.Evaluations
	}
	return []Evaluation{e}
}

// Origin says how an individual entered its generation: "random" (initial or random search), or an
// EA "copy", "mutant" or "elite" of Parent, an index into the previous generation (-1 for random).
type Origin struct {
	Kind   string `json:"kind"`
	Parent int    `json:"parent"`
}

// Snapshot is one evaluated generation, handed to an observer before selection. Observers must not
// modify it; they see the same state the search uses, so observing never changes a run.
type Snapshot struct {
	Generation  int
	Population  [][]int
	Origins     []Origin
	Evaluations []Evaluation
	BestIndex   int // this generation's first maximum, as np.argmax
	Record      Record
	Best        Elite // best so far, including this generation
}

// Run preserves the original 4x4 WFC API and JSON layout.
func Run(method string, d Domain, seed uint64, c Config) (Result, error) {
	return RunObserved(method, d, seed, c, nil)
}

// RunObserved is Run with an observer called once per generation (nil for none), e.g. for the demo.
func RunObserved(method string, d Domain, seed uint64, c Config, observe func(Snapshot)) (Result, error) {
	evaluate := func(g []int, s uint64, cfg wfc.Config) (Evaluation, error) {
		var fixed Genotype
		copy(fixed[:], g)
		return d.Evaluate(fixed, s, cfg)
	}
	elite := func(e searchElite) Elite {
		var genotype Genotype
		copy(genotype[:], e.Genotype)
		return Elite{genotype, e.Fitness, e.Generation, e.Evaluation}
	}
	var hook func(searchSnapshot)
	if observe != nil {
		hook = func(s searchSnapshot) {
			observe(Snapshot{s.Generation, s.Population, s.Origins, s.Evaluations, s.BestIndex, s.Record, elite(s.Best)})
		}
	}
	r, err := runSearch(method, searchDomain{d.Name, d.Tiles, 16, evaluate}, seed, c, hook)
	if err != nil {
		return Result{}, err
	}
	return Result{r.Method, r.Domain, r.Seed, r.Config, r.Evaluations, r.Elapsed, elite(r.Best), r.History}, nil
}

type searchDomain struct {
	Name     string
	Tiles    []int
	Cells    int
	Evaluate func([]int, uint64, wfc.Config) (Evaluation, error)
}
type searchElite struct {
	Genotype   []int
	Fitness    float64
	Generation int
	Evaluation Evaluation
}
type searchSnapshot struct {
	Generation  int
	Population  [][]int
	Origins     []Origin
	Evaluations []Evaluation
	BestIndex   int
	Record      Record
	Best        searchElite
}
type searchResult struct {
	Method, Domain string
	Seed           uint64
	Config         Config
	Evaluations    int
	Elapsed        time.Duration
	Best           searchElite
	History        []Record
}

func runSearch(method string, d searchDomain, seed uint64, c Config, observe func(searchSnapshot)) (searchResult, error) {
	if method != "ea" && method != "random" {
		return searchResult{}, errors.New(`method must be "ea" or "random"`)
	}
	if err := c.Validate(); err != nil {
		return searchResult{}, err
	}
	if len(d.Tiles) == 0 || d.Cells < 1 {
		return searchResult{}, errors.New("search requires genotype cells and a nonempty tileset")
	}
	start := time.Now()
	if method == "ea" && d.Cells < c.MaxMutations {
		return searchResult{}, fmt.Errorf("max_mutations %d exceeds the %d genotype cells", c.MaxMutations, d.Cells)
	}
	free, err := unlockedPositions(c.LockedTiles, d.Tiles)
	if err != nil {
		return searchResult{}, err
	}
	rng := numpy.NewGenerator(seed)
	newPopulation := func() [][]int {
		population := randomPopulation(d, c.Population, rng)
		applyLocks(population, c.LockedTiles)
		return population
	}
	population := newPopulation()
	randomOrigins := func() []Origin {
		origins := make([]Origin, c.Population)
		for k := range origins {
			origins[k] = Origin{"random", -1}
		}
		return origins
	}
	origins := randomOrigins()
	p := c.InitialP
	var best *searchElite
	var history []Record
	var cached []*Evaluation
	calls := 0
	for gen := range c.Generations {
		evals, successes, n, err := evaluatePopulation(population, d, c, rng, cached)
		if err != nil {
			return searchResult{}, err
		}
		calls += n
		fitness := make([]float64, len(evals))
		for k, e := range evals {
			fitness[k] = e.Fitness
		}
		i := 0 // np.argmax: first maximum
		for k, f := range fitness {
			if f > fitness[i] {
				i = k
			}
		}
		improved := best == nil || fitness[i] > best.Fitness
		if improved {
			best = &searchElite{slices.Clone(population[i]), fitness[i], gen, evals[i]}
		}
		if method == "ea" && gen > 0 {
			pImproved := improved
			if c.PAdaptationRule == PAdaptGenerationBest {
				pImproved = fitness[i] > history[gen-1].Best
			}
			p = adaptP(p, pImproved, c)
		}
		std := numpy.Std(fitness)
		record := Record{Generation: gen, Best: fitness[i], Mean: numpy.Mean(fitness), Std: std,
			BestSoFar: best.Fitness, SuccessRate: float64(successes) / float64(len(evals)*c.repeats())}
		count := 0
		if method == "ea" {
			count = mutationCount(std, c)
			if free != nil {
				count = min(count, len(free))
			}
			mutationP := p
			record.MutationP, record.Mutations = &mutationP, &count
		}
		history = append(history, record)
		if observe != nil {
			observe(searchSnapshot{gen, population, origins, evals, i, record, *best})
		}
		if gen == c.Generations-1 {
			break
		}
		if method == "random" {
			population, cached = newPopulation(), nil
			if c.RandomKeepBest == RandomKeepCached || c.RandomKeepBest == RandomKeepReevaluate {
				last := len(population) - 1 // the last fresh input gives way to the best so far
				population[last] = slices.Clone(best.Genotype)
				if c.RandomKeepBest == RandomKeepCached {
					cached = make([]*Evaluation, len(population))
					kept := best.Evaluation
					cached[last] = &kept
				}
			}
			continue
		}
		children := make([][]int, 0, c.Population)
		childOrigins := make([]Origin, 0, c.Population)
		for range c.Population / 2 {
			j := tournamentDraw(fitness, c.Tournament, c.TournamentReplacement, rng)
			children = append(children, slices.Clone(population[j]), mutatePositions(population[j], count, p, d, rng, free))
			childOrigins = append(childOrigins, Origin{"copy", j}, Origin{"mutant", j})
		}
		if !slices.ContainsFunc(children, func(g []int) bool { return slices.Equal(g, population[i]) }) {
			children[len(children)-1] = slices.Clone(population[i])
			childOrigins[len(childOrigins)-1] = Origin{"elite", i}
		}
		cached = nil
		if c.CacheUnchanged {
			cached = make([]*Evaluation, len(children))
			for k, child := range children {
				if parent := childOrigins[k].Parent; slices.Equal(child, population[parent]) {
					kept := evals[parent]
					cached[k] = &kept
				}
			}
		}
		population, origins = children, childOrigins
	}
	return searchResult{method, d.Name, seed, c, calls, time.Since(start), *best, history}, nil
}
