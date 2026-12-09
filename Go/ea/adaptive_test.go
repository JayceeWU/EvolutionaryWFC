package ea

import (
	"reflect"
	"slices"
	"testing"

	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

func TestAdaptiveBudgetAndCumulativeSamples(t *testing.T) {
	for _, tt := range []struct {
		method string
		count  int
	}{{"cumulative", 40}, {"racing", 20}} {
		t.Run(tt.method, func(t *testing.T) {
			calls := map[uint64]bool{}
			domain := Domain{"constant", []int{0}, func(g Genotype, seed uint64, c wfc.Config) (Evaluation, error) {
				if calls[seed] {
					t.Fatalf("seed %d was reused", seed)
				}
				calls[seed] = true
				return Evaluation{Status: wfc.Success, Fitness: 0.5}, nil
			}}
			result, err := RunAdaptive(tt.method, domain, 4, 40, wfc.DefaultConfig())
			if err != nil {
				t.Fatal(err)
			}
			if result.Evaluations != 40 || len(calls) != 40 || result.Best.Evaluation.Detail.(adaptiveDetail).Samples != tt.count {
				t.Fatalf("unexpected use of budget: %+v", result)
			}
			for i, r := range result.History {
				if r.Evaluations != 20*(i+1) || r.InitialCalls != 10 || r.ExtraCalls != 10 ||
					len(r.ExtraAllocations) != 1 || r.ExtraAllocations[0].ExtraCalls != 10 {
					t.Fatalf("unexpected allocation: %+v", r)
				}
			}
		})
	}
}

func TestRacingTieOrder(t *testing.T) {
	domain := Domain{"flat", []int{0, 1}, func(g Genotype, seed uint64, c wfc.Config) (Evaluation, error) {
		return Evaluation{Status: wfc.Success, Fitness: 0.5}, nil
	}}
	result, err := RunAdaptive("racing", domain, 0, 20, wfc.DefaultConfig())
	if err != nil {
		t.Fatal(err)
	}
	allocations := result.History[0].ExtraAllocations
	if len(allocations) != 3 {
		t.Fatalf("racing has %d candidates", len(allocations))
	}
	if allocations[0].ExtraCalls != 4 || allocations[1].ExtraCalls != 3 || allocations[2].ExtraCalls != 3 ||
		result.Best.Genotype != allocations[0].Genotype {
		t.Fatalf("unexpected stable allocation: %+v", allocations)
	}
}

func TestRunAdaptiveObservedDoesNotChangeTheRun(t *testing.T) {
	domain, err := MazeDomain(32)
	if err != nil {
		t.Fatal(err)
	}
	plain, err := RunAdaptive("racing", domain, 9, 200, wfc.DefaultConfig())
	if err != nil {
		t.Fatal(err)
	}
	var snapshots []AdaptiveSnapshot
	observed, err := RunAdaptiveObserved("racing", domain, 9, 200, wfc.DefaultConfig(), func(s AdaptiveSnapshot) {
		snapshots = append(snapshots, s)
	})
	if err != nil {
		t.Fatal(err)
	}
	for _, result := range []*AdaptiveResult{&plain, &observed} {
		result.Elapsed = 0
		detail := result.Best.Evaluation.Detail.(adaptiveDetail)
		metadata := detail.FirstEvaluation.Detail.(evaluation.MazeMetadata)
		metadata.ElapsedSeconds, metadata.WFC.ElapsedSeconds = 0, 0
		detail.FirstEvaluation.Detail = metadata
		result.Best.Evaluation.Detail = detail
	}
	if !reflect.DeepEqual(plain, observed) || len(snapshots) != 10 {
		t.Fatalf("observing changed the run or missed generations (%d snapshots)", len(snapshots))
	}
	for g, s := range snapshots {
		if s.Generation != g || s.Incumbent.Fitness != s.Record.IncumbentFitness ||
			!slices.Equal(s.Population[s.BestIndex], s.Incumbent.Genotype[:]) || len(s.First) != len(s.Population) {
			t.Fatalf("generation %d: inconsistent snapshot %+v", g, s.Record)
		}
	}
	if last := snapshots[len(snapshots)-1].Incumbent; last.Genotype != observed.Best.Genotype || last.Fitness != observed.Best.Fitness {
		t.Fatal("the last incumbent must be the returned elite")
	}
}
