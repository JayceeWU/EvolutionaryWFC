// Command baselines mirrors python -m Python.EA.baselines: the PCG Benchmark authors' ES and GA on WFC
// inputs or direct full levels, with the same output layout as cmd/ea.
package main

import (
	"errors"
	"flag"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"

	"github.com/JayceeWU/EWFC/Go/ea"
	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/internal/cli"
)

func mean(v []float64) float64 {
	s := 0.0
	for _, x := range v {
		s += x
	}
	return s / float64(len(v))
}

func summarize(results []ea.BaselineResult) map[string]any {
	finals, perSeed, elapsed := []float64{}, map[string]float64{}, 0.0
	for _, r := range results {
		finals = append(finals, r.Best.Fitness)
		perSeed[strconv.FormatUint(r.Seed, 10)] = r.Best.Fitness
		elapsed += r.Elapsed.Seconds()
	}
	m := mean(finals)
	variance := 0.0
	for _, f := range finals {
		variance += (f - m) * (f - m)
	}
	var evaluations []int
	var curveMean, curveMedian []float64
	for i, h := range results[0].History {
		column := []float64{}
		for _, r := range results {
			column = append(column, r.History[i].BestSoFar)
		}
		evaluations = append(evaluations, h.Evaluations)
		curveMean, curveMedian = append(curveMean, mean(column)), append(curveMedian, cli.Quantile(slices.Sorted(slices.Values(column)), 0.5))
	}
	return map[string]any{"runs": len(results),
		"final_best": map[string]float64{"mean": m, "median": cli.Quantile(slices.Sorted(slices.Values(finals)), 0.5),
			"std": math.Sqrt(variance / float64(len(finals))), "min": slices.Min(finals), "max": slices.Max(finals)},
		"per_seed_final_best": perSeed, "mean_elapsed_seconds": elapsed / float64(len(results)),
		"curves": map[string]any{"evaluations": evaluations, "best_so_far_mean": curveMean,
			"best_so_far_median": curveMedian}}
}

func run(args []string) error {
	flags := flag.NewFlagSet("baselines", flag.ContinueOnError)
	method := flags.String("method", "both", "es, ga or both")
	domainName := flags.String("domain", "maze", "maze or zelda")
	representation := flags.String("representation", "wfc", "wfc or direct")
	seedRange := flags.String("seed-range", "0:30", "half-open seed range START:STOP")
	c := ea.DefaultBaselineConfig()
	flags.IntVar(&c.Population, "population", c.Population, "ES mu / GA population")
	offspring := flags.Int("offspring", 0, "ES lambda; 0 means the population")
	flags.IntVar(&c.Budget, "budget", c.Budget, "evaluations including the initial population")
	flags.Float64Var(&c.MutationRate, "mutation-rate", c.MutationRate, "per-cell mutation rate")
	flags.Float64Var(&c.CrossoverRate, "crossover-rate", c.CrossoverRate, "GA crossover rate")
	flags.IntVar(&c.Tournament, "tournament", c.Tournament, "GA tournament size")
	flags.Float64Var(&c.Elitism, "elitism", c.Elitism, "GA elite fraction")
	flags.IntVar(&c.WFC.Symmetry, "symmetry", c.WFC.Symmetry, "WFC symmetry 1-8")
	output := flags.String("output", "", "new run directory (required)")
	if err := flags.Parse(args); err != nil {
		return err
	}
	if flags.NArg() != 0 {
		return errors.New("positional arguments are unsupported")
	}
	c.Offspring = *offspring
	if c.Offspring == 0 {
		c.Offspring = c.Population
	}
	if *output == "" {
		return errors.New("-output is required")
	}
	if _, err := os.Stat(*output); err == nil {
		return errors.New("output directory must not exist")
	} else if !errors.Is(err, os.ErrNotExist) {
		return err
	}
	if *representation == "direct" && c.WFC.Symmetry != 1 {
		return errors.New("symmetry does not apply to direct search")
	}
	seeds, err := cli.Seeds(*seedRange)
	if err != nil {
		return err
	}
	methods := []string{*method}
	if *method == "both" {
		methods = []string{"es", "ga"}
	}
	var wfcDomain ea.Domain
	var direct ea.DirectDomain
	switch {
	case *domainName == "maze" && *representation == "wfc":
		wfcDomain, err = ea.MazeDomain(evaluation.PathTarget)
	case *domainName == "maze" && *representation == "direct":
		direct, err = ea.DirectMazeDomain(evaluation.PathTarget)
	case *domainName == "zelda" && *representation == "wfc":
		wfcDomain, err = ea.ZeldaDomain(evaluation.ZeldaTiles, evaluation.EnemyRange, evaluation.ZeldaPathTarget)
	case *domainName == "zelda" && *representation == "direct":
		direct, err = ea.DirectZeldaDomain(evaluation.ZeldaTiles, evaluation.EnemyRange, evaluation.ZeldaPathTarget)
	default:
		return errors.New("-domain must be maze or zelda and -representation wfc or direct")
	}
	if err != nil {
		return err
	}
	name := wfcDomain.Name
	if *representation == "direct" {
		name = direct.Name
	}
	results := map[string][]ea.BaselineResult{}
	for _, m := range methods {
		for _, s := range seeds {
			var r ea.BaselineResult
			if *representation == "direct" {
				r, err = ea.RunBaselineDirect(m, direct, s, c)
			} else {
				r, err = ea.RunBaseline(m, wfcDomain, s, c)
			}
			if err != nil {
				return err
			}
			results[m] = append(results[m], r)
		}
	}
	if err := os.MkdirAll(filepath.Dir(*output), 0o755); err != nil {
		return err
	}
	if err := os.Mkdir(*output, 0o755); err != nil {
		return fmt.Errorf("create output directory: %w", err)
	}
	summaries := map[string]any{}
	for m, rs := range results {
		for _, r := range rs {
			dest := filepath.Join(*output, m, fmt.Sprintf("seed_%d", r.Seed))
			if err := os.MkdirAll(dest, 0o755); err != nil {
				return err
			}
			if err := cli.WriteJSON(filepath.Join(dest, "run.json"), r); err != nil {
				return err
			}
			if r.Best.Evaluation.Grid != nil {
				if err := cli.WriteJSON(filepath.Join(dest, "best_output.json"), r.Best.Evaluation.Grid); err != nil {
					return err
				}
			}
		}
		summaries[m] = summarize(rs)
	}
	summary := map[string]any{"command": strings.Join(append([]string{"go run ./cmd/baselines"}, args...), " "),
		"domain": name, "seeds": seeds, "config": c, "methods": summaries}
	if err := cli.WriteJSON(filepath.Join(*output, "summary.json"), summary); err != nil {
		return err
	}
	for m, s := range summaries {
		fmt.Printf("%s %s median %.4f\n", name, m, s.(map[string]any)["final_best"].(map[string]float64)["median"])
	}
	return nil
}

func main() {
	if err := run(os.Args[1:]); err != nil {
		if errors.Is(err, flag.ErrHelp) {
			return
		}
		fmt.Fprintln(os.Stderr, "baselines:", err)
		os.Exit(2)
	}
}
