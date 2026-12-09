package main

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestCLIDomainsAndDefaults(t *testing.T) {
	for _, test := range []struct {
		name, domain string
		args         []string
	}{
		{"maze default", "maze-path32", nil},
		{"maze explicit", "maze-path16", []string{"-domain", "maze", "-path-target", "16"}},
		{"zelda default", "zelda-8tiles-enemies1to25-path128", []string{"-domain", "zelda"}},
		{"zelda custom", "zelda-6tiles-enemies15to25-path64",
			[]string{"-domain", "zelda", "-tiles", "6", "-enemy-range", "15:25", "-path-target", "64"}},
		{"single method", "zelda-8tiles-enemies1to25-path128", []string{"-domain", "zelda", "-method", "random"}},
		{"direct maze", "direct-maze-path32", []string{"-representation", "direct"}},
		{"direct zelda", "direct-zelda-8tiles-enemies1to25-path128", []string{"-representation", "direct", "-domain", "zelda"}},
	} {
		t.Run(test.name, func(t *testing.T) {
			out := filepath.Join(t.TempDir(), "search")
			args := append([]string{"-output", out, "-population", "4", "-generations", "2", "-seed-range", "0:2"}, test.args...)
			if err := run(args); err != nil {
				t.Fatal(err)
			}
			data, err := os.ReadFile(filepath.Join(out, "summary.json"))
			if err != nil {
				t.Fatal(err)
			}
			var summary struct {
				Domain  string
				Seeds   []int
				Methods map[string]json.RawMessage
			}
			if err := json.Unmarshal(data, &summary); err != nil {
				t.Fatal(err)
			}
			if summary.Domain != test.domain || len(summary.Seeds) != 2 {
				t.Fatalf("wrong domain/seeds: %s", data)
			}
			wantMethods := 2
			if test.name == "single method" {
				wantMethods = 1
			}
			if len(summary.Methods) != wantMethods {
				t.Fatalf("wrong methods: %s", data)
			}
			for method := range summary.Methods {
				for _, seed := range []string{"seed_0", "seed_1"} {
					folder := filepath.Join(out, method, seed)
					data, err := os.ReadFile(filepath.Join(folder, "run.json"))
					if err != nil {
						t.Fatal(err)
					}
					var record struct {
						Evaluations int
						Best        struct{ Evaluation struct{ Status string } }
					}
					if err := json.Unmarshal(data, &record); err != nil {
						t.Fatal(err)
					}
					if record.Evaluations != 8 {
						t.Fatalf("wrong evaluation budget: %s", data)
					}
					_, err = os.Stat(filepath.Join(folder, "best_output.json"))
					if (record.Best.Evaluation.Status == "success") != (err == nil) {
						t.Fatal("map artifact does not match evaluation status")
					}
				}
			}
		})
	}
}

func TestCLIRejectsInvalidParametersBeforeWriting(t *testing.T) {
	for _, args := range [][]string{
		{"-domain", "bad"}, {"-method", "bad"}, {"-tiles", "7"},
		{"-enemy-range", "1,25"}, {"-domain", "zelda", "-enemy-range", "30:25"},
		{"-domain", "zelda", "-enemy-range", "1:256"},
		{"-enemy-range", "1:2:3"}, {"-path-target", "0"},
		{"-domain", "zelda", "-path-target", "513"},
		{"-seed-range", "2:2"}, {"-seed", "-1"}, {"-population", "5"},
		{"-generations", "0"}, {"-symmetry", "9"}, {"extra"}, {"-repeats", "0"}, {"-repeats", "-2"},
		{"-representation", "bad"}, {"-representation", "direct", "-symmetry", "1"},
		{"-representation", "direct", "-input-periodic=true"},
		{"-representation", "direct", "-pattern-size", "3"}, {"-genotype-size", "6x6x2"},
		{"-genotype-size", "2x6", "-pattern-size", "3"}, {"-min-mutations", "6", "-max-mutations", "5"},
	} {
		out := filepath.Join(t.TempDir(), "bad")
		if err := run(append([]string{"-output", out}, args...)); err == nil {
			t.Errorf("accepted %v", args)
		}
		if _, err := os.Stat(out); !os.IsNotExist(err) {
			t.Fatalf("invalid arguments created an output: %v", args)
		}
	}
}

func TestCLIRectangularGenotype(t *testing.T) {
	out := filepath.Join(t.TempDir(), "search")
	if err := run([]string{"-output", out, "-population", "4", "-generations", "2", "-method", "ea",
		"-genotype-size", "3x5", "-pattern-size", "3", "-min-mutations", "2", "-max-mutations", "11"}); err != nil {
		t.Fatal(err)
	}
	var record struct {
		Evaluations int
		Best        struct{ Genotype [][]int }
	}
	data, err := os.ReadFile(filepath.Join(out, "ea", "seed_0", "run.json"))
	if err != nil || json.Unmarshal(data, &record) != nil {
		t.Fatalf("run: %v", err)
	}
	if record.Evaluations != 8 || len(record.Best.Genotype) != 3 {
		t.Fatalf("wrong budget or genotype height: %s", data)
	}
	for _, row := range record.Best.Genotype {
		if len(row) != 5 {
			t.Fatalf("wrong genotype width: %s", data)
		}
	}
}

func TestCLIRepeats(t *testing.T) {
	out := filepath.Join(t.TempDir(), "search")
	if err := run([]string{"-output", out, "-population", "4", "-generations", "2", "-repeats", "3", "-method", "ea"}); err != nil {
		t.Fatal(err)
	}
	var summary struct{ Config map[string]any }
	data, err := os.ReadFile(filepath.Join(out, "summary.json"))
	if err != nil || json.Unmarshal(data, &summary) != nil {
		t.Fatalf("summary: %v", err)
	}
	if summary.Config["repeats"] != 3.0 {
		t.Fatalf("summary config lacks repeats 3: %s", data)
	}
	var record struct {
		Evaluations int
		Best        struct{ Evaluation struct{ Repeats int } }
	}
	data, err = os.ReadFile(filepath.Join(out, "ea", "seed_0", "run.json"))
	if err != nil || json.Unmarshal(data, &record) != nil {
		t.Fatalf("run: %v", err)
	}
	if record.Evaluations != 24 || record.Best.Evaluation.Repeats != 3 {
		t.Fatalf("want 24 evaluations and a 3-repeat elite: %s", data)
	}
}

func TestCLIRefusesExistingOutputBeforeSearching(t *testing.T) {
	out := t.TempDir()
	sentinel := filepath.Join(out, "keep.txt")
	if err := os.WriteFile(sentinel, []byte("keep"), 0o644); err != nil {
		t.Fatal(err)
	}
	err := run([]string{"-output", out, "-domain", "zelda", "-generations", "2147483647"})
	if err == nil || !strings.Contains(err.Error(), "must not exist") {
		t.Fatalf("did not reject existing output: %v", err)
	}
	if data, err := os.ReadFile(sentinel); err != nil || string(data) != "keep" {
		t.Fatal("existing output was modified")
	}
}
