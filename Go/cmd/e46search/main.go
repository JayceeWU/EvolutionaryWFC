// Command e46search interleaves Zelda placement searches on one serial worker.
package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"

	"github.com/JayceeWU/EWFC/Go/ea"
	"github.com/JayceeWU/EWFC/Go/evaluation"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

type request struct {
	Seeds  []uint64 `json:"seeds"`
	Budget int      `json:"budget"`
}

type search struct {
	Method string `json:"method"`
	Run    any    `json:"run"`
}

type block struct {
	Seed     uint64   `json:"seed"`
	Searches []search `json:"searches"`
}

var methods = [...]string{"single", "fixed5", "racing"}

func runSearch(method string, domain ea.Domain, seed uint64, budget int, wfcConfig wfc.Config) (any, error) {
	if method == "racing" {
		return ea.RunAdaptive("racing", domain, seed, budget, wfcConfig)
	}
	config := ea.DefaultConfig()
	config.WFC = wfcConfig
	if method == "fixed5" {
		config.Repeats = 5
	}
	config.Generations = budget / (config.Population * config.Repeats)
	return ea.Run("ea", domain, seed, config)
}

func run(input io.Reader, output io.Writer) error {
	var req request
	if err := json.NewDecoder(input).Decode(&req); err != nil {
		return err
	}
	if len(req.Seeds) == 0 || req.Budget < 100 || req.Budget%100 != 0 {
		return errors.New("provide seeds and a positive budget divisible by 100")
	}
	domain, err := ea.ZeldaPlacementDomain(evaluation.EnemyRange, evaluation.ZeldaPathTarget)
	if err != nil {
		return err
	}
	wfcConfig := wfc.DefaultConfig()
	wfcConfig.Symmetry = 8
	encoder := json.NewEncoder(output)
	for _, seed := range req.Seeds {
		result := block{Seed: seed, Searches: make([]search, 0, len(methods))}
		offset := int(seed % uint64(len(methods)))
		for i := range methods {
			method := methods[(i+offset)%len(methods)]
			run, err := runSearch(method, domain, seed, req.Budget, wfcConfig)
			if err != nil {
				return fmt.Errorf("%s seed %d: %w", method, seed, err)
			}
			result.Searches = append(result.Searches, search{method, run})
		}
		if err := encoder.Encode(result); err != nil {
			return err
		}
	}
	return nil
}

func main() {
	if err := run(os.Stdin, os.Stdout); err != nil {
		fmt.Fprintln(os.Stderr, "e46search:", err)
		os.Exit(1)
	}
}
