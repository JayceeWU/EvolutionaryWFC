package ea

import (
	"encoding/json"
	"errors"
	"fmt"
	"slices"
)

// LockedTile fixes a zero-based cell in the 4×4 WFC input throughout a run.
type LockedTile struct {
	Row  int `json:"row"`
	Col  int `json:"col"`
	Tile int `json:"tile"`
}

func (lock *LockedTile) UnmarshalJSON(data []byte) error {
	var fields struct {
		Row  *int `json:"row"`
		Col  *int `json:"col"`
		Tile *int `json:"tile"`
	}
	if err := json.Unmarshal(data, &fields); err != nil {
		return err
	}
	if fields.Row == nil || fields.Col == nil || fields.Tile == nil {
		return errors.New("locked tile requires integer row, col and tile fields")
	}
	*lock = LockedTile{Row: *fields.Row, Col: *fields.Col, Tile: *fields.Tile}
	return nil
}

func unlockedPositions(locks []LockedTile, tiles []int) ([]int, error) {
	if len(locks) == 0 {
		return nil, nil
	}
	var fixed [16]bool
	for _, lock := range locks {
		if lock.Row < 0 || lock.Row >= 4 || lock.Col < 0 || lock.Col >= 4 {
			return nil, fmt.Errorf("locked tile position (%d, %d) is outside the 4×4 input", lock.Row, lock.Col)
		}
		position := lock.Row*4 + lock.Col
		if fixed[position] {
			return nil, fmt.Errorf("duplicate locked tile position (%d, %d)", lock.Row, lock.Col)
		}
		if !slices.Contains(tiles, lock.Tile) {
			return nil, fmt.Errorf("locked tile %d is outside the domain tileset", lock.Tile)
		}
		fixed[position] = true
	}
	free := make([]int, 0, len(fixed)-len(locks))
	for i, locked := range fixed {
		if !locked {
			free = append(free, i)
		}
	}
	return free, nil
}

func applyLocks(population [][]int, locks []LockedTile) {
	for _, lock := range locks {
		position := lock.Row*4 + lock.Col
		for _, g := range population {
			g[position] = lock.Tile
		}
	}
}
