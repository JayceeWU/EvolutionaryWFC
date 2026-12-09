package ea

import (
	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

// MazeDomain is Python's maze_domain: 8x8 Maze scored by evaluation.EvaluateMaze.
func MazeDomain(pathTarget int) (Domain, error) {
	return MazeDomainSized(pathTarget, evaluation.MazeSize)
}

func MazeDomainSized(pathTarget, size int) (Domain, error) {
	return fixedDomain(MazeGridDomain(pathTarget, size, [2]int{4, 4}))
}

// ZeldaDomain is Python's zelda_domain: generate once, then score the 16x16 map. tiles is
// evaluation.ZeldaTiles or evaluation.BenchmarkZeldaTiles.
func ZeldaDomain(tiles []int, enemyRange [2]int, pathTarget int) (Domain, error) {
	return fixedDomain(ZeldaGridDomain(tiles, enemyRange, pathTarget, [2]int{4, 4}))
}

func fixedDomain(d GridDomain, err error) (Domain, error) {
	if err != nil {
		return Domain{}, err
	}
	return Domain{d.Name, d.Tiles, func(g Genotype, seed uint64, cfg wfc.Config) (Evaluation, error) {
		return d.Evaluate(g.Grid(), seed, cfg)
	}}, nil
}
