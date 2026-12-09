// Package wfc ports Python/WFC/core.py (itself a port of Maxim Gumin's Model.cs and
// OverlappingModel.cs, MIT; see LICENSE) step for step, including NumPy's random
// stream (package numpy), so the same input, config and seed give the same grid as Python.
//
// Coordinates are (y, x); directions follow the original: left, down, right, up.
package wfc

import (
	"encoding/binary"
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"time"

	"github.com/JayceeWU/EWFC/Go/numpy"
)

var directions = [4][2]int{{0, -1}, {1, 0}, {0, 1}, {-1, 0}}
var opposite = [4]int{2, 3, 0, 1}

type Config struct {
	PatternSize    int
	InputPeriodic  bool
	OutputPeriodic bool
	Symmetry       int
	MaxSteps       int // negative: no limit; 0 only checks whether initialization already solved it
}

// DefaultConfig matches Python's Config(); the zero Config is invalid on purpose.
func DefaultConfig() Config {
	return Config{PatternSize: 2, InputPeriodic: true, OutputPeriodic: false, Symmetry: 1, MaxSteps: -1}
}

func (c Config) Validate() error {
	if c.PatternSize < 1 {
		return errors.New("pattern_size must be a positive integer")
	}
	if c.Symmetry < 1 || c.Symmetry > 8 {
		return errors.New("symmetry must be between 1 and 8")
	}
	return nil
}

type configJSON struct {
	PatternSize    int  `json:"pattern_size"`
	InputPeriodic  bool `json:"input_periodic"`
	OutputPeriodic bool `json:"output_periodic"`
	Symmetry       int  `json:"symmetry"`
	MaxSteps       *int `json:"max_steps"`
}

// MarshalJSON uses Python's field names, with max_steps null when there is no limit.
func (c Config) MarshalJSON() ([]byte, error) {
	out := configJSON{c.PatternSize, c.InputPeriodic, c.OutputPeriodic, c.Symmetry, nil}
	if c.MaxSteps >= 0 {
		out.MaxSteps = &c.MaxSteps
	}
	return json.Marshal(out)
}

func (c *Config) UnmarshalJSON(data []byte) error {
	var in configJSON
	if err := json.Unmarshal(data, &in); err != nil {
		return err
	}
	*c = Config{in.PatternSize, in.InputPeriodic, in.OutputPeriodic, in.Symmetry, -1}
	if in.MaxSteps != nil {
		c.MaxSteps = *in.MaxSteps
	}
	return nil
}

type Status string

const (
	Success       Status = "success"
	Contradiction Status = "contradiction"
	StepLimit     Status = "step_limit"
)

type Result struct {
	Status       Status
	Grid         [][]int // Grid[y][x]; nil unless Status is Success
	Seed         uint64
	Config       Config
	PatternCount int
	Steps        int
	Elapsed      time.Duration
}

// Metadata has the same JSON layout as Python's Result.metadata().
type Metadata struct {
	Status         Status  `json:"status"`
	Seed           uint64  `json:"seed"`
	Config         Config  `json:"config"`
	PatternCount   int     `json:"pattern_count"`
	Steps          int     `json:"steps"`
	ElapsedSeconds float64 `json:"elapsed_seconds"`
}

func (r Result) Metadata() Metadata {
	return Metadata{r.Status, r.Seed, r.Config, r.PatternCount, r.Steps, r.Elapsed.Seconds()}
}

type Catalog struct {
	N        int
	Patterns [][]int    // row-major N*N tiles, in order of first occurrence
	Weights  []float64  // occurrence counts
	Allowed  [4][][]int // Allowed[d][p]: patterns that may sit next to p in direction d
}

func gridShape(sample [][]int) (int, int, error) {
	if len(sample) == 0 || len(sample[0]) == 0 {
		return 0, 0, errors.New("sample must be a nonempty 2D integer grid")
	}
	for _, row := range sample {
		if len(row) != len(sample[0]) {
			return 0, 0, errors.New("sample rows must have equal length")
		}
	}
	return len(sample), len(sample[0]), nil
}

// reflect is np.fliplr and rotate is np.rot90 (counterclockwise) on a row-major n*n pattern.
func reflect(p []int, n int) []int {
	r := make([]int, len(p))
	for y := range n {
		for x := range n {
			r[y*n+x] = p[y*n+n-1-x]
		}
	}
	return r
}

func rotate(p []int, n int) []int {
	r := make([]int, len(p))
	for y := range n {
		for x := range n {
			r[y*n+x] = p[x*n+n-1-y]
		}
	}
	return r
}

