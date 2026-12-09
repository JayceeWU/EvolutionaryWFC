package ea

import (
	"encoding/json"
	"os"
	"reflect"
	"testing"

	"github.com/JayceeWU/EWFC/Go/evaluation"
)

func TestBaselinesMatchPython(t *testing.T) {
	data, err := os.ReadFile("testdata/baselines_golden.json")
	if err != nil {
		t.Fatal(err)
	}
	var fixtures struct {
		Runs []struct {
			Kind   string
			Result json.RawMessage
		}
	}
	if err := json.Unmarshal(data, &fixtures); err != nil {
		t.Fatal(err)
	}
	for _, f := range fixtures.Runs {
		var head struct {
			Method string
			Seed   uint64
			Config BaselineConfig
		}
		if err := json.Unmarshal(f.Result, &head); err != nil {
			t.Fatal(err)
		}
		t.Run(f.Kind+"/"+head.Method, func(t *testing.T) {
			var got BaselineResult
			switch f.Kind {
			case "maze", "zelda":
				d, err := MazeDomain(evaluation.PathTarget)
				if f.Kind == "zelda" {
					d, err = ZeldaDomain(evaluation.ZeldaTiles, [2]int{1, 25}, evaluation.ZeldaPathTarget)
				}
				if err != nil {
					t.Fatal(err)
				}
				got, err = RunBaseline(head.Method, d, head.Seed, head.Config)
				if err != nil {
					t.Fatal(err)
				}
			default:
				d, err := DirectMazeDomain(evaluation.PathTarget)
				if f.Kind == "direct-zelda" {
					d, err = DirectZeldaDomain(evaluation.ZeldaTiles, [2]int{1, 25}, evaluation.ZeldaPathTarget)
				}
				if err != nil {
					t.Fatal(err)
				}
				got, err = RunBaselineDirect(head.Method, d, head.Seed, head.Config)
				if err != nil {
					t.Fatal(err)
				}
			}
			encoded, _ := json.Marshal(got)
			if err := compareSeeds(encoded, f.Result); err != nil {
				t.Fatal(err)
			}
			var actual, expected any
			if json.Unmarshal(encoded, &actual) != nil || json.Unmarshal(f.Result, &expected) != nil {
				t.Fatal("bad JSON")
			}
			if !reflect.DeepEqual(withoutTimings(actual), expected) {
				t.Fatalf("run differs from Python:\n got %s\nwant %s", encoded, f.Result)
			}
		})
	}
}

func TestBaselineValidation(t *testing.T) {
	c := DefaultBaselineConfig()
	if c.Validate("es") != nil || c.Validate("pso") == nil {
		t.Fatal("method validation")
	}
	c.Budget = 50
	if c.Validate("es") == nil {
		t.Fatal("budget below the initial population accepted")
	}
	c = DefaultBaselineConfig()
	c.Population, c.Tournament = 5, 7
	if c.Validate("ga") == nil {
		t.Fatal("tournament larger than the population accepted")
	}
	c.Population, c.Tournament, c.Elitism = 10, 7, 0.95
	if c.Validate("ga") == nil || c.Validate("es") != nil {
		t.Fatal("only GA must leave space for newly evaluated children")
	}
	domain, err := MazeDomain(32)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := RunBaseline("ga", domain, 0, c); err == nil {
		t.Fatal("GA runner accepted an elitism setting that never advances the budget")
	}
}
