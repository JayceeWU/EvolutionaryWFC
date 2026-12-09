package ea

import (
	"encoding/json"
	"reflect"
	"strings"
	"testing"

	"github.com/JayceeWU/EWFC/Go/wfc"
)

type evaluatedInput struct {
	genotype Genotype
	seed     uint64
}

func recordInputs(t *testing.T, method string, cfg Config) ([]evaluatedInput, Result) {
	t.Helper()
	var inputs []evaluatedInput
	domain := Domain{"fixture", []int{0, 1}, func(g Genotype, seed uint64, c wfc.Config) (Evaluation, error) {
		inputs = append(inputs, evaluatedInput{g, seed})
		score := 0.0
		for _, tile := range g {
			score += float64(tile) / 16
		}
		return Evaluation{Status: wfc.Success, Fitness: score}, nil
	}}
	result, err := Run(method, domain, 7, cfg)
	if err != nil {
		t.Fatal(err)
	}
	return inputs, result
}

func TestLocksPreservePopulationDraws(t *testing.T) {
	c := DefaultConfig()
	c.Generations = 4
	baseline, _ := recordInputs(t, "random", c)
	c.LockedTiles = []LockedTile{{Row: 0, Col: 1, Tile: 1}, {Row: 3, Col: 3, Tile: 0}}
	for _, method := range []string{"random", "ea"} {
		seen, result := recordInputs(t, method, c)
		if len(seen) != len(baseline) || len(seen) != result.Evaluations {
			t.Fatal("locks changed the evaluation budget")
		}
		for i, call := range seen {
			if call.genotype[1] != 1 || call.genotype[15] != 0 {
				t.Fatalf("%s call %d lost a lock: %v", method, i, call.genotype)
			}
			if method == "random" || i < c.Population {
				want := baseline[i]
				want.genotype[1], want.genotype[15] = 1, 0
				if call != want {
					t.Fatalf("%s call %d changed a draw or unlocked cell", method, i)
				}
			}
		}
	}
}

func TestLocksLimitMutationToFreeCells(t *testing.T) {
	c := DefaultConfig()
	c.Generations = 3
	for count := 15; count <= 16; count++ {
		c.LockedTiles = nil
		for i := range count {
			c.LockedTiles = append(c.LockedTiles, LockedTile{i / 4, i % 4, 1})
		}
		calls, result := recordInputs(t, "ea", c)
		for _, call := range calls {
			for _, tile := range call.genotype[:count] {
				if tile != 1 {
					t.Fatal("mutation changed a locked cell")
				}
			}
		}
		for _, row := range result.History {
			if *row.Mutations != 16-count {
				t.Fatalf("%d locks permit %d mutations, got %d", count, 16-count, *row.Mutations)
			}
		}
	}
}

func TestEmptyAndNilLocksAreEquivalent(t *testing.T) {
	c := DefaultConfig()
	c.Generations = 3
	first, a := recordInputs(t, "ea", c)
	c.LockedTiles = []LockedTile{}
	second, b := recordInputs(t, "ea", c)
	if !reflect.DeepEqual(first, second) || !reflect.DeepEqual(a.History, b.History) {
		t.Fatal("passing no locks must preserve the stream and history")
	}
	encoded, _ := json.Marshal(b.Config)
	if strings.Contains(string(encoded), "locked_tiles") {
		t.Fatal("historical JSON should not gain an empty locked_tiles key")
	}
}

func TestRejectsInvalidLocks(t *testing.T) {
	c := DefaultConfig()
	c.Generations = 1
	domain, _ := MazeDomain(32)
	for _, locks := range [][]LockedTile{{{-1, 0, 1}}, {{0, 4, 1}}, {{0, 0, 2}}, {{0, 0, 0}, {0, 0, 1}}} {
		c.LockedTiles = locks
		if _, err := Run("ea", domain, 0, c); err == nil {
			t.Fatalf("accepted invalid locks: %v", locks)
		}
	}
}

func TestJSONLockRequiresEachField(t *testing.T) {
	for _, input := range []string{`null`, `{}`, `{"row":0,"col":0}`, `{"row":0,"col":0,"tile":null}`} {
		var lock LockedTile
		if err := json.Unmarshal([]byte(input), &lock); err == nil {
			t.Errorf("incomplete lock accepted: %s", input)
		}
	}
	var lock LockedTile
	if err := json.Unmarshal([]byte(`{"row":0,"col":0,"tile":0}`), &lock); err != nil || lock != (LockedTile{}) {
		t.Fatalf("zero-valued lock rejected: %v", err)
	}
}
