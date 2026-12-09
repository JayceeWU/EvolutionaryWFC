package evaluation

import (
	"encoding/json"
	"os"
	"slices"
	"testing"

	"github.com/JayceeWU/EWFC/Go/wfc"
)

type zeldaGolden struct {
	Scores []struct {
		Level   [][]int
		Results []struct {
			EnemyRange [2]int `json:"enemy_range"`
			PathTarget int    `json:"path_target"`
			ZeldaScore
		}
	}
	Evaluations []struct {
		Genotype      [][]int
		Seed          uint64
		InputPeriodic bool   `json:"input_periodic"`
		Tiles         []int  `json:"tiles"`
		EnemyRange    [2]int `json:"enemy_range"`
		PathTarget    int    `json:"path_target"`
		Status        wfc.Status
		Fitness       float64
		Score         *ZeldaScore
	}
}

func loadZeldaGolden(t *testing.T) zeldaGolden {
	t.Helper()
	data, err := os.ReadFile("testdata/zelda_golden.json")
	if err != nil {
		t.Fatal(err)
	}
	var g zeldaGolden
	if err := json.Unmarshal(data, &g); err != nil {
		t.Fatal(err)
	}
	return g
}

func TestScoreZeldaMatchesPython(t *testing.T) {
	playable := 0
	for i, level := range loadZeldaGolden(t).Scores {
		for _, want := range level.Results {
			got := ScoreZelda(level.Level, want.EnemyRange, want.PathTarget)
			if got != want.ZeldaScore {
				t.Errorf("level %d, enemies %v, target %d: got %+v, want %+v", i, want.EnemyRange,
					want.PathTarget, got, want.ZeldaScore)
			}
			if got.Play > 0 {
				playable++
			}
		}
	}
	if playable == 0 {
		t.Error("golden data should include levels with Rplay > 0")
	}
}

func TestEvaluateZeldaMatchesPython(t *testing.T) {
	failures := 0
	for i, want := range loadZeldaGolden(t).Evaluations {
		cfg := wfc.DefaultConfig()
		cfg.InputPeriodic = want.InputPeriodic
		got, err := EvaluateZelda(want.Genotype, want.Seed, cfg, want.Tiles, want.EnemyRange, want.PathTarget)
		if err != nil {
			t.Fatal(err)
		}
		sameScore := (got.Score == nil) == (want.Score == nil) && (got.Score == nil || *got.Score == *want.Score)
		if got.Status != want.Status || got.Fitness != want.Fitness || !sameScore {
			t.Errorf("evaluation %d: got %s %v, want %s %v", i, got.Status, got.Fitness, want.Status, want.Fitness)
		}
		if got.Status != wfc.Success {
			failures++
		}
	}
	if failures == 0 {
		t.Error("golden data should include failed generations")
	}
}

func emptyZelda() [][]int {
	level := make([][]int, ZeldaSize)
	for y := range level {
		level[y] = make([]int, ZeldaSize)
	}
	return level
}

func TestZeldaByHand(t *testing.T) {
	level := emptyZelda()
	for x := range level[8] {
		level[8][x] = Empty
	}
	level[8][0], level[8][7], level[8][15] = Player, Key, Door // player-key 7 steps, key-door 8 steps
	s := ScoreZelda(level, EnemyRange, ZeldaPathTarget)
	// Variables, not constants: Go evaluates constant expressions exactly instead of in float64.
	entity, play := 0.75, (1+15/(float64(ZeldaPathTarget)+0.00000001))/2
	if s.Regions != 1 || s.PlayerKey != 7 || s.KeyDoor != 8 || s.Entity != entity || s.Play != play ||
		s.Fitness != float64(0.7*entity)+float64(0.3*play) {
		t.Errorf("corridor: %+v", s)
	}
	level[8][3] = Door // the player may not walk through a door: key unreachable, only key-door counts
	level[8][15] = Empty
	if s := ScoreZelda(level, EnemyRange, ZeldaPathTarget); s.PlayerKey != -1 || s.KeyDoor != 4 || s.Play != 0.25 {
		t.Errorf("door between player and key: %+v", s)
	}
	level[8][1], level[8][2] = Scorpion, Spider // both count as enemies and are passable
	if s := ScoreZelda(level, EnemyRange, ZeldaPathTarget); s.Enemies != 2 || s.Regions != 1 || s.Entity != 1 {
		t.Errorf("scorpion and spider: %+v", s)
	}
	if s := ScoreZelda(emptyZelda(), EnemyRange, ZeldaPathTarget); s != (ZeldaScore{PlayerKey: -1, KeyDoor: -1}) {
		t.Errorf("walls: %+v", s)
	}
}

func TestZeldaScoringValidationAndMetadata(t *testing.T) {
	for _, bad := range []struct {
		enemies [2]int
		target  int
	}{{[2]int{-1, 25}, 128}, {[2]int{26, 25}, 128}, {[2]int{1, 256}, 128}, {EnemyRange, 0}, {EnemyRange, 513}} {
		if ValidateZeldaScoring(bad.enemies, bad.target) == nil {
			t.Errorf("enemies %v, target %d accepted", bad.enemies, bad.target)
		}
	}
	ok := [][]int{{0, 0, 0, 0}, {0, 1, 2, 0}, {0, 3, 1, 4}, {0, 1, 5, 1}}
	e, err := EvaluateZelda(ok, 0, wfc.DefaultConfig(), ZeldaTiles, EnemyRange, ZeldaPathTarget)
	if err != nil || !slices.Equal(e.Metadata().Tiles, ZeldaTiles) {
		t.Errorf("valid evaluation: %v, %+v", err, e.Metadata())
	}
}

func BenchmarkEvaluateZelda(b *testing.B) {
	sample := [][]int{{0, 0, 0, 0}, {0, 1, 2, 0}, {0, 3, 1, 4}, {0, 1, 5, 1}} // Python/WFC/examples/zelda.json
	cfg := wfc.DefaultConfig()
	for i := range b.N {
		if _, err := EvaluateZelda(sample, uint64(i), cfg, ZeldaTiles, EnemyRange, ZeldaPathTarget); err != nil {
			b.Fatal(err)
		}
	}
}
