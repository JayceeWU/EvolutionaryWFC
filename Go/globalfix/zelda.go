package globalfix

import (
	"slices"
	"sort"

	"github.com/JayceeWU/EWFC/Go/evaluation"
)

// Zelda tiles, as defined by the evaluation package.
const (
	Wall, Empty, Player, Key, Door = evaluation.Wall, evaluation.Empty, evaluation.Player, evaluation.Key, evaluation.Door
)

// PlacementTiles is the genotype tileset when entities are placed after generation.
var PlacementTiles = []int{Wall, Empty, evaluation.Bat, evaluation.Scorpion, evaluation.Spider}

func isEntity(t int) bool { return t == Player || t == Key || t == Door }
func isEnemy(t int) bool  { return t >= evaluation.Bat && t <= evaluation.Spider }

// Solvable reports Python's check(level)["solvable"]: exactly one player, key and door, and both of the
// Benchmark's distances (player->key avoiding the door, key->door) positive.
func Solvable(level [][]int) bool {
	return evaluation.ScoreZelda(level, evaluation.EnemyRange, evaluation.ZeldaPathTarget).StaticallySolvable()
}

// PlaceResult is Python's PlaceResult; Positions are (player, key, door) cell indices.
type PlaceResult struct {
	Status    string
	Level     [][]int
	Positions []int
	Cost      int
}

// PlaceMetadata has the layout of PlaceResult.metadata().
type PlaceMetadata struct {
	Status    string `json:"status"`
	Positions []int  `json:"positions"`
	Cost      int    `json:"cost"`
}

func (r PlaceResult) Metadata() PlaceMetadata { return PlaceMetadata{r.Status, r.Positions, r.Cost} }

// argmaxFirst returns the cell with the largest value, the lowest index on ties.
func argmaxFirst(cells []int, value func(int) int) int {
	best := cells[0]
	for _, c := range cells[1:] {
		if value(c) > value(best) {
			best = c
		}
	}
	return best
}

// Place puts one player, key and door on the largest open region of an entity-free level (Python's place).
func Place(level [][]int) PlaceResult {
	h, w, cells := flatten(level)
	nbrs := neighbourLists(h, w)
	passable := make([]bool, len(cells))
	empty := make([]bool, len(cells))
	for i, c := range cells {
		passable[i], empty[i] = c == Empty || isEnemy(c), c == Empty
	}
	labels, sizes := components(passable, nbrs)
	counts := make([]int, len(sizes))
	for i, l := range labels {
		if l >= 0 && empty[i] {
			counts[l]++
		}
	}
	if len(counts) == 0 || slices.Max(counts) < 3 {
		return PlaceResult{"no_room", unflatten(cells, h, w), nil, 0}
	}
	region := slices.Index(counts, slices.Max(counts))
	var in []int
	for i := range cells {
		if labels[i] == region && empty[i] {
			in = append(in, i)
		}
	}
	d0 := bfsSteps(passable, in[0], nbrs, -1)
	a := argmaxFirst(in, func(i int) int { return d0[i] })
	da := bfsSteps(passable, a, nbrs, -1)
	b := argmaxFirst(in, func(i int) int { return da[i] })
	fromDoor := bfsSteps(passable, b, nbrs, -1)
	// No shortest path to another empty tile can go through the farthest one (b).
	keys := slices.DeleteFunc(in, func(i int) bool { return i == a || i == b })
	k := argmaxFirst(keys, func(i int) int { return da[i] + fromDoor[i] })
	out := slices.Clone(cells)
	out[a], out[k], out[b] = Player, Key, Door
	return PlaceResult{"ok", unflatten(out, h, w), []int{a, k, b}, 3}
}

// RepairResult is Python's RepairResult; Cost and Carved are nil when unknown.
type RepairResult struct {
	Status    string
	Level     [][]int
	Cost      *int
	Base      int
	Removed   int
	Placed    int
	Carved    *int
	Positions []int
}

// RepairMetadata has the layout of RepairResult.metadata().
type RepairMetadata struct {
	Status    string `json:"status"`
	Cost      *int   `json:"cost"`
	Base      int    `json:"base"`
	Removed   int    `json:"removed"`
	Placed    int    `json:"placed"`
	Carved    *int   `json:"carved"`
	Positions []int  `json:"positions"`
}

