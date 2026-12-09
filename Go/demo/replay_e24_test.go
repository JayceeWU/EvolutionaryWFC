package demo

import (
	"encoding/csv"
	"math"
	"os"
	"reflect"
	"strconv"
	"strings"
	"testing"

	"github.com/JayceeWU/EWFC/Go/wfc"
)

func TestE24DetailedRunsMatchReport(t *testing.T) {
	archive, err := os.Open("../../Python/EA/experiments/e24_algorithm_comparison/per_run.csv")
	if err != nil {
		t.Fatal(err)
	}
	defer archive.Close()
	rows, err := csv.NewReader(archive).ReadAll()
	if err != nil {
		t.Fatal(err)
	}
	conditions := 0
	for _, row := range rows[1:] {
		if row[3] != "10" || row[4] != "1000" || row[5] != "0" {
			continue
		}
		conditions++
		condition := strings.Join(row[:3], "/")
		fit := func(column int) float64 {
			v, err := strconv.ParseFloat(row[column], 64)
			if err != nil {
				t.Fatalf("invalid archived score in %s: %v", condition, err)
			}
			return v
		}
		wantSearch, wantFinal := fit(6), fit(7)
		t.Run(condition, func(t *testing.T) {
			t.Parallel()
			record, err := RecordE24(condition, 0, true)
			if err != nil {
				t.Fatal(err)
			}
			if record.Condition != condition || record.Seed != 0 || record.SearchCalls != 1000 {
				t.Fatalf("incorrect run provenance or search budget: %+v", record)
			}
			if len(record.Search) != 10 {
				t.Fatalf("expected ten search checkpoints, got %+v", record.Search)
			}
			for i, step := range record.Search {
				if step.Calls != 100*(i+1) || (i > 0 && step.Score < record.Search[i-1].Score) {
					t.Fatalf("invalid search checkpoints: %+v", record.Search)
				}
				if row[1] == "direct" && (len(step.Input) != 0 || len(step.Level) == 0) {
					t.Fatalf("checkpoint %d must show the direct incumbent map only", step.Calls)
				}
				if row[1] != "direct" && (len(step.Input) != 4 || (step.Score > 0 && len(step.Level) == 0)) {
					t.Fatalf("checkpoint %d lacks the actual WFC incumbent", step.Calls)
				}
			}
			last := record.Search[9]
			if got := last.Score; math.Abs(got-wantSearch) > 1e-12 {
				t.Fatalf("final search checkpoint %g, archived %g", got, wantSearch)
			}
			if !reflect.DeepEqual(last.Input, record.Input) || !reflect.DeepEqual(last.Level, record.Level) {
				t.Fatal("last search checkpoint differs from the selected input or map")
			}
			if row[1] == "direct" {
				if record.Attempts != 0 || len(record.Samples) != 0 || len(record.Input) != 0 || len(record.Level) == 0 {
					t.Fatal("direct search should record its selected map with no WFC input or attempts")
				}
			} else {
				if record.Attempts != 30 || len(record.Input) != 4 || len(record.Samples) != record.Attempts {
					t.Fatal("WFC search did not record the required panel, input and map samples")
				}
				for i, sample := range record.Samples {
					if sample.At != i+1 || sample.Seed != uint64(FinalSeedStart+i) ||
						(sample.Status == string(wfc.Success)) != (len(sample.Level) > 0) {
						t.Fatalf("invalid held-out sample %+v", sample)
					}
				}
			}
			if got := record.ScoreSum / float64(max(1, record.Attempts)); math.Abs(got-wantFinal) > 1e-12 {
				t.Fatalf("final score %g, archived %g", got, wantFinal)
			}
		})
	}
	if conditions != 24 {
		t.Fatalf("expected 24 Table 3 conditions, found %d in the archive", conditions)
	}
}

func TestE24AggregateRunDoesNotRetainDetail(t *testing.T) {
	cond := "maze/wfc_symmetry8/es"
	detail, err := RecordE24(cond, 24, true)
	if err != nil {
		t.Fatal(err)
	}
	record, err := RecordE24(cond, detail.Seed, false)
	if err != nil {
		t.Fatal(err)
	}
	if record.SearchCalls != detail.SearchCalls || record.Attempts != detail.Attempts || record.ScoreSum != detail.ScoreSum {
		t.Fatal("retaining playback detail changed aggregate metrics")
	}
	if record.Input != nil || record.Level != nil || record.Search != nil || record.Samples != nil {
		t.Fatal("aggregate run retained playback detail")
	}
}

func TestE24RejectsConditionsOutsideTable3(t *testing.T) {
	for _, req := range []struct {
		condition string
		seed      uint64
	}{
		{"maze/wfc_symmetry8/es", 30}, {"maze/wfc_symmetry2/ga", 0}, {"maze/direct/racing", 0},
		{"zelda/direct/ea/extra", 0}, {"other/direct/ea", 0},
	} {
		if _, err := RecordE24(req.condition, req.seed, false); err == nil {
			t.Errorf("accepted E24 request outside Table 3: %+v", req)
		}
	}
}
