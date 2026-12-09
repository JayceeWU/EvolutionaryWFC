// Command demoreplay records the data for the three report-table replays in the web demo.
package main

import (
	"bufio"
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"os"
	"os/signal"
	"path/filepath"
	"runtime"
	"time"

	"github.com/JayceeWU/EWFC/Go/demo"
)

// Keep maps compact while making each seed's result a distinct line in Git diffs.
func writeRows[T any](out io.Writer, rows []T) error {
	for i, row := range rows {
		data, err := json.Marshal(row)
		if err != nil {
			return err
		}
		suffix := ""
		if i < len(rows)-1 {
			suffix = ","
		}
		if _, err := fmt.Fprintf(out, "    %s%s\n", data, suffix); err != nil {
			return err
		}
	}
	return nil
}

func writeReplay(path string, replay demo.Replay) error {
	file, err := os.CreateTemp(filepath.Dir(path), ".replay-*.tmp")
	if err != nil {
		return err
	}
	defer os.Remove(file.Name())
	defer file.Close()
	out := bufio.NewWriter(file)
	fmt.Fprintf(out, "{\n  \"version\": %d,\n  \"case\": %q,\n  \"conditions\": [\n", replay.Version, replay.Case)
	if err := writeRows(out, replay.Conditions); err != nil {
		return err
	}
	fmt.Fprintln(out, "  ],\n  \"runs\": [")
	if err := writeRows(out, replay.Runs); err != nil {
		return err
	}
	fmt.Fprintln(out, "  ]\n}")
	if err := out.Flush(); err != nil {
		return err
	}
	if err := file.Close(); err != nil {
		return err
	}
	return os.Rename(file.Name(), path)
}

func run(ctx context.Context) error {
	output := flag.String("output", "demo/web/replays", "directory for replay JSON files")
	workers := flag.Int("workers", min(runtime.GOMAXPROCS(0), 4), "parallel native searches")
	which := flag.String("case", "all", "all, e39, e38, or e24")
	refresh := flag.Bool("refresh-e24-details", false, "with -case=e24, update the first seed's details without rerunning the full table")
	flag.Parse()
	var cases []string
	switch *which {
	case "all":
		cases = []string{"e39", "e38", "e24"}
	case "e39", "e38", "e24":
		cases = []string{*which}
	default:
		return fmt.Errorf("unknown replay case %q", *which)
	}
	if *workers < 1 {
		return fmt.Errorf("workers must be positive")
	}
	if *refresh && *which != "e24" {
		return fmt.Errorf("-refresh-e24-details requires -case=e24")
	}
	if err := os.MkdirAll(*output, 0o755); err != nil {
		return err
	}
	for _, id := range cases {
		start := time.Now()
		path := filepath.Join(*output, id+".json")
		fmt.Printf("Recording %s\n", id)
		progress := func(done, total int) {
			if done%30 == 0 || done == total {
				fmt.Printf("%s: %d/%d seed runs complete\n", id, done, total)
			}
		}
		var replay demo.Replay
		var err error
		if *refresh {
			src, readErr := os.ReadFile(path)
			if readErr != nil {
				return readErr
			}
			var previous demo.Replay
			if err := json.Unmarshal(src, &previous); err != nil {
				return err
			}
			replay, err = demo.RefreshE24Replay(ctx, previous, *workers, progress)
		} else {
			replay, err = demo.BuildReplay(ctx, id, *workers, progress)
		}
		if err != nil {
			return err
		}
		if err := writeReplay(path, replay); err != nil {
			return err
		}
		fmt.Printf("Wrote %s (%s)\n", path, time.Since(start).Round(time.Millisecond))
	}
	return nil
}

func main() {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt)
	defer stop()
	if err := run(ctx); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
