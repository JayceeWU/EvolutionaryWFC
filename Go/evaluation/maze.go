// Package evaluation ports Python/evaluation: generate a level once with WFC, then score it with
// the pinned PCG Benchmark's metrics, matching Python value for value.
package evaluation

import (
	"fmt"
	"math"
	"time"

	"github.com/JayceeWU/EWFC/Go/wfc"
)

const (
	MazeSize = 8
	// PathTarget is the Maze default: every step in the paper's Fig. 2 equals (1 + path/32) / 2.
	PathTarget = 32
)

// RangeReward is the Benchmark's get_range_reward: 1 on [platLow, platHigh], 0 at or beyond minValue
// and maxValue, linear in between (with the Benchmark's 1e-8 in the denominator).
func RangeReward(value, minValue, platLow, platHigh, maxValue float64) float64 {
	if value >= platLow && value <= platHigh {
		return 1
	}
	if value <= minValue || value >= maxValue {
		return 0
	}
	if value < platLow {
		return math.Min(math.Max((value-minValue)/(platLow-minValue+0.00000001), 0), 1)
	}
	return math.Min(math.Max((maxValue-value)/(maxValue-platHigh+0.00000001), 0), 1)
}

// bfs is the Benchmark's _run_dikjstra: 4-neighbour distances from (x, y), -1 where unreachable.
func bfs(level [][]int, x, y int, passable func(int) bool) []int {
	h, w := len(level), len(level[0])
	dist := make([]int, h*w)
	for i := range dist {
		dist[i] = -1
	}
	dist[y*w+x] = 0
	queue := []int{y*w + x}
	for len(queue) > 0 {
		cell := queue[0]
		queue = queue[1:]
		cy, cx := cell/w, cell%w
		for _, d := range [4][2]int{{-1, 0}, {1, 0}, {0, -1}, {0, 1}} {
			nx, ny := cx+d[0], cy+d[1]
			if nx < 0 || ny < 0 || nx >= w || ny >= h || !passable(level[ny][nx]) || dist[ny*w+nx] >= 0 {
				continue
			}
			dist[ny*w+nx] = dist[cell] + 1
			queue = append(queue, ny*w+nx)
		}
	}
	return dist
}

// NumberRegions is the Benchmark's get_number_regions: 4-connected regions of passable tiles.
func NumberRegions(level [][]int, passable func(int) bool) int {
	w := len(level[0])
	seen := make([]bool, len(level)*w)
	regions := 0
	for y, row := range level {
		for x, tile := range row {
			if !passable(tile) || seen[y*w+x] {
				continue
			}
			regions++
			for cell, d := range bfs(level, x, y, passable) {
				seen[cell] = seen[cell] || d >= 0
			}
		}
	}
	return regions
}

// LongestPath is the Benchmark's get_longest_path heuristic, not an exact longest path: per region,
// search from its first tile in row-major order, then again from the first farthest tile.
func LongestPath(level [][]int, passable func(int) bool) int {
	_, longest := regionsAndLongestPath(level, passable)
	return longest
}

func regionsAndLongestPath(level [][]int, passable func(int) bool) (int, int) {
	w := len(level[0])
	seen := make([]bool, len(level)*w)
	regions, longest := 0, 0
	for y, row := range level {
		for x, tile := range row {
			if !passable(tile) || seen[y*w+x] {
				continue
			}
			regions++
			first := bfs(level, x, y, passable)
			far := 0
			for cell, d := range first {
				seen[cell] = seen[cell] || d >= 0
				if d > first[far] {
					far = cell
				}
			}
			for _, d := range bfs(level, far%w, far/w, passable) {
				longest = max(longest, d)
			}
		}
	}
	return regions, longest
}

// DefaultMazePathTarget returns half the level area, rounded down.
func DefaultMazePathTarget(size int) int { return size * size / 2 }

// ValidateMazePathTarget checks a user-supplied Maze size and path target.
func ValidateMazePathTarget(target, size int) error {
	if size < 2 || size > math.MaxInt/size {
		return fmt.Errorf("invalid Maze size %d: expected a square width and height of at least 2", size)
	}
	if target < 1 || target > size*size {
		return fmt.Errorf("path_target must be an integer in [1, %d]", size*size)
	}
	return nil
}

func MazeDomainName(pathTarget, size int) string {
	if size == MazeSize {
		return fmt.Sprintf("maze-path%d", pathTarget)
	}
	return fmt.Sprintf("maze-%dx%d-path%d", size, size, pathTarget)
}

func walkable(tile int) bool { return tile == 1 }

func mazeQuality(regions, path, pathTarget, size int) float64 {
	area := float64(size * size)
	r := RangeReward(float64(regions), 0, 1, 1, area/10)
	p := RangeReward(float64(path), 0, float64(pathTarget), area, area)
	return (r + p) / 2
}

type MazeScore struct {
	Fitness float64
	Regions int
	Path    int
}

// ScoreMaze scores an 8x8 level with tiles 0 = wall, 1 = walkable.
func ScoreMaze(level [][]int, pathTarget int) MazeScore {
	return ScoreMazeSized(level, pathTarget, MazeSize)
}

// ScoreMazeSized scores a size×size level using the Benchmark metrics.
func ScoreMazeSized(level [][]int, pathTarget, size int) MazeScore {
	regions, path := regionsAndLongestPath(level, walkable)
	return MazeScore{mazeQuality(regions, path, pathTarget, size), regions, path}
}

type MazeEvaluation struct {
	Status     wfc.Status
	Fitness    float64
	Regions    *int // nil when generation failed
	Path       *int
	WFC        wfc.Result
	Elapsed    time.Duration
	PathTarget int
	Size       int
}

// MazeMetadata has the JSON layout of Python's MazeEvaluation.metadata().
type MazeMetadata struct {
	Status         wfc.Status     `json:"status"`
	Fitness        float64        `json:"fitness"`
	Regions        *int           `json:"regions"`
	Path           *int           `json:"path"`
	ElapsedSeconds float64        `json:"elapsed_seconds"`
	WFC            wfc.Metadata   `json:"wfc"`
	OutputShape    [2]int         `json:"output_shape"`
	Scoring        map[string]any `json:"scoring"`
}

func (e MazeEvaluation) Metadata() MazeMetadata {
	return MazeMetadata{e.Status, e.Fitness, e.Regions, e.Path, e.Elapsed.Seconds(), e.WFC.Metadata(),
		[2]int{e.Size, e.Size}, map[string]any{"name": "BinaryProblem.quality formula", "width": e.Size,
			"height": e.Size, "path_target": e.PathTarget, "failure_fitness": 0.0}}
}

// EvaluateMaze generates one size×size level exactly once and scores it, like Python's evaluate_maze;
// failed generations get fitness 0 and no metrics.
func EvaluateMaze(sample [][]int, seed uint64, cfg wfc.Config, pathTarget, size int) (MazeEvaluation, error) {
	start := time.Now()
	res, err := wfc.Generate(sample, size, size, seed, cfg)
	if err != nil {
		return MazeEvaluation{}, err
	}
	e := MazeEvaluation{Status: res.Status, WFC: res, PathTarget: pathTarget, Size: size}
	if res.Status == wfc.Success {
		score := ScoreMazeSized(res.Grid, pathTarget, size)
		e.Fitness, e.Regions, e.Path = score.Fitness, &score.Regions, &score.Path
	}
	e.Elapsed = time.Since(start)
	return e, nil
}
