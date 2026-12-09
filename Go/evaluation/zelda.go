package evaluation

import (
	"errors"
	"slices"
	"time"

	"github.com/JayceeWU/EWFC/Go/wfc"
)

// Benchmark ZeldaProblem IDs 0-5; the paper's Fig. 1 also draws scorpions and spiders, kept as 6 and 7
// and scored as the Benchmark's single enemy tile.
const (
	Wall = iota
	Empty
	Player
	Key
	Door
	Bat
	Scorpion
	Spider
)

const (
	ZeldaSize       = 16
	zeldaArea       = ZeldaSize * ZeldaSize
	ZeldaPathTarget = zeldaArea / 2
)

var (
	ZeldaTiles          = []int{Wall, Empty, Player, Key, Door, Bat, Scorpion, Spider}
	BenchmarkZeldaTiles = []int{Wall, Empty, Player, Key, Door, Bat}
	EnemyRange          = [2]int{1, 25}
)

// ValidateZeldaScoring checks a user-supplied enemy range and path target.
func ValidateZeldaScoring(enemyRange [2]int, pathTarget int) error {
	if low, high := enemyRange[0], enemyRange[1]; low < 0 || low > high || high >= zeldaArea ||
		pathTarget < 1 || pathTarget > 2*zeldaArea {
		return errors.New("enemy_range must be integers 0 <= low <= high < 256 and path_target in [1, 512]")
	}
	return nil
}

// benchmarkLevel merges every enemy type into the Benchmark's enemy tile 5.
func benchmarkLevel(level [][]int) [][]int {
	merged := make([][]int, len(level))
	for y, row := range level {
		merged[y] = make([]int, len(row))
		for x, t := range row {
			merged[y][x] = min(t, Bat)
		}
	}
	return merged
}

func countTiles(level [][]int, tile int) int {
	n := 0
	for _, row := range level {
		for _, t := range row {
			if t == tile {
				n++
			}
		}
	}
	return n
}

// firstTile is the first (x, y) holding tile in row-major order, as _get_certain_tiles(...)[0].
func firstTile(level [][]int, tile int) (int, int, bool) {
	for y, row := range level {
		for x, t := range row {
			if t == tile {
				return x, y, true
			}
		}
	}
	return 0, 0, false
}

// DistanceLength is the Benchmark's get_distance_length: steps from the first start tile to the first
// end tile, -1 when either is missing or the end is unreachable.
func DistanceLength(level [][]int, start, end int, passable func(int) bool) int {
	sx, sy, ok := firstTile(level, start)
	ex, ey, ok2 := firstTile(level, end)
	if !ok || !ok2 {
		return -1
	}
	return bfs(level, sx, sy, passable)[ey*len(level[0])+ex]
}

type ZeldaScore struct {
	Fitness   float64 `json:"fitness"`
	Entity    float64 `json:"entity"`
	Play      float64 `json:"play"`
	Regions   int     `json:"regions"`
	Players   int     `json:"players"`
	Keys      int     `json:"keys"`
	Doors     int     `json:"doors"`
	Enemies   int     `json:"enemies"`
	PlayerKey int     `json:"player_key"`
	KeyDoor   int     `json:"key_door"`
}

// StaticallySolvable reports whether the unique player can reach the key and then the door.
func (s ZeldaScore) StaticallySolvable() bool {
	return s.Players == 1 && s.Keys == 1 && s.Doors == 1 && s.PlayerKey > 0 && s.KeyDoor > 0
}

// zeldaInfo is the Benchmark's ZeldaProblem.info metrics, without the paths it only needs for diversity.
func zeldaInfo(level [][]int) ZeldaScore {
	level = benchmarkLevel(level)
	in := func(tiles ...int) func(int) bool { return func(t int) bool { return slices.Contains(tiles, t) } }
	return ZeldaScore{
		Regions: NumberRegions(level, in(Empty, Player, Key, Door, Bat)),
		Players: countTiles(level, Player), Keys: countTiles(level, Key),
		Doors: countTiles(level, Door), Enemies: countTiles(level, Bat),
		PlayerKey: DistanceLength(level, Player, Key, in(Empty, Player, Key, Bat)),
		KeyDoor:   DistanceLength(level, Key, Door, in(Empty, Player, Key, Door, Bat)),
	}
}

