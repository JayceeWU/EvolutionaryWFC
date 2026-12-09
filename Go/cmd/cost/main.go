// Command cost times in-memory search, scoring and level qualification for E26.
package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"time"

	"github.com/JayceeWU/EWFC/Go/ea"
	"github.com/JayceeWU/EWFC/Go/enumerate"
	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/globalfix"
	"github.com/JayceeWU/EWFC/Go/internal/cli"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

type sample struct {
	Level [][]int `json:"level"`
	Seed  uint64  `json:"seed"`
}

type job struct {
	Name       string   `json:"name"`
	Stage      string   `json:"stage"`
	Domain     string   `json:"domain"`
	Pipeline   string   `json:"pipeline"`
	Method     string   `json:"method"`
	Preset     string   `json:"preset"`
	Symmetry   int      `json:"symmetry"`
	Population int      `json:"population"`
	Budget     int      `json:"budget"`
	Repeats    int      `json:"repeats"`
	Samples    []sample `json:"samples"`
	SearchSeed []uint64 `json:"search_seeds"`
	IDs        []int    `json:"ids"`
	Seeds      []uint64 `json:"seeds"`
}

type timing struct {
	Name         string    `json:"name"`
	Seconds      []float64 `json:"seconds"`
	CallsPerPass int       `json:"calls_per_pass"`
}

func (j job) config() wfc.Config {
	c := wfc.DefaultConfig()
	if j.Symmetry != 0 {
		c.Symmetry = j.Symmetry
	}
	return c
}

var enemies = evaluation.EnemyRange

func (j job) searchDomain() (ea.Domain, error) {
	if j.Domain == "maze" {
		return ea.MazeDomain(evaluation.PathTarget)
	}
	switch j.Preset {
	case "placement":
		return ea.ZeldaPlacementDomain(enemies, evaluation.ZeldaPathTarget)
	case "repair_aware":
		return ea.ZeldaRepairDomain(enemies, evaluation.ZeldaPathTarget, 32, .01)
	default:
		return ea.ZeldaDomain(evaluation.ZeldaTiles, enemies, evaluation.ZeldaPathTarget)
	}
}

func (j job) directDomain() (ea.DirectDomain, error) {
	if j.Domain == "maze" {
		return ea.DirectMazeDomain(evaluation.PathTarget)
	}
	return ea.DirectZeldaDomain(evaluation.ZeldaTiles, enemies, evaluation.ZeldaPathTarget)
}

func checkLevel(domain, pipeline string, level [][]int) bool {
	if pipeline == "placement" {
		placed := globalfix.Place(level)
		if placed.Status != "ok" {
			return false
		}
		level = placed.Level
	} else if pipeline == "repair8" {
		fixed := globalfix.Repair(level, 8)
		if fixed.Status != "ok" {
			return false
		}
		level = fixed.Level
	} else if pipeline == "carve" {
		var cost *int
		level, cost = globalfix.CarveMaze(level)
		if cost == nil {
			return false
		}
	} else if pipeline == "fill" {
		var cost *int
		level, cost = globalfix.FillMaze(level)
		if cost == nil {
			return false
		}
	}
	if domain == "maze" {
		return evaluation.ScoreMaze(level, evaluation.PathTarget).Regions == 1
	}
	return globalfix.Solvable(level)
}

func setupSearch(j job) (func(uint64) ([][]int, error), error) {
	cfg := ea.DefaultConfig()
	if j.Population < 1 || j.Repeats < 1 || j.Budget < j.Population ||
		j.Budget%(j.Population*j.Repeats) != 0 || len(j.SearchSeed) == 0 {
		return nil, errors.New("invalid search budget or seed list")
	}
	cfg.Population, cfg.Generations = j.Population, j.Budget/(j.Population*j.Repeats)
	cfg.Repeats, cfg.WFC = j.Repeats, j.config()
	base := ea.DefaultBaselineConfig()
	base.Population, base.Offspring, base.Budget, base.WFC = j.Population, j.Population, j.Budget, cfg.WFC
	direct := j.Symmetry == 0
	useBaseline := j.Method == "ga" || j.Method == "es"
	if direct {
		d, err := j.directDomain()
		if err != nil {
			return nil, err
		}
		if useBaseline {
			return func(seed uint64) ([][]int, error) {
				r, err := ea.RunBaselineDirect(j.Method, d, seed, base)
				return r.Best.Genotype, err
			}, nil
		}
		return func(seed uint64) ([][]int, error) {
			r, err := ea.RunDirect(j.Method, d, seed, cfg)
			return r.Best.Genotype, err
		}, nil
	}
	d, err := j.searchDomain()
	if err != nil {
		return nil, err
	}
	if useBaseline {
		return func(seed uint64) ([][]int, error) {
			r, err := ea.RunBaseline(j.Method, d, seed, base)
			return r.Best.Genotype, err
		}, nil
	}
	return func(seed uint64) ([][]int, error) {
		r, err := ea.Run(j.Method, d, seed, cfg)
		return r.Best.Genotype.Grid(), err
	}, nil
}

