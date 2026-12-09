// Command ea mirrors python -m Python.EA for Maze and Zelda.
package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"math"
	"os"
	"path/filepath"
	"runtime"
	"slices"
	"strconv"
	"strings"
	"time"

	"github.com/JayceeWU/EWFC/Go/ea"
	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/internal/cli"
)

var labels = map[string]string{"ea": "Evolutionary Search", "random": "Random Search"}

func parseSeeds(single uint64, span string) ([]uint64, error) {
	if span == "" {
		return []uint64{single}, nil
	}
	return cli.Seeds(span)
}

func parseGenotypeSize(text string) ([2]int, error) {
	height, width, rectangular := strings.Cut(strings.ToLower(text), "x")
	if !rectangular {
		width = height
	}
	h, hErr := strconv.Atoi(strings.TrimSpace(height))
	w, wErr := strconv.Atoi(strings.TrimSpace(width))
	if hErr != nil || wErr != nil || h < 1 || w < 1 {
		return [2]int{}, errors.New("genotype size must be S or HxW with positive dimensions")
	}
	return [2]int{h, w}, nil
}

func mean(v []float64) float64 {
	s := 0.0
	for _, x := range v {
		s += x
	}
	return s / float64(len(v))
}

// recordedRun keeps complete JSON while giving both representations the same summary path.
type recordedRun struct {
	Seed    uint64
	Fitness float64
	Grid    [][]int
	History []ea.Record
	Elapsed time.Duration
	Data    json.RawMessage
}

// summarize mirrors the per-method block of Python.EA's summary.json.
func summarize(results []recordedRun) map[string]any {
	finals, perSeed, success, elapsed := []float64{}, map[string]float64{}, []float64{}, 0.0
	for _, r := range results {
		finals = append(finals, r.Fitness)
		perSeed[strconv.FormatUint(r.Seed, 10)] = r.Fitness
		for _, h := range r.History {
			success = append(success, h.SuccessRate)
		}
		elapsed += r.Elapsed.Seconds()
	}
	m := mean(finals)
	variance := 0.0
	for _, f := range finals {
		variance += (f - m) * (f - m)
	}
	curves := map[string][]float64{}
	for g := range results[0].History {
		column, best, avg := []float64{}, []float64{}, []float64{}
		for _, r := range results {
			column, best, avg = append(column, r.History[g].BestSoFar), append(best, r.History[g].Best), append(avg, r.History[g].Mean)
		}
		curves["best_so_far_mean"] = append(curves["best_so_far_mean"], mean(column))
		sorted := slices.Sorted(slices.Values(column))
		curves["best_so_far_median"] = append(curves["best_so_far_median"], cli.Quantile(sorted, 0.5))
		curves["best_so_far_q25"] = append(curves["best_so_far_q25"], cli.Quantile(sorted, 0.25))
		curves["best_so_far_q75"] = append(curves["best_so_far_q75"], cli.Quantile(sorted, 0.75))
		curves["best_so_far_seed0"] = append(curves["best_so_far_seed0"], column[0])
		curves["generation_best_mean"] = append(curves["generation_best_mean"], mean(best))
		curves["generation_mean_mean"] = append(curves["generation_mean_mean"], mean(avg))
	}
	return map[string]any{"runs": len(results),
		"final_best": map[string]float64{"mean": m, "median": cli.Quantile(slices.Sorted(slices.Values(finals)), 0.5),
			"std": math.Sqrt(variance / float64(len(finals))), "min": slices.Min(finals), "max": slices.Max(finals)},
		"per_seed_final_best": perSeed, "mean_success_rate": mean(success),
		"mean_elapsed_seconds": elapsed / float64(len(results)), "curves": curves}
}