// entityReward is Rentity: one player, one key, one door and enemies within enemyRange.
func entityReward(s ZeldaScore, enemyRange [2]int) float64 {
	one := func(n int) float64 { return RangeReward(float64(n), 0, 1, 1, zeldaArea) }
	enemies := RangeReward(float64(s.Enemies), 0, float64(enemyRange[0]), float64(enemyRange[1]), zeldaArea)
	return (one(s.Players) + one(s.Keys) + one(s.Doors) + enemies) / 4
}

// playReward is Rplay: 0 unless exactly one player, key and door; then mean of reachability and the length bonus.
func playReward(s ZeldaScore, pathTarget int) float64 {
	if s.Players != 1 || s.Keys != 1 || s.Doors != 1 {
		return 0
	}
	reach := 0.0
	for _, d := range []int{s.PlayerKey, s.KeyDoor} {
		if d > 0 {
			reach++
		}
	}
	reach /= 2
	bonus := 0.0
	if reach == 1 {
		bonus = RangeReward(float64(s.PlayerKey+s.KeyDoor), 0, float64(pathTarget), 2*zeldaArea, 2*zeldaArea)
	}
	return (reach + bonus) / 2
}

// ScoreZelda scores a 16x16 level with 0.7 * Rentity + 0.3 * Rplay; enemies may use any of tiles 5-7.
func ScoreZelda(level [][]int, enemyRange [2]int, pathTarget int) ZeldaScore {
	s := zeldaInfo(level)
	s.Entity, s.Play = entityReward(s, enemyRange), playReward(s, pathTarget)
	// Explicit conversions keep the products rounded separately (no fused multiply-add), as in Python.
	s.Fitness = float64(0.7*s.Entity) + float64(0.3*s.Play)
	return s
}

type ZeldaEvaluation struct {
	Status     wfc.Status
	Fitness    float64
	Score      *ZeldaScore // nil when generation failed
	WFC        wfc.Result
	Elapsed    time.Duration
	Tiles      []int
	EnemyRange [2]int
	PathTarget int
}

// ZeldaMetadata has the JSON layout of Python's ZeldaEvaluation.metadata().
type ZeldaMetadata struct {
	Status         wfc.Status     `json:"status"`
	Fitness        float64        `json:"fitness"`
	Score          *ZeldaScore    `json:"score"`
	ElapsedSeconds float64        `json:"elapsed_seconds"`
	WFC            wfc.Metadata   `json:"wfc"`
	OutputShape    [2]int         `json:"output_shape"`
	Tiles          []int          `json:"tiles"`
	Scoring        map[string]any `json:"scoring"`
}

func (e ZeldaEvaluation) Metadata() ZeldaMetadata {
	return ZeldaMetadata{e.Status, e.Fitness, e.Score, e.Elapsed.Seconds(), e.WFC.Metadata(),
		[2]int{ZeldaSize, ZeldaSize}, e.Tiles, map[string]any{"name": "0.7 * Rentity + 0.3 * Rplay",
			"enemy_range": e.EnemyRange, "path_target": e.PathTarget, "failure_fitness": 0.0}}
}

// EvaluateZelda generates a 16x16 level exactly once; failed generations get fitness 0 and no score.
// tiles is the genotype tileset recorded in the metadata.
func EvaluateZelda(sample [][]int, seed uint64, cfg wfc.Config, tiles []int, enemyRange [2]int,
	pathTarget int) (ZeldaEvaluation, error) {
	start := time.Now()
	res, err := wfc.Generate(sample, ZeldaSize, ZeldaSize, seed, cfg)
	if err != nil {
		return ZeldaEvaluation{}, err
	}
	e := ZeldaEvaluation{Status: res.Status, WFC: res, Tiles: slices.Clone(tiles), EnemyRange: enemyRange,
		PathTarget: pathTarget}
	if res.Status == wfc.Success {
		score := ScoreZelda(res.Grid, enemyRange, pathTarget)
		e.Fitness, e.Score = score.Fitness, &score
	}
	e.Elapsed = time.Since(start)
	return e, nil
}
