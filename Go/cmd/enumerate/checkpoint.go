package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"time"

	"github.com/JayceeWU/EWFC/Go/enumerate"
	"github.com/JayceeWU/EWFC/Go/wfc"
)

// checkpointSpec holds the settings that determine a shard's contents. Shard file names give the IDs,
// so a checkpoint directory accepts any ID range and shard size but no other change of these settings.
type checkpointSpec struct {
	Seeds          []uint64   `json:"seeds"`
	WFC            wfc.Config `json:"wfc"`
	Size           int        `json:"size"`
	PathTarget     int        `json:"path_target"`
	IncludeMetrics bool       `json:"include_metrics"`
}

type checkpointShard struct {
	Records     []enumerate.Record         `json:"records"`
	Metrics     [][]enumerate.LevelMetrics `json:"metrics,omitempty"`
	WorkSeconds float64                    `json:"work_seconds"`
}

func readCheckpoint(path string, value any) error {
	file, err := os.Open(path)
	if err != nil {
		return err
	}
	defer file.Close()
	return json.NewDecoder(file).Decode(value)
}

func saveCheckpoint(path string, value any) error {
	file, err := os.CreateTemp(filepath.Dir(path), ".enum-checkpoint-*")
	if err != nil {
		return err
	}
	name := file.Name()
	defer os.Remove(name)
	err = json.NewEncoder(file).Encode(value)
	if err != nil {
		_ = file.Close()
		return err
	}
	if err := file.Close(); err != nil {
		return err
	}
	return os.Rename(name, path)
}

func evaluateRecords(ids []int, spec checkpointSpec, workers int) (checkpointShard, error) {
	var shard checkpointShard
	var err error
	started := time.Now()
	if spec.IncludeMetrics {
		shard.Records, shard.Metrics, err = enumerate.RunDetailedSized(ids, spec.Seeds, spec.WFC, spec.PathTarget, spec.Size, workers)
	} else {
		shard.Records, err = enumerate.RunSized(ids, spec.Seeds, spec.WFC, spec.PathTarget, spec.Size, workers)
	}
	shard.WorkSeconds = time.Since(started).Seconds()
	return shard, err
}

func checkpointedRecords(folder string, ids []int, spec checkpointSpec, shardSize, workers int) (checkpointShard, error) {
	if err := os.MkdirAll(folder, 0o755); err != nil {
		return checkpointShard{}, err
	}
	manifest := filepath.Join(folder, "manifest.json")
	var previous checkpointSpec
	switch err := readCheckpoint(manifest, &previous); {
	case errors.Is(err, os.ErrNotExist):
		if err := saveCheckpoint(manifest, spec); err != nil {
			return checkpointShard{}, err
		}
	case err != nil:
		return checkpointShard{}, err
	case !reflect.DeepEqual(spec, previous):
		return checkpointShard{}, errors.New("checkpoint parameters differ; choose a new directory")
	}
	var result checkpointShard
	for start := 0; start < len(ids); start += shardSize {
		stop := min(start+shardSize, len(ids))
		path := filepath.Join(folder, fmt.Sprintf("ids_%05d_%05d.json", ids[start], ids[stop-1]+1))
		var shard checkpointShard
		err := readCheckpoint(path, &shard)
		reused := err == nil
		if errors.Is(err, os.ErrNotExist) {
			shard, err = evaluateRecords(ids[start:stop], spec, workers)
			if err == nil {
				err = saveCheckpoint(path, shard)
			}
		}
		if err != nil {
			return checkpointShard{}, fmt.Errorf("%s: %w", path, err)
		}
		result.Records = append(result.Records, shard.Records...)
		result.Metrics = append(result.Metrics, shard.Metrics...)
		result.WorkSeconds += shard.WorkSeconds
		fmt.Fprintf(os.Stderr, "Completed %d/%d genotypes (shard computation %.1fs, resumed=%t)\n",
			stop, len(ids), shard.WorkSeconds, reused)
	}
	return result, nil
}
