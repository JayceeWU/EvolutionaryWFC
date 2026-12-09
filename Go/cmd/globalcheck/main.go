// Command globalcheck replays E20/E21 generation seeds and checks the repaired levels.
// It reads a JSON array of exemplars from stdin and returns one result array per exemplar.
package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"sync"
	"sync/atomic"

	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/globalfix"
	"github.com/JayceeWU/EWFC/Go/internal/cli"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

type exemplar struct {
	Domain   string     `json:"domain"`
	Genotype [][]int    `json:"genotype"`
	Config   wfc.Config `json:"wfc"`
	Seeds    []uint64   `json:"seeds"`
	Level    [][]int    `json:"level"`
}

type result struct {
	Status     wfc.Status `json:"status"`
	RawScore   float64    `json:"raw_score"`
	Regions    int        `json:"regions"`
	Path       int        `json:"path"`
	CarveCost  *int       `json:"carve_cost"`
	FillCost   *int       `json:"fill_cost"`
	CarveScore float64    `json:"carve_score"`
	FillScore  float64    `json:"fill_score"`
	CarvePath  *int       `json:"carve_path"`
	FillPath   *int       `json:"fill_path"`
	Process    string     `json:"process"`
	Cost       *int       `json:"cost"`
	Score      float64    `json:"score"`
	Play       float64    `json:"play"`
	Solvable   bool       `json:"solvable"`
	Violations int        `json:"violations"`
}

func key(level [][]int) string {
	cells := make([]byte, 0, len(level)*len(level[0]))
	for _, row := range level {
		for _, tile := range row {
			cells = append(cells, byte(tile))
		}
	}
	return string(cells)
}

func mazeResult(level [][]int) result {
	raw := evaluation.ScoreMaze(level, evaluation.PathTarget)
	fixed := globalfix.RepairMaze(level)
	r := result{Status: wfc.Success, RawScore: raw.Fitness, Regions: raw.Regions, Path: raw.Path,
		CarveCost: fixed.CarveCost, FillCost: fixed.FillCost, CarveScore: raw.Fitness, FillScore: raw.Fitness}
	if fixed.CarveCost != nil {
		carved := evaluation.ScoreMaze(fixed.CarveLevel, evaluation.PathTarget)
		filled := evaluation.ScoreMaze(fixed.FillLevel, evaluation.PathTarget)
		r.CarveScore, r.FillScore = carved.Fitness, filled.Fitness
		r.CarvePath, r.FillPath = &carved.Path, &filled.Path
	}
	return r
}

func zeldaResult(level [][]int, patterns map[[4]int]bool) result {
	fixed := globalfix.Repair(level, evaluation.ZeldaSize*evaluation.ZeldaSize)
	final := level
	if fixed.Status == "ok" {
		final = fixed.Level
	}
	score := evaluation.ScoreZelda(final, evaluation.EnemyRange, evaluation.ZeldaPathTarget)
	solvable := score.StaticallySolvable()
	violations := 0
	if patterns != nil {
		for y := range len(final) - 1 {
			for x := range len(final[y]) - 1 {
				window := [4]int{final[y][x], final[y][x+1], final[y+1][x], final[y+1][x+1]}
				if !patterns[window] {
					violations++
				}
			}
		}
	}
	return result{Status: wfc.Success, Process: fixed.Status, Cost: fixed.Cost,
		Score: score.Fitness, Play: score.Play, Solvable: solvable, Violations: violations}
}

func replay(ex exemplar) ([]result, error) {
	var size int
	var tiles []int
	var inspect func([][]int) result
	switch ex.Domain {
	case "maze":
		size, inspect = evaluation.MazeSize, mazeResult
		tiles = []int{0, 1}
	case "zelda":
		size = evaluation.ZeldaSize
		tiles = evaluation.ZeldaTiles
		var patterns map[[4]int]bool
		if ex.Level == nil {
			if ex.Config.PatternSize != 2 {
				return nil, errors.New("Zelda replay expects 2x2 patterns")
			}
			catalog, err := wfc.BuildCatalog(ex.Genotype, ex.Config)
			if err != nil {
				return nil, err
			}
			patterns = make(map[[4]int]bool, len(catalog.Patterns))
			for _, pattern := range catalog.Patterns {
				patterns[[4]int(pattern)] = true
			}
		}
		inspect = func(level [][]int) result { return zeldaResult(level, patterns) }
	default:
		return nil, fmt.Errorf("unknown domain %q", ex.Domain)
	}
	if ex.Level != nil {
		if err := cli.ValidateGrid(ex.Level, [2]int{size, size}, tiles); err != nil {
			return nil, fmt.Errorf("level: %w", err)
		}
		return []result{inspect(ex.Level)}, nil
	}
	if err := cli.ValidateGrid(ex.Genotype, [2]int{}, tiles); err != nil {
		return nil, fmt.Errorf("genotype: %w", err)
	}
	results := make([]result, 0, len(ex.Seeds))
	cache := make(map[string]result)
	for _, seed := range ex.Seeds {
		generated, err := wfc.Generate(ex.Genotype, size, size, seed, ex.Config)
		if err != nil {
			return nil, err
		}
		if generated.Status != wfc.Success {
			results = append(results, result{Status: generated.Status, Process: "failed"})
			continue
		}
		gridKey := key(generated.Grid)
		r, found := cache[gridKey]
		if !found {
			r = inspect(generated.Grid)
			cache[gridKey] = r
		}
		results = append(results, r)
	}
	return results, nil
}

func run(workers int) error {
	if workers < 1 {
		return errors.New("workers must be positive")
	}
	var tasks []exemplar
	if err := json.NewDecoder(os.Stdin).Decode(&tasks); err != nil {
		return err
	}
	results, errs := make([][]result, len(tasks)), make([]error, len(tasks))
	queue := make(chan int)
	var wg sync.WaitGroup
	var completed atomic.Int64
	for range workers {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for i := range queue {
				results[i], errs[i] = replay(tasks[i])
				if n := completed.Add(1); n%100 == 0 || n == int64(len(tasks)) {
					fmt.Fprintf(os.Stderr, "Checked %d/%d exemplars\n", n, len(tasks))
				}
			}
		}()
	}
	for i := range tasks {
		queue <- i
	}
	close(queue)
	wg.Wait()
	for i, err := range errs {
		if err != nil {
			return fmt.Errorf("exemplar %d: %w", i, err)
		}
	}
	return json.NewEncoder(os.Stdout).Encode(results)
}

func main() {
	workers := flag.Int("workers", 1, "parallel exemplar workers")
	flag.Parse()
	if err := run(*workers); err != nil {
		fmt.Fprintln(os.Stderr, "globalcheck:", err)
		os.Exit(1)
	}
}
