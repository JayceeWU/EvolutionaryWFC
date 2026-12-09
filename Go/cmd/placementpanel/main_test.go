package main

import (
	"bytes"
	"encoding/json"
	"slices"
	"strings"
	"testing"

	"github.com/JayceeWU/EWFC/Go/ea"
	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/globalfix"
)

func TestWFCPlacementMatchesSearchEvaluation(t *testing.T) {
	domain, err := ea.ZeldaPlacementDomain(evaluation.EnemyRange, evaluation.ZeldaPathTarget)
	if err != nil {
		t.Fatal(err)
	}
	for _, genotype := range []ea.Genotype{
		{},
		{1, 5, 1, 1, 0, 1, 1, 0, 1, 6, 1, 7, 1, 1, 0, 1},
	} {
		for _, seed := range []uint64{2, 4, 29} {
			expected, err := domain.Evaluate(genotype, seed, panelWFC)
			if err != nil {
				t.Fatal(err)
			}
			got, err := generate(task{Genotype: genotype.Grid()}, seed)
			if err != nil {
				t.Fatal(err)
			}
			raw, _, process, _ := ea.ZeldaProcessing(expected)
			if process == "" {
				process = "failed"
			}
			if got.Status != expected.Status || got.Score != expected.Fitness || got.Process != process ||
				!slices.EqualFunc(got.Raw, raw, slices.Equal[[]int]) ||
				!slices.EqualFunc(got.Placed, expected.Grid, slices.Equal[[]int]) {
				t.Fatalf("seed %d, genotype %v: replay differs from the search domain", seed, genotype)
			}
			if got.Placed != nil {
				checkPlacement(t, got)
			}
		}
	}
}

func TestDirectTerrainConnectedAndSeeded(t *testing.T) {
	previous := directTerrain(2)
	for _, seed := range []uint64{4, 29} {
		got, err := generate(task{Direct: true}, seed)
		if err != nil {
			t.Fatal(err)
		}
		if !slices.EqualFunc(got.Raw, directTerrain(seed), slices.Equal[[]int]) ||
			slices.EqualFunc(got.Raw, previous, slices.Equal[[]int]) {
			t.Fatalf("seed %d: direct terrain does not depend deterministically on the seed", seed)
		}
		previous = got.Raw
		if regions := evaluation.NumberRegions(got.Raw, func(tile int) bool { return tile != globalfix.Wall }); regions != 1 {
			t.Fatalf("seed %d: direct terrain has %d regions, want 1", seed, regions)
		}
		checkPlacement(t, got)
	}
}

func TestUniformTaskFreezesNumPyInput(t *testing.T) {
	want := [][]int{{6, 7, 0, 0}, {5, 5, 6, 1}, {0, 1, 5, 1}, {7, 5, 6, 6}}
	var output bytes.Buffer
	input := strings.NewReader(`[{"uniform_seed":17,"seeds":[2,4]}]`)
	if err := run(input, &output); err != nil {
		t.Fatal(err)
	}
	var got [][]result
	if err := json.Unmarshal(output.Bytes(), &got); err != nil {
		t.Fatal(err)
	}
	if len(got) != 1 || len(got[0]) != 2 {
		t.Fatalf("bad uniform task response: %v", got)
	}
	first, second := got[0][0], got[0][1]
	if !slices.EqualFunc(first.Genotype, want, slices.Equal[[]int]) || second.Genotype != nil || first.SetupNS <= 0 || second.SetupNS != 0 {
		t.Fatal("expected one frozen NumPy genotype and one setup measurement")
	}
	for _, actual := range got[0] {
		expected, err := generate(task{Genotype: want}, actual.Seed)
		if err != nil {
			t.Fatal(err)
		}
		if actual.Score != expected.Score || !slices.EqualFunc(actual.Raw, expected.Raw, slices.Equal[[]int]) {
			t.Fatalf("seed %d: uniform task did not use the frozen genotype", actual.Seed)
		}
	}
}

func checkPlacement(t *testing.T, got result) {
	t.Helper()
	check := globalfix.Solvable(got.Placed)
	edits := 0
	for y, row := range got.Raw {
		for x, value := range row {
			if value != got.Placed[y][x] {
				edits++
			}
		}
	}
	if got.Solvable != check || got.Cost != edits {
		t.Fatalf("seed %d: validity or edit cost differs from reference, want %t and %d", got.Seed, check, edits)
	}
}