func (r RepairResult) Metadata() RepairMetadata {
	return RepairMetadata{r.Status, r.Cost, r.Base, r.Removed, r.Placed, r.Carved, r.Positions}
}

// choose is Python's _choose: the empty cell outside excluded with the lowest cost, longest route, lowest index.
func choose(empty []bool, excluded map[int]bool, cost, steps []int) int {
	best := -1
	for i, ok := range empty {
		if !ok || excluded[i] || cost[i] >= Inf {
			continue
		}
		if best < 0 || cost[i] < cost[best] || (cost[i] == cost[best] && steps[i] > steps[best]) {
			best = i
		}
	}
	return best
}

type completed struct {
	cells     []int
	positions [3]int
	carved    int
	steps     int
}

type searchKey struct{ start, blocked int }

// complete is Python's _complete: place missing entities next to kept ones (-1 = missing), open both legs.
func complete(cleared []int, nbrs [][]int, find func(int, int) search, p, k, d int) (completed, bool) {
	empty := make([]bool, len(cleared))
	for i, c := range cleared {
		empty[i] = c == Empty
	}
	taken := map[int]bool{}
	for _, x := range []int{p, k, d} {
		if x >= 0 {
			taken[x] = true
		}
	}
	if k < 0 {
		var cost, steps []int
		if p < 0 {
			s := find(d, -1)
			cost, steps = s.cost, s.steps
		} else {
			s := find(p, d)
			cost, steps = slices.Clone(s.cost), slices.Clone(s.steps)
			if d >= 0 {
				s2 := find(d, -1)
				for i := range cost {
					cost[i] = min(cost[i]+s2.cost[i], Inf)
					steps[i] += s2.steps[i]
				}
			}
		}
		if k = choose(empty, taken, cost, steps); k < 0 {
			return completed{}, false
		}
		taken[k] = true
	}
	if p < 0 {
		s := find(k, d)
		if p = choose(empty, taken, s.cost, s.steps); p < 0 {
			return completed{}, false
		}
		taken[p] = true
	}
	leg1 := find(p, d)
	if leg1.cost[k] >= Inf {
		return completed{}, false
	}
	route1 := pathTo(leg1.parent, p, k)
	if d < 0 {
		excluded := map[int]bool{}
		for x := range taken {
			excluded[x] = true
		}
		for _, c := range route1 {
			excluded[c] = true
		}
		s := find(k, -1)
		if d = choose(empty, excluded, s.cost, s.steps); d < 0 {
			return completed{}, false
		}
	}
	out := slices.Clone(cleared)
	out[p], out[k], out[d] = Player, Key, Door
	carved := 0
	for _, c := range route1 {
		if out[c] == Wall {
			out[c] = Empty
			carved++
		}
	}
	var leg2 search
	if carved == 0 {
		leg2 = find(k, -1)
	} else {
		open := make([]bool, len(out))
		for i, c := range out {
			open[i] = c != Wall
		}
		leg2 = carveSearch(open, k, nbrs, -1)
	}
	for _, c := range pathTo(leg2.parent, k, d) {
		if out[c] == Wall {
			out[c] = Empty
			carved++
		}
	}
	return completed{out, [3]int{p, k, d}, carved, leg1.steps[k] + leg2.steps[d]}, true
}

func less(changed, steps int, pos [3]int, bestChanged, bestSteps int, bestPos [3]int) bool {
	if changed != bestChanged {
		return changed < bestChanged
	}
	if steps != bestSteps {
		return steps > bestSteps
	}
	return slices.Compare(pos[:], bestPos[:]) < 0
}

// connectedEntities searches zero-wall routes by BFS. With all entities
// present, keeping one of each and carving no walls attains the lower bound
// on edits. The repair's route-length and position tie-breaks still apply.
func connectedEntities(open []bool, nbrs [][]int, players, keys, doors []int) ([3]int, bool) {
	doorSteps := make(map[int][]int, len(doors))
	for _, door := range doors {
		doorSteps[door] = bfsSteps(open, door, nbrs, -1)
	}
	var best [3]int
	bestSteps := -1
	for _, player := range players {
		for _, door := range doors {
			toKey := bfsSteps(open, player, nbrs, door)
			toDoor := doorSteps[door]
			for _, key := range keys {
				if toKey[key] < 0 || toDoor[key] < 0 {
					continue
				}
				pos, steps := [3]int{player, key, door}, toKey[key]+toDoor[key]
				if less(0, steps, pos, 0, bestSteps, best) {
					best, bestSteps = pos, steps
				}
			}
		}
	}
	return best, bestSteps >= 0
}

