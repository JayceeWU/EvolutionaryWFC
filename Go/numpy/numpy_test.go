package numpy

import (
	"encoding/json"
	"fmt"
	"math"
	"os"
	"slices"
	"testing"
)

type golden struct {
	Seeds []struct {
		Seed   uint64
		State  []uint64
		Random []float64
	}
	Sequences []struct {
		Seed uint64
		Ops  []struct {
			Op    string
			Args  []uint64
			Float float64
			Ints  []uint64
		}
	}
	Stats []struct {
		Values         []float64
		Sum, Mean, Std float64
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

func TestSeedingMatchesNumPy(t *testing.T) {
	for _, c := range loadGolden(t).Seeds {
		if got := SeedState(c.Seed, 4); !slices.Equal(got, c.State) {
			t.Errorf("seed %d: SeedSequence state %v, want %v", c.Seed, got, c.State)
		}
		g := NewGenerator(c.Seed)
		for i, want := range c.Random {
			if got := g.Float64(); got != want {
				t.Errorf("seed %d draw %d: %v, want %v", c.Seed, i, got, want)
			}
		}
	}
}

// Replays interleaved random/integers/choice calls, so the buffered 32-bit half must carry over
// between methods exactly as in NumPy.
func TestInterleavedCallsMatchNumPy(t *testing.T) {
	ops := 0
	for _, seq := range loadGolden(t).Sequences {
		g := NewGenerator(seq.Seed)
		for i, op := range seq.Ops {
			var got []uint64
			switch op.Op {
			case "random":
				if v := g.Float64(); v != op.Float {
					t.Fatalf("seed %d op %d random: %v, want %v", seq.Seed, i, v, op.Float)
				}
				continue
			case "integers":
				for range op.Args[1] {
					got = append(got, g.Integers(op.Args[0]))
				}
			case "choice":
				for _, v := range g.Choice(int(op.Args[0]), int(op.Args[1])) {
					got = append(got, uint64(v))
				}
			case "tiles":
				for range max(op.Args[1]*4, 1) {
					got = append(got, g.Integers(op.Args[0]))
				}
			default:
				t.Fatalf("unknown op %q", op.Op)
			}
			if !slices.Equal(got, op.Ints) {
				t.Fatalf("seed %d op %d %s%v: %v, want %v", seq.Seed, i, op.Op, op.Args, got, op.Ints)
			}
			ops++
		}
	}
	t.Logf("%d integer and choice calls match NumPy", ops)
}

func TestStatsMatchNumPy(t *testing.T) {
	for _, s := range loadGolden(t).Stats {
		name := fmt.Sprintf("n=%d", len(s.Values))
		if got := PairwiseSum(s.Values); got != s.Sum {
			t.Errorf("%s sum %v, want %v", name, got, s.Sum)
		}
		if got := Mean(s.Values); got != s.Mean {
			t.Errorf("%s mean %v, want %v", name, got, s.Mean)
		}
		if got := Std(s.Values); got != s.Std {
			t.Errorf("%s std %v, want %v", name, got, s.Std)
		}
	}
}

func TestChoiceIsASample(t *testing.T) {
	g := NewGenerator(5)
	for range 200 {
		got := g.Choice(16, 5)
		seen := map[int]bool{}
		for _, v := range got {
			if v < 0 || v >= 16 || seen[v] {
				t.Fatalf("not a sample without replacement: %v", got)
			}
			seen[v] = true
		}
	}
	if math.IsNaN(Std([]float64{1, 1, 1})) || Std([]float64{1, 1, 1}) != 0 {
		t.Error("std of constants must be 0")
	}
}
