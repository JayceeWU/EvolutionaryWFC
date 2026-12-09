package ea

import (
	"fmt"
	"slices"

	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

// GridDomain uses a rectangular WFC input.
type GridDomain struct {
	Name     string
	Tiles    []int
	Shape    [2]int // height and width of the genotype
	Evaluate func(grid [][]int, seed uint64, cfg wfc.Config) (Evaluation, error)
}

// MazeGridDomain scores Maze outputs from a rectangular genotype.
func MazeGridDomain(pathTarget, size int, shape [2]int) (GridDomain, error) {
	if err := evaluation.ValidateMazePathTarget(pathTarget, size); err != nil {
		return GridDomain{}, err
	}
	evaluate := func(g [][]int, seed uint64, cfg wfc.Config) (Evaluation, error) {
		e, err := evaluation.EvaluateMaze(g, seed, cfg, pathTarget, size)
		if err != nil {
			return Evaluation{}, err
		}
		return Evaluation{e.Status, e.Fitness, e.WFC.Grid, e.Metadata()}, nil
	}
	return GridDomain{evaluation.MazeDomainName(pathTarget, size), []int{0, 1}, shape, evaluate}, nil
}

// ZeldaGridDomain scores Zelda outputs from a rectangular genotype.
func ZeldaGridDomain(tiles []int, enemyRange [2]int, pathTarget int, shape [2]int) (GridDomain, error) {
	if err := evaluation.ValidateZeldaScoring(enemyRange, pathTarget); err != nil {
		return GridDomain{}, err
	}
	tiles = slices.Clone(tiles)
	evaluate := func(g [][]int, seed uint64, cfg wfc.Config) (Evaluation, error) {
		e, err := evaluation.EvaluateZelda(g, seed, cfg, tiles, enemyRange, pathTarget)
		if err != nil {
			return Evaluation{}, err
		}
		return Evaluation{e.Status, e.Fitness, e.WFC.Grid, e.Metadata()}, nil
	}
	name := fmt.Sprintf("zelda-%dtiles-enemies%dto%d-path%d", len(tiles), enemyRange[0], enemyRange[1], pathTarget)
	return GridDomain{name, slices.Clone(tiles), shape, evaluate}, nil
}

type GridElite struct {
	Genotype   [][]int    `json:"genotype"`
	Fitness    float64    `json:"fitness"`
	Generation int        `json:"generation"`
	Evaluation Evaluation `json:"evaluation"`
}

// GridResult is a run over a rectangular WFC input.
type GridResult = RunResult[Config, GridElite, Record]

// RunGrid uses the same RNG, scoring budgets and search rules as Run on a rectangular WFC genotype.
func RunGrid(method string, d GridDomain, seed uint64, c Config) (GridResult, error) {
	evaluate := func(g []int, seed uint64, cfg wfc.Config) (Evaluation, error) {
		return d.Evaluate(levelGrid(g, d.Shape), seed, cfg)
	}
	r, err := runSearch(method, searchDomain{d.Name, d.Tiles, d.Shape[0] * d.Shape[1], evaluate}, seed, c, nil)
	if err != nil {
		return GridResult{}, err
	}
	best := GridElite{levelGrid(r.Best.Genotype, d.Shape), r.Best.Fitness, r.Best.Generation, r.Best.Evaluation}
	return GridResult{r.Method, r.Domain, r.Seed, r.Config, r.Evaluations, r.Elapsed, best, r.History}, nil
}