func agrees(p, q []int, dy, dx, n int) bool {
	for y := max(0, dy); y < min(n, n+dy); y++ {
		for x := max(0, dx); x < min(n, n+dx); x++ {
			if p[y*n+x] != q[(y-dy)*n+x-dx] {
				return false
			}
		}
	}
	return true
}

func BuildCatalog(sample [][]int, cfg Config) (*Catalog, error) {
	if err := cfg.Validate(); err != nil {
		return nil, err
	}
	h, w, err := gridShape(sample)
	if err != nil {
		return nil, err
	}
	n := cfg.PatternSize
	if min(h, w) < n {
		return nil, errors.New("sample dimensions must be at least pattern_size")
	}
	ys, xs := h, w
	if !cfg.InputPeriodic {
		ys, xs = h-n+1, w-n+1
	}
	c := &Catalog{N: n}
	indices := map[string]int{}
	var key []byte
	for y := range ys {
		for x := range xs {
			p := make([]int, n*n)
			for dy := range n {
				for dx := range n {
					p[dy*n+dx] = sample[(y+dy)%h][(x+dx)%w]
				}
			}
			for k := range cfg.Symmetry {
				if k > 0 && k%2 == 0 {
					p = rotate(p, n)
				}
				v := p
				if k%2 != 0 {
					v = reflect(p, n)
				}
				key = key[:0]
				for _, t := range v {
					key = binary.AppendVarint(key, int64(t))
				}
				i, ok := indices[string(key)]
				if !ok {
					i = len(c.Patterns)
					indices[string(key)] = i
					c.Patterns = append(c.Patterns, v)
					c.Weights = append(c.Weights, 0)
				}
				c.Weights[i]++
			}
		}
	}
	for d, dir := range directions {
		c.Allowed[d] = make([][]int, len(c.Patterns))
		for i, p := range c.Patterns {
			for j, q := range c.Patterns {
				if agrees(p, q, dir[0], dir[1], n) {
					c.Allowed[d][i] = append(c.Allowed[d][i], j)
				}
			}
		}
	}
	return c, nil
}

type banned struct{ cell, p int }

type solver struct {
	c          *Catalog
	t          int
	rng        *numpy.Generator
	neighbors  []int // cell*4+d -> neighboring cell, -1 off the edge
	wave       []bool
	compatible []int32 // ((cell*t)+p)*4 + d
	counts     []int
	weightSums []float64
	logSums    []float64
	weightLogs []float64
	stack      []banned
	choices    []int
	cdf        []float64
}

func newSolver(c *Catalog, h, w int, periodic bool, rng *numpy.Generator) *solver {
	t, cells := len(c.Weights), h*w
	s := &solver{c: c, t: t, rng: rng,
		neighbors: make([]int, cells*4), wave: make([]bool, cells*t),
		compatible: make([]int32, cells*t*4), counts: make([]int, cells),
		weightSums: make([]float64, cells), logSums: make([]float64, cells),
		weightLogs: make([]float64, t)}
	for i, w := range c.Weights {
		s.weightLogs[i] = float64(w * math.Log(w))
	}
	weightSum, logSum := numpy.PairwiseSum(c.Weights), numpy.PairwiseSum(s.weightLogs)
	for cell := range cells {
		y, x := cell/w, cell%w
		for d, dir := range directions {
			yy, xx := y+dir[0], x+dir[1]
			if periodic {
				yy, xx = (yy+h)%h, (xx+w)%w
			}
			s.neighbors[cell*4+d] = -1
			if 0 <= yy && yy < h && 0 <= xx && xx < w {
				s.neighbors[cell*4+d] = yy*w + xx
			}
		}
		for p := range t {
			s.wave[cell*t+p] = true
			for d := range 4 {
				s.compatible[(cell*t+p)*4+d] = int32(len(c.Allowed[opposite[d]][p]))
			}
		}
		s.counts[cell], s.weightSums[cell], s.logSums[cell] = t, weightSum, logSum
	}
	return s
}

// ban removes an active pattern. Propagation ignores its support counts afterward.
func (s *solver) ban(cell, p int) {
	i := cell*s.t + p
	s.wave[i] = false
	s.counts[cell]--
	s.weightSums[cell] -= s.c.Weights[p]
	s.logSums[cell] -= s.weightLogs[p]
	s.stack = append(s.stack, banned{cell, p})
}

