package demo

import (
	"math"
	"reflect"
	"testing"

	"github.com/JayceeWU/EWFC/Go/wfc"
)

func TestRecordE39UsesReportedSearchAndPanel(t *testing.T) {
	for _, arm := range []string{"single", "fixed5", "racing"} {
		t.Run(arm, func(t *testing.T) {
			t.Parallel()
			logged, err := RecordE39(arm, 4000, true)
			if err != nil {
				t.Fatal(err)
			}
			plain, err := RunE39Seed(arm, 4000)
			if err != nil {
				t.Fatal(err)
			}
			if logged.Condition != arm || logged.Seed != 4000 || logged.Connected != plain.Connected ||
				logged.Path16 != plain.Path16 || logged.Path32 != plain.Path32 || logged.Attempts != 100 || logged.SearchCalls != 1000 {
				t.Fatalf("recording changed the experiment: %+v, want counts from %+v", logged, plain)
			}
			checkReplayHundreds(t, logged)
			checkReplayPanel(t, logged, 5000)
			if len(logged.Input) != 4 {
				t.Fatal("selected 4×4 input was not recorded")
			}
		})
	}
}

func TestRecordE38UsesReportArmAndPlacement(t *testing.T) {
	for _, tc := range []struct {
		arm           string
		input         [][]int
		mean, variety float64
	}{
		{"uniform", [][]int{{1, 0, 1, 7}, {5, 5, 1, 5}, {7, 6, 1, 7}, {0, 1, 0, 1}}, 0.8552852746115468, 0.3611016414141414},
		{"random", [][]int{{1, 5, 6, 1}, {5, 0, 1, 1}, {0, 1, 0, 0}, {0, 5, 7, 7}}, 0.8578426846494622, 0.4425536616161616},
		{"ea", [][]int{{0, 1, 1, 1}, {1, 0, 5, 1}, {1, 1, 1, 7}, {1, 0, 0, 1}}, 0.9069999999892798, 0.3753511679292929},
	} {
		t.Run(tc.arm, func(t *testing.T) {
			t.Parallel()
			run, err := RecordE38(tc.arm, 4100, true)
			if err != nil {
				t.Fatal(err)
			}
			if !reflect.DeepEqual(run.Input, tc.input) || run.Attempts != 100 || run.Solvable != 100 || run.Distinct != 100 ||
				math.Abs(run.ScoreSum/100-tc.mean) > 1e-12 {
				t.Fatalf("E38 panel differs from archive: input %v, attempts %d, solvable %d, distinct %d, mean %.16f",
					run.Input, run.Attempts, run.Solvable, run.Distinct, run.ScoreSum/100)
			}
			if run.WallVariety == nil || math.Abs(*run.WallVariety-tc.variety) > 1e-12 {
				t.Fatalf("E38 wall variety = %v, want %.16f", run.WallVariety, tc.variety)
			}
			if tc.arm == "uniform" {
				if run.SearchCalls != 0 || len(run.Search) != 0 || run.Level != nil {
					t.Fatal("no-search arm recorded search activity")
				}
			} else {
				checkReplayHundreds(t, run)
			}
			checkReplayPanel(t, run, 5100)
			for _, sample := range run.Samples {
				if sample.Placement != "ok" || len(sample.Raw) != 16 || len(sample.Level) != 16 {
					t.Fatalf("sample %d did not record its actual placement: %+v", sample.Seed, sample)
				}
				changed := 0
				for y, row := range sample.Raw {
					for x, raw := range row {
						if raw != sample.Level[y][x] {
							changed++
						}
					}
				}
				if changed != 3 {
					t.Fatalf("sample %d: got %d placement changes, want 3", sample.Seed, changed)
				}
			}
		})
	}
}

// Cases 3 and 4 run these searches live in the browser, then show the report's held-out results for the same seed.
func TestLiveCasesReproduceReportSearches(t *testing.T) {
	maze := func(generations int, evaluation string, repeats int) Params {
		return Params{Domain: "maze", Method: "ea", Seed: 4000, Generations: generations, Evaluation: evaluation, Repeats: repeats,
			HoldoutStart: 5000, Holdout: 100}
	}
	zelda := func(method string) Params {
		return Params{Domain: "zelda", Method: method, Seed: 4100, Generations: 100, Pipeline: "placement",
			HoldoutStart: 5100, Holdout: 100}
	}
	for _, tc := range []struct {
		arm    string
		params Params
		record func(string, uint64, bool) (ReplayRun, error)
	}{
		{"single", maze(100, "single", 0), RecordE39}, {"fixed5", maze(20, "repeat", 5), RecordE39},
		{"racing", maze(50, "racing", 0), RecordE39}, {"random", zelda("random"), RecordE38}, {"ea", zelda("ea"), RecordE38},
	} {
		t.Run(tc.arm, func(t *testing.T) {
			t.Parallel()
			live, err := ExecuteObserved(tc.params, nil)
			if err != nil {
				t.Fatal(err)
			}
			report, err := tc.record(tc.arm, tc.params.Seed, true)
			if err != nil {
				t.Fatal(err)
			}
			if got := live.Generations[len(live.Generations)-1].BestSoFar.Genotype; live.Evaluations != 1000 || !reflect.DeepEqual(got, report.Input) {
				t.Fatalf("live search chose %v with %d WFC calls, report chose %v with 1000", got, live.Evaluations, report.Input)
			}
			q := live.Final.Qualifications
			if len(live.Final.Levels) != report.Attempts || math.Abs(live.Final.Mean*100-report.ScoreSum) > 1e-9 ||
				q["connected"] != report.Connected || q["path_16"] != report.Path16 || q["path_32"] != report.Path32 ||
				q["solvable"] != report.Solvable {
				t.Fatalf("live final check %v (mean %v over %d levels) differs from the report row %+v",
					q, live.Final.Mean, len(live.Final.Levels), report)
			}
		})
	}
}

func TestRecordingOmitsDetailsOutsideRepresentativeRun(t *testing.T) {
	for _, tc := range []struct {
		condition string
		seed      uint64
		record    func(string, uint64, bool) (ReplayRun, error)
	}{{"single", 4001, RecordE39}, {"uniform", 4101, RecordE38}} {
		r, err := tc.record(tc.condition, tc.seed, false)
		if err != nil {
			t.Fatal(err)
		}
		if r.Input != nil || r.Level != nil || len(r.Search) != 0 || len(r.Samples) != 0 || r.Attempts != 100 {
			t.Fatalf("nonrepresentative run has playback data or lacks summary: %+v", r)
		}
	}
}

func checkReplayHundreds(t *testing.T, r ReplayRun) {
	t.Helper()
	if r.SearchCalls != 1000 || len(r.Search) != 10 {
		t.Fatalf("got %d checkpoints and %d evaluations, want 10 and 1000", len(r.Search), r.SearchCalls)
	}
	for i, point := range r.Search {
		if point.Calls != (i+1)*100 || point.Score < 0 || point.Score > 1 {
			t.Fatalf("misrecorded search checkpoint: %+v", point)
		}
	}
}

func checkReplayPanel(t *testing.T, r ReplayRun, seedStart uint64) {
	t.Helper()
	if len(r.Samples) != 11 {
		t.Fatalf("got %d samples, want 11", len(r.Samples))
	}
	for i, sample := range r.Samples {
		at := max(1, i*10)
		if sample.At != at || sample.Seed != seedStart+uint64(at-1) || (sample.Status == string(wfc.Success)) != (sample.Level != nil) {
			t.Fatalf("misrecorded held-out checkpoint: %+v", sample)
		}
	}
}