func operation(j job) (func(int) error, int, error) {
	switch j.Stage {
	case "search":
		search, err := setupSearch(j)
		if err != nil {
			return nil, 0, err
		}
		return func(pass int) error {
			level, err := search(j.SearchSeed[pass%len(j.SearchSeed)])
			if err == nil && j.Symmetry == 0 {
				checkLevel(j.Domain, "raw", level)
			}
			return err
		}, 1, nil
	case "enumerate":
		return func(int) error {
			_, err := enumerate.Run(j.IDs, j.Seeds, j.config(), evaluation.PathTarget, 1)
			return err
		}, len(j.IDs), nil
	case "score", "attempt":
	default:
		return nil, 0, fmt.Errorf("unknown stage %q", j.Stage)
	}
	d, err := j.searchDomain()
	if err != nil {
		return nil, 0, err
	}
	direct, err := j.directDomain()
	if err != nil {
		return nil, 0, err
	}
	shape, tiles := [2]int{4, 4}, d.Tiles
	if j.Stage == "score" && j.Symmetry == 0 {
		shape, tiles = direct.Shape, direct.Tiles
	}
	for i, sample := range j.Samples {
		if err := cli.ValidateGrid(sample.Level, shape, tiles); err != nil {
			return nil, 0, fmt.Errorf("sample %d: %w", i, err)
		}
	}
	size := direct.Shape[0]
	return func(int) error {
		for _, s := range j.Samples {
			if j.Stage == "score" {
				if j.Symmetry == 0 {
					direct.Evaluate(s.Level)
					continue
				}
				var g ea.Genotype
				for y := range 4 {
					copy(g[y*4:], s.Level[y])
				}
				if _, err := d.Evaluate(g, s.Seed, j.config()); err != nil {
					return err
				}
				continue
			}
			result, err := wfc.Generate(s.Level, size, size, s.Seed, j.config())
			if err != nil {
				return err
			}
			if result.Status == wfc.Success && !checkLevel(j.Domain, "raw", result.Grid) && j.Pipeline != "raw" {
				checkLevel(j.Domain, j.Pipeline, result.Grid)
			}
		}
		return nil
	}, len(j.Samples), nil
}

func run(repetitions int) error {
	if repetitions < 1 {
		return errors.New("repetitions must be positive")
	}
	var jobs []job
	if err := json.NewDecoder(os.Stdin).Decode(&jobs); err != nil {
		return err
	}
	out := json.NewEncoder(os.Stdout)
	for i, j := range jobs {
		if j.Domain != "maze" && j.Domain != "zelda" {
			return fmt.Errorf("%s: expected a Maze or Zelda domain", j.Name)
		}
		f, n, err := operation(j)
		if err != nil {
			return fmt.Errorf("%s: %w", j.Name, err)
		}
		if n == 0 {
			return fmt.Errorf("%s: empty job", j.Name)
		}
		warmup := time.Now()
		if err := f(repetitions); err != nil {
			return fmt.Errorf("%s warm-up: %w", j.Name, err)
		}
		batches := 1
		if j.Stage == "score" || j.Stage == "attempt" {
			// Group short operations so the Windows clock resolves their
			// duration. Each pass still uses the same fixed samples.
			batches = min(1024, 1+int(20*time.Millisecond/max(time.Since(warmup), time.Microsecond)))
		}
		t := timing{Name: j.Name, CallsPerPass: n * batches}
		for k := range repetitions {
			start := time.Now()
			for range batches {
				if err := f(k); err != nil {
					return fmt.Errorf("%s: %w", j.Name, err)
				}
			}
			elapsed := time.Since(start).Seconds()
			t.Seconds = append(t.Seconds, elapsed)
		}
		if err := out.Encode(t); err != nil {
			return err
		}
		fmt.Fprintf(os.Stderr, "%d/%d %s\n", i+1, len(jobs), j.Name)
	}
	return nil
}

func main() {
	repetitions := flag.Int("repetitions", 5, "timed passes after one warm-up")
	flag.Parse()
	if err := run(*repetitions); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