// Repair is Python's repair(level, cap): the fewest-change fix, with cost = cells whose tile changed.
func Repair(level [][]int, limit int) RepairResult {
	h, w, cells := flatten(level)
	nbrs := neighbourLists(h, w)
	var players, keys, doors []int
	for i, c := range cells {
		switch c {
		case Player:
			players = append(players, i)
		case Key:
			keys = append(keys, i)
		case Door:
			doors = append(doors, i)
		}
	}
	removed, placed := 0, 0
	for _, x := range [][]int{players, keys, doors} {
		removed += max(len(x)-1, 0)
		if len(x) == 0 {
			placed++
		}
	}
	base := removed + placed
	original := unflatten(cells, h, w)
	fail := func(status string) RepairResult {
		return RepairResult{status, original, nil, base, removed, placed, nil, nil}
	}
	if max(removed, placed) > limit {
		return fail("over_budget")
	}
	cleared := make([]int, len(cells))
	open := make([]bool, len(cells))
	for i, c := range cells {
		cleared[i] = c
		if isEntity(c) {
			cleared[i] = Empty
		}
		open[i] = cleared[i] != Wall
	}
	status := func(cost int) string {
		if cost <= limit {
			return "ok"
		}
		return "over_budget"
	}
	if len(players)+len(keys)+len(doors) == 0 {
		r := Place(unflatten(cleared, h, w))
		if r.Status != "ok" {
			return fail("no_room")
		}
		cost, carved := base, 0
		return RepairResult{status(base), r.Level, &cost, base, removed, placed, &carved, r.Positions}
	}
	all := len(players) > 0 && len(keys) > 0 && len(doors) > 0
	if all && removed > 32 {
		// Unbounded replay encounters many duplicate entities. Avoid
		// constructing the full Cartesian product when a zero-wall route exists.
		if best, ok := connectedEntities(open, nbrs, players, keys, doors); ok {
			cleared[best[0]], cleared[best[1]], cleared[best[2]] = Player, Key, Door
			carved := 0
			return RepairResult{status(removed), unflatten(cleared, h, w), &removed, base, removed, placed,
				&carved, best[:]}
		}
	}
	cache := map[searchKey]search{}
	find := func(start, blocked int) search {
		key := searchKey{start, blocked}
		if s, ok := cache[key]; ok {
			return s
		}
		s := carveSearch(open, start, nbrs, blocked)
		cache[key] = s
		return s
	}
	orMissing := func(x []int) []int {
		if len(x) == 0 {
			return []int{-1}
		}
		return x
	}
	type combo struct{ p, k, d, bound int }
	var combos []combo
	for _, p := range orMissing(players) {
		for _, k := range orMissing(keys) {
			for _, d := range orMissing(doors) {
				c := combo{p, k, d, 0}
				if all {
					c.bound = max(find(p, d).cost[k], find(d, -1).cost[k])
					if c.bound >= Inf {
						continue
					}
				}
				combos = append(combos, c)
			}
		}
	}
	if all { // evaluation order by lower bound; the selection below is the exhaustive optimum regardless
		sort.SliceStable(combos, func(i, j int) bool {
			a, b := combos[i], combos[j]
			return a.bound < b.bound || (a.bound == b.bound && slices.Compare([]int{a.p, a.k, a.d}, []int{b.p, b.k, b.d}) < 0)
		})
	}
	var best completed
	bestChanged, found := 0, false
	for _, c := range combos {
		if all && found && removed+c.bound > bestChanged {
			break
		}
		done, ok := complete(cleared, nbrs, find, c.p, c.k, c.d)
		if !ok {
			continue
		}
		changed := 0
		for i := range cells {
			if done.cells[i] != cells[i] {
				changed++
			}
		}
		if !found || less(changed, done.steps, done.positions, bestChanged, best.steps, best.positions) {
			best, bestChanged, found = done, changed, true
		}
	}
	if !found {
		return fail("no_room")
	}
	cost, carved := bestChanged, best.carved
	return RepairResult{status(cost), unflatten(best.cells, h, w), &cost, base, removed, placed, &carved,
		best.positions[:]}
}
