package ea

import (
	"encoding/json"
	"fmt"
	"os"
	"reflect"
	"slices"
	"testing"

	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

// Dynamic JSON decoding rounds numbers to float64. Check both seed fields separately as uint64.
type exactSeeds struct {
	Seed uint64
	Best struct {
		Evaluation struct {
			WFC struct{ Seed uint64 }
		}
	}
}

func compareSeeds(actual, expected []byte) error {
	var a, e exactSeeds
	if err := json.Unmarshal(actual, &a); err != nil {
		return err
	}
	if err := json.Unmarshal(expected, &e); err != nil {
		return err
	}
	if a != e {
		return fmt.Errorf("seed mismatch: got %+v, want %+v", a, e)
	}
	return nil
}

func withoutTimings(v any) any {
	switch x := v.(type) {
	case map[string]any:
		delete(x, "elapsed_seconds")
		for k, child := range x {
			x[k] = withoutTimings(child)
		}
	case []any:
		for i, child := range x {
			x[i] = withoutTimings(child)
		}
	}
	return v
}

func TestZeldaRunMatchesPython(t *testing.T) {
	data, err := os.ReadFile("testdata/zelda_golden.json")
	if err != nil {
		t.Fatal(err)
	}
	var fixtures struct {
		Runs []struct {
			Tiles      []int
			EnemyRange [2]int `json:"enemy_range"`
			PathTarget int    `json:"path_target"`
			Result     json.RawMessage
			BestGrid   [][]int `json:"best_grid"`
		}
	}
	if err := json.Unmarshal(data, &fixtures); err != nil {
		t.Fatal(err)
	}
	for _, fixture := range fixtures.Runs {
		var config struct {
			Method string
			Seed   uint64
			Config Config
		}
		if err := json.Unmarshal(fixture.Result, &config); err != nil {
			t.Fatal(err)
		}
		domain, err := ZeldaDomain(fixture.Tiles, fixture.EnemyRange, fixture.PathTarget)
		if err != nil {
			t.Fatal(err)
		}
		t.Run(domain.Name+"/"+config.Method, func(t *testing.T) {
			got, err := Run(config.Method, domain, config.Seed, config.Config)
			if err != nil {
				t.Fatal(err)
			}
			encoded, err := json.Marshal(got)
			if err != nil {
				t.Fatal(err)
			}
			if err := compareSeeds(encoded, fixture.Result); err != nil {
				t.Fatal(err)
			}
			var actual, expected any
			if err := json.Unmarshal(encoded, &actual); err != nil {
				t.Fatal(err)
			}
			if err := json.Unmarshal(fixture.Result, &expected); err != nil {
				t.Fatal(err)
			}
			if !reflect.DeepEqual(withoutTimings(actual), expected) {
				t.Fatalf("run differs from Python:\n got %s\nwant %s", encoded, fixture.Result)
			}
			if !slices.EqualFunc(got.Best.Evaluation.Grid, fixture.BestGrid, slices.Equal[[]int]) {
				t.Fatal("best output map differs from Python")
			}
		})
	}
}

func TestExactSeedComparison(t *testing.T) {
	for _, seed := range []uint64{1<<53 - 1, 1 << 53, 1<<53 + 1, 1<<60 + 1, 4642713124248000438, ^uint64(0) - 1} {
		encode := func(search, wfc uint64) []byte {
			return []byte(fmt.Sprintf(`{"seed":%d,"best":{"evaluation":{"wfc":{"seed":%d}}}}`, search, wfc))
		}
		original := encode(seed, seed)
		if err := compareSeeds(original, original); err != nil {
			t.Fatal(err)
		}
		if err := compareSeeds(encode(seed+1, seed), original); err == nil {
			t.Fatalf("missed adjacent search seed %d", seed)
		}
		if err := compareSeeds(encode(seed, seed+1), original); err == nil {
			t.Fatalf("missed adjacent WFC seed %d", seed)
		}
	}
}

func TestZeldaDomainValidationAndOwnership(t *testing.T) {
	for _, bad := range []struct {
		tiles  []int
		range_ [2]int
		target int
	}{
		{evaluation.ZeldaTiles, [2]int{30, 25}, 128},
		{evaluation.ZeldaTiles, [2]int{1, 256}, 128},
		{evaluation.ZeldaTiles, [2]int{1, 25}, 0},
	} {
		if _, err := ZeldaDomain(bad.tiles, bad.range_, bad.target); err == nil {
			t.Errorf("accepted invalid Zelda parameters: %v", bad)
		}
	}
	tiles := slices.Clone(evaluation.BenchmarkZeldaTiles)
	domain, err := ZeldaDomain(tiles, [2]int{15, 25}, 32)
	if err != nil {
		t.Fatal(err)
	}
	tiles[0] = 99
	if domain.Name != "zelda-6tiles-enemies15to25-path32" || domain.Tiles[0] != 0 {
		t.Fatal("domain did not copy the caller's tiles or name does not match Python")
	}
	domain.Tiles[0] = 98 // The evaluator also owns its own copy.
	e, err := domain.Evaluate(Genotype{}, 0, wfc.DefaultConfig())
	if err != nil || !slices.Equal(e.Detail.(evaluation.ZeldaMetadata).Tiles, evaluation.BenchmarkZeldaTiles) {
		t.Fatalf("caller mutated evaluator's tiles: %v", err)
	}
}
