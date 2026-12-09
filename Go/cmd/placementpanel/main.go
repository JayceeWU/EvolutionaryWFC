// Command placementpanel generates Zelda terrain and applies the same global processor to every map.
package main

import (
	"encoding/json"
	"fmt"
	"io"
	"os"

	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/globalfix"
	"github.com/JayceeWU/EWFC/Go/numpy"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

var panelWFC = wfc.Config{PatternSize: 2, InputPeriodic: true, OutputPeriodic: false, Symmetry: 8, MaxSteps: -1}

type task struct {
	Direct      bool     `json:"direct"`
	Genotype    [][]int  `json:"genotype"`
	UniformSeed *uint64  `json:"uniform_seed"`
	Seeds       []uint64 `json:"seeds"`
}

type result struct {
	Seed      uint64     `json:"seed"`
	Status    wfc.Status `json:"status"`
	Process   string     `json:"process"`
	Solvable  bool       `json:"solvable"`
	Cost      int        `json:"cost"`
	Score     float64    `json:"score"`
	Raw       [][]int    `json:"raw"`
	Placed    [][]int    `json:"placed"`
	ElapsedNS int64      `json:"elapsed_ns"`
	SetupNS   int64      `json:"setup_ns,omitempty"`
	Genotype  [][]int    `json:"genotype,omitempty"`
}

type cell struct{ y, x int }

// directTerrain carves one room per quadrant and connects their centers with a tree of corridors.
func directTerrain(seed uint64) [][]int {
	const size = evaluation.ZeldaSize
	const quadrant = size / 2
	rng := numpy.NewGenerator(seed)
	level := make([][]int, size)
	for y := range level {
		level[y] = make([]int, size)
	}

	offsets := [...]cell{{0, 0}, {0, quadrant}, {quadrant, quadrant}, {quadrant, 0}}
	var centers [len(offsets)]cell
	for i, offset := range offsets {
		height, width := 3+int(rng.Integers(4)), 3+int(rng.Integers(4))
		y := offset.y + 1 + int(rng.Integers(uint64(quadrant-height-1)))
		x := offset.x + 1 + int(rng.Integers(uint64(quadrant-width-1)))
		for row := y; row < y+height; row++ {
			for col := x; col < x+width; col++ {
				level[row][col] = globalfix.Empty
			}
		}
		centers[i] = cell{y + height/2, x + width/2}
	}

	droppedEdge := int(rng.Integers(uint64(len(centers))))
	for i, from := range centers {
		if i == droppedEdge {
			continue
		}
		to := centers[(i+1)%len(centers)]
		bend := cell{from.y, to.x}
		if rng.Integers(2) == 1 {
			bend = cell{to.y, from.x}
		}
		carveSegment(level, from, bend)
		carveSegment(level, bend, to)
	}

	var floors []cell
	for y, row := range level {
		for x, tile := range row {
			if tile == globalfix.Empty {
				floors = append(floors, cell{y, x})
			}
		}
	}
	count := 1 + int(rng.Integers(25))
	for _, index := range rng.Choice(len(floors), count) {
		pos := floors[index]
		level[pos.y][pos.x] = evaluation.Bat + int(rng.Integers(3))
	}
	return level
}

// carveSegment visits an axis-aligned segment including its endpoints.
func carveSegment(level [][]int, from, to cell) {
	for y := min(from.y, to.y); y <= max(from.y, to.y); y++ {
		for x := min(from.x, to.x); x <= max(from.x, to.x); x++ {
			level[y][x] = globalfix.Empty
		}
	}
}

func uniformGenotype(seed uint64) [][]int {
	rng := numpy.NewGenerator(seed)
	tiles := globalfix.PlacementTiles
	genotype := make([][]int, 4)
	for y := range genotype {
		genotype[y] = make([]int, 4)
		for x := range genotype[y] {
			genotype[y][x] = tiles[rng.Integers(uint64(len(tiles)))]
		}
	}
	return genotype
}

func generate(t task, seed uint64) (result, error) {
	start := clockNS()
	r := result{Seed: seed, Status: wfc.Success, Process: "failed"}
	if t.Direct {
		r.Raw = directTerrain(seed)
	} else {
		terrain, err := wfc.Generate(t.Genotype, evaluation.ZeldaSize, evaluation.ZeldaSize, seed, panelWFC)
		if err != nil {
			return result{}, err
		}
		r.Raw, r.Status = terrain.Grid, terrain.Status
	}
	if r.Status == wfc.Success {
		placed := globalfix.Place(r.Raw)
		score := evaluation.ScoreZelda(placed.Level, evaluation.EnemyRange, evaluation.ZeldaPathTarget)
		r.Placed, r.Process, r.Cost, r.Score = placed.Level, placed.Status, placed.Cost, score.Fitness
		r.Solvable = score.StaticallySolvable()
	}
	r.ElapsedNS = clockNS() - start
	return r, nil
}

func run(input io.Reader, output io.Writer) error {
	var tasks []task
	if err := json.NewDecoder(input).Decode(&tasks); err != nil {
		return err
	}
	results := make([][]result, len(tasks))
	for i, t := range tasks {
		var setupNS int64
		if t.UniformSeed != nil {
			start := clockNS()
			t.Genotype = uniformGenotype(*t.UniformSeed)
			setupNS = clockNS() - start
		}
		results[i] = make([]result, len(t.Seeds))
		for j, seed := range t.Seeds {
			r, err := generate(t, seed)
			if err != nil {
				return fmt.Errorf("task %d, seed %d: %w", i, seed, err)
			}
			results[i][j] = r
		}
		if t.UniformSeed != nil {
			results[i][0].SetupNS, results[i][0].Genotype = setupNS, t.Genotype
		}
	}
	return json.NewEncoder(output).Encode(results)
}

func main() {
	if err := run(os.Stdin, os.Stdout); err != nil {
		fmt.Fprintln(os.Stderr, "placementpanel:", err)
		os.Exit(1)
	}
}
