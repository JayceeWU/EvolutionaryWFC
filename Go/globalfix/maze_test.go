package globalfix

import (
	"encoding/json"
	"os"
	"reflect"
	"testing"
)

func TestMazeRepairsMatchPython(t *testing.T) {
	var cases []struct {
		Level      [][]int
		Regions    int
		CarveCost  *int    `json:"carve_cost"`
		CarveLevel [][]int `json:"carve_level"`
		FillCost   *int    `json:"fill_cost"`
		FillLevel  [][]int `json:"fill_level"`
	}
	data, err := os.ReadFile("testdata/maze_golden.json")
	if err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(data, &cases); err != nil {
		t.Fatal(err)
	}
	for i, c := range cases {
		want := MazeRepair{c.Regions, c.CarveCost, c.CarveLevel, c.FillCost, c.FillLevel}
		fixed := RepairMaze(c.Level)
		if !reflect.DeepEqual(fixed, want) {
			t.Fatalf("case %d: repair differs from Python", i)
		}
		carved, carveCost := CarveMaze(c.Level)
		filled, fillCost := FillMaze(c.Level)
		if !reflect.DeepEqual(carved, want.CarveLevel) || !reflect.DeepEqual(carveCost, want.CarveCost) ||
			!reflect.DeepEqual(filled, want.FillLevel) || !reflect.DeepEqual(fillCost, want.FillCost) {
			t.Fatalf("case %d: individual repair differs from Python", i)
		}
	}
}
