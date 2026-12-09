package ea

import (
	"encoding/json"
	"math"
	"os"
	"reflect"
	"slices"
	"strings"
	"testing"

	"github.com/JayceeWU/EWFC/Go/wfc"
)

type goldenRun struct {
	PathTarget int `json:"path_target"`
	Result     struct {
		Method string
		Seed   uint64
		Config Config
		Best   struct {
			Genotype   [][]int
			Fitness    float64
			Generation int
			Evaluation struct {
				Status        wfc.Status
				Regions, Path *int
			}
		}
		History []Record
	}
	BestGrid [][]int `json:"best_grid"`
}

func loadGolden(t *testing.T) []goldenRun {
	t.Helper()
	data, err := os.ReadFile("testdata/golden.json")
	if err != nil {
		t.Fatal(err)
	}
	var g struct{ Runs []goldenRun }
	if err := json.Unmarshal(data, &g); err != nil {
		t.Fatal(err)
	}
	return g.Runs
}

func sameRecord(a, b Record) bool {
	ptrEq := func(x, y *float64) bool { return (x == nil) == (y == nil) && (x == nil || *x == *y) }
	intEq := func(x, y *int) bool { return (x == nil) == (y == nil) && (x == nil || *x == *y) }
	return a.Generation == b.Generation && a.Best == b.Best && a.Mean == b.Mean && a.Std == b.Std &&
		a.BestSoFar == b.BestSoFar && a.SuccessRate == b.SuccessRate && ptrEq(a.MutationP, b.MutationP) &&
		intEq(a.Mutations, b.Mutations)
}

func TestRunMatchesPython(t *testing.T) {
	for _, want := range loadGolden(t) {
		w := want.Result
		domain, err := MazeDomain(want.PathTarget)
		if err != nil {
			t.Fatal(err)
		}
		got, err := Run(w.Method, domain, w.Seed, w.Config)
		if err != nil {
			t.Fatal(err)
		}
		name := domain.Name + "/" + w.Method
		if len(got.History) != len(w.History) {
			t.Fatalf("%s seed %d: %d generations, want %d", name, w.Seed, len(got.History), len(w.History))
		}
		for g := range got.History {
			if !sameRecord(got.History[g], w.History[g]) {
				gr, _ := json.Marshal(got.History[g])
				wr, _ := json.Marshal(w.History[g])
				t.Fatalf("%s seed %d generation %d:\n got %s\nwant %s", name, w.Seed, g, gr, wr)
			}
		}
		b := got.Best
		if !slices.EqualFunc(b.Genotype.Grid(), w.Best.Genotype, slices.Equal[[]int]) || b.Fitness != w.Best.Fitness ||
			b.Generation != w.Best.Generation || b.Evaluation.Status != w.Best.Evaluation.Status ||
			!slices.EqualFunc(b.Evaluation.Grid, want.BestGrid, slices.Equal[[]int]) {
			t.Errorf("%s seed %d: best %v (%v, gen %d), want %v (%v, gen %d)", name, w.Seed, b.Genotype.Grid(),
				b.Fitness, b.Generation, w.Best.Genotype, w.Best.Fitness, w.Best.Generation)
		}
	}
}

func TestMutationRules(t *testing.T) {
	c := DefaultConfig()
	if mutationCount(0, c) != 5 || mutationCount(0.25, c) != 1 || mutationCount(1, c) != 1 || mutationCount(0.125, c) != 3 {
		t.Error("mutation count mapping changed")
	}
	if mutationCount(0.03125, c) != 5 { // 4 * 0.125 = 0.5 rounds half to even, as Python's round
		t.Error("mutation count must round half to even")
	}
	if adaptP(0.5, true, c) != 0.45 || adaptP(0.5, false, c) != 0.5/0.9 || adaptP(0.1, true, c) != 0.1 || adaptP(1, false, c) != 1 {
		t.Error("p adaptation changed")
	}
}

