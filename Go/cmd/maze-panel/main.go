// Command maze-panel evaluates selected 4x4 binary inputs across Maze sizes and seeds.
// It reads a JSON array of panels on stdin and writes one JSON object per level to stdout.
package main

import (
	"bufio"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"runtime"
	"sync"

	"github.com/JayceeWU/EWFC/Go/enumerate"
	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

type panel struct {
	Size  int        `json:"size"`
	WFC   wfc.Config `json:"wfc"`
	IDs   []int      `json:"ids"`
	Seeds []uint64   `json:"seeds"`
}

type level struct {
	ID       int        `json:"id"`
	Size     int        `json:"size"`
	Symmetry int        `json:"symmetry"`
	Seed     uint64     `json:"seed"`
	Status   wfc.Status `json:"status"`
	Fitness  float64    `json:"fitness"`
	Regions  *int       `json:"regions"`
	Path     *int       `json:"path"`
}

func run(workers int) error {
	if workers < 1 {
		return fmt.Errorf("-workers must be positive")
	}
	var panels []panel
	if err := json.NewDecoder(os.Stdin).Decode(&panels); err != nil {
		return err
	}
	writer := bufio.NewWriter(os.Stdout)
	encoder := json.NewEncoder(writer)
	for _, p := range panels {
		target := evaluation.DefaultMazePathTarget(p.Size)
		if err := evaluation.ValidateMazePathTarget(target, p.Size); err != nil {
			return err
		}
		for _, id := range p.IDs {
			if id < 0 || id >= enumerate.Count {
				return fmt.Errorf("invalid Maze genotype ID %d", id)
			}
		}
		rows := make([][]level, len(p.IDs))
		failures := make([]error, len(p.IDs))
		jobs := make(chan int)
		var wg sync.WaitGroup
		for range min(workers, len(p.IDs)) {
			wg.Add(1)
			go func() {
				defer wg.Done()
				for j := range jobs {
					id := p.IDs[j]
					genotype := enumerate.Genotype(id)
					for _, seed := range p.Seeds {
						result, err := evaluation.EvaluateMaze(genotype, seed, p.WFC, target, p.Size)
						if err != nil {
							failures[j] = err
							break
						}
						rows[j] = append(rows[j], level{id, p.Size, p.WFC.Symmetry, seed, result.Status,
							result.Fitness, result.Regions, result.Path})
					}
				}
			}()
		}
		for j := range p.IDs {
			jobs <- j
		}
		close(jobs)
		wg.Wait()
		for j, group := range rows {
			if failures[j] != nil {
				return failures[j]
			}
			for _, row := range group {
				if err := encoder.Encode(row); err != nil {
					return err
				}
			}
		}
	}
	return writer.Flush()
}

func main() {
	workers := flag.Int("workers", runtime.GOMAXPROCS(0), "parallel Maze evaluations")
	flag.Parse()
	if err := run(*workers); err != nil {
		fmt.Fprintln(os.Stderr, "maze-panel:", err)
		os.Exit(2)
	}
}
