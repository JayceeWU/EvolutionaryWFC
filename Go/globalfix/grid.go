// Package globalfix ports Python/globalfix: Zelda requirement checks, constructive placement of the player,
// key and door, and bounded repair. Every search breaks ties exactly as the Python reference does, so the
// same level gives the same placement, repair and cost.
package globalfix

import "container/heap"

// Inf marks an unreachable cell in carve searches.
const Inf = 1 << 30

// neighbourLists gives each row-major cell its neighbours in the Benchmark's order: left, right, up, down.
func neighbourLists(h, w int) [][]int {
	out := make([][]int, h*w)
	for y := range h {
		for x := range w {
			for _, d := range [4][2]int{{0, -1}, {0, 1}, {-1, 0}, {1, 0}} {
				ny, nx := y+d[0], x+d[1]
				if ny >= 0 && ny < h && nx >= 0 && nx < w {
					out[y*w+x] = append(out[y*w+x], ny*w+nx)
				}
			}
		}
	}
	return out
}

// bfsSteps is the step count from start over passable cells (-1 when unreachable); blocked < 0 for none.
func bfsSteps(passable []bool, start int, nbrs [][]int, blocked int) []int {
	dist := make([]int, len(passable))
	for i := range dist {
		dist[i] = -1
	}
	if start == blocked {
		return dist
	}
	dist[start] = 0
	queue := []int{start}
	for head := 0; head < len(queue); head++ {
		c := queue[head]
		for _, n := range nbrs[c] {
			if dist[n] < 0 && passable[n] && n != blocked {
				dist[n] = dist[c] + 1
				queue = append(queue, n)
			}
		}
	}
	return dist
}

type node struct{ cost, steps, cell int }
type nodeHeap []node

func (h nodeHeap) Len() int { return len(h) }
func (h nodeHeap) Less(i, j int) bool {
	a, b := h[i], h[j]
	if a.cost != b.cost {
		return a.cost < b.cost
	}
	if a.steps != b.steps {
		return a.steps < b.steps
	}
	return a.cell < b.cell
}
func (h nodeHeap) Swap(i, j int) { h[i], h[j] = h[j], h[i] }
func (h *nodeHeap) Push(x any)   { *h = append(*h, x.(node)) }
func (h *nodeHeap) Pop() any {
	old := *h
	x := old[len(old)-1]
	*h = old[:len(old)-1]
	return x
}

// search is one carve search: fewest walls entered, then fewest steps; parents follow pop order by cell index.
type search struct{ cost, steps, parent []int }

// carveSearch charges one for entering a wall and skips the blocked cell (-1 for none).
func carveSearch(open []bool, start int, nbrs [][]int, blocked int) search {
	n := len(open)
	s := search{make([]int, n), make([]int, n), make([]int, n)}
	for i := range n {
		s.cost[i], s.steps[i], s.parent[i] = Inf, Inf, -1
	}
	s.cost[start], s.steps[start] = 0, 0
	done := make([]bool, n)
	h := &nodeHeap{{0, 0, start}}
	for h.Len() > 0 {
		c := heap.Pop(h).(node)
		if done[c.cell] {
			continue
		}
		done[c.cell] = true
		for _, m := range nbrs[c.cell] {
			if done[m] || m == blocked {
				continue
			}
			cost := c.cost
			if !open[m] {
				cost++
			}
			steps := c.steps + 1
			if cost < s.cost[m] || (cost == s.cost[m] && steps < s.steps[m]) {
				s.cost[m], s.steps[m], s.parent[m] = cost, steps, c.cell
				heap.Push(h, node{cost, steps, m})
			}
		}
	}
	return s
}

// pathTo lists the cells from start to end (inclusive) along parent links.
func pathTo(parent []int, start, end int) []int {
	path := []int{end}
	for path[len(path)-1] != start {
		path = append(path, parent[path[len(path)-1]])
	}
	for i, j := 0, len(path)-1; i < j; i, j = i+1, j-1 {
		path[i], path[j] = path[j], path[i]
	}
	return path
}

// components labels each masked cell (-1 elsewhere) in row-major order of first cell and returns sizes.
func components(mask []bool, nbrs [][]int) ([]int, []int) {
	labels := make([]int, len(mask))
	for i := range labels {
		labels[i] = -1
	}
	var sizes []int
	for s := range mask {
		if !mask[s] || labels[s] >= 0 {
			continue
		}
		label := len(sizes)
		labels[s] = label
		queue := []int{s}
		for head := 0; head < len(queue); head++ {
			for _, n := range nbrs[queue[head]] {
				if mask[n] && labels[n] < 0 {
					labels[n] = label
					queue = append(queue, n)
				}
			}
		}
		sizes = append(sizes, len(queue))
	}
	return labels, sizes
}

func flatten(level [][]int) (int, int, []int) {
	h, w := len(level), len(level[0])
	cells := make([]int, 0, h*w)
	for _, row := range level {
		cells = append(cells, row...)
	}
	return h, w, cells
}

func unflatten(cells []int, h, w int) [][]int {
	out := make([][]int, h)
	for y := range h {
		out[y] = append([]int(nil), cells[y*w:(y+1)*w]...)
	}
	return out
}
