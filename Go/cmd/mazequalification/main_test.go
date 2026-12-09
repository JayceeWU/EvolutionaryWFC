package main

import "testing"

func TestShapedObjectivePrioritizesOneMoreQualifiedMap(t *testing.T) {
	// A mean over five maps with one hit beats a mean over five saturated paper scores
	// without any hits, even with the minimum paper score for the qualifying candidate.
	if fitness("shaped", 0, true)/5 <= fitness("shaped", 1, false) {
		t.Fatal("a higher mean paper score can outweigh one more qualifying map")
	}
	if fitness("strict", 0.9, false) != 0 || fitness("strict", 0.9, true) != 1 {
		t.Fatal("strict fitness must be the qualification indicator")
	}
}
