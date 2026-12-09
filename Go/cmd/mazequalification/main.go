// Command mazequalification runs E45's three training objectives on the existing Maze EA.
package main

import (
	"encoding/json"
	"fmt"
	"io"
	"os"
	"sync"

	"github.com/JayceeWU/EWFC/Go/ea"
	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

type request struct {
	Objective   string   `json:"objective"`
	Seeds       []uint64 `json:"seeds"`
	Generations int      `json:"generations"`
	Workers     int      `json:"workers"`
}

type record struct {
	Run          ea.Result `json:"run"`
	BestOutput   [][]int   `json:"best_output"`
	TrainingHits int       `json:"training_hits"`
}

type outcome struct {
	record record
	err    error
}

func fitness(objective string, paper float64, qualified bool) float64 {
	hit := 0.0
	if qualified {
		hit = 1
	}
	switch objective {
	case "strict":
		return hit
	case "shaped":
		return 0.9*hit + float64(0.1*paper)
	default:
		return paper
	}
}

func search(req request, seed uint64) (record, error) {
	domain, err := ea.MazeDomain(evaluation.PathTarget)
	if err != nil {
		return record{}, err
	}
	var hits int
	evaluate := domain.Evaluate
	if req.Objective != "paper" {
		domain.Name += "-" + req.Objective
	}
	domain.Evaluate = func(g ea.Genotype, seed uint64, config wfc.Config) (ea.Evaluation, error) {
		e, err := evaluate(g, seed, config)
		if err != nil {
			return e, err
		}
		meta := e.Detail.(evaluation.MazeMetadata)
		qualified := e.Status == wfc.Success && *meta.Regions == 1 && *meta.Path >= evaluation.PathTarget
		if qualified {
			hits++
		}
		e.Fitness = fitness(req.Objective, e.Fitness, qualified)
		if req.Objective != "paper" {
			meta.Fitness = e.Fitness
			meta.Scoring["name"] = "E45 " + req.Objective
			e.Detail = meta
		}
		return e, nil
	}
	c := ea.DefaultConfig()
	c.Generations, c.Repeats = req.Generations, 5
	c.WFC.Symmetry = 8
	result, err := ea.Run("ea", domain, seed, c)
	if err != nil {
		return record{}, err
	}
	return record{Run: result, BestOutput: result.Best.Evaluation.Grid, TrainingHits: hits}, nil
}

func run(input io.Reader, output io.Writer) error {
	var req request
	if err := json.NewDecoder(input).Decode(&req); err != nil {
		return err
	}
	if req.Objective != "paper" && req.Objective != "strict" && req.Objective != "shaped" {
		return fmt.Errorf("objective must be paper, strict or shaped")
	}
	if len(req.Seeds) == 0 || req.Generations < 1 || req.Workers < 1 {
		return fmt.Errorf("supply seeds, a positive number of generations and at least one worker")
	}
	results := make([]outcome, len(req.Seeds))
	jobs := make(chan int)
	var wg sync.WaitGroup
	for range min(req.Workers, len(results)) {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for i := range jobs {
				results[i].record, results[i].err = search(req, req.Seeds[i])
			}
		}()
	}
	for i := range results {
		jobs <- i
	}
	close(jobs)
	wg.Wait()
	records := make([]record, len(results))
	for i, result := range results {
		if result.err != nil {
			return fmt.Errorf("seed %d: %w", req.Seeds[i], result.err)
		}
		records[i] = result.record
	}
	return json.NewEncoder(output).Encode(struct {
		Records []record `json:"records"`
	}{records})
}

func main() {
	if err := run(os.Stdin, os.Stdout); err != nil {
		fmt.Fprintln(os.Stderr, "mazequalification:", err)
		os.Exit(2)
	}
}
