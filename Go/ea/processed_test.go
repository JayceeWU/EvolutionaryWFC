package ea

import (
	"encoding/json"
	"os"
	"reflect"
	"slices"
	"testing"

	"github.com/JayceeWU/EWFC/Go/evaluation"
)

func TestProcessedDomainsMatchPython(t *testing.T) {
	data, err := os.ReadFile("testdata/processed_golden.json")
	if err != nil {
		t.Fatal(err)
	}
	var fixtures struct {
		Runs []struct {
			Kind string
			Args struct {
				EnemyRange *[2]int  `json:"enemy_range"`
				PathTarget *int     `json:"path_target"`
				Cap        *int     `json:"cap"`
				Penalty    *float64 `json:"penalty"`
			}
			Result   json.RawMessage
			BestGrid [][]int `json:"best_grid"`
		}
	}
	if err := json.Unmarshal(data, &fixtures); err != nil {
		t.Fatal(err)
	}
	for _, f := range fixtures.Runs {
		var head struct {
			Method string
			Seed   uint64
			Config Config
		}
		if err := json.Unmarshal(f.Result, &head); err != nil {
			t.Fatal(err)
		}
		enemies, target, limit, penalty := [2]int{1, 25}, evaluation.ZeldaPathTarget, 32, 0.01
		if f.Args.EnemyRange != nil {
			enemies = *f.Args.EnemyRange
		}
		if f.Args.PathTarget != nil {
			target = *f.Args.PathTarget
		}
		if f.Args.Cap != nil {
			limit = *f.Args.Cap
		}
		if f.Args.Penalty != nil {
			penalty = *f.Args.Penalty
		}
		domain, err := ZeldaPlacementDomain(enemies, target)
		if f.Kind == "repair" {
			domain, err = ZeldaRepairDomain(enemies, target, limit, penalty)
		}
		if err != nil {
			t.Fatal(err)
		}
		t.Run(domain.Name+"/"+head.Method, func(t *testing.T) {
			got, err := Run(head.Method, domain, head.Seed, head.Config)
			if err != nil {
				t.Fatal(err)
			}
			encoded, _ := json.Marshal(got)
			if err := compareSeeds(encoded, f.Result); err != nil {
				t.Fatal(err)
			}
			if a, b := rawSeeds(t, encoded), rawSeeds(t, f.Result); !slices.Equal(a, b) {
				t.Fatalf("repeat seeds %v, want %v", a, b)
			}
			var actual, expected any
			if json.Unmarshal(encoded, &actual) != nil || json.Unmarshal(f.Result, &expected) != nil {
				t.Fatal("bad JSON")
			}
			if !reflect.DeepEqual(withoutTimings(actual), expected) {
				t.Fatalf("run differs from Python:\n got %s\nwant %s", encoded, f.Result)
			}
			if !slices.EqualFunc(got.Best.Evaluation.Grid, f.BestGrid, slices.Equal[[]int]) {
				t.Fatal("best scored level differs from Python")
			}
		})
	}
}

func TestProcessedDomainValidation(t *testing.T) {
	if _, err := ZeldaRepairDomain([2]int{1, 25}, 128, -1, 0.01); err == nil {
		t.Error("negative cap accepted")
	}
	if _, err := ZeldaRepairDomain([2]int{1, 25}, 128, 8, 1); err == nil {
		t.Error("penalty 1 accepted")
	}
	if _, err := ZeldaPlacementDomain([2]int{1, 25}, 0); err == nil {
		t.Error("path target 0 accepted")
	}
}
