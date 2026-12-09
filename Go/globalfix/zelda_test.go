package globalfix

import (
	"encoding/json"
	"os"
	"reflect"
	"slices"
	"testing"
)

type goldenCase struct {
	Level  [][]int
	Result json.RawMessage
	Out    [][]int
}

func loadGolden(t *testing.T) (int, []goldenCase, []goldenCase) {
	t.Helper()
	data, err := os.ReadFile("testdata/golden.json")
	if err != nil {
		t.Fatal(err)
	}
	var g struct {
		Cap    int
		Place  []goldenCase
		Repair []goldenCase
	}
	if err := json.Unmarshal(data, &g); err != nil {
		t.Fatal(err)
	}
	return g.Cap, g.Place, g.Repair
}

func sameJSON(t *testing.T, got any, want json.RawMessage) bool {
	t.Helper()
	encoded, err := json.Marshal(got)
	if err != nil {
		t.Fatal(err)
	}
	var a, b any
	if json.Unmarshal(encoded, &a) != nil || json.Unmarshal(want, &b) != nil {
		t.Fatal("bad JSON")
	}
	return reflect.DeepEqual(a, b)
}

func TestPlaceMatchesPython(t *testing.T) {
	_, places, _ := loadGolden(t)
	for i, c := range places {
		r := Place(c.Level)
		if !sameJSON(t, r.Metadata(), c.Result) || !slices.EqualFunc(r.Level, c.Out, slices.Equal[[]int]) {
			got, _ := json.Marshal(r.Metadata())
			t.Fatalf("placement %d: got %s, want %s", i, got, c.Result)
		}
		if r.Status == "ok" && !Solvable(r.Level) {
			t.Fatalf("placement %d is not solvable", i)
		}
	}
}

func TestPlaceKeepsRowMajorTies(t *testing.T) {
	level := [][]int{{Wall, Empty, Wall}, {Empty, Empty, Empty}, {Wall, Empty, Wall}}
	r := Place(level)
	if r.Status != "ok" || !slices.Equal(r.Positions, []int{3, 5, 1}) || !Solvable(r.Level) {
		t.Fatalf("placement on a cross: %+v", r)
	}
}

func TestRepairMatchesPython(t *testing.T) {
	limit, _, repairs := loadGolden(t)
	known := 0
	for i, c := range repairs {
		r := Repair(c.Level, limit)
		if !sameJSON(t, r.Metadata(), c.Result) || !slices.EqualFunc(r.Level, c.Out, slices.Equal[[]int]) {
			got, _ := json.Marshal(r.Metadata())
			t.Fatalf("repair %d: got %s, want %s", i, got, c.Result)
		}
		if r.Cost != nil {
			known++
			if !Solvable(r.Level) {
				t.Fatalf("repair %d is not solvable", i)
			}
		}
	}
	if known < 50 {
		t.Fatalf("only %d fixtures exercise a full repair", known)
	}
}
