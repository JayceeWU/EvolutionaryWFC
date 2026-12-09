package ea

import (
	"fmt"
	"slices"
	"time"

	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

// DirectDomain scores an entire level; its evaluator never calls WFC.
type DirectDomain struct {
	Name     string
	Tiles    []int
	Shape    [2]int
	Evaluate func([][]int) Evaluation
}

type DirectElite struct {
	Genotype   [][]int    `json:"genotype"`
	Fitness    float64    `json:"fitness"`
	Generation int        `json:"generation"`
	Evaluation Evaluation `json:"evaluation"`
}

// DirectResult is a run over full levels.
type DirectResult = RunResult[Config, DirectElite, Record]

type directMetadata struct {
	Status         wfc.Status     `json:"status"`
	Fitness        float64        `json:"fitness"`
	Score          any            `json:"score"`
	ElapsedSeconds float64        `json:"elapsed_seconds"`
	Representation string         `json:"representation"`
	OutputShape    [2]int         `json:"output_shape"`
	Tiles          []int          `json:"tiles"`
	Scoring        map[string]any `json:"scoring"`
}

func cloneGrid(g [][]int) [][]int {
	out := make([][]int, len(g))
	for i := range g {
		out[i] = slices.Clone(g[i])
	}
	return out
}

func levelGrid(flat []int, shape [2]int) [][]int {
	g := make([][]int, shape[0])
	for y := range g {
		g[y] = slices.Clone(flat[y*shape[1] : (y+1)*shape[1]])
	}
	return g
}

func directEvaluation(grid [][]int, fitness float64, score any, start time.Time, tiles []int,
	shape [2]int, scoring map[string]any) Evaluation {
	return Evaluation{wfc.Success, fitness, cloneGrid(grid), directMetadata{wfc.Success, fitness, score,
		time.Since(start).Seconds(), "direct", shape, slices.Clone(tiles), scoring}}
}

func DirectMazeDomain(pathTarget int) (DirectDomain, error) {
	return DirectMazeDomainSized(pathTarget, evaluation.MazeSize)
}

func DirectMazeDomainSized(pathTarget, size int) (DirectDomain, error) {
	if err := evaluation.ValidateMazePathTarget(pathTarget, size); err != nil {
		return DirectDomain{}, err
	}
	shape := [2]int{size, size}
	evaluate := func(level [][]int) Evaluation {
		start := time.Now()
		s := evaluation.ScoreMazeSized(level, pathTarget, size)
		score := map[string]any{"fitness": s.Fitness, "regions": s.Regions, "path": s.Path}
		return directEvaluation(level, s.Fitness, score, start, []int{0, 1}, shape,
			map[string]any{"name": "BinaryProblem.quality formula", "width": size, "height": size,
				"path_target": pathTarget, "failure_fitness": 0.0})
	}
	return DirectDomain{"direct-" + evaluation.MazeDomainName(pathTarget, size), []int{0, 1}, shape, evaluate}, nil
}

// DirectZeldaDomain searches 16x16 levels over tiles, evaluation.ZeldaTiles or evaluation.BenchmarkZeldaTiles.
func DirectZeldaDomain(tiles []int, enemies [2]int, target int) (DirectDomain, error) {
	if err := evaluation.ValidateZeldaScoring(enemies, target); err != nil {
		return DirectDomain{}, err
	}
	tiles = slices.Clone(tiles)
	evaluate := func(level [][]int) Evaluation {
		start := time.Now()
		s := evaluation.ScoreZelda(level, enemies, target)
		return directEvaluation(level, s.Fitness, s, start, tiles, [2]int{16, 16},
			map[string]any{"name": "0.7 * Rentity + 0.3 * Rplay", "enemy_range": enemies,
				"path_target": target, "failure_fitness": 0.0})
	}
	return DirectDomain{fmt.Sprintf("direct-zelda-%dtiles-enemies%dto%d-path%d", len(tiles), enemies[0], enemies[1], target),
		slices.Clone(tiles), [2]int{16, 16}, evaluate}, nil
}

func RunDirect(method string, d DirectDomain, seed uint64, cfg Config) (DirectResult, error) {
	return RunDirectObserved(method, d, seed, cfg, nil)
}

// RunDirectObserved additionally reports the generation and read-only best level after scoring.
func RunDirectObserved(method string, d DirectDomain, seed uint64, cfg Config, observe func(Record, Evaluation)) (DirectResult, error) {
	evaluate := func(g []int, _ uint64, _ wfc.Config) (Evaluation, error) {
		return d.Evaluate(levelGrid(g, d.Shape)), nil
	}
	var hook func(searchSnapshot)
	if observe != nil {
		hook = func(s searchSnapshot) { observe(s.Record, s.Best.Evaluation) }
	}
	r, err := runSearch(method, searchDomain{d.Name, d.Tiles, d.Shape[0] * d.Shape[1], evaluate}, seed, cfg, hook)
	if err != nil {
		return DirectResult{}, err
	}
	return DirectResult{r.Method, r.Domain, r.Seed, r.Config, r.Evaluations, r.Elapsed,
		DirectElite{levelGrid(r.Best.Genotype, d.Shape), r.Best.Fitness, r.Best.Generation, r.Best.Evaluation}, r.History}, nil
}
