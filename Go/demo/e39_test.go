package demo

import "testing"

func TestE39ReevaluationMatchesReport(t *testing.T) {
	for _, want := range []E39Result{
		{Arm: "single", Attempts: 3000, Connected: 1700, Path16: 688},
		{Arm: "fixed5", Attempts: 3000, Connected: 2304, Path16: 716},
		{Arm: "racing", Attempts: 3000, Connected: 2544, Path16: 665},
	} {
		t.Run(want.Arm, func(t *testing.T) {
			t.Parallel()
			got := E39Result{Arm: want.Arm}
			for seed := uint64(4000); seed <= 4029; seed++ {
				run, err := RunE39Seed(want.Arm, seed)
				if err != nil {
					t.Fatalf("search seed %d: %v", seed, err)
				}
				if run.Seed != seed || run.Arm != want.Arm || run.Attempts != 100 {
					t.Fatalf("search seed %d: wrong result provenance or held-out count: %+v", seed, run)
				}
				got.Attempts += run.Attempts
				got.Connected += run.Connected
				got.Path16 += run.Path16
				got.Path32 += run.Path32
			}
			if got != want {
				t.Fatalf("got %+v, want %+v", got, want)
			}
		})
	}
}

func TestE39RejectsConditionsOutsideTheReport(t *testing.T) {
	for _, request := range []struct {
		arm  string
		seed uint64
	}{{"repeat10", 4000}, {"single", 3999}, {"racing", 4030}} {
		if _, err := RunE39Seed(request.arm, request.seed); err == nil {
			t.Errorf("accepted out-of-protocol request %+v", request)
		}
	}
}