func run(args []string) error {
	flags := flag.NewFlagSet("ea", flag.ContinueOnError)
	method := flags.String("method", "both", "ea, random or both")
	domainName := flags.String("domain", "maze", "maze, zelda, zelda-placement (entities placed after generation) "+
		"or zelda-repair (repair in the loop)")
	repairCap := flags.Int("repair-cap", 32, "zelda-repair: most changed cells")
	repairPenalty := flags.Float64("repair-penalty", 0.01, "zelda-repair: fitness per changed cell")
	representation := flags.String("representation", "wfc", "wfc or direct")
	tileCount := flags.Int("tiles", 8, "Zelda tileset: 8 (paper) or 6 (Benchmark)")
	enemySpan := flags.String("enemy-range", "1:25", "Zelda full-reward enemy range LOW:HIGH")
	seed := flags.Uint64("seed", 0, "seed for a single run")
	seedRange := flags.String("seed-range", "", "half-open seed range START:STOP, e.g. 0:30")
	size := flags.Int("size", evaluation.MazeSize, "Maze output width and height")
	pathTarget := flags.Int("path-target", 0, "path target; defaults to half the level area for Maze, 128 for Zelda")
	cfg := ea.DefaultConfig()
	flags.IntVar(&cfg.Population, "population", cfg.Population, "individuals per generation")
	flags.IntVar(&cfg.Generations, "generations", cfg.Generations, "generations per run")
	flags.IntVar(&cfg.Tournament, "tournament", cfg.Tournament, "tournament size")
	flags.IntVar(&cfg.MinMutations, "min-mutations", cfg.MinMutations, "minimum candidate mutations")
	flags.IntVar(&cfg.MaxMutations, "max-mutations", cfg.MaxMutations, "maximum candidate mutations")
	flags.Float64Var(&cfg.StdReference, "std-reference", cfg.StdReference,
		"fitness standard deviation at which the candidate mutation count saturates")
	flags.StringVar(&cfg.MutationCountRule, "mutation-count-rule", cfg.MutationCountRule, "inverse-std or direct-std")
	flags.Float64Var(&cfg.PDecay, "p-decay", cfg.PDecay, "multiplier for a downward p update")
	flags.Float64Var(&cfg.PMin, "p-min", cfg.PMin, "minimum per-candidate mutation probability")
	flags.Float64Var(&cfg.PMax, "p-max", cfg.PMax, "maximum per-candidate mutation probability")
	flags.StringVar(&cfg.PAdaptationRule, "p-adaptation-rule", cfg.PAdaptationRule,
		"best-so-far, generation-best or reverse-best-so-far")
	flags.BoolVar(&cfg.CacheUnchanged, "cache-unchanged", cfg.CacheUnchanged,
		"E42: children identical to their parent reuse its evaluation instead of a new generation")
	flags.BoolVar(&cfg.TournamentReplacement, "tournament-replacement", cfg.TournamentReplacement,
		"E42: draw tournament entrants with replacement")
	flags.StringVar(&cfg.RandomKeepBest, "random-keep-best", "none",
		"E42: random search carries its best input: none, cached or reevaluate")
	flags.IntVar(&cfg.Repeats, "repeats", cfg.Repeats,
		"evaluations averaged per individual and generation; budget = population * generations * repeats")
	flags.BoolVar(&cfg.WFC.InputPeriodic, "input-periodic", cfg.WFC.InputPeriodic, "wrap around when extracting WFC patterns")
	flags.BoolVar(&cfg.WFC.OutputPeriodic, "output-periodic", cfg.WFC.OutputPeriodic, "wrap around the WFC output")
	genotypeSize := flags.String("genotype-size", "4", "WFC input shape S or HxW (default 4x4)")
	flags.IntVar(&cfg.WFC.PatternSize, "pattern-size", cfg.WFC.PatternSize, "square WFC pattern size")
	flags.IntVar(&cfg.WFC.Symmetry, "symmetry", cfg.WFC.Symmetry, "WFC symmetry 1-8")
	flags.IntVar(&cfg.WFC.MaxSteps, "max-steps", cfg.WFC.MaxSteps, "WFC collapse limit; negative means none")
	output := flags.String("output", "", "new run directory (required); existing directories are rejected")
	if err := flags.Parse(args); err != nil {
		return err
	}
	if *representation != "wfc" && *representation != "direct" {
		return errors.New("-representation must be wfc or direct")
	}
	explicitWFC := false
	flags.Visit(func(f *flag.Flag) {
		if slices.Contains([]string{"input-periodic", "output-periodic", "genotype-size", "pattern-size", "symmetry", "max-steps"}, f.Name) {
			explicitWFC = true
		}
	})
	if *representation == "direct" && explicitWFC {
		return errors.New("explicit WFC settings are not applicable to direct search")
	}
	if flags.NArg() != 0 {
		return errors.New("unexpected positional arguments")
	}

	if *output == "" {
		return errors.New("-output is required")
	}
	if *method != "ea" && *method != "random" && *method != "both" {
		return errors.New("-method must be ea, random or both")
	}
	processed := *domainName == "zelda-placement" || *domainName == "zelda-repair"
	shape, err := parseGenotypeSize(*genotypeSize)
	if err != nil {
		return err
	}
	shaped := shape != [2]int{4, 4}
	if processed && shaped {
		return errors.New("processed Zelda domains require a 4x4 genotype")
	}
	if processed && (*representation == "direct" || *tileCount != 8) {
		return errors.New("-domain " + *domainName + " uses WFC with its own tileset; drop -representation/-tiles")
	}
	if *domainName != "maze" && *domainName != "zelda" && !processed {
		return errors.New("-domain must be maze, zelda, zelda-placement or zelda-repair")
	}
	if *tileCount != 6 && *tileCount != 8 {
		return errors.New("-tiles must be 8 or 6")
	}
	low, high, ok := strings.Cut(*enemySpan, ":")
	lo, err1 := strconv.Atoi(low)
	hi, err2 := strconv.Atoi(high)
	if !ok || err1 != nil || err2 != nil {
		return errors.New("-enemy-range must be LOW:HIGH")
	}
	enemyRange := [2]int{lo, hi}
	if cfg.Repeats < 1 {
		return errors.New("-repeats must be a positive integer")
	}
	if _, err := os.Stat(*output); err == nil {
		return errors.New("output directory must not exist")
	} else if !errors.Is(err, os.ErrNotExist) {
		return err
	}
	targetGiven, sizeGiven := false, false
	flags.Visit(func(f *flag.Flag) {
		if f.Name == "path-target" {
			targetGiven = true
		}
		if f.Name == "size" {
			sizeGiven = true
		}
	})
	if sizeGiven && *domainName != "maze" {
		return errors.New("-size applies only to Maze")
	}
	if !targetGiven {
		if *domainName == "maze" {
			*pathTarget = evaluation.DefaultMazePathTarget(*size)
		} else {
			*pathTarget = evaluation.ZeldaPathTarget
		}
	}
	methods := []string{*method}
	if *method == "both" {
		methods = []string{"ea", "random"}
	}
	seeds, err := parseSeeds(*seed, *seedRange)
	if err != nil {
		return err
	}
	var domain ea.Domain
	var gridDomain ea.GridDomain
	var direct ea.DirectDomain
	var name string
	if *domainName == "zelda-placement" {
		domain, err = ea.ZeldaPlacementDomain(enemyRange, *pathTarget)
	} else if *domainName == "zelda-repair" {
		domain, err = ea.ZeldaRepairDomain(enemyRange, *pathTarget, *repairCap, *repairPenalty)
	} else if *domainName == "maze" {
		if *representation == "direct" {
			direct, err = ea.DirectMazeDomainSized(*pathTarget, *size)
		} else if shaped {
			gridDomain, err = ea.MazeGridDomain(*pathTarget, *size, shape)
		} else {
			domain, err = ea.MazeDomainSized(*pathTarget, *size)
		}
	} else {
		tiles := evaluation.ZeldaTiles
		if *tileCount == 6 {
			tiles = evaluation.BenchmarkZeldaTiles
		}
		if *representation == "direct" {
			direct, err = ea.DirectZeldaDomain(tiles, enemyRange, *pathTarget)
		} else if shaped {
			gridDomain, err = ea.ZeldaGridDomain(tiles, enemyRange, *pathTarget, shape)
		} else {
			domain, err = ea.ZeldaDomain(tiles, enemyRange, *pathTarget)
		}
	}
	if err != nil {
		return err
	}
	name = domain.Name
	if *representation == "direct" {
		name = direct.Name
	} else if shaped {
		name = gridDomain.Name
	}

	start := time.Now()
	results := map[string][]recordedRun{}
	for _, m := range methods {
		for _, s := range seeds {
			var packed recordedRun
			if *representation == "direct" {
				r, e := ea.RunDirect(m, direct, s, cfg)
				if e != nil {
					return e
				}
				data, e := json.Marshal(r)
				if e != nil {
					return e
				}
				packed = recordedRun{r.Seed, r.Best.Fitness, r.Best.Evaluation.Grid, r.History, r.Elapsed, data}
			} else if shaped {
				r, e := ea.RunGrid(m, gridDomain, s, cfg)
				if e != nil {
					return e
				}
				data, e := json.Marshal(r)
				if e != nil {
					return e
				}
				packed = recordedRun{r.Seed, r.Best.Fitness, r.Best.Evaluation.Grid, r.History, r.Elapsed, data}
			} else {
				r, e := ea.Run(m, domain, s, cfg)
				if e != nil {
					return e
				}
				data, e := json.Marshal(r)
				if e != nil {
					return e
				}
				packed = recordedRun{r.Seed, r.Best.Fitness, r.Best.Evaluation.Grid, r.History, r.Elapsed, data}
			}
			results[m] = append(results[m], packed)
		}
	}
	if err := os.MkdirAll(filepath.Dir(*output), 0o755); err != nil {
		return err
	}
	if err := os.Mkdir(*output, 0o755); err != nil {
		return fmt.Errorf("output directory must not exist: %w", err)
	}
	summaries, headline := map[string]any{}, map[string]any{}
	for m, rs := range results {
		for _, r := range rs {
			dest := filepath.Join(*output, m, fmt.Sprintf("seed_%d", r.Seed))
			if err := os.MkdirAll(dest, 0o755); err != nil {
				return err
			}
			if err := cli.WriteJSON(filepath.Join(dest, "run.json"), r.Data); err != nil {
				return err
			}
			if r.Grid != nil {
				if err := cli.WriteJSON(filepath.Join(dest, "best_output.json"), r.Grid); err != nil {
					return err
				}
			}
		}
		s := summarize(rs)
		summaries[m] = s
		curves := s["curves"].(map[string][]float64)
		headline[labels[m]] = map[string]any{"final_best_mean": s["final_best"].(map[string]float64)["mean"],
			"final_best_median": s["final_best"].(map[string]float64)["median"],
			"seed0_final_best":  curves["best_so_far_seed0"][len(curves["best_so_far_seed0"])-1],
			"mean_success_rate": s["mean_success_rate"]}
	}
	summary := map[string]any{"command": strings.Join(append([]string{"go run ./cmd/ea"}, args...), " "),
		"domain": name, "seeds": seeds, "config": cfg, "methods": summaries,
		"elapsed_seconds": time.Since(start).Seconds(),
		"environment":     map[string]string{"go": runtime.Version(), "implementation": "ewfc-go 0.1.0"}}
	if shaped {
		summary["genotype_shape"] = shape
	}
	if err := cli.WriteJSON(filepath.Join(*output, "summary.json"), summary); err != nil {
		return err
	}
	brief, _ := json.MarshalIndent(headline, "", "  ")
	fmt.Println(string(brief))
	return nil
}

func main() {
	if err := run(os.Args[1:]); err != nil {
		if errors.Is(err, flag.ErrHelp) {
			return
		}
		fmt.Fprintln(os.Stderr, "ea:", err)
		os.Exit(2)
	}
}