func (s *solver) propagate() bool {
	for len(s.stack) > 0 {
		b := s.stack[len(s.stack)-1]
		s.stack = s.stack[:len(s.stack)-1]
		for d := range 4 {
			nb := s.neighbors[b.cell*4+d]
			if nb < 0 {
				continue
			}
			for _, q := range s.c.Allowed[d][b.p] {
				if i := nb*s.t + q; s.wave[i] {
					s.compatible[i*4+d]--
					if s.compatible[i*4+d] == 0 {
						s.ban(nb, q)
					}
				}
			}
		}
	}
	for _, count := range s.counts {
		if count == 0 {
			return false
		}
	}
	return true
}

func (s *solver) initialize() bool {
	for cell := range s.counts {
		for p := range s.t {
			for d := range 4 {
				if s.neighbors[cell*4+d] >= 0 && len(s.c.Allowed[d][p]) == 0 {
					s.ban(cell, p)
					break
				}
			}
		}
	}
	return s.propagate()
}

// selectCell returns the lowest-entropy undecided cell, or -1 when every cell is decided.
// Like Python, the tie-breaking noise is drawn only for cells that could win.
func (s *solver) selectCell() int {
	best, pos := math.Inf(1), -1
	for cell, count := range s.counts {
		if count <= 1 {
			continue
		}
		total := s.weightSums[cell]
		entropy := math.Log(total) - s.logSums[cell]/total
		if entropy <= best {
			// The conversion forbids fusing into an FMA, which NumPy never does.
			if score := entropy + float64(1e-6*s.rng.Float64()); score < best {
				best, pos = score, cell
			}
		}
	}
	return pos
}

// choose is Generator.choice(choices, p=weights/weights.sum()): cumsum, normalize by the
// last value, then searchsorted(side="right") on one uniform draw.
func (s *solver) choose(cell int) int {
	s.choices, s.cdf = s.choices[:0], s.cdf[:0]
	for p := range s.t {
		if s.wave[cell*s.t+p] {
			s.choices = append(s.choices, p)
			s.cdf = append(s.cdf, s.c.Weights[p])
		}
	}
	total, acc := numpy.PairwiseSum(s.cdf), 0.0
	for i, w := range s.cdf {
		acc += w / total
		s.cdf[i] = acc
	}
	lastIdx := len(s.cdf) - 1
	last, u := s.cdf[lastIdx], s.rng.Float64()
	for i, v := range s.cdf[:lastIdx] {
		if v/last > u {
			return s.choices[i]
		}
	}
	return s.choices[lastIdx] // the normalized final entry is 1
}

func (s *solver) solve(maxSteps int) (Status, int) {
	steps := 0
	if !s.initialize() {
		return Contradiction, steps
	}
	for {
		cell := s.selectCell()
		if cell < 0 {
			return Success, steps
		}
		if maxSteps >= 0 && steps >= maxSteps {
			return StepLimit, steps
		}
		p := s.choose(cell)
		for _, q := range s.choices {
			if q != p {
				s.ban(cell, q)
			}
		}
		steps++
		if !s.propagate() {
			return Contradiction, steps
		}
	}
}

// Generate runs one WFC attempt: no retries, backtracking, repair, or fitness evaluation.
func Generate(sample [][]int, height, width int, seed uint64, cfg Config) (Result, error) {
	start := time.Now()
	n := cfg.PatternSize
	if height < n || width < n {
		return Result{}, fmt.Errorf("output shape (%d, %d) must be at least pattern_size %d", height, width, n)
	}
	c, err := BuildCatalog(sample, cfg)
	if err != nil {
		return Result{}, err
	}
	ah, aw := height, width
	if !cfg.OutputPeriodic {
		ah, aw = height-n+1, width-n+1
	}
	s := newSolver(c, ah, aw, cfg.OutputPeriodic, numpy.NewGenerator(seed))
	status, steps := s.solve(cfg.MaxSteps)
	var grid [][]int
	if status == Success {
		ids := make([]int, ah*aw)
		for cell := range ids {
			for p := range s.t {
				if s.wave[cell*s.t+p] {
					ids[cell] = p
					break
				}
			}
		}
		grid = make([][]int, height)
		for y := range height {
			grid[y] = make([]int, width)
			for x := range width {
				ay, ax := min(y, ah-1), min(x, aw-1)
				grid[y][x] = c.Patterns[ids[ay*aw+ax]][(y-ay)*n+x-ax]
			}
		}
	}
	return Result{status, grid, seed, cfg, len(c.Weights), steps, time.Since(start)}, nil
}
