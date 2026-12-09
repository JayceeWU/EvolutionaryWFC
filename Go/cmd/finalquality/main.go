// Command finalquality scores a batch of WFC genotypes on the same generation seeds.
// Input is JSON Lines with domain, genotype and wfc fields. Output is JSON Lines in input order.
package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"regexp"
	"strconv"
	"strings"
	"sync"

	"github.com/JayceeWU/EWFC/Go/ea"
	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/globalfix"
	"github.com/JayceeWU/EWFC/Go/internal/cli"
	"github.com/JayceeWU/EWFC/Go/numpy"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

type request struct {
	Domain   string     `json:"domain"`
	Genotype [][]int    `json:"genotype"`
	WFC      wfc.Config `json:"wfc"`
}

type quality struct {
	Scores         []float64      `json:"scores"`
	Mean           float64        `json:"mean"`
	Std            float64        `json:"std"`
	SuccessRate    float64        `json:"success_rate"`
	Qualifications map[string]int `json:"qualifications"`
	Repair         *repairQuality `json:"repair,omitempty"`
}

type repairQuality struct {
	Cap       int   `json:"cap"`
	Attempted int   `json:"attempted"`
	Costs     []int `json:"costs"` // one cost for each successful repair, including already valid maps
}

var mazePattern = regexp.MustCompile(`^maze(-([0-9]+)x([0-9]+))?-path(\d+)$`)
var zeldaPattern = regexp.MustCompile(`^zelda-(6|8)tiles-enemies(\d+)to(\d+)-path(\d+)$`)

func domain(name string) (ea.GridDomain, error) {
	number := func(digits string) int { // the patterns only capture digits
		n, _ := strconv.Atoi(digits)
		return n
	}
	if parts := mazePattern.FindStringSubmatch(name); parts != nil {
		size := evaluation.MazeSize
		if parts[1] != "" {
			if parts[2] != parts[3] {
				return ea.GridDomain{}, fmt.Errorf("invalid Maze size in %q", name)
			}
			size = number(parts[2])
		}
		return ea.MazeGridDomain(number(parts[4]), size, [2]int{})
	}
	if parts := zeldaPattern.FindStringSubmatch(name); parts != nil {
		tiles := evaluation.ZeldaTiles
		if parts[1] == "6" {
			tiles = evaluation.BenchmarkZeldaTiles
		}
		return ea.ZeldaGridDomain(tiles, [2]int{number(parts[2]), number(parts[3])}, number(parts[4]), [2]int{})
	}
	return ea.GridDomain{}, fmt.Errorf("unsupported WFC domain %q", name)
}

func score(req request, seeds []uint64, repairCap int) (quality, error) {
	d, err := domain(req.Domain)
	if err != nil {
		return quality{}, err
	}
	if err := cli.ValidateGrid(req.Genotype, d.Shape, d.Tiles); err != nil {
		return quality{}, fmt.Errorf("genotype: %w", err)
	}
	scores := make([]float64, len(seeds))
	successes := 0
	counts := map[string]int{"solvable": 0}
	var repairs *repairQuality
	if strings.HasPrefix(d.Name, "maze-") {
		counts = map[string]int{"connected": 0, "path_16": 0, "path_24": 0, "path_32": 0}
	} else if repairCap >= 0 {
		repairs = &repairQuality{Cap: repairCap, Costs: []int{}}
	}
	for i, seed := range seeds {
		result, err := d.Evaluate(req.Genotype, seed, req.WFC)
		if err != nil {
			return quality{}, err
		}
		scores[i] = result.Fitness
		if result.Status == wfc.Success {
			successes++
			countQualifications(result.Detail, counts)
			if repairs != nil {
				repairs.Attempted++
				fixed := globalfix.Repair(result.Grid, repairs.Cap)
				if fixed.Status == "ok" {
					repairs.Costs = append(repairs.Costs, *fixed.Cost)
				}
			}
		}
	}
	return quality{scores, numpy.Mean(scores), numpy.Std(scores), float64(successes) / float64(len(scores)), counts, repairs}, nil
}

func countQualifications(detail any, counts map[string]int) {
	switch meta := detail.(type) {
	case evaluation.MazeMetadata:
		if *meta.Regions == 1 {
			counts["connected"]++
			for _, threshold := range []int{16, 24, 32} {
				if *meta.Path >= threshold {
					counts[fmt.Sprintf("path_%d", threshold)]++
				}
			}
		}
	case evaluation.ZeldaMetadata:
		if meta.Score.StaticallySolvable() {
			counts["solvable"]++
		}
	}
}

func readRequests(input io.Reader) ([]request, error) {
	decoder := json.NewDecoder(input)
	var requests []request
	for {
		var r request
		err := decoder.Decode(&r)
		if errors.Is(err, io.EOF) {
			return requests, nil
		}
		if err != nil {
			return nil, fmt.Errorf("request %d: %w", len(requests)+1, err)
		}
		requests = append(requests, r)
	}
}

func run(args []string, input io.Reader, output io.Writer) error {
	flags := flag.NewFlagSet("finalquality", flag.ContinueOnError)
	span := flags.String("seed-range", "30:60", "half-open WFC generation-seed range START:STOP")
	workers := flags.Int("workers", 1, "number of concurrent evaluations")
	repairCap := flags.Int("zelda-repair-cap", -1, "Zelda qualification after at most this many changed cells (-1 disables)")
	if err := flags.Parse(args); err != nil {
		return err
	}
	seeds, err := cli.Seeds(*span)
	if err != nil {
		return err
	}
	if *workers < 1 || flags.NArg() != 0 {
		return errors.New("-workers must be positive and positional arguments are unsupported")
	}
	if *repairCap < -1 {
		return errors.New("-zelda-repair-cap must be -1 or nonnegative")
	}
	requests, err := readRequests(input)
	if err != nil {
		return err
	}
	type outcome struct {
		result quality
		err    error
	}
	results := make([]outcome, len(requests))
	jobs := make(chan int)
	var wg sync.WaitGroup
	for range min(*workers, len(requests)) {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for i := range jobs {
				results[i].result, results[i].err = score(requests[i], seeds, *repairCap)
			}
		}()
	}
	for i := range requests {
		jobs <- i
	}
	close(jobs)
	wg.Wait()
	for i, r := range results {
		if r.err != nil {
			return fmt.Errorf("request %d: %w", i+1, r.err)
		}
	}
	encoder := json.NewEncoder(output)
	for _, r := range results {
		if err := encoder.Encode(r.result); err != nil {
			return err
		}
	}
	return nil
}

func main() {
	if err := run(os.Args[1:], os.Stdin, os.Stdout); err != nil && !errors.Is(err, flag.ErrHelp) {
		fmt.Fprintln(os.Stderr, "finalquality:", err)
		os.Exit(2)
	}
}
