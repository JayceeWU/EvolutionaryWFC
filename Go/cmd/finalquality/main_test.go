package main

import (
	"bytes"
	"encoding/json"
	"reflect"
	"strings"
	"testing"

	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

func TestRunOrderedQualifications(t *testing.T) {
	var input, output bytes.Buffer
	encode := json.NewEncoder(&input)
	for tile := 0; tile <= 1; tile++ {
		grid := make([][]int, 4)
		for i := range grid {
			grid[i] = []int{tile, tile, tile, tile}
		}
		if err := encode.Encode(request{"maze-16x16-path128", grid, wfc.DefaultConfig()}); err != nil {
			t.Fatal(err)
		}
	}
	if err := run([]string{"-seed-range", "30:33", "-workers", "2"}, &input, &output); err != nil {
		t.Fatal(err)
	}
	decode := json.NewDecoder(&output)
	wanted := []map[string]int{{"connected": 0, "path_16": 0, "path_24": 0, "path_32": 0},
		{"connected": 3, "path_16": 3, "path_24": 3, "path_32": 0}}
	for _, expected := range wanted {
		var result quality
		if err := decode.Decode(&result); err != nil {
			t.Fatal(err)
		}
		if len(result.Scores) != 3 || result.SuccessRate != 1 || result.Std != 0 ||
			!reflect.DeepEqual(result.Qualifications, expected) {
			t.Fatalf("result = %+v, expected 3 successful samples with %+v", result, expected)
		}
	}
}

func TestZeldaStaticQualification(t *testing.T) {
	counts := map[string]int{"solvable": 0}
	valid := evaluation.ZeldaScore{Players: 1, Keys: 1, Doors: 1, PlayerKey: 2, KeyDoor: 3}
	invalid := valid
	invalid.PlayerKey = -1
	countQualifications(evaluation.ZeldaMetadata{Score: &valid}, counts)
	countQualifications(evaluation.ZeldaMetadata{Score: &invalid}, counts)
	if counts["solvable"] != 1 {
		t.Fatalf("solvable count = %d, expected 1", counts["solvable"])
	}
}

func TestInvalidGenotypeDoesNotBecomeAQualityRecord(t *testing.T) {
	cases := []struct {
		name     string
		genotype [][]int
		reason   string
	}{
		{"no rows", nil, "nonempty"},
		{"empty row", [][]int{{}}, "nonempty"},
		{"ragged rows", [][]int{{0, 1}, {1}}, "shape 2x2"},
		{"invalid tile", [][]int{{0, 1}, {1, 2}}, "tile 2"},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			var input, output bytes.Buffer
			if err := json.NewEncoder(&input).Encode(request{"maze-path32", c.genotype, wfc.DefaultConfig()}); err != nil {
				t.Fatal(err)
			}
			err := run([]string{"-seed-range", "30:31"}, &input, &output)
			if err == nil || !strings.Contains(err.Error(), c.reason) || output.Len() != 0 {
				t.Fatalf("wanted %q in the validation error and no output, got %v and %q", c.reason, err, output.String())
			}
		})
	}
}

func TestConsiderBoundedRepairsForShapedZelda(t *testing.T) {
	genotype := make([][]int, 6)
	for i := range genotype {
		genotype[i] = []int{1, 1, 1, 1, 1}
	}
	config := wfc.DefaultConfig()
	config.PatternSize = 3
	result, err := score(request{"zelda-8tiles-enemies1to25-path128", genotype, config}, []uint64{30}, 8)
	if err != nil {
		t.Fatal(err)
	}
	if result.Qualifications["solvable"] != 0 || result.Repair == nil || result.Repair.Attempted != 1 ||
		!reflect.DeepEqual(result.Repair.Costs, []int{3}) {
		t.Fatalf("strict pass and conditional repair must be distinct, got %+v, repair %+v", result, result.Repair)
	}
}

