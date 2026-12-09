// Command adaptive mirrors python -m Python.EA.adaptive for E27's two equal-budget strategies.
package main

import (
	"errors"
	"flag"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"sync"

	"github.com/JayceeWU/EWFC/Go/ea"
	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/internal/cli"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

type job struct {
	method string
	seed   uint64
	result ea.AdaptiveResult
	err    error
}

func run(args []string) error {
	flags := flag.NewFlagSet("adaptive", flag.ContinueOnError)
	domainName := flags.String("domain", "maze", "maze or zelda")
	method := flags.String("method", "both", "cumulative, racing or both")
	seedRange := flags.String("seed-range", "0:30", "half-open seed range START:STOP")
	budget := flags.Int("budget", 1000, "raw WFC calls per run, a multiple of 20")
	workers := flags.Int("workers", 1, "parallel independent search runs")
	config := wfc.DefaultConfig()
	flags.IntVar(&config.Symmetry, "symmetry", config.Symmetry, "WFC symmetry 1 or 8")
	output := flags.String("output", "", "new run directory (required)")
	if err := flags.Parse(args); err != nil {
		return err
	}
	if flags.NArg() > 0 || *output == "" || *workers < 1 {
		return errors.New("provide -output, a positive -workers count, and no positional arguments")
	}
	if _, err := os.Stat(*output); !errors.Is(err, os.ErrNotExist) {
		if err != nil {
			return err
		}
		return errors.New("output directory must not exist")
	}
	if config.Symmetry != 1 && config.Symmetry != 8 {
		return errors.New("-symmetry must be 1 or 8")
	}
	c, err := ea.AdaptiveConfig(*budget, config)
	if err != nil {
		return err
	}
	var domain ea.Domain
	switch *domainName {
	case "maze":
		domain, err = ea.MazeDomain(evaluation.PathTarget)
	case "zelda":
		domain, err = ea.ZeldaDomain(evaluation.ZeldaTiles, evaluation.EnemyRange, evaluation.ZeldaPathTarget)
	default:
		return errors.New("-domain must be maze or zelda")
	}
	if err != nil {
		return err
	}
	methods := []string{*method}
	switch *method {
	case "cumulative", "racing":
	case "both":
		methods = []string{"cumulative", "racing"}
	default:
		return errors.New("-method must be cumulative, racing or both")
	}
	seeds, err := cli.Seeds(*seedRange)
	if err != nil {
		return err
	}
	var jobs []job
	for _, m := range methods {
		for _, s := range seeds {
			jobs = append(jobs, job{method: m, seed: s})
		}
	}
	queue := make(chan *job, len(jobs))
	for i := range jobs {
		queue <- &jobs[i]
	}
	close(queue)
	var done sync.WaitGroup
	for range min(*workers, len(jobs)) {
		done.Add(1)
		go func() {
			defer done.Done()
			for j := range queue {
				j.result, j.err = ea.RunAdaptive(j.method, domain, j.seed, *budget, config)
			}
		}()
	}
	done.Wait()
	for _, j := range jobs {
		if j.err != nil {
			return fmt.Errorf("%s seed %d: %w", j.method, j.seed, j.err)
		}
	}
	if err := os.MkdirAll(filepath.Dir(*output), 0o755); err != nil {
		return err
	}
	if err := os.Mkdir(*output, 0o755); err != nil {
		return err
	}
	finals := map[string]map[uint64]float64{}
	for _, m := range methods {
		finals[m] = map[uint64]float64{}
	}
	for _, j := range jobs {
		dest := filepath.Join(*output, j.method, fmt.Sprintf("seed_%d", j.seed))
		if err := os.MkdirAll(dest, 0o755); err != nil {
			return err
		}
		if err := cli.WriteJSON(filepath.Join(dest, "run.json"), j.result); err != nil {
			return err
		}
		finals[j.method][j.seed] = j.result.Best.Fitness
	}
	summaries := map[string]any{}
	for m, values := range finals {
		summaries[m] = map[string]any{"runs": len(values), "per_seed_final_best": values}
	}
	return cli.WriteJSON(filepath.Join(*output, "summary.json"), map[string]any{
		"command": strings.Join(append([]string{"go run ./cmd/adaptive"}, args...), " "),
		"domain":  domain.Name, "seeds": seeds, "config": c, "budget": *budget, "methods": summaries,
	})
}

func main() {
	if err := run(os.Args[1:]); err != nil && !errors.Is(err, flag.ErrHelp) {
		fmt.Fprintln(os.Stderr, "adaptive:", err)
		os.Exit(2)
	}
}