func TestOptionalMutationCountRulesAndMetadata(t *testing.T) {
	c := DefaultConfig()
	data, err := json.Marshal(c)
	if err != nil {
		t.Fatal(err)
	}
	var metadata map[string]any
	if err := json.Unmarshal(data, &metadata); err != nil {
		t.Fatal(err)
	}
	for _, key := range []string{"mutation_count_rule", "p_adaptation_rule"} {
		if _, ok := metadata[key]; ok {
			t.Fatalf("canonical config emits %q", key)
		}
	}
	c.MutationCountRule, c.PAdaptationRule = MutationCountDirectStd, PAdaptReverseBestSoFar
	data, err = json.Marshal(c)
	if err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(data, &metadata); err != nil {
		t.Fatal(err)
	}
	if metadata["mutation_count_rule"] != MutationCountDirectStd || metadata["p_adaptation_rule"] != PAdaptReverseBestSoFar {
		t.Fatalf("optional rules missing from config: %v", metadata)
	}
	for _, test := range []struct {
		std  float64
		want int
	}{{0, 1}, {.03125, 1}, {.125, 3}, {.25, 5}, {1, 5}} {
		if got := mutationCount(test.std, c); got != test.want {
			t.Errorf("direct mapping at %g = %d, want %d", test.std, got, test.want)
		}
	}
	c.MinMutations, c.MaxMutations = 3, 3
	if mutationCount(0, c) != 3 || mutationCount(1, c) != 3 {
		t.Fatal("fixed count must ignore the standard deviation")
	}
}

func TestPAdaptationUsesSelectedImprovementSignal(t *testing.T) {
	for _, test := range []struct {
		rule   string
		powers []float64
		fixed  bool
	}{
		{rule: PAdaptBestSoFar, powers: []float64{0, -1, -2, -3, -2}},
		{rule: PAdaptGenerationBest, powers: []float64{0, -1, 0, -1, 0}},
		{rule: PAdaptReverseBestSoFar, powers: []float64{0, 1, 2, 3, 2}},
		{rule: PAdaptBestSoFar, powers: []float64{0, 0, 0, 0, 0}, fixed: true},
	} {
		config := DefaultConfig()
		config.Population, config.Generations, config.PAdaptationRule = 4, 5, test.rule
		if test.fixed {
			config.PMin, config.PMax = .5, .5
		}
		// Generation 3 improves over generation 2 but remains below generation 1.
		fitnesses := []float64{.6, .4, .5, .5, .7}
		calls := 0
		domain := Domain{Name: "controlled", Tiles: []int{0, 1},
			Evaluate: func(_ Genotype, _ uint64, _ wfc.Config) (Evaluation, error) {
				fitness := fitnesses[calls/config.Population]
				calls++
				return Evaluation{Status: wfc.Success, Fitness: fitness}, nil
			}}
		run, err := Run("ea", domain, 0, config)
		if err != nil {
			t.Fatal(err)
		}
		for i, entry := range run.History {
			want := config.InitialP * math.Pow(config.PDecay, test.powers[i])
			if math.Abs(*entry.MutationP-want) > 1e-12 || entry.BestSoFar != math.Max(fitnesses[0], fitnesses[i]) {
				t.Errorf("%s (fixed=%t), generation %d: p = %.16g, want %.16g", test.rule, test.fixed, i+1, *entry.MutationP, want)
			}
		}
	}
}

func TestInvalidConfigs(t *testing.T) {
	for name, edit := range map[string]func(*Config){
		"odd population": func(c *Config) { c.Population = 5 }, "zero generations": func(c *Config) { c.Generations = 0 },
		"tournament too large": func(c *Config) { c.Tournament = 11 }, "min > max": func(c *Config) { c.MinMutations = 3; c.MaxMutations = 2 },
		"p above 1": func(c *Config) { c.InitialP = 1.5 },
		"decay 1":   func(c *Config) { c.PDecay = 1 }, "zero std reference": func(c *Config) { c.StdReference = 0 },
		"NaN std reference":      func(c *Config) { c.StdReference = math.NaN() },
		"infinite std reference": func(c *Config) { c.StdReference = math.Inf(1) },
		"unknown count rule":     func(c *Config) { c.MutationCountRule = "unknown" },
		"unknown p rule":         func(c *Config) { c.PAdaptationRule = "unknown" },
		"negative repeats":       func(c *Config) { c.Repeats = -1 },
	} {
		c := DefaultConfig()
		edit(&c)
		if c.Validate() == nil {
			t.Errorf("%s accepted", name)
		}
	}
	domain, _ := MazeDomain(32)
	c := DefaultConfig()
	if _, err := Run("typo", domain, 0, c); err == nil {
		t.Error("unknown method accepted")
	}
	c.MaxMutations = 17
	if _, err := Run("ea", domain, 0, c); err == nil {
		t.Error("more mutations than genotype cells accepted")
	}
	c = DefaultConfig()
	c.WFC = wfc.Config{}
	if _, err := Run("ea", domain, 0, c); err == nil {
		t.Error("zero WFC config accepted")
	}
	if _, err := MazeDomain(0); err == nil {
		t.Error("path target 0 accepted")
	}
}

