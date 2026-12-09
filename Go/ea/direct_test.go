package ea

import (
	"encoding/json"
	"os"
	"reflect"
	"slices"
	"testing"

	"github.com/JayceeWU/EWFC/Go/evaluation"
)

func TestDirectMatchesPython(t *testing.T) {
	data, err := os.ReadFile("testdata/direct_golden.json")
	if err != nil {
		t.Fatal(err)
	}
	var fixtures struct {
		Runs []struct {
			Domain     string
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
	for _, f := range fixtures.Runs {
		var config struct {
			Method string
			Seed   uint64
			Config Config
		}
		if err := json.Unmarshal(f.Result, &config); err != nil {
			t.Fatal(err)
		}
		var d DirectDomain
		if f.Domain == "maze" {
			d, err = DirectMazeDomain(f.PathTarget)
		} else {
			d, err = DirectZeldaDomain(f.Tiles, f.EnemyRange, f.PathTarget)
		}
		if err != nil {
			t.Fatal(err)
		}
		t.Run(d.Name+"/"+config.Method, func(t *testing.T) {
			r, err := RunDirect(config.Method, d, config.Seed, config.Config)
			if err != nil {
				t.Fatal(err)
			}
			encoded, err := json.Marshal(r)
			if err != nil {
				t.Fatal(err)
			}
			if err := compareSeeds(encoded, f.Result); err != nil {
				t.Fatal(err)
			}
			var actual, expected any
			if err := json.Unmarshal(encoded, &actual); err != nil {
				t.Fatal(err)
			}
			if err := json.Unmarshal(f.Result, &expected); err != nil {
				t.Fatal(err)
			}
			if !reflect.DeepEqual(withoutTimings(actual), expected) {
				t.Fatalf("direct run differs:\n%s\n%s", encoded, f.Result)
			}
			if !slices.EqualFunc(r.Best.Evaluation.Grid, f.BestGrid, slices.Equal[[]int]) {
				t.Fatal("best map differs")
			}
		})
	}
}

func TestDirectOwnershipAndBudget(t *testing.T) {
	d, _ := DirectMazeDomain(32)
	original := d.Evaluate
	var first [][]int
	var frozen [][]int
	calls := 0
	d.Evaluate = func(grid [][]int) Evaluation {
		calls++
		if first == nil {
			first = grid
			frozen = cloneGrid(grid)
		}
		return original(grid)
	}
	c := DefaultConfig()
	c.Population, c.Generations = 4, 5
	r, err := RunDirect("ea", d, 0, c)
	if err != nil {
		t.Fatal(err)
	}
	if calls != 20 || r.Evaluations != 20 || !reflect.DeepEqual(first, frozen) {
		t.Fatal("budget or parent ownership changed")
	}
	if !reflect.DeepEqual(r.Best.Genotype, r.Best.Evaluation.Grid) {
		t.Fatal("best genotype and map differ")
	}
	r.Best.Genotype[0][0] = 99
	if r.Best.Evaluation.Grid[0][0] == 99 {
		t.Fatal("best map aliases genotype")
	}
	if _, err := DirectMazeDomain(0); err == nil {
		t.Fatal("invalid target accepted")
	}
	if _, err := DirectZeldaDomain(evaluation.ZeldaTiles, [2]int{30, 25}, 128); err == nil {
		t.Fatal("invalid enemy range accepted")
	}
}
