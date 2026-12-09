package evaluation

import (
	"encoding/json"
	"os"
	"testing"

	"github.com/JayceeWU/EWFC/Go/wfc"
)

type golden struct {
	Scores []struct {
		Level                [][]int
		Regions, Path        int
		Fitness16, Fitness32 float64
	}
	Evaluations []struct {
		Genotype      [][]int
		Seed          uint64
		InputPeriodic bool `json:"input_periodic"`
		PathTarget    int  `json:"path_target"`
		Status        wfc.Status
		Fitness       float64
		Regions, Path *int
	}
}

func loadGolden(t *testing.T) golden {
	t.Helper()
	data, err := os.ReadFile("testdata/golden.json")
	if err != nil {
		t.Fatal(err)
	}
	var g golden
	if err := json.Unmarshal(data, &g); err != nil {
		t.Fatal(err)
	}
	return g
}

func TestScoreMazeMatchesPython(t *testing.T) {
	for i, want := range loadGolden(t).Scores {
		a, b := ScoreMaze(want.Level, 16), ScoreMaze(want.Level, 32)
		if a.Regions != want.Regions || a.Path != want.Path || a.Fitness != want.Fitness16 || b.Fitness != want.Fitness32 {
			t.Errorf("level %d: got regions %d path %d fitness %v/%v, want %d %d %v/%v", i, a.Regions, a.Path,
				a.Fitness, b.Fitness, want.Regions, want.Path, want.Fitness16, want.Fitness32)
		}
	}
}

func TestEvaluateMazeMatchesPython(t *testing.T) {
	failures := 0
	for i, want := range loadGolden(t).Evaluations {
		cfg := wfc.DefaultConfig()
		cfg.InputPeriodic = want.InputPeriodic
		got, err := EvaluateMaze(want.Genotype, want.Seed, cfg, want.PathTarget, MazeSize)
		if err != nil {
			t.Fatal(err)
		}
		same := func(a, b *int) bool { return (a == nil) == (b == nil) && (a == nil || *a == *b) }
		if got.Status != want.Status || got.Fitness != want.Fitness || !same(got.Regions, want.Regions) ||
			!same(got.Path, want.Path) {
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

func TestMazeByHand(t *testing.T) {
	level := make([][]int, 8)
	for y := range level {
		level[y] = make([]int, 8)
	}
	level[3] = []int{1, 1, 1, 1, 1, 1, 1, 1} // one corridor: 1 region, path 7
	score := ScoreMaze(level, 32)
	if score.Regions != 1 || score.Path != 7 || score.Fitness != (1+7/(32+0.00000001))/2 {
		t.Errorf("corridor: %+v", score)
	}
	level[0][0] = 1
	if score := ScoreMaze(level, 32); score.Regions != 2 || score.Path != 7 {
		t.Errorf("corridor and isolated cell: %+v", score)
	}
	level[0][0] = 0
	level[3] = make([]int, 8) // all walls: no region, no path
	if score := ScoreMaze(level, 32); score != (MazeScore{}) {
		t.Errorf("walls: %+v", score)
	}
}

func TestSizedMaze(t *testing.T) {
	for _, size := range []int{16, 32} {
		target := DefaultMazePathTarget(size)
		if target != size*size/2 {
			t.Fatalf("size %d: target %d", size, target)
		}
		level := make([][]int, size)
		for y := range level {
			level[y] = make([]int, size)
		}
		for x := range level[0] {
			level[0][x] = 1
		}
		score := ScoreMazeSized(level, target, size)
		want := MazeScore{(1 + float64(size-1)/(float64(target)+1e-8)) / 2, 1, size - 1}
		if score != want {
			t.Fatalf("size %d: got %+v, want %+v", size, score, want)
		}
		input := [][]int{{1, 1, 1, 1}, {1, 1, 1, 1}, {1, 1, 1, 1}, {1, 1, 1, 1}}
		result, err := EvaluateMaze(input, 30, wfc.DefaultConfig(), target, size)
		meta := result.Metadata()
		if err != nil || meta.OutputShape != [2]int{size, size} || meta.Scoring["path_target"] != target ||
			result.Status != wfc.Success || len(result.WFC.Grid) != size || result.Path == nil || *result.Path != 2*(size-1) {
			t.Fatalf("size %d: unexpected result %+v, err %v", size, meta, err)
		}
		if ValidateMazePathTarget(target, size) != nil || ValidateMazePathTarget(size*size+1, size) == nil {
			t.Fatalf("size %d: path target validation", size)
		}
	}
}

func TestValidateMazePathTarget(t *testing.T) {
	for _, bad := range [][2]int{{0, MazeSize}, {65, MazeSize}, {1, 1}} {
		if ValidateMazePathTarget(bad[0], bad[1]) == nil {
			t.Errorf("path target %d at size %d accepted", bad[0], bad[1])
		}
	}
}
