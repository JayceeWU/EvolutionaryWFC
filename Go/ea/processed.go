package ea

import (
	"errors"
	"fmt"
	"slices"
	"strconv"
	"time"

	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/globalfix"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

// processedMetadata has the layout of Python's ProcessedEvaluation.metadata().
type processedMetadata struct {
	Status         wfc.Status             `json:"status"`
	Fitness        float64                `json:"fitness"`
	Score          *evaluation.ZeldaScore `json:"score"`
	ElapsedSeconds float64                `json:"elapsed_seconds"`
	WFC            wfc.Metadata           `json:"wfc"`
	OutputShape    [2]int                 `json:"output_shape"`
	Tiles          []int                  `json:"tiles"`
	Scoring        map[string]any         `json:"scoring"`
	Process        any                    `json:"process"`
	RawGrid        [][]int                `json:"-"` // for the browser comparison, not experiment records
}

// ZeldaProcessing exposes the two maps of an already evaluated Zelda individual and its repair or placement outcome.
// The processed map is Evaluation.Grid. No WFC or processing step is repeated.
func ZeldaProcessing(e Evaluation) (raw [][]int, score *evaluation.ZeldaScore, status string, requiredEdits *int) {
	if m, ok := e.Detail.(processedMetadata); ok {
		switch p := m.Process.(type) {
		case globalfix.RepairMetadata:
			return m.RawGrid, m.Score, p.Status, p.Cost
		case globalfix.PlaceMetadata:
			return m.RawGrid, m.Score, p.Status, nil
		}
	}
	return nil, nil, "", nil
}

// processor scores one generated level after global processing: (fitness, score, scored level, metadata).
type processor func(grid [][]int) (float64, evaluation.ZeldaScore, [][]int, any)

func processedDomain(name string, tiles []int, scoring map[string]any, process processor) Domain {
	evaluate := func(g Genotype, seed uint64, cfg wfc.Config) (Evaluation, error) {
		start := time.Now()
		res, err := wfc.Generate(g.Grid(), evaluation.ZeldaSize, evaluation.ZeldaSize, seed, cfg)
		if err != nil {
			return Evaluation{}, err
		}
		meta := processedMetadata{Status: res.Status, WFC: res.Metadata(),
			OutputShape: [2]int{evaluation.ZeldaSize, evaluation.ZeldaSize}, Tiles: tiles, Scoring: scoring}
		if res.Status != wfc.Success {
			meta.ElapsedSeconds = time.Since(start).Seconds()
			return Evaluation{res.Status, 0, nil, meta}, nil
		}
		fitness, score, level, detail := process(res.Grid)
		meta.Fitness, meta.Score, meta.Process, meta.RawGrid = fitness, &score, detail, res.Grid
		meta.ElapsedSeconds = time.Since(start).Seconds()
		return Evaluation{res.Status, fitness, level, meta}, nil
	}
	return Domain{name, slices.Clone(tiles), evaluate}
}

// ZeldaPlacementDomain is Python's zelda_placement_domain: walls/floor/enemies genotypes, one player, key and
// door placed after generation (globalfix.Place), the paper's score on the result.
func ZeldaPlacementDomain(enemyRange [2]int, pathTarget int) (Domain, error) {
	if err := evaluation.ValidateZeldaScoring(enemyRange, pathTarget); err != nil {
		return Domain{}, err
	}
	scoring := map[string]any{"name": "0.7 * Rentity + 0.3 * Rplay after placement", "enemy_range": enemyRange,
		"path_target": pathTarget, "failure_fitness": 0.0}
	process := func(grid [][]int) (float64, evaluation.ZeldaScore, [][]int, any) {
		placed := globalfix.Place(grid)
		s := evaluation.ScoreZelda(placed.Level, enemyRange, pathTarget)
		return s.Fitness, s, placed.Level, placed.Metadata()
	}
	name := fmt.Sprintf("zelda-placement-enemies%dto%d-path%d", enemyRange[0], enemyRange[1], pathTarget)
	return processedDomain(name, globalfix.PlacementTiles, scoring, process), nil
}

// ZeldaRepairDomain is Python's zelda_repair_domain: score(repaired) - penalty * changed cells, or
// score(raw) - penalty * (limit + 1) when the repair needs more than limit changes.
func ZeldaRepairDomain(enemyRange [2]int, pathTarget, limit int, penalty float64) (Domain, error) {
	if err := evaluation.ValidateZeldaScoring(enemyRange, pathTarget); err != nil {
		return Domain{}, err
	}
	if limit < 0 || penalty < 0 || penalty >= 1 {
		return Domain{}, errors.New("cap must be a nonnegative integer and 0 <= penalty < 1")
	}
	scoring := map[string]any{"name": "0.7 * Rentity + 0.3 * Rplay after repair - penalty * changed cells",
		"enemy_range": enemyRange, "path_target": pathTarget, "repair_cap": limit, "penalty": penalty,
		"failure_fitness": 0.0}
	process := func(grid [][]int) (float64, evaluation.ZeldaScore, [][]int, any) {
		fixed := globalfix.Repair(grid, limit)
		if fixed.Status == "ok" {
			s := evaluation.ScoreZelda(fixed.Level, enemyRange, pathTarget)
			// Explicit conversion keeps the product rounded on its own (no fused multiply-add), as in Python.
			return s.Fitness - float64(penalty*float64(*fixed.Cost)), s, fixed.Level, fixed.Metadata()
		}
		s := evaluation.ScoreZelda(grid, enemyRange, pathTarget)
		return s.Fitness - float64(penalty*float64(limit+1)), s, grid, fixed.Metadata()
	}
	name := fmt.Sprintf("zelda-repair-cap%d-penalty%s-enemies%dto%d-path%d", limit,
		strconv.FormatFloat(penalty, 'g', -1, 64), enemyRange[0], enemyRange[1], pathTarget)
	return processedDomain(name, evaluation.ZeldaTiles, scoring, process), nil
}