// E34 scored elites from non-periodic-input searches with this batch scorer. The expected scores come from
// Python's final_quality._quality on the same E34/E07 elites and generation seeds 30-35; the periodic
// rows show that the input-wrap flag changes these scores, so a scorer ignoring it would fail.
func TestInputPeriodicMatchesPython(t *testing.T) {
	cases := []struct {
		domain         string
		symmetry       int
		genotype       [][]int
		open, periodic []float64
	}{
		{"maze-path32", 8, [][]int{{0, 1, 0, 1}, {0, 1, 0, 1}, {1, 1, 0, 0}, {0, 1, 0, 0}},
			[]float64{0.5648148141536995, 0.6574074065748243, 0.45543981418787916, 0.8437499998925782, 0.5949074065943556, 0.5949074065943556},
			[]float64{0.06249999998046875, 0.07812499997558593, 0.06249999998046875, 0.17766203692450463, 0.07812499997558593, 0.046874999985351565}},
		{"zelda-8tiles-enemies1to25-path128", 8, [][]int{{2, 6, 3, 1}, {0, 0, 0, 3}, {0, 1, 0, 3}, {0, 7, 4, 2}},
			[]float64{0.6600534759092375, 0.6814705882154325, 0.6676737967645505, 0.34382352940514416, 0.6599821746614716, 0.6553208555885645},
			[]float64{0.6279411764528258, 0.6286007129871445, 0.6202941176220544, 0.6392245989047469, 0.6293137254723798, 0.6121568627279546}},
		{"zelda-8tiles-enemies1to25-path128", 1, [][]int{{7, 7, 7, 5}, {7, 7, 1, 4}, {7, 2, 3, 3}, {1, 4, 0, 0}},
			[]float64{0.5305169340255104, 0.5305169340255104, 0.5305169340255104, 0.5305169340255104, 0.6830610795449832, 0.5281729055119782},
			[]float64{0.5804901960552256, 0.5812477718127684, 0.5812477718127684, 0.5812477718127684, 0.5812477718127684, 0.5812477718127684}},
	}
	seeds := []uint64{30, 31, 32, 33, 34, 35}
	for _, c := range cases {
		for _, periodic := range []bool{false, true} {
			config := wfc.DefaultConfig()
			config.Symmetry, config.InputPeriodic = c.symmetry, periodic
			result, err := score(request{c.domain, c.genotype, config}, seeds, -1)
			if err != nil {
				t.Fatal(err)
			}
			expected := c.open
			if periodic {
				expected = c.periodic
			}
			if !reflect.DeepEqual(result.Scores, expected) || result.SuccessRate != 1 {
				t.Errorf("%s symmetry %d input_periodic=%v: scores %v, success %v; Python gives %v",
					c.domain, c.symmetry, periodic, result.Scores, result.SuccessRate, expected)
			}
		}
	}

	t.Run("Zelda contradiction in E34", func(t *testing.T) {
		var input, output bytes.Buffer
		encode := json.NewEncoder(&input)
		genotype := [][]int{{5, 0, 0, 4}, {1, 0, 1, 5}, {1, 6, 1, 0}, {1, 2, 3, 4}}
		config := wfc.DefaultConfig()
		config.Symmetry = 8
		for _, periodic := range []bool{false, true} {
			config.InputPeriodic = periodic
			if err := encode.Encode(request{"zelda-8tiles-enemies1to25-path128", genotype, config}); err != nil {
				t.Fatal(err)
			}
		}
		if err := run([]string{"-seed-range", "47:48"}, &input, &output); err != nil {
			t.Fatal(err)
		}
		decode := json.NewDecoder(&output)
		// The Python reference contradicts on the first request and succeeds on the second.
		for success, expected := range []float64{0, 0.6440017825053035} {
			var result quality
			if err := decode.Decode(&result); err != nil {
				t.Fatal(err)
			}
			if !reflect.DeepEqual(result.Scores, []float64{expected}) || result.SuccessRate != float64(success) ||
				result.Qualifications["solvable"] != 0 {
				t.Errorf("input periodic %v: %+v, expected score %v and %d successes", success == 1, result, expected, success)
			}
		}
	})
}

func TestRunRejectsBadDomain(t *testing.T) {
	var output bytes.Buffer
	err := run(nil, strings.NewReader(`{"domain":"maze-8x16-path32"}`), &output)
	if err == nil || output.Len() != 0 {
		t.Fatalf("expected an invalid size error and empty output, got %v and %q", err, output.String())
	}
}