func TestSingleEvaluationConfigRoundTrip(t *testing.T) {
	c := DefaultConfig()
	c.Generations = 1
	encoded, err := json.Marshal(c)
	if err != nil {
		t.Fatal(err)
	}
	var read Config
	if err := json.Unmarshal(encoded, &read); err != nil {
		t.Fatal(err)
	}
	domain, err := MazeDomain(32)
	if err != nil {
		t.Fatal(err)
	}
	result, err := Run("ea", domain, 0, read)
	if err != nil || result.Evaluations != c.Population {
		t.Fatalf("omitted repeats should run one evaluation per individual: got %d, %v", result.Evaluations, err)
	}
}

func TestResultJSONLayout(t *testing.T) {
	domain, _ := MazeDomain(32)
	c := DefaultConfig()
	c.Generations = 2
	res, err := Run("ea", domain, 0, c)
	if err != nil {
		t.Fatal(err)
	}
	data, err := json.Marshal(res)
	if err != nil {
		t.Fatal(err)
	}
	var m map[string]any
	_ = json.Unmarshal(data, &m)
	for _, key := range []string{"method", "domain", "seed", "config", "evaluations", "elapsed_seconds", "best", "history"} {
		if _, ok := m[key]; !ok {
			t.Errorf("run JSON lacks %q", key)
		}
	}
	best := m["best"].(map[string]any)
	if _, ok := best["evaluation"].(map[string]any)["scoring"]; !ok || len(best["genotype"].([]any)) != 4 {
		t.Errorf("best record has the wrong layout: %v", best)
	}
}

func BenchmarkMazeRun(b *testing.B) {
	domain, _ := MazeDomain(32)
	for i := 0; b.Loop(); i++ {
		if _, err := Run("ea", domain, uint64(i), DefaultConfig()); err != nil {
			b.Fatal(err)
		}
	}
}

func TestImplementationVariantsKeepDefaultRecords(t *testing.T) {
	data, err := json.Marshal(DefaultConfig())
	if err != nil {
		t.Fatal(err)
	}
	for _, key := range []string{"cache_unchanged", "tournament_replacement", "random_keep_best"} {
		if strings.Contains(string(data), key) {
			t.Fatalf("default config writes %s: %s", key, data)
		}
	}
	bad := DefaultConfig()
	bad.RandomKeepBest = "always"
	if bad.Validate() == nil {
		t.Fatal("unknown random_keep_best accepted")
	}
}

func TestCacheAndKeepBestCountRealGenerations(t *testing.T) {
	domain, err := MazeDomain(32)
	if err != nil {
		t.Fatal(err)
	}
	cfg := DefaultConfig()
	cfg.Generations = 12
	plain, err := Run("ea", domain, 3, cfg)
	if err != nil {
		t.Fatal(err)
	}
	cached := cfg
	cached.CacheUnchanged = true
	got, err := Run("ea", domain, 3, cached)
	if err != nil {
		t.Fatal(err)
	}
	if plain.Evaluations != 120 || got.Evaluations >= 120 || got.Evaluations < 21 || !reflect.DeepEqual(got.History[0], plain.History[0]) {
		t.Fatalf("cached EA: %d generations (plain %d)", got.Evaluations, plain.Evaluations)
	}
	for _, mode := range []string{RandomKeepCached, RandomKeepReevaluate} {
		keep := cfg
		keep.RandomKeepBest = mode
		r, err := Run("random", domain, 5, keep)
		if err != nil {
			t.Fatal(err)
		}
		want := 120
		if mode == RandomKeepCached {
			want = 120 - 11
		}
		for g := 1; g < len(r.History); g++ {
			if r.History[g].BestSoFar < r.History[g-1].BestSoFar {
				t.Fatalf("%s: best so far fell at generation %d", mode, g)
			}
		}
		if r.Evaluations != want {
			t.Fatalf("%s: %d generations, want %d", mode, r.Evaluations, want)
		}
	}
}
