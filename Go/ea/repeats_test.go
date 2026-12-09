package ea

import (
	"bytes"
	"encoding/json"
	"os"
	"reflect"
	"slices"
	"testing"

	"github.com/JayceeWU/EWFC/Go/evaluation"
)

// rawSeeds decodes every repeat's WFC seed as uint64; generic JSON decoding would round them to float64.
func rawSeeds(t *testing.T, data []byte) []uint64 {
	t.Helper()
	var r struct {
		Best struct {
			Evaluation struct {
				Evaluations []struct{ WFC struct{ Seed uint64 } }
			}
		}
	}
	if err := json.Unmarshal(data, &r); err != nil {
		t.Fatal(err)
	}
	seeds := []uint64{}
	for _, e := range r.Best.Evaluation.Evaluations {
		seeds = append(seeds, e.WFC.Seed)
	}
	return seeds
}

func TestRepeatsMatchPython(t *testing.T) {
	data, err := os.ReadFile("testdata/repeats_golden.json")
	if err != nil {
		t.Fatal(err)
	}
	var fixtures struct {
		Runs []struct {
			Kind     string
			Result   json.RawMessage
			BestGrid [][]int `json:"best_grid"`
		}
	}
	if err := json.Unmarshal(data, &fixtures); err != nil {
		t.Fatal(err)
	}
	for _, fixture := range fixtures.Runs {
		var head struct {
			Method string
			Seed   uint64
			Config Config
		}
		if err := json.Unmarshal(fixture.Result, &head); err != nil {
			t.Fatal(err)
		}
		if head.Config.Repeats < 2 {
			t.Fatalf("fixture %s seed %d does not exercise repeats", fixture.Kind, head.Seed)
		}
		t.Run(fixture.Kind+"/"+head.Method, func(t *testing.T) {
			var encoded []byte
			var grid [][]int
			switch fixture.Kind {
			case "maze", "zelda":
				domain, err := MazeDomain(evaluation.PathTarget)
				if fixture.Kind == "zelda" {
					domain, err = ZeldaDomain(evaluation.ZeldaTiles, [2]int{1, 25}, evaluation.ZeldaPathTarget)
				}
				if err != nil {
					t.Fatal(err)
				}
				got, err := Run(head.Method, domain, head.Seed, head.Config)
				if err != nil {
					t.Fatal(err)
				}
				if encoded, err = json.Marshal(got); err != nil {
					t.Fatal(err)
				}
				grid = got.Best.Evaluation.Grid
			case "direct-maze":
				domain, err := DirectMazeDomain(evaluation.PathTarget)
				if err != nil {
					t.Fatal(err)
				}
				got, err := RunDirect(head.Method, domain, head.Seed, head.Config)
				if err != nil {
					t.Fatal(err)
				}
				if encoded, err = json.Marshal(got); err != nil {
					t.Fatal(err)
				}
				grid = got.Best.Evaluation.Grid
			default:
				t.Fatalf("unknown fixture kind %q", fixture.Kind)
			}
			if err := compareSeeds(encoded, fixture.Result); err != nil {
				t.Fatal(err)
			}
			if got, want := rawSeeds(t, encoded), rawSeeds(t, fixture.Result); !slices.Equal(got, want) {
				t.Fatalf("repeat WFC seeds %v, want %v", got, want)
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
			if !slices.EqualFunc(grid, fixture.BestGrid, slices.Equal[[]int]) {
				t.Fatal("best output map (first repeat) differs from Python")
			}
		})
	}
}

func TestRepeatsConfigEncodingAndBudget(t *testing.T) {
	domain, err := MazeDomain(evaluation.PathTarget)
	if err != nil {
		t.Fatal(err)
	}
	c := DefaultConfig()
	c.Population, c.Generations = 4, 3
	single, err := Run("ea", domain, 7, c)
	if err != nil {
		t.Fatal(err)
	}
	c.Repeats = 0 // decoded single-evaluation Python records leave the field unset
	unset, err := Run("ea", domain, 7, c)
	if err != nil {
		t.Fatal(err)
	}
	a, _ := json.Marshal(single)
	b, _ := json.Marshal(unset)
	if !bytes.Equal(withoutElapsed(t, a), withoutElapsed(t, b)) || bytes.Contains(a, []byte(`"repeats"`)) {
		t.Fatal("repeats 0 and 1 must be the original protocol and omit the field")
	}
	if single.Evaluations != 12 {
		t.Fatalf("evaluations %d, want 12", single.Evaluations)
	}
	c.Repeats = 3
	repeated, err := Run("ea", domain, 7, c)
	if err != nil {
		t.Fatal(err)
	}
	encoded, _ := json.Marshal(repeated.Config)
	if !bytes.HasSuffix(encoded, []byte(`,"repeats":3}`)) || repeated.Evaluations != 36 {
		t.Fatalf("config %s, evaluations %d: want repeats after wfc and 36 evaluations", encoded, repeated.Evaluations)
	}
}

func withoutElapsed(t *testing.T, data []byte) []byte {
	t.Helper()
	var v any
	if err := json.Unmarshal(data, &v); err != nil {
		t.Fatal(err)
	}
	out, err := json.Marshal(withoutTimings(v))
	if err != nil {
		t.Fatal(err)
	}
	return out
}
