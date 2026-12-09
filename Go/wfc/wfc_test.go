package wfc

import (
	"encoding/json"
	"fmt"
	"os"
	"slices"
	"testing"

	"github.com/JayceeWU/EWFC/Go/numpy"
)

type golden struct {
	Samples  map[string][][]int
	Catalogs []struct {
		Sample   string
		Config   Config
		Patterns [][]int
		Weights  []float64
		Allowed  [4][][]int
	}
	Generations []struct {
		Sample        [][]int
		Height, Width int
		Seed          uint64
		Config        Config
		Status        Status
		Steps         int
		PatternCount  int `json:"pattern_count"`
		Grid          [][]int
	}
}

func loadGolden(t *testing.T) golden {
	t.Helper()
	data, err := os.ReadFile("testdata/golden.json")
	if err != nil {
		t.Fatal(err)
	}
	var g golden
	if err := json.Unmarshal(data, &g); err != nil {
		t.Fatal(err)
	}
	return g
}

func equalGrids(a, b [][]int) bool {
	return slices.EqualFunc(a, b, slices.Equal[[]int])
}

func TestCatalogMatchesPython(t *testing.T) {
	g := loadGolden(t)
	for _, want := range g.Catalogs {
		name := fmt.Sprintf("%s/%+v", want.Sample, want.Config)
		got, err := BuildCatalog(g.Samples[want.Sample], want.Config)
		if err != nil {
			t.Fatalf("%s: %v", name, err)
		}
		if !equalGrids(got.Patterns, want.Patterns) || !slices.Equal(got.Weights, want.Weights) {
			t.Errorf("%s: patterns or weights differ", name)
		}
		for d := range 4 {
			if !equalGrids(got.Allowed[d], want.Allowed[d]) {
				t.Errorf("%s: allowed[%d] differs", name, d)
			}
		}
	}
}

func TestGenerateMatchesPython(t *testing.T) {
	g := loadGolden(t)
	statuses := map[Status]int{}
	for i, want := range g.Generations {
		got, err := Generate(want.Sample, want.Height, want.Width, want.Seed, want.Config)
		if err != nil {
			t.Fatalf("case %d: %v", i, err)
		}
		statuses[got.Status]++
		if got.Status != want.Status || got.Steps != want.Steps || got.PatternCount != want.PatternCount ||
			!equalGrids(got.Grid, want.Grid) {
			t.Errorf("case %d (seed %d, %+v): got %s after %d steps, want %s after %d steps",
				i, want.Seed, want.Config, got.Status, got.Steps, want.Status, want.Steps)
		}
	}
	// The golden set must keep exercising every outcome.
	for _, s := range []Status{Success, Contradiction, StepLimit} {
		if statuses[s] == 0 {
			t.Errorf("golden data has no %s case", s)
		}
	}
	t.Logf("%d generations match Python: %v", len(g.Generations), statuses)
}

func TestSymmetryVariantsFollowNumPy(t *testing.T) {
	p := []int{1, 2, 3, 4}
	if got := rotate(p, 2); !slices.Equal(got, []int{2, 4, 1, 3}) {
		t.Errorf("rot90 = %v", got)
	}
	if got := reflect(p, 2); !slices.Equal(got, []int{2, 1, 4, 3}) {
		t.Errorf("fliplr = %v", got)
	}
	cfg := DefaultConfig()
	cfg.InputPeriodic, cfg.Symmetry = false, 8
	c, err := BuildCatalog([][]int{{1, 2}, {3, 4}}, cfg)
	if err != nil {
		t.Fatal(err)
	}
	want := [][]int{{1, 2, 3, 4}, {2, 1, 4, 3}, {2, 4, 1, 3}, {4, 2, 3, 1},
		{4, 3, 2, 1}, {3, 4, 1, 2}, {3, 1, 4, 2}, {1, 3, 2, 4}}
	if !equalGrids(c.Patterns, want) {
		t.Errorf("variants = %v, want %v", c.Patterns, want)
	}
}

