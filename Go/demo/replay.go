package demo

import (
	"context"
	"fmt"
	"sync"
	"sync/atomic"
)

// Replay is a versioned recording of one report table, in seed-major order.
// Only the first seed in each condition retains detailed search and map samples.
type Replay struct {
	Version    int               `json:"version"`
	Case       string            `json:"case"`
	Conditions []ReplayCondition `json:"conditions"`
	Runs       []ReplayRun       `json:"runs"`
}

type ReplayCondition struct {
	ID             string  `json:"id"`
	Label          string  `json:"label"`
	Domain         string  `json:"domain"`
	Representation string  `json:"representation,omitempty"`
	SearchCalls    int     `json:"searchCalls"`
	Attempts       int     `json:"attempts"`
	ReportTimeMS   float64 `json:"reportTimeMs,omitempty"`
}

type ReplayRun struct {
	Condition   string         `json:"condition"`
	Seed        uint64         `json:"seed"`
	SearchCalls int            `json:"searchCalls"`
	Attempts    int            `json:"attempts"`
	ScoreSum    float64        `json:"scoreSum,omitempty"`
	Connected   int            `json:"connected,omitempty"`
	Path16      int            `json:"path16,omitempty"`
	Path32      int            `json:"path32,omitempty"`
	Solvable    int            `json:"solvable,omitempty"`
	Distinct    int            `json:"distinct,omitempty"`
	WallVariety *float64       `json:"wallVariety,omitempty"`
	Input       [][]int        `json:"input,omitempty"`
	Level       [][]int        `json:"level,omitempty"`
	Search      []ReplayPoint  `json:"search,omitempty"`
	Samples     []ReplaySample `json:"samples,omitempty"`
}

type ReplayPoint struct {
	Calls int     `json:"calls"`
	Score float64 `json:"score"`
}

type ReplaySample struct {
	At        int     `json:"at"`
	Seed      uint64  `json:"seed"`
	Score     float64 `json:"score"`
	Status    string  `json:"status"`
	Placement string  `json:"placement,omitempty"`
	Raw       [][]int `json:"raw,omitempty"`
	Level     [][]int `json:"level,omitempty"`
}

type replayRecorder func(string, uint64, bool) (ReplayRun, error)

const replaySeedCount = 30

func replayProtocol(id string) ([]ReplayCondition, uint64, replayRecorder) {
	switch id {
	case "e39":
		return []ReplayCondition{
			{ID: "single", Label: "Single evaluation", Domain: "maze", SearchCalls: 1000, Attempts: 100},
			{ID: "fixed5", Label: "Fixed five", Domain: "maze", SearchCalls: 1000, Attempts: 100},
			{ID: "racing", Label: "Racing", Domain: "maze", SearchCalls: 1000, Attempts: 100},
		}, 4000, RecordE39
	case "e38":
		// Timing comes from the report's original native run, not this recorder.
		// Source: Python/EA/experiments/e38_zelda_placement_increment/summary.json.
		return []ReplayCondition{
			{ID: "uniform", Label: "No search", Domain: "zelda", Attempts: 100, ReportTimeMS: 2.294704854368932},
			{ID: "ea", Label: "EA", Domain: "zelda", SearchCalls: 1000, Attempts: 100, ReportTimeMS: 19.072947766666665},
		}, 4100, RecordE38
	case "e24":
		var conditions []ReplayCondition
		for _, domain := range []string{"maze", "zelda"} {
			for _, rep := range []string{"direct", "wfc_symmetry1", "wfc_symmetry8"} {
				attempts := 30
				if rep == "direct" {
					attempts = 0
				}
				for _, method := range [][2]string{{"ea", "Paper EA"}, {"random", "Random"}, {"ga", "GA"}, {"es", "ES"}} {
					conditions = append(conditions, ReplayCondition{ID: domain + "/" + rep + "/" + method[0], Label: method[1],
						Domain: domain, Representation: rep, SearchCalls: 1000, Attempts: attempts})
				}
			}
		}
		return conditions, 0, RecordE24
	}
	return nil, 0, nil
}

// BuildReplay runs every fixed seed in a report table. Worker scheduling never affects the output order.
func BuildReplay(ctx context.Context, id string, workers int, progress func(int, int)) (Replay, error) {
	conditions, first, record := replayProtocol(id)
	if record == nil || workers < 1 {
		return Replay{}, fmt.Errorf("unknown replay case %q or invalid worker count %d", id, workers)
	}
	runs := make([]ReplayRun, len(conditions)*replaySeedCount)
	var next atomic.Int64
	var done int
	var firstErr error
	var status sync.Mutex
	var group sync.WaitGroup
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	for range min(workers, len(runs)) {
		group.Add(1)
		go func() {
			defer group.Done()
			for ctx.Err() == nil {
				i := int(next.Add(1) - 1)
				if i >= len(runs) {
					return
				}
				c, offset := conditions[i%len(conditions)], i/len(conditions)
				seed := first + uint64(offset)
				row, err := record(c.ID, seed, offset == 0)
				if err == nil && (row.Condition != c.ID || row.Seed != seed || row.SearchCalls != c.SearchCalls || row.Attempts != c.Attempts) {
					err = fmt.Errorf("unexpected recording identity or evaluation counts")
				}
				status.Lock()
				if err != nil {
					if firstErr == nil {
						firstErr = fmt.Errorf("record %s %s seed %d: %w", id, c.ID, seed, err)
						cancel()
					}
				} else {
					runs[i] = row
					done++
					if progress != nil {
						progress(done, len(runs))
					}
				}
				status.Unlock()
			}
		}()
	}
	group.Wait()
	if firstErr != nil {
		return Replay{}, firstErr
	}
	if err := ctx.Err(); err != nil {
		return Replay{}, err
	}
	return Replay{Version: 1, Case: id, Conditions: conditions, Runs: runs}, nil
}
