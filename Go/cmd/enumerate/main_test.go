package main

import (
	"bytes"
	"encoding/csv"
	"encoding/json"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"testing"

	"github.com/JayceeWU/EWFC/Go/enumerate"
	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

func TestCheckpointResumeWithMetrics(t *testing.T) {
	dir := t.TempDir()
	checkpoints := filepath.Join(dir, "checkpoints")
	cfg := []string{"-size", "32", "-pattern-size", "3", "-metrics", "-checkpoint-dir", checkpoints,
		"-checkpoint-size", "4", "-workers", "2", "-id-range", "22353:22361", "-seed-range", "30:32"}
	first, resumed := filepath.Join(dir, "first"), filepath.Join(dir, "resumed")
	if err := run(append(slices.Clone(cfg), "-output", first)); err != nil {
		t.Fatal(err)
	}
	if err := run(append(slices.Clone(cfg), "-output", resumed)); err != nil {
		t.Fatal(err)
	}
	for _, name := range []string{"scores.csv", "metrics.csv", "best_outputs.json"} {
		a, err := os.ReadFile(filepath.Join(first, name))
		if err != nil {
			t.Fatal(err)
		}
		b, err := os.ReadFile(filepath.Join(resumed, name))
		if err != nil || !bytes.Equal(a, b) {
			t.Fatalf("resumed file %s differs: %v", name, err)
		}
	}
	if err := run(append(cfg, "-symmetry", "8", "-output", filepath.Join(dir, "mismatch"))); err == nil ||
		!strings.Contains(err.Error(), "checkpoint parameters differ") {
		t.Fatalf("changed symmetry should reject the checkpoint: %v", err)
	}
}

type summaryFile struct {
	Seeds       []uint64
	IDRange     [2]int `json:"id_range"`
	Size        int
	PathTarget  int `json:"path_target"`
	Genotypes   int
	Generations int
	Best        struct {
		Total     float64
		Count     int
		Genotypes []recordJSON
	}
	Top          []recordJSON
	Distribution struct {
		SuccessRate float64 `json:"success_rate"`
	}
	ShiftClasses json.RawMessage `json:"shift_classes"`
}

func TestCLISizedMaze(t *testing.T) {
	dir := filepath.Join(t.TempDir(), "large-maze")
	if err := run([]string{"-size", "16", "-output", dir, "-id-range", "65535:65536", "-seed-range", "30:31"}); err != nil {
		t.Fatal(err)
	}
	summary, _, outputs := readOutput(t, dir)
	grid := outputs[0]["outputs"].([]any)[0].(map[string]any)["grid"].([]any)
	if summary.Size != 16 || summary.PathTarget != 128 || len(grid) != 16 || len(grid[0].([]any)) != 16 {
		t.Fatalf("unexpected 16x16 output: %+v with grid height %d", summary, len(grid))
	}
}

func readOutput(t *testing.T, dir string) (summaryFile, [][]string, []map[string]any) {
	t.Helper()
	var s summaryFile
	data, err := os.ReadFile(filepath.Join(dir, "summary.json"))
	if err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(data, &s); err != nil {
		t.Fatal(err)
	}
	f, err := os.Open(filepath.Join(dir, "scores.csv"))
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	rows, err := csv.NewReader(f).ReadAll()
	if err != nil {
		t.Fatal(err)
	}
	var outputs []map[string]any
	data, err = os.ReadFile(filepath.Join(dir, "best_outputs.json"))
	if err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(data, &outputs); err != nil {
		t.Fatal(err)
	}
	return s, rows, outputs
}

func TestCLIWritesConsistentFiles(t *testing.T) {
	for _, test := range []struct {
		name     string
		args     []string
		periodic bool
	}{
		{"periodic", nil, true},
		{"nonperiodic", []string{"-input-periodic=false"}, false},
	} {
		t.Run(test.name, func(t *testing.T) {
			dir := filepath.Join(t.TempDir(), "enumeration")
			args := append([]string{"-output", dir, "-id-range", "1600:1640", "-seed-range", "3:7", "-top", "5",
				"-workers", "3"}, test.args...)
			if err := run(args); err != nil {
				t.Fatal(err)
			}
			s, rows, outputs := readOutput(t, dir)
			if s.Genotypes != 40 || s.Generations != 160 || !slices.Equal(s.Seeds, []uint64{3, 4, 5, 6}) ||
				s.IDRange != [2]int{1600, 1640} || len(s.Top) != 5 || string(s.ShiftClasses) != "null" {
				t.Fatalf("summary: %+v", s)
			}
			header := rows[0]
			if len(rows) != 41 || header[0] != "id" || header[10] != "seed_3" || header[len(header)-1] != "seed_6" {
				t.Fatalf("csv header %v, %d rows", header, len(rows))
			}
			cfg := wfc.DefaultConfig()
			cfg.InputPeriodic = test.periodic
			failures, bestRows := 0, 0
			for i, row := range rows[1:] {
				want, err := enumerate.Evaluate(1600+i, s.Seeds, cfg, 32, evaluation.MazeSize)
				if err != nil {
					t.Fatal(err)
				}
				id, _ := strconv.Atoi(row[0])
				rank, _ := strconv.Atoi(row[2])
				total, _ := strconv.ParseFloat(row[7], 64)
				if id != want.ID || row[1] != strings.Repeat("0", 5)+strconv.FormatInt(int64(id), 2) || total != want.Total {
					t.Fatalf("row %v does not match %+v", row, want)
				}
				for j, field := range row[10:] {
					if v, _ := strconv.ParseFloat(field, 64); v != want.Scores[j] {
						t.Fatalf("genotype %d seed %d: csv %s, want %v", id, s.Seeds[j], field, want.Scores[j])
					}
				}
				if got := strings.Fields(row[9]); len(got) != len(want.Failed) {
					t.Fatalf("failed seeds %q, want %v", row[9], want.Failed)
				}
				failures += len(want.Failed)
				if rank == 1 {
					bestRows++
					if total != s.Best.Total {
						t.Fatalf("rank 1 row has total %v, best is %v", total, s.Best.Total)
					}
				} else if total >= s.Best.Total {
					t.Fatalf("row %v should rank first", row)
				}
			}
			if bestRows != s.Best.Count || len(outputs) != s.Best.Count || len(s.Best.Genotypes) != s.Best.Count {
				t.Fatalf("%d rank-1 rows, best count %d, %d best outputs", bestRows, s.Best.Count, len(outputs))
			}
			if got := 1 - float64(failures)/160; got != s.Distribution.SuccessRate {
				t.Fatalf("success rate %v, want %v", s.Distribution.SuccessRate, got)
			}
			if test.periodic == (failures > 0) {
				t.Fatalf("%d failures with periodic=%v; this range should fail only without wrap-around", failures, test.periodic)
			}
			for i := 1; i < len(s.Top); i++ {
				if s.Top[i].Total > s.Top[i-1].Total || (s.Top[i].Total == s.Top[i-1].Total && s.Top[i].ID < s.Top[i-1].ID) {
					t.Fatalf("top list out of order: %+v", s.Top)
				}
			}
		})
	}
}

func TestCLIRejectsInvalidParametersBeforeWriting(t *testing.T) {
	existing := t.TempDir()
	for _, args := range [][]string{
		{"-id-range", "0:65537"}, {"-id-range", "5:5"}, {"-seed-range", "x"}, {"-path-target", "0"},
		{"-path-target", "65"}, {"-symmetry", "9"}, {"-top", "-1"}, {"-workers", "-2"}, {"extra"},
	} {
		dir := filepath.Join(t.TempDir(), "enumeration")
		if err := run(append([]string{"-output", dir}, args...)); err == nil {
			t.Errorf("%v should be rejected", args)
		}
		if _, err := os.Stat(dir); !os.IsNotExist(err) {
			t.Errorf("%v created the output directory", args)
		}
	}
	if err := run([]string{"-output", existing, "-id-range", "0:2", "-seed-range", "0:1"}); err == nil {
		t.Error("an existing output directory should be rejected")
	}
	if err := run([]string{"-id-range", "0:2"}); err == nil {
		t.Error("-output should be required")
	}
}

func TestShiftClassSummary(t *testing.T) {
	// Synthetic scores: each genotype gets its popcount / 16, plus its ID for class 1's members.
	records := make([]enumerate.Record, enumerate.Count)
	for id := range records {
		score := float64(strings.Count(strconv.FormatInt(int64(id), 2), "1")) / 16
		records[id] = enumerate.Record{ID: id, Scores: []float64{score, score}, Mean: score, Total: 2 * score}
	}
	records[0x8000].Scores, records[0x8000].Mean, records[0x8000].Total = []float64{1, 1}, 1, 2
	order, ranks := enumerate.Rank(records)
	best := []enumerate.Record{records[order[0]], records[order[1]]} // 0x8000 and 0xFFFF tie at 2
	summary := shiftClasses(records, ranks, best, 2)
	data, _ := json.Marshal(summary)
	var got struct {
		Classes int
		Best    []struct {
			Class, Size int
			PooledMean  float64 `json:"pooled_mean"`
			Range       float64 `json:"member_mean_range"`
		} `json:"classes_of_best"`
		Top []struct {
			Class      int
			PooledMean float64 `json:"pooled_mean"`
		} `json:"top_classes_by_pooled_mean"`
	}
	if err := json.Unmarshal(data, &got); err != nil {
		t.Fatal(err)
	}
	if got.Classes != 4156 || len(got.Best) != 2 || got.Top[0].Class != 0xFFFF || got.Top[0].PooledMean != 1 {
		t.Fatalf("summary %s", data)
	}
	// Class 1 holds the 16 single-cell genotypes: one scores 1, the others 1/16.
	if b := got.Best[0]; b.Class != 1 || b.Size != 16 || b.PooledMean != (1+15.0/16)/16 || b.Range != 1-1.0/16 {
		t.Fatalf("class of 0x8000: %+v", b)
	}
}
