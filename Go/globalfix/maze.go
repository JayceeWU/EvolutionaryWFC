package globalfix

// MazeRepair contains both repairs of a binary level. A nil cost indicates a
// level without any floor, which neither repair can make connected.
type MazeRepair struct {
	Regions    int
	CarveCost  *int
	CarveLevel [][]int
	FillCost   *int
	FillLevel  [][]int
}

func largestRegion(sizes []int) int {
	largest := 0
	for label, size := range sizes {
		if size > sizes[largest] {
			largest = label
		}
	}
	return largest
}

// RepairMaze mirrors Python's fill and greedy carve repairs, including tie
// breaking by cost, steps, target cell, and start cell.
func RepairMaze(level [][]int) MazeRepair {
	return repairMaze(level, true, true)
}

// CarveMaze connects all floor regions by opening walls.
func CarveMaze(level [][]int) ([][]int, *int) {
	result := repairMaze(level, true, false)
	return result.CarveLevel, result.CarveCost
}

// FillMaze keeps the largest floor region and fills the others with walls.
func FillMaze(level [][]int) ([][]int, *int) {
	result := repairMaze(level, false, true)
	return result.FillLevel, result.FillCost
}

func repairMaze(level [][]int, carve, fill bool) MazeRepair {
	h, w, cells := flatten(level)
	neighbors := neighbourLists(h, w)
	floor := make([]bool, len(cells))
	for i, cell := range cells {
		floor[i] = cell == 1
	}
	labels, sizes := components(floor, neighbors)
	result := MazeRepair{Regions: len(sizes)}
	if result.Regions == 0 {
		return MazeRepair{CarveLevel: unflatten(cells, h, w), FillLevel: unflatten(cells, h, w)}
	}
	if fill {
		main := largestRegion(sizes)
		filled := append([]int(nil), cells...)
		fillCost := 0
		for i, label := range labels {
			if label >= 0 && label != main {
				filled[i] = 0
				fillCost++
			}
		}
		result.FillLevel, result.FillCost = unflatten(filled, h, w), &fillCost
	}
	if carve {
		carveCost := carveFloor(cells, floor, labels, sizes, neighbors)
		result.CarveLevel, result.CarveCost = unflatten(cells, h, w), &carveCost
	}
	return result
}

func carveFloor(cells []int, floor []bool, labels, sizes []int, neighbors [][]int) int {
	carveCost := 0
	for len(sizes) > 1 {
		main := largestRegion(sizes)
		// Traversing starts and targets in index order leaves an explicit
		// target tie-break below and keeps the first start for equal targets.
		bestCost, bestSteps, bestStart, bestTarget := Inf, Inf, -1, -1
		var bestParent []int
		for start, label := range labels {
			if label != main {
				continue
			}
			route := carveSearch(floor, start, neighbors, -1)
			for target, other := range labels {
				if other < 0 || other == main {
					continue
				}
				cost, steps := route.cost[target], route.steps[target]
				if cost < bestCost || (cost == bestCost && (steps < bestSteps ||
					(steps == bestSteps && target < bestTarget))) {
					bestCost, bestSteps, bestStart, bestTarget = cost, steps, start, target
					bestParent = route.parent
				}
			}
		}
		for _, cell := range pathTo(bestParent, bestStart, bestTarget) {
			if cells[cell] == 0 {
				cells[cell], floor[cell] = 1, true
				carveCost++
			}
		}
		labels, sizes = components(floor, neighbors)
	}
	return carveCost
}
