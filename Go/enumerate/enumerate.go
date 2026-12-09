// Package enumerate scores every 4x4 binary Maze genotype on a fixed set of WFC seeds
// (the E08 protocol in Python/EA/EXPERIMENTS.md).
//
// Genotype IDs read the grid row by row as a 16-bit binary number: bit 15 (the most significant)
// is cell (0, 0), bit 0 is cell (3, 3). So fmt.Sprintf("%016b", id) is the grid in row-major order,
// and Python's format(id, "016b") gives the same string.
package enumerate

import (
	"errors"
	"math/big"
	"runtime"
	"slices"
	"sync"
	"time"

	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/numpy"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

const (
	Side  = 4
	Cells = Side * Side
	Count = 1 << Cells // 65,536 genotypes
)

// Genotype decodes an ID into its 4x4 grid (0 = wall, 1 = walkable).
func Genotype(id int) [][]int {
	grid := make([][]int, Side)
	for y := range grid {
		grid[y] = make([]int, Side)
		for x := range grid[y] {
			grid[y][x] = id >> (Cells - 1 - (y*Side + x)) & 1
		}
	}
	return grid
}

// Shift moves the grid cyclically: cell (y, x) of the result is cell (y+dy, x+dx) of id, mod 4.
func Shift(id, dy, dx int) int {
	out := 0
	for y := range Side {
		for x := range Side {
			sy, sx := (y+dy)%Side, (x+dx)%Side
			out = out<<1 | id>>(Cells-1-(sy*Side+sx))&1
		}
	}
	return out
}

// Class returns the smallest ID among the 16 cyclic shifts of id and the number of distinct shifts.
// With a periodic input, all members of a class give WFC the same patterns and weights, listed
// in a different order (patterns are numbered by first occurrence); see TestShiftsShareCatalog.
func Class(id int) (canonical, size int) {
	seen := map[int]bool{}
	canonical = id
	for dy := range Side {
		for dx := range Side {
			s := Shift(id, dy, dx)
			seen[s] = true
			canonical = min(canonical, s)
		}
	}
	return canonical, len(seen)
}

// Record holds one genotype's scores on the fixed seeds; failed generations score 0.
type Record struct {
	ID          int
	Scores      []float64 // Scores[i] is the fitness for seeds[i]
	Failed      []uint64  // seeds whose generation failed (contradiction or step limit)
	Mean        float64   // np.mean(Scores)
	Std         float64   // np.std(Scores), ddof=0
	Total       float64   // exact sum of Scores rounded once (math.fsum); ranks and ties use this
	SuccessRate float64
	Elapsed     time.Duration // summed time of the generations and scoring
}

// LevelMetrics holds one generation's measurements, or -1 for each metric when generation failed.
type LevelMetrics struct {
	Regions int `json:"regions"`
	Path    int `json:"path"`
}

// ExactSum is the sum of v computed exactly and rounded once to float64, like Python's math.fsum.
// It does not depend on the order of v, so equal score sets always give equal totals.
func ExactSum(v []float64) float64 {
	// Finite float64 values span about 2,100 binary places, so 2,200 bits keep the sum exact.
	s := new(big.Float).SetPrec(2200)
	for _, x := range v {
		s.Add(s, new(big.Float).SetFloat64(x))
	}
	f, _ := s.Float64()
	return f
}

// Evaluate generates one size×size level per seed and scores each, without retries or repair.
func Evaluate(id int, seeds []uint64, cfg wfc.Config, pathTarget, size int) (Record, error) {
	return evaluate(id, seeds, cfg, pathTarget, size, nil)
}

func evaluate(id int, seeds []uint64, cfg wfc.Config, pathTarget, size int, metrics []LevelMetrics) (Record, error) {
	sample := Genotype(id)
	r := Record{ID: id, Scores: make([]float64, len(seeds))}
	for i, seed := range seeds {
		e, err := evaluation.EvaluateMaze(sample, seed, cfg, pathTarget, size)
		if err != nil {
			return Record{}, err
		}
		r.Scores[i] = e.Fitness
		r.Elapsed += e.Elapsed
		if e.Status != wfc.Success {
			r.Failed = append(r.Failed, seed)
		}
		if metrics != nil {
			metrics[i] = LevelMetrics{-1, -1}
			if e.Status == wfc.Success {
				metrics[i] = LevelMetrics{*e.Regions, *e.Path}
			}
		}
	}
	r.Mean, r.Std, r.Total = numpy.Mean(r.Scores), numpy.Std(r.Scores), ExactSum(r.Scores)
	r.SuccessRate = float64(len(seeds)-len(r.Failed)) / float64(len(seeds))
	return r, nil
}

// Run evaluates ids on workers goroutines (0 means GOMAXPROCS). Records come back in the order
// of ids, and every value except Elapsed is the same for any number of workers.
func Run(ids []int, seeds []uint64, cfg wfc.Config, pathTarget, workers int) ([]Record, error) {
	return RunSized(ids, seeds, cfg, pathTarget, evaluation.MazeSize, workers)
}

// RunSized is the ordered, parallel enumeration at a specified output size.
func RunSized(ids []int, seeds []uint64, cfg wfc.Config, pathTarget, size, workers int) ([]Record, error) {
	return runSized(ids, seeds, cfg, pathTarget, size, workers, nil)
}

// RunDetailedSized captures one metrics row per ID from the same generations used for scoring.
func RunDetailedSized(ids []int, seeds []uint64, cfg wfc.Config, pathTarget, size, workers int) ([]Record, [][]LevelMetrics, error) {
	metrics := make([][]LevelMetrics, len(ids))
	records, err := runSized(ids, seeds, cfg, pathTarget, size, workers, metrics)
	if err != nil {
		return nil, nil, err
	}
	return records, metrics, nil
}

func runSized(ids []int, seeds []uint64, cfg wfc.Config, pathTarget, size, workers int, metrics [][]LevelMetrics) ([]Record, error) {
	if workers <= 0 {
		workers = runtime.GOMAXPROCS(0)
	}
	records := make([]Record, len(ids))
	errs := make([]error, len(ids))
	next := make(chan int)
	var wg sync.WaitGroup
	for range min(workers, max(len(ids), 1)) {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for i := range next {
				var row []LevelMetrics
				if metrics != nil {
					row = make([]LevelMetrics, len(seeds))
					metrics[i] = row
				}
				records[i], errs[i] = evaluate(ids[i], seeds, cfg, pathTarget, size, row)
			}
		}()
	}
	for i := range ids {
		next <- i
	}
	close(next)
	wg.Wait()
	if err := errors.Join(errs...); err != nil {
		return nil, err
	}
	return records, nil
}

// Rank orders record indices by Total (highest first), then by ID. ranks[i] is the competition
// rank of records[i]: tied totals share the rank of the first of them (1, 1, 3, ...).
func Rank(records []Record) (order, ranks []int) {
	order = make([]int, len(records))
	for i := range order {
		order[i] = i
	}
	slices.SortFunc(order, func(a, b int) int {
		if records[a].Total != records[b].Total {
			if records[a].Total > records[b].Total {
				return -1
			}
			return 1
		}
		return records[a].ID - records[b].ID
	})
	ranks = make([]int, len(records))
	for pos, i := range order {
		ranks[i] = pos + 1
		if pos > 0 && records[order[pos-1]].Total == records[i].Total {
			ranks[i] = ranks[order[pos-1]]
		}
	}
	return order, ranks
}