func TestOutputsOnlyUseCatalogPatterns(t *testing.T) {
	rng := numpy.NewGenerator(99)
	cfg := DefaultConfig()
	for i := range 200 {
		sample := make([][]int, 4)
		for y := range sample {
			sample[y] = make([]int, 4)
			for x := range sample[y] {
				sample[y][x] = int(rng.Float64() * 3)
			}
		}
		cfg.InputPeriodic = i%2 == 0
		res, err := Generate(sample, 8, 8, uint64(i), cfg)
		if err != nil {
			t.Fatal(err)
		}
		if res.Status != Success {
			continue
		}
		c, _ := BuildCatalog(sample, cfg)
		for y := range 7 {
			for x := range 7 {
				window := []int{res.Grid[y][x], res.Grid[y][x+1], res.Grid[y+1][x], res.Grid[y+1][x+1]}
				if !slices.ContainsFunc(c.Patterns, func(p []int) bool { return slices.Equal(p, window) }) {
					t.Fatalf("sample %v seed %d: window %v at (%d, %d) is not a pattern", sample, i, window, y, x)
				}
			}
		}
	}
}

func TestRepeatableAndStepLimit(t *testing.T) {
	sample := [][]int{{0, 0, 0, 0}, {0, 1, 1, 0}, {0, 1, 0, 0}, {0, 1, 1, 1}}
	a, _ := Generate(sample, 8, 8, 42, DefaultConfig())
	b, _ := Generate(sample, 8, 8, 42, DefaultConfig())
	if a.Status != Success || !equalGrids(a.Grid, b.Grid) || a.Steps != b.Steps {
		t.Fatalf("same seed gave %s/%v and %s/%v", a.Status, a.Grid, b.Status, b.Grid)
	}
	cfg := DefaultConfig()
	cfg.MaxSteps = 0
	limited, _ := Generate(sample, 8, 8, 42, cfg)
	if limited.Status != StepLimit || limited.Grid != nil || limited.Steps != 0 {
		t.Errorf("max_steps 0: %s, %d steps", limited.Status, limited.Steps)
	}
}

func TestInvalidInputs(t *testing.T) {
	sample := [][]int{{0, 1}, {1, 0}}
	bad := []struct {
		name          string
		sample        [][]int
		height, width int
		cfg           func(*Config)
	}{
		{"empty sample", [][]int{}, 4, 4, nil},
		{"ragged sample", [][]int{{0, 1}, {1}}, 4, 4, nil},
		{"sample smaller than pattern", sample, 4, 4, func(c *Config) { c.PatternSize = 3 }},
		{"output smaller than pattern", sample, 1, 4, nil},
		{"zero pattern size", sample, 4, 4, func(c *Config) { c.PatternSize = 0 }},
		{"symmetry 9", sample, 4, 4, func(c *Config) { c.Symmetry = 9 }},
		{"zero config", sample, 4, 4, func(c *Config) { *c = Config{} }},
	}
	for _, b := range bad {
		cfg := DefaultConfig()
		if b.cfg != nil {
			b.cfg(&cfg)
		}
		if _, err := Generate(b.sample, b.height, b.width, 0, cfg); err == nil {
			t.Errorf("%s: no error", b.name)
		}
	}
}

func TestConfigJSONMatchesPython(t *testing.T) {
	data, _ := json.Marshal(DefaultConfig())
	want := `{"pattern_size":2,"input_periodic":true,"output_periodic":false,"symmetry":1,"max_steps":null}`
	if string(data) != want {
		t.Errorf("got %s", data)
	}
	var cfg Config
	if err := json.Unmarshal([]byte(`{"pattern_size":3,"input_periodic":false,"output_periodic":true,"symmetry":8,"max_steps":0}`), &cfg); err != nil {
		t.Fatal(err)
	}
	if cfg != (Config{3, false, true, 8, 0}) {
		t.Errorf("got %+v", cfg)
	}
}

func benchmarkGenerate(b *testing.B, sample [][]int, size int) {
	for i := 0; b.Loop(); i++ {
		if _, err := Generate(sample, size, size, uint64(i), DefaultConfig()); err != nil {
			b.Fatal(err)
		}
	}
}

func BenchmarkMaze8x8(b *testing.B) {
	benchmarkGenerate(b, [][]int{{0, 0, 0, 0}, {0, 1, 1, 0}, {0, 1, 0, 0}, {0, 1, 1, 1}}, 8)
}

func BenchmarkZelda16x16(b *testing.B) {
	benchmarkGenerate(b, [][]int{{0, 0, 0, 0}, {0, 1, 2, 0}, {0, 3, 1, 4}, {0, 1, 5, 1}}, 16)
}
