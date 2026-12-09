// Command enumerate scores every 4x4 binary Maze genotype on fixed WFC seeds (Maze enumeration,
// E08–E09 in Python/EA/EXPERIMENTS.md). Run from EWFC/Go with go run ./cmd/enumerate -help.
package main

import (
	"encoding/csv"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"maps"
	"math"
	"os"
	"path/filepath"
	"runtime"
	"slices"
	"strconv"
	"strings"
	"time"

	"github.com/JayceeWU/EWFC/Go/enumerate"
	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/internal/cli"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

const encoding = "ID bit 15 is cell (0,0) and bit 0 is cell (3,3): the genotype string format(id, '016b') " +
	"is the grid read row by row; 0 = wall, 1 = walkable"

const ranking = "total = exact sum of the seed scores rounded once (math.fsum); higher total ranks first; " +
	"ties are exactly equal totals and share a rank; ties are listed by ID"

func formatFloat(f float64) string { return strconv.FormatFloat(f, 'g', -1, 64) }

type recordJSON struct {
	ID          int       `json:"id"`
	Genotype    string    `json:"genotype"`
	Grid        [][]int   `json:"grid"`
	Rank        int       `json:"rank"`
	Class       int       `json:"class"`
	ClassSize   int       `json:"class_size"`
	Mean        float64   `json:"mean"`
	Std         float64   `json:"std"`
	Total       float64   `json:"total"`
	SuccessRate float64   `json:"success_rate"`
	FailedSeeds []uint64  `json:"failed_seeds"`
	Scores      []float64 `json:"scores"`
}

func describe(r enumerate.Record, rank int) recordJSON {
	class, size := enumerate.Class(r.ID)
	failed := r.Failed
	if failed == nil {
		failed = []uint64{}
	}
	return recordJSON{r.ID, fmt.Sprintf("%016b", r.ID), enumerate.Genotype(r.ID), rank, class, size,
		r.Mean, r.Std, r.Total, r.SuccessRate, failed, r.Scores}
}

func writeCSV(path string, records []enumerate.Record, ranks []int, seeds []uint64) error {
	f, err := os.Create(path)
	if err != nil {
		return err
	}
	defer f.Close()
	w := csv.NewWriter(f)
	header := []string{"id", "genotype", "rank", "class", "class_size", "mean", "std", "total", "success_rate",
		"failed_seeds"}
	for _, s := range seeds {
		header = append(header, fmt.Sprintf("seed_%d", s))
	}
	if err := w.Write(header); err != nil {
		return err
	}
	for i, r := range records {
		class, size := enumerate.Class(r.ID)
		failed := make([]string, len(r.Failed))
		for j, s := range r.Failed {
			failed[j] = strconv.FormatUint(s, 10)
		}
		row := []string{strconv.Itoa(r.ID), fmt.Sprintf("%016b", r.ID), strconv.Itoa(ranks[i]), strconv.Itoa(class),
			strconv.Itoa(size), formatFloat(r.Mean), formatFloat(r.Std), formatFloat(r.Total),
			formatFloat(r.SuccessRate), strings.Join(failed, " ")}
		for _, s := range r.Scores {
			row = append(row, formatFloat(s))
		}
		if err := w.Write(row); err != nil {
			return err
		}
	}
	w.Flush()
	if err := w.Error(); err != nil {
		return err
	}
	return f.Close()
}

func writeMetrics(path string, records []enumerate.Record, metrics [][]enumerate.LevelMetrics, seeds []uint64) error {
	f, err := os.Create(path)
	if err != nil {
		return err
	}
	defer f.Close()
	w := csv.NewWriter(f)
	header := []string{"id"}
	for _, seed := range seeds {
		header = append(header, fmt.Sprintf("regions_%d", seed), fmt.Sprintf("path_%d", seed))
	}
	if err := w.Write(header); err != nil {
		return err
	}
	for i, r := range records {
		row := []string{strconv.Itoa(r.ID)}
		for _, m := range metrics[i] {
			if m.Regions < 0 {
				row = append(row, "", "")
			} else {
				row = append(row, strconv.Itoa(m.Regions), strconv.Itoa(m.Path))
			}
		}
		if err := w.Write(row); err != nil {
			return err
		}
	}
	w.Flush()
	if err := w.Error(); err != nil {
		return err
	}
	return f.Close()
}

type output struct {
	Seed    uint64     `json:"seed"`
	Status  wfc.Status `json:"status"`
	Fitness float64    `json:"fitness"`
	Regions *int       `json:"regions"`
	Path    *int       `json:"path"`
	Grid    [][]int    `json:"grid"`
}

// bestOutputs regenerates the maps of the tied best genotypes.
func bestOutputs(best []enumerate.Record, seeds []uint64, cfg wfc.Config, pathTarget, size int) ([]map[string]any, error) {
	var all []map[string]any
	for _, r := range best {
		outputs := make([]output, len(seeds))
		for i, s := range seeds {
			e, err := evaluation.EvaluateMaze(enumerate.Genotype(r.ID), s, cfg, pathTarget, size)
			if err != nil {
				return nil, err
			}
			outputs[i] = output{s, e.Status, e.Fitness, e.Regions, e.Path, e.WFC.Grid}
		}
		all = append(all, map[string]any{"id": r.ID, "genotype": fmt.Sprintf("%016b", r.ID),
			"grid": enumerate.Genotype(r.ID), "outputs": outputs})
	}
	return all, nil
}

// shiftClasses summarizes the full enumeration by cyclic-shift class. Members of a class give WFC
// the same patterns and weights in a different order, so their spread shows the noise of the seed set.
func shiftClasses(records []enumerate.Record, ranks []int, best []enumerate.Record, seeds int) map[string]any {
	byClass := map[int][]int{}
	for i, r := range records {
		c, _ := enumerate.Class(r.ID)
		byClass[c] = append(byClass[c], i)
	}
	type classStats struct {
		Class       int       `json:"class"`
		Size        int       `json:"size"`
		PooledMean  float64   `json:"pooled_mean"`
		MemberMeans []float64 `json:"member_means"`
		MemberIDs   []int     `json:"member_ids"`
		MemberRanks []int     `json:"member_ranks"`
		MeanRange   float64   `json:"member_mean_range"`
		BestRank    int       `json:"best_member_rank"`
	}
	stats := map[int]classStats{}
	var ranges []float64
	for c, members := range byClass {
		s := classStats{Class: c, Size: len(members), BestRank: math.MaxInt}
		var scores []float64
		for _, i := range members {
			s.MemberIDs = append(s.MemberIDs, records[i].ID)
			s.MemberMeans = append(s.MemberMeans, records[i].Mean)
			s.MemberRanks = append(s.MemberRanks, ranks[i])
			s.BestRank = min(s.BestRank, ranks[i])
			scores = append(scores, records[i].Scores...)
		}
		s.PooledMean = enumerate.ExactSum(scores) / float64(len(members)*seeds)
		s.MeanRange = slices.Max(s.MemberMeans) - slices.Min(s.MemberMeans)
		if s.Size > 1 {
			ranges = append(ranges, s.MeanRange)
		}
		stats[c] = s
	}
	classes := slices.Sorted(maps.Keys(stats))
	slices.SortStableFunc(classes, func(a, b int) int {
		if stats[a].PooledMean != stats[b].PooledMean {
			if stats[a].PooledMean > stats[b].PooledMean {
				return -1
			}
			return 1
		}
		return a - b
	})
	var top []classStats
	for _, c := range classes[:min(10, len(classes))] {
		top = append(top, stats[c])
	}
	var ofBest []classStats
	for _, r := range best {
		c, _ := enumerate.Class(r.ID)
		if !slices.ContainsFunc(ofBest, func(s classStats) bool { return s.Class == c }) {
			ofBest = append(ofBest, stats[c])
		}
	}
	slices.Sort(ranges)
	return map[string]any{
		"note": "with a periodic input, the cyclic shifts of a genotype give WFC the same patterns, weights and " +
			"adjacencies numbered in a different order; member differences come from the fixed seed set, " +
			"pooled_mean averages all members' scores; supplementary, the protocol's ranking is per genotype",
		"classes":                      len(classes),
		"classes_of_best":              ofBest,
		"top_classes_by_pooled_mean":   top,
		"member_mean_range_quantiles":  map[string]float64{"0.5": cli.Quantile(ranges, 0.5), "0.9": cli.Quantile(ranges, 0.9), "1": ranges[len(ranges)-1]},
		"classes_with_several_members": len(ranges),
	}
}

func run(args []string) error {
	flags := flag.NewFlagSet("enumerate", flag.ContinueOnError)
	seedRange := flags.String("seed-range", "0:30", "fixed WFC seeds START:STOP (half-open)")
	idRange := flags.String("id-range", fmt.Sprintf("0:%d", enumerate.Count), "genotype IDs START:STOP (half-open)")
	size := flags.Int("size", evaluation.MazeSize, "Maze output width and height")
	pathTarget := flags.Int("path-target", 0, "Maze path target (default half the level area)")
	workers := flags.Int("workers", 0, "parallel workers; 0 means GOMAXPROCS")
	top := flags.Int("top", 20, "genotypes listed in summary.json")
	metrics := flags.Bool("metrics", false, "write per-seed regions and path lengths to metrics.csv")
	checkpointDir := flags.String("checkpoint-dir", "", "separate directory for resumable genotype shards")
	checkpointSize := flags.Int("checkpoint-size", 4096, "genotypes in each checkpoint shard")
	cfg := wfc.DefaultConfig()
	flags.IntVar(&cfg.PatternSize, "pattern-size", cfg.PatternSize, "N x N overlapping window")
	flags.BoolVar(&cfg.InputPeriodic, "input-periodic", cfg.InputPeriodic, "wrap around when extracting WFC patterns")
	flags.BoolVar(&cfg.OutputPeriodic, "output-periodic", cfg.OutputPeriodic, "wrap around the WFC output")
	flags.IntVar(&cfg.Symmetry, "symmetry", cfg.Symmetry, "WFC symmetry 1-8")
	flags.IntVar(&cfg.MaxSteps, "max-steps", cfg.MaxSteps, "WFC collapse limit; negative means none")
	out := flags.String("output", "", "new run directory (required); existing directories are rejected")
	if err := flags.Parse(args); err != nil {
		return err
	}
	if flags.NArg() != 0 {
		return errors.New("unexpected positional arguments")
	}
	if *out == "" {
		return errors.New("-output is required")
	}
	seeds, err := cli.Seeds(*seedRange)
	if err != nil {
		return err
	}
	idStart, idStop, err := cli.Range("id-range", *idRange)
	if err != nil {
		return err
	}
	if idStop > enumerate.Count {
		return fmt.Errorf("-id-range must end at or below %d", enumerate.Count)
	}
	if *top < 0 || *workers < 0 {
		return errors.New("-top and -workers must not be negative")
	}
	if *checkpointSize < 1 {
		return errors.New("-checkpoint-size must be positive")
	}
	// Checked here rather than per generation, where every genotype would report the same error.
	if err := cfg.Validate(); err != nil {
		return err
	}
	if cfg.PatternSize > min(enumerate.Side, *size) {
		return errors.New("-pattern-size must fit both the 4x4 genotype and the output")
	}
	targetGiven := false
	flags.Visit(func(f *flag.Flag) {
		targetGiven = targetGiven || f.Name == "path-target"
	})
	if !targetGiven {
		*pathTarget = evaluation.DefaultMazePathTarget(*size)
	}
	if err := evaluation.ValidateMazePathTarget(*pathTarget, *size); err != nil {
		return err
	}
	if _, err := os.Stat(*out); err == nil {
		return errors.New("output directory must not exist")
	} else if !errors.Is(err, os.ErrNotExist) {
		return err
	}
	var ids []int
	for id := idStart; id < idStop; id++ {
		ids = append(ids, int(id))
	}
	if *workers == 0 {
		*workers = runtime.GOMAXPROCS(0)
	}

	start := time.Now()
	spec := checkpointSpec{Seeds: seeds, WFC: cfg, Size: *size, PathTarget: *pathTarget, IncludeMetrics: *metrics}
	var result checkpointShard
	if *checkpointDir == "" {
		result, err = evaluateRecords(ids, spec, *workers)
	} else {
		result, err = checkpointedRecords(*checkpointDir, ids, spec, *checkpointSize, *workers)
	}
	if err != nil {
		return err
	}
	records := result.Records
	wall := time.Since(start)
	order, ranks := enumerate.Rank(records)
	var best []enumerate.Record
	for _, i := range order {
		if ranks[i] == 1 {
			best = append(best, records[i])
		}
	}
	outputs, err := bestOutputs(best, seeds, cfg, *pathTarget, *size)
	if err != nil {
		return err
	}

	means, evalTime := make([]float64, len(records)), time.Duration(0)
	zero, perfect, withFailures, allFailed, failures := 0, 0, 0, 0, 0
	for i, r := range records {
		means[i] = r.Mean
		evalTime += r.Elapsed
		failures += len(r.Failed)
		if r.Total == 0 {
			zero++
		}
		if r.Total == float64(len(seeds)) {
			perfect++
		}
		if len(r.Failed) > 0 {
			withFailures++
		}
		if len(r.Failed) == len(seeds) {
			allFailed++
		}
	}
	slices.Sort(means)
	quantiles := map[string]float64{}
	for _, q := range []float64{0, 0.25, 0.5, 0.75, 0.9, 0.99, 0.999, 1} {
		quantiles[formatFloat(q)] = cli.Quantile(means, q)
	}
	generations := len(records) * len(seeds)
	describeAll := func(rs []enumerate.Record) []recordJSON {
		list := []recordJSON{}
		for _, r := range rs {
			list = append(list, describe(r, 1))
		}
		return list
	}
	var topList []recordJSON
	for _, i := range order[:min(*top, len(order))] {
		topList = append(topList, describe(records[i], ranks[i]))
	}
	summary := map[string]any{
		"command":  strings.Join(append([]string{"go run ./cmd/enumerate"}, args...), " "),
		"protocol": "Python/EA/EXPERIMENTS.md, E08–E09 Maze enumeration",
		"encoding": encoding, "ranking": ranking,
		"domain": evaluation.MazeDomainName(*pathTarget, *size), "config": cfg, "path_target": *pathTarget,
		"seeds": seeds, "id_range": [2]uint64{idStart, idStop}, "genotypes": len(records), "generations": generations,
		"failure_fitness": 0.0,
		"best": map[string]any{"total": best[0].Total, "mean": best[0].Mean, "count": len(best),
			"genotypes": describeAll(best)},
		"top": topList,
		"distribution": map[string]any{"mean_quantiles": quantiles, "mean_of_means": enumerate.ExactSum(means) / float64(len(means)),
			"zero_total_genotypes": zero, "perfect_genotypes": perfect,
			"success_rate":            float64(generations-failures) / float64(generations),
			"genotypes_with_failures": withFailures, "genotypes_all_failed": allFailed},
		"shift_classes": nil,
		"timing": map[string]any{"wall_seconds": wall.Seconds(), "evaluation_seconds": evalTime.Seconds(),
			"mean_evaluation_microseconds": float64(evalTime.Microseconds()) / float64(generations),
			"workers":                      *workers, "cpus": runtime.NumCPU(),
			"note": "evaluation_seconds sums the time of every generation and scoring across workers; " +
				"wall_seconds is the elapsed time of the parallel run, excluding output files"},
		"environment": map[string]string{"go": runtime.Version(), "implementation": "ewfc-go",
			"os": runtime.GOOS + "/" + runtime.GOARCH},
	}
	if *size != evaluation.MazeSize {
		summary["size"] = *size
	}
	if *metrics {
		summary["level_metrics"] = "metrics.csv"
	}
	if *checkpointDir != "" {
		summary["checkpoint"] = map[string]any{"ids_per_shard": *checkpointSize, "work_seconds": result.WorkSeconds}
	}
	if cfg.InputPeriodic && len(records) == enumerate.Count {
		summary["shift_classes"] = shiftClasses(records, ranks, best, len(seeds))
	}

	if err := os.MkdirAll(filepath.Dir(*out), 0o755); err != nil {
		return err
	}
	if err := os.Mkdir(*out, 0o755); err != nil {
		return err
	}
	if err := writeCSV(filepath.Join(*out, "scores.csv"), records, ranks, seeds); err != nil {
		return err
	}
	if *metrics {
		if err := writeMetrics(filepath.Join(*out, "metrics.csv"), records, result.Metrics, seeds); err != nil {
			return err
		}
	}
	if err := cli.WriteJSON(filepath.Join(*out, "best_outputs.json"), outputs); err != nil {
		return err
	}
	if err := cli.WriteJSON(filepath.Join(*out, "summary.json"), summary); err != nil {
		return err
	}
	var bestIDs []int
	for _, r := range best {
		bestIDs = append(bestIDs, r.ID)
	}
	brief, _ := json.MarshalIndent(map[string]any{"genotypes": len(records), "generations": generations,
		"best_mean": best[0].Mean, "best_ids": bestIDs, "wall_seconds": wall.Seconds()}, "", "  ")
	fmt.Println(string(brief))
	return nil
}

func main() {
	if err := run(os.Args[1:]); err != nil {
		if errors.Is(err, flag.ErrHelp) {
			return
		}
		fmt.Fprintln(os.Stderr, "enumerate:", err)
		os.Exit(2)
	}
}
