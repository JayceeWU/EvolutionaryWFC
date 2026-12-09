package enumerate

import (
	"encoding/json"
	"fmt"
	"maps"
	"math/rand/v2"
	"os"
	"slices"
	"testing"

	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

type golden struct {
	Seeds      []uint64
	PathTarget int `json:"path_target"`
	Cases      []struct {
		ID            int
		Genotype      [][]int
		InputPeriodic bool `json:"input_periodic"`
		Scores        []float64
		Failed        []uint64
		Mean, Std     float64
		Total         float64
		SuccessRate   float64 `json:"success_rate"`
	}
	Sums []struct {
		Values []float64
		Fsum   float64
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

func TestEncoding(t *testing.T) {
	if got := Genotype(0x8000); got[0][0] != 1 || slices.Max(slices.Concat(got[1:]...)) != 0 {
		t.Errorf("bit 15 must be cell (0,0): %v", got)
	}
	if got := Genotype(1); got[3][3] != 1 || slices.Max(slices.Concat(got[:3]...)) != 0 {
		t.Errorf("bit 0 must be cell (3,3): %v", got)
	}
	maze := [][]int{{0, 0, 0, 0}, {0, 1, 1, 0}, {0, 1, 0, 0}, {0, 1, 1, 1}}
	if got := Genotype(0b0000011001000111); !slices.EqualFunc(got, maze, slices.Equal[[]int]) {
		t.Errorf("row-major binary string: got %v", got)
	}
}

func TestClasses(t *testing.T) {
	// The ID rotates one cell left in every row: (y, x) <- (y, x+1).
	if got := Shift(0x8000, 0, 1); got != 0x1000 {
		t.Errorf("Shift(0x8000, 0, 1) = %#x, want 0x1000", got)
	}
	classes, members := map[int]int{}, 0
	for id := range Count {
		c, size := Class(id)
		if Shift(id, 0, 0) != id || c > id {
			t.Fatalf("class of %d: %d", id, c)
		}
		if prev, ok := classes[c]; ok && prev != size {
			t.Fatalf("class %d has sizes %d and %d", c, prev, size)
		}
		if _, ok := classes[c]; !ok {
			members += size
		}
		classes[c] = size
	}
	// Burnside over Z4 x Z4: (2^16 + 3*2^8 + 12*2^4) / 16 = 4,156 classes.
	if len(classes) != 4156 || members != Count {
		t.Errorf("got %d classes covering %d genotypes, want 4156 covering %d", len(classes), members, Count)
	}
	if c, size := Class(0); c != 0 || size != 1 {
		t.Errorf("all walls: class %d size %d", c, size)
	}
	if c, size := Class(0x8000); c != 1 || size != 16 {
		t.Errorf("single cell: class %d size %d", c, size)
	}
}

// catalogKey describes a catalog without its pattern order.
func catalogKey(t *testing.T, id int, cfg wfc.Config) map[string]float64 {
	t.Helper()
	c, err := wfc.BuildCatalog(Genotype(id), cfg)
	if err != nil {
		t.Fatal(err)
	}
	key := map[string]float64{}
	for i, p := range c.Patterns {
		key[fmt.Sprint(p)] = c.Weights[i]
		for d := range 4 {
			var next []string
			for _, j := range c.Allowed[d][i] {
				next = append(next, fmt.Sprint(c.Patterns[j]))
			}
			slices.Sort(next)
			key[fmt.Sprint(p, d, next)] = 1
		}
	}
	return key
}

// With a periodic input, cyclic shifts change only the order in which patterns are numbered.
func TestShiftsShareCatalog(t *testing.T) {
	sym8 := wfc.DefaultConfig()
	sym8.Symmetry = 8
	for _, cfg := range []wfc.Config{wfc.DefaultConfig(), sym8} {
		for id := range Count {
			c, _ := Class(id)
			if id == c || id%7 != 0 { // every 7th genotype keeps the test fast
				continue
			}
			if !maps.Equal(catalogKey(t, id, cfg), catalogKey(t, c, cfg)) {
				t.Fatalf("genotype %d and its class %d have different catalogs (symmetry %d)", id, c, cfg.Symmetry)
			}
		}
	}
	// Without wrap-around the shifts are different inputs.
	cfg := wfc.DefaultConfig()
	cfg.InputPeriodic = false
	if maps.Equal(catalogKey(t, 0b0000_0110_0100_0111, cfg), catalogKey(t, Shift(0b0000_0110_0100_0111, 1, 0), cfg)) {
		t.Error("non-periodic shifts should differ")
	}
}

func TestExactSumMatchesFsum(t *testing.T) {
	for i, s := range loadGolden(t).Sums {
		if got := ExactSum(s.Values); got != s.Fsum {
			t.Errorf("sum %d: got %v, want %v", i, got, s.Fsum)
		}
		shuffled := slices.Clone(s.Values)
		rand.New(rand.NewPCG(uint64(i), 0)).Shuffle(len(shuffled), func(a, b int) {
			shuffled[a], shuffled[b] = shuffled[b], shuffled[a]
		})
		if got := ExactSum(shuffled); got != s.Fsum {
			t.Errorf("sum %d depends on order: got %v, want %v", i, got, s.Fsum)
		}
	}
	if ExactSum(nil) != 0 {
		t.Error("empty sum must be 0")
	}
}

func TestEvaluateMatchesPython(t *testing.T) {
	g := loadGolden(t)
	failures := 0
	for _, want := range g.Cases {
		if got := Genotype(want.ID); !slices.EqualFunc(got, want.Genotype, slices.Equal) {
			t.Fatalf("genotype %d: got %v, Python decodes %v", want.ID, got, want.Genotype)
		}
		cfg := wfc.DefaultConfig()
		cfg.InputPeriodic = want.InputPeriodic
		got, err := Evaluate(want.ID, g.Seeds, cfg, g.PathTarget, evaluation.MazeSize)
		if err != nil {
			t.Fatal(err)
		}
		if !slices.Equal(got.Scores, want.Scores) || !slices.Equal(got.Failed, want.Failed) ||
			got.Mean != want.Mean || got.Std != want.Std || got.Total != want.Total || got.SuccessRate != want.SuccessRate {
			t.Errorf("genotype %d (periodic %v):\n got %+v\nwant %+v", want.ID, want.InputPeriodic, got, want)
		}
		failures += len(want.Failed)
	}
	if failures == 0 {
		t.Error("golden data should include failed generations")
	}
}

func TestRunIsIndependentOfWorkers(t *testing.T) {
	ids := []int{0, 1607, 65535, 40000, 12345, 777, 31000, 2}
	seeds := []uint64{0, 1, 2, 3, 4}
	cfg := wfc.DefaultConfig()
	cfg.InputPeriodic = false // includes failed generations
	one, err := Run(ids, seeds, cfg, 32, 1)
	if err != nil {
		t.Fatal(err)
	}
	many, err := Run(ids, seeds, cfg, 32, 5)
	if err != nil {
		t.Fatal(err)
	}
	for i := range ids {
		a, b := one[i], many[i]
		if a.ID != ids[i] || b.ID != ids[i] || !slices.Equal(a.Scores, b.Scores) || !slices.Equal(a.Failed, b.Failed) ||
			a.Total != b.Total || a.Mean != b.Mean || a.Std != b.Std {
			t.Errorf("genotype %d differs between 1 and 5 workers", ids[i])
		}
	}
}

func TestRankTies(t *testing.T) {
	records := []Record{{ID: 5, Total: 2}, {ID: 1, Total: 3}, {ID: 9, Total: 3}, {ID: 2, Total: 1}, {ID: 4, Total: 2}}
	order, ranks := Rank(records)
	if !slices.Equal(order, []int{1, 2, 4, 0, 3}) || !slices.Equal(ranks, []int{3, 1, 1, 5, 3}) {
		t.Errorf("order %v ranks %v", order, ranks)
	}
	// Equal score sets tie exactly, whatever the seed order.
	a := []float64{0.1, 0.7, 0.3, 1e-9, 0.2}
	b := []float64{1e-9, 0.3, 0.2, 0.7, 0.1}
	if ExactSum(a) != ExactSum(b) {
		t.Error("totals of equal score sets must be equal")
	}
}
