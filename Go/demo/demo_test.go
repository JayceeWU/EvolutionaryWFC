package demo

import (
	"encoding/csv"
	"encoding/json"
	"os"
	"reflect"
	"slices"
	"strconv"
	"strings"
	"testing"

	"github.com/JayceeWU/EWFC/Go/ea"
	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

func TestDemoMatchesTheExperimentRun(t *testing.T) {
	open := false
	for _, p := range []Params{{Domain: "maze", Method: "ea", Seed: 0, Generations: 100},
		{Domain: "maze", Method: "random", Seed: 3, Generations: 30}, {Domain: "zelda", Method: "ea", Seed: 1, Generations: 20},
		{Domain: "zelda", Method: "random", Seed: 2, Generations: 10},
		{Domain: "maze", Method: "ea", Seed: 4, Generations: 15, Symmetry: 1, InputPeriodic: &open}} {
		run, err := execute(p)
		if err != nil {
			t.Fatal(err)
		}
		var d ea.Domain
		if p.Domain == "maze" {
			d, _ = ea.MazeDomain(evaluation.PathTarget)
		} else {
			d, _ = ea.ZeldaDomain(evaluation.ZeldaTiles, evaluation.EnemyRange, evaluation.ZeldaPathTarget)
		}
		cfg := ea.DefaultConfig()
		cfg.Generations = p.Generations
		cfg.WFC.Symmetry, cfg.WFC.InputPeriodic = 8, true
		if p.Symmetry != 0 {
			cfg.WFC.Symmetry, cfg.WFC.InputPeriodic = p.Symmetry, *p.InputPeriodic
		}
		if run.Symmetry != cfg.WFC.Symmetry || run.InputPeriodic != cfg.WFC.InputPeriodic {
			t.Fatalf("%+v: ran symmetry %d, input wrap %v", p, run.Symmetry, run.InputPeriodic)
		}
		want, err := ea.Run(p.Method, d, p.Seed, cfg)
		if err != nil {
			t.Fatal(err)
		}
		if len(run.Generations) != p.Generations || run.Evaluations != want.Evaluations || run.DomainName != want.Domain {
			t.Fatalf("%+v: %d generations, %d evaluations", p, len(run.Generations), run.Evaluations)
		}
		for g, gen := range run.Generations {
			if !reflect.DeepEqual(gen.Record, want.History[g]) {
				t.Errorf("%+v generation %d: record %+v, want %+v", p, g, gen.Record, want.History[g])
			}
			if gen.Individuals[gen.BestIndex].Fitness != gen.Record.Best || gen.BestSoFar.Fitness != gen.Record.BestSoFar {
				t.Errorf("%+v generation %d: best fields disagree with the record", p, g)
			}
			for _, ind := range gen.Individuals {
				if (ind.Level == nil) != (ind.Status != "success") || len(ind.Genotype) != 4 {
					t.Errorf("%+v generation %d: level %v for status %s", p, g, ind.Level != nil, ind.Status)
				}
			}
		}
		last := run.Generations[len(run.Generations)-1].BestSoFar
		if !reflect.DeepEqual(last.Genotype, want.Best.Genotype.Grid()) || last.Fitness != want.Best.Fitness ||
			last.Generation != want.Best.Generation || !reflect.DeepEqual(last.Level, want.Best.Evaluation.Grid) {
			t.Errorf("%+v: final best %+v, want %+v", p, last, want.Best)
		}
		if _, err := json.Marshal(run); err != nil {
			t.Fatal(err)
		}
	}
}

func TestOrigins(t *testing.T) {
	run, err := execute(Params{Domain: "maze", Method: "ea", Seed: 5, Generations: 40})
	if err != nil {
		t.Fatal(err)
	}
	elites := 0
	for g, gen := range run.Generations {
		for k, ind := range gen.Individuals {
			if g == 0 {
				if ind.Origin != (ea.Origin{Kind: "random", Parent: -1}) {
					t.Fatalf("generation 0 individual %d: %+v", k, ind.Origin)
				}
				continue
			}
			prev := run.Generations[g-1]
			parent := prev.Individuals[ind.Origin.Parent].Genotype
			switch ind.Origin.Kind {
			case "copy":
				if !reflect.DeepEqual(ind.Genotype, parent) || k%2 != 0 {
					t.Errorf("generation %d individual %d: copy differs from its parent", g, k)
				}
			case "mutant":
				changed := 0
				for y := range parent {
					for x := range parent[y] {
						if parent[y][x] != ind.Genotype[y][x] {
							changed++
						}
					}
				}
				if changed > *prev.Record.Mutations || k%2 != 1 {
					t.Errorf("generation %d individual %d: %d tiles changed, at most %d allowed", g, k, changed,
						*prev.Record.Mutations)
				}
			case "elite":
				elites++
				if ind.Origin.Parent != prev.BestIndex || !reflect.DeepEqual(ind.Genotype, parent) || k != len(gen.Individuals)-1 {
					t.Errorf("generation %d: elite is not the previous generation's best", g)
				}
			default:
				t.Errorf("generation %d individual %d: origin %+v", g, k, ind.Origin)
			}
		}
		if g > 0 && !slices.ContainsFunc(gen.Individuals, func(ind Individual) bool {
			return reflect.DeepEqual(ind.Genotype, run.Generations[g-1].Individuals[run.Generations[g-1].BestIndex].Genotype)
		}) {
			t.Errorf("generation %d lost the previous best genotype", g)
		}
	}
	if elites == 0 {
		t.Error("expected at least one explicit elite replacement in 40 generations")
	}
	random, _ := execute(Params{Domain: "zelda", Method: "random", Seed: 0, Generations: 5})
	for _, gen := range random.Generations {
		for _, ind := range gen.Individuals {
			if ind.Origin.Kind != "random" {
				t.Fatalf("random search origin %+v", ind.Origin)
			}
		}
	}
}

func TestRejectsBadParams(t *testing.T) {
	for _, p := range []Params{{Domain: "binary", Method: "ea", Generations: 10},
		{Domain: "maze", Method: "ga", Generations: 10}, {Domain: "maze", Method: "ea"},
		{Domain: "zelda", Method: "ea", Generations: 501}, {Domain: "maze", Method: "ea", Generations: 10, Pipeline: "repair"},
		{Domain: "maze", Method: "ea", Generations: 10, Symmetry: 9},
		{Domain: "maze", Method: "random", Generations: 10, Evaluation: "racing"},
		{Domain: "maze", Method: "ea", Generations: 10, Evaluation: "racing", LockedTiles: []ea.LockedTile{{Tile: 1}}},
		{Domain: "zelda", Method: "ea", Generations: 10, Evaluation: "repeat", Repeats: 10, Pipeline: "placement"},
		{Domain: "maze", Method: "ea", Generations: 10, Repeats: 10},
		{Domain: "maze", Method: "ea", Generations: 10, Evaluation: "repeat", Repeats: 1},
		{Domain: "zelda", Method: "ea", Generations: 10, Pipeline: "placement", LockedTiles: []ea.LockedTile{{Tile: 2}}}} {
		if _, err := execute(p); err == nil {
			t.Errorf("%+v accepted", p)
		}
	}
}

// TestFinalQualityMatchesE34 compares the demo with E34's per-seed record, which covers all four WFC
// settings (symmetry 1 or 8, input wrap or not) with 100 generations and held-out WFC seeds 30-59.
func TestFinalQualityMatchesE34(t *testing.T) {
	data, err := os.ReadFile("../../Python/EA/experiments/e34_input_periodic/per_seed.csv")
	if err != nil {
		t.Fatal(err)
	}
	rows, err := csv.NewReader(strings.NewReader(string(data))).ReadAll()
	if err != nil {
		t.Fatal(err)
	}
	wanted := map[string]bool{"maze 8 True ea 0": true, "maze 8 False random 7": true, "maze 1 True random 0": true,
		"maze 1 False ea 7": true, "zelda 8 True ea 0": true, "zelda 1 False random 0": true}
	checked := 0
	for _, row := range rows[1:] {
		domain, symmetry, wrap, method, seed := row[0], row[1], row[2], row[3], row[4]
		if !wanted[strings.Join([]string{domain, symmetry, wrap, method, seed}, " ")] {
			continue
		}
		s, _ := strconv.ParseUint(seed, 10, 64)
		sym, _ := strconv.Atoi(symmetry)
		periodic := wrap == "True"
		run, err := execute(Params{Domain: domain, Method: method, Seed: s, Generations: 100, Symmetry: sym,
			InputPeriodic: &periodic})
		if err != nil {
			t.Fatal(err)
		}
		terminal, _ := strconv.ParseFloat(row[6], 64)
		finalMean, _ := strconv.ParseFloat(row[9], 64)
		successRate, _ := strconv.ParseFloat(row[10], 64)
		qualificationRate, _ := strconv.ParseFloat(row[11], 64)
		criterion := "solvable"
		if domain == "maze" {
			criterion = "connected"
		}
		qualified, present := run.Final.Qualifications[criterion]
		last := run.Generations[len(run.Generations)-1].BestSoFar
		if last.Fitness != terminal || run.Final.Mean != finalMean || run.Final.SuccessRate != successRate ||
			len(run.Final.Scores) != FinalSeeds {
			t.Errorf("%v: search %v final %v success %v, want %v %v %v", row[:5], last.Fitness, run.Final.Mean,
				run.Final.SuccessRate, terminal, finalMean, successRate)
		}
		if !present || float64(qualified)/FinalSeeds != qualificationRate {
			t.Errorf("%v: %s count %v, want rate %v", row[:5], criterion, run.Final.Qualifications, qualificationRate)
		}
		checked++
	}
	if checked != len(wanted) {
		t.Fatalf("checked %d rows, want %d", checked, len(wanted))
	}
}

func TestMazeFinalQualificationUsesConnectedPathAndAllAttempts(t *testing.T) {
	d := ea.Domain{Evaluate: func(_ ea.Genotype, seed uint64, _ wfc.Config) (ea.Evaluation, error) {
		regions, path := 1, 32
		switch seed - FinalSeedStart {
		case 0:
		case 1:
			path = 31
		case 2:
			regions, path = 2, 40
		default:
			return ea.Evaluation{Status: wfc.Contradiction}, nil
		}
		return ea.Evaluation{Status: wfc.Success, Fitness: .5,
			Detail: evaluation.MazeMetadata{Regions: &regions, Path: &path}}, nil
	}}
	final, err := finalQuality("maze", d, ea.Genotype{}, wfc.DefaultConfig())
	if err != nil {
		t.Fatal(err)
	}
	want := map[string]int{"connected": 2, "path_32": 1}
	if !reflect.DeepEqual(final.Qualifications, want) || len(final.Scores) != FinalSeeds || final.SuccessRate != 3.0/FinalSeeds {
		t.Fatalf("got qualifications %v, %d attempts and success rate %v", final.Qualifications, len(final.Scores), final.SuccessRate)
	}
}

func TestZeldaFinalQualificationUsesTheSelectedPipeline(t *testing.T) {
	var floor ea.Genotype
	for i := range floor {
		floor[i] = evaluation.Empty
	}
	for _, tc := range []struct {
		pipeline string
		want     int
	}{{"standard", 0}, {"placement", FinalSeeds}} {
		t.Run(tc.pipeline, func(t *testing.T) {
			d, _, err := domainFor(Params{Domain: "zelda", Pipeline: tc.pipeline})
			if err != nil {
				t.Fatal(err)
			}
			final, err := finalQuality("zelda", d, floor, wfc.DefaultConfig())
			if err != nil {
				t.Fatal(err)
			}
			if qualified, ok := final.Qualifications["solvable"]; !ok || qualified != tc.want || final.SuccessRate != 1 {
				t.Fatalf("got %+v, want %d solvable maps", final, tc.want)
			}
		})
	}
}

func TestZeldaTerms(t *testing.T) {
	run, err := execute(Params{Domain: "zelda", Method: "ea", Generations: 5})
	if err != nil {
		t.Fatal(err)
	}
	for _, g := range run.Generations {
		b := g.BestSoFar
		if b.Entity == nil || b.Play == nil || b.Fitness != float64(0.7**b.Entity)+float64(0.3**b.Play) {
			t.Fatalf("generation %d: fitness %v, entity %v, play %v", g.Generation, b.Fitness, b.Entity, b.Play)
		}
	}
	maze, _ := execute(Params{Domain: "maze", Method: "ea", Generations: 2})
	if maze.Generations[0].BestSoFar.Entity != nil {
		t.Error("Maze best should carry no Zelda terms")
	}
}

func fullLocks(tile int) []ea.LockedTile {
	var locks []ea.LockedTile
	for i := range 16 {
		locks = append(locks, ea.LockedTile{Row: i / 4, Col: i % 4, Tile: tile})
	}
	return locks
}

func TestGenerationComparisonPipelines(t *testing.T) {
	for _, tt := range []struct {
		name, domain, pipeline, status string
		locks                          []ea.LockedTile
		before, after                  bool
		edits                          int
	}{
		{"standard", "zelda", "", "standard", fullLocks(0), false, false, 0},
		{"placement", "zelda", "placement", "ok", fullLocks(1), false, true, 3},
		{"no room", "zelda", "placement", "no_room", fullLocks(0), false, false, 0},
		{"repair capped", "zelda", "repair", "over_budget", fullLocks(2), false, false, 0},
		{"maze wall", "maze", "", "no_floor", fullLocks(0), false, false, 0},
	} {
		t.Run(tt.name, func(t *testing.T) {
			r, err := execute(Params{Domain: tt.domain, Pipeline: tt.pipeline, Method: "ea", Generations: 2, LockedTiles: tt.locks})
			if err != nil {
				t.Fatal(err)
			}
			for _, g := range r.Generations {
				c := g.Comparison
				if c.Status != tt.status || len(c.Changed) != tt.edits || *c.BeforeQualified != tt.before || *c.AfterQualified != tt.after {
					t.Fatalf("unexpected comparison %+v", c)
				}
				if !reflect.DeepEqual(c.Changed, changedCells(c.Original, c.Processed)) {
					t.Fatal("comparison edits do not match the map cells")
				}
				if !reflect.DeepEqual(c.Processed, g.Individuals[g.BestIndex].Level) {
					t.Fatal("comparison did not use the generation winner's processed map")
				}
				if tt.status == "over_budget" && g.Record.Best >= 0 {
					t.Fatal("over-budget repair should test the negative search score")
				}
			}
		})
	}
}

func TestGenerationComparisonForWFCFailure(t *testing.T) {
	result := compareWinner("zelda", ea.Evaluation{Status: wfc.Contradiction})
	if result.Original != nil || result.Processed != nil || result.BeforeQualified != nil ||
		result.AfterQualified != nil || len(result.Changed) != 0 || result.Status != "contradiction" {
		t.Fatalf("WFC failure comparison: %+v", result)
	}
}

func changedCells(before, after [][]int) [][2]int {
	changed := [][2]int{}
	for y, row := range before {
		for x, v := range row {
			if v != after[y][x] {
				changed = append(changed, [2]int{y, x})
			}
		}
	}
	return changed
}

func TestMazeComparisonUsesTheCurrentWinner(t *testing.T) {
	// The fixture (seed 0, symmetry 1) has winners with walls to carve within eight generations.
	r, err := execute(Params{Domain: "maze", Method: "ea", Generations: 8, Symmetry: 1})
	if err != nil {
		t.Fatal(err)
	}
	carved := false
	for _, g := range r.Generations {
		c := g.Comparison
		if !reflect.DeepEqual(c.Original, g.Individuals[g.BestIndex].Level) {
			t.Fatal("original map must come from this generation's winner")
		}
		if len(c.Changed) > 0 {
			carved = true
			for _, pos := range c.Changed {
				if c.Original[pos[0]][pos[1]] != 0 || c.Processed[pos[0]][pos[1]] != 1 {
					t.Fatal("carve may only open walls")
				}
			}
			if score := evaluation.ScoreMaze(c.Processed, 32); score.Regions != 1 {
				t.Fatalf("carved map must be connected: %+v", score)
			}
		}
	}
	if !carved {
		t.Fatal("fixture must contain a winner with walls to carve")
	}
}

func TestExecuteObservedStreamsEveryGeneration(t *testing.T) {
	p := Params{Domain: "zelda", Method: "ea", Seed: 3, Generations: 6}
	var streamed []Generation
	run, err := ExecuteObserved(p, func(g Generation) { streamed = append(streamed, g) })
	if err != nil {
		t.Fatal(err)
	}
	plain, err := execute(p)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(streamed, run.Generations) || !reflect.DeepEqual(run, plain) {
		t.Fatal("streamed generations must equal the run's generations and the unobserved run")
	}
}

// TestEvaluationModesMatchE27 compares repeated and racing searches with E27's per-seed record: the same
// elite, search estimate, held-out quality on WFC seeds 30-59 and generation success.
func TestEvaluationModesMatchE27(t *testing.T) {
	data, err := os.ReadFile("../../Python/EA/experiments/e27_adaptive_reevaluation/per_seed.csv")
	if err != nil {
		t.Fatal(err)
	}
	rows, err := csv.NewReader(strings.NewReader(string(data))).ReadAll()
	if err != nil {
		t.Fatal(err)
	}
	wanted := map[string]bool{"maze 8 k10 0": true, "maze 1 k10 5": true, "maze 8 racing 0": true, "maze 1 racing 3": true,
		"zelda 8 racing 2": true}
	checked := 0
	for _, row := range rows[1:] {
		domain, symmetry, strategy, seed := row[0], row[1], row[2], row[3]
		if !wanted[strings.Join([]string{domain, symmetry, strategy, seed}, " ")] {
			continue
		}
		s, _ := strconv.ParseUint(seed, 10, 64)
		sym, _ := strconv.Atoi(symmetry)
		p := Params{Domain: domain, Method: "ea", Seed: s, Symmetry: sym, Evaluation: "racing", Generations: 50}
		if strategy == "k10" {
			p.Evaluation, p.Repeats, p.Generations = "repeat", 10, 10
		}
		run, err := execute(p)
		if err != nil {
			t.Fatal(err)
		}
		last := run.Generations[len(run.Generations)-1].BestSoFar
		var genotype strings.Builder
		for _, r := range last.Genotype {
			for _, v := range r {
				genotype.WriteString(strconv.Itoa(v))
			}
		}
		fitness, _ := strconv.ParseFloat(row[6], 64)
		final, _ := strconv.ParseFloat(row[7], 64)
		success, _ := strconv.ParseFloat(row[8], 64)
		if run.Evaluations != 1000 || genotype.String() != row[4] || last.Fitness != fitness || run.Final.Mean != final ||
			run.Final.SuccessRate != success {
			t.Errorf("%v: %d calls, elite %s %v, final %v %v; want %s %v, %v %v", row[:4], run.Evaluations, genotype.String(),
				last.Fitness, run.Final.Mean, run.Final.SuccessRate, row[4], fitness, final, success)
		}
		checked++
	}
	if checked != len(wanted) {
		t.Fatalf("checked %d rows, want %d", checked, len(wanted))
	}
}

func TestRacingGenerations(t *testing.T) {
	run, err := execute(Params{Domain: "maze", Method: "ea", Seed: 6, Evaluation: "racing", Generations: 12})
	if err != nil {
		t.Fatal(err)
	}
	if len(run.Generations) != 12 || run.Evaluations != 12*RacingCalls || run.Evaluation != "racing" {
		t.Fatalf("%d generations, %d calls, mode %s", len(run.Generations), run.Evaluations, run.Evaluation)
	}
	for g, gen := range run.Generations {
		winner := gen.Individuals[gen.BestIndex]
		samples := map[string]int{}
		for _, ind := range gen.Individuals {
			samples[fmtGrid(ind.Genotype)] = ind.Samples // duplicate genotypes share their samples
			if ind.Samples < 1 || (ind.Level == nil) != (ind.Status != "success") {
				t.Fatalf("generation %d: individual with %d samples, level %v, status %s", g, ind.Samples, ind.Level != nil, ind.Status)
			}
		}
		total := 0
		for _, n := range samples {
			total += n
		}
		if total != RacingCalls || !reflect.DeepEqual(winner.Genotype, gen.BestSoFar.Genotype) ||
			winner.Fitness != gen.BestSoFar.Fitness || gen.Record.BestSoFar != gen.BestSoFar.Fitness ||
			gen.BestSoFar.Generation > g || !reflect.DeepEqual(gen.Comparison.Original, winner.Level) {
			t.Fatalf("generation %d: %d samples, winner %v (%v), incumbent %v", g, total, winner.Genotype, winner.Fitness, gen.BestSoFar)
		}
		for k, ind := range gen.Individuals {
			if g > 0 && ind.Origin.Kind == "random" || g == 0 && ind.Origin.Kind != "random" ||
				ind.Origin.Kind == "copy" && !reflect.DeepEqual(ind.Genotype, run.Generations[g-1].Individuals[ind.Origin.Parent].Genotype) ||
				ind.Origin.Kind == "elite" && (k != len(gen.Individuals)-1 || !reflect.DeepEqual(ind.Genotype, run.Generations[g-1].BestSoFar.Genotype)) {
				t.Fatalf("generation %d individual %d: origin %+v", g, k, ind.Origin)
			}
		}
	}
}

func fmtGrid(g [][]int) string {
	data, _ := json.Marshal(g)
	return strings.ReplaceAll(string(data), ",", "")
}

func execute(p Params) (Run, error) { return ExecuteObserved(p, nil) }
