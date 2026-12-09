// Package cli holds the small helpers shared by the command-line tools.
package cli

import (
	"encoding/json"
	"fmt"
	"math"
	"os"
	"slices"
	"strconv"
	"strings"
)

// WriteJSON writes v as indented JSON.
func WriteJSON(path string, v any) error {
	data, err := json.MarshalIndent(v, "", "  ")
	if err != nil {
		return err
	}
	return os.WriteFile(path, data, 0o644)
}

// ValidateGrid checks a decoded map. A zero shape accepts any nonempty rectangle.
func ValidateGrid(grid [][]int, shape [2]int, tiles []int) error {
	if len(grid) == 0 || len(grid[0]) == 0 {
		return fmt.Errorf("grid must be nonempty")
	}
	if shape == [2]int{} {
		shape = [2]int{len(grid), len(grid[0])}
	}
	if len(grid) != shape[0] {
		return fmt.Errorf("grid must have shape %dx%d", shape[0], shape[1])
	}
	for _, row := range grid {
		if len(row) != shape[1] {
			return fmt.Errorf("grid must have shape %dx%d", shape[0], shape[1])
		}
		for _, tile := range row {
			if !slices.Contains(tiles, tile) {
				return fmt.Errorf("tile %d is outside the tileset %v", tile, tiles)
			}
		}
	}
	return nil
}

// Range parses the half-open range START:STOP given to the flag -name.
func Range(name, span string) (uint64, uint64, error) {
	lo, hi, ok := strings.Cut(span, ":")
	start, err1 := strconv.ParseUint(lo, 10, 64)
	stop, err2 := strconv.ParseUint(hi, 10, 64)
	if !ok || err1 != nil || err2 != nil || start >= stop {
		return 0, 0, fmt.Errorf("-%s must be START:STOP with START < STOP", name)
	}
	return start, stop, nil
}

// Seeds expands the -seed-range value START:STOP.
func Seeds(span string) ([]uint64, error) {
	start, stop, err := Range("seed-range", span)
	if err != nil {
		return nil, err
	}
	seeds := make([]uint64, 0, stop-start)
	for s := start; s < stop; s++ {
		seeds = append(seeds, s)
	}
	return seeds, nil
}

// Quantile is np.quantile's default linear interpolation over already sorted values.
func Quantile(sorted []float64, q float64) float64 {
	pos := q * float64(len(sorted)-1)
	lo := int(math.Floor(pos))
	if lo+1 >= len(sorted) {
		return sorted[lo]
	}
	return sorted[lo] + (sorted[lo+1]-sorted[lo])*(pos-float64(lo))
}
