// Command wfc is the batch WFC generator behind the Python drivers of E31–E33 and E37.
//
// Run as `wfc -stream`: each JSON request on stdin, {"sample", "output_shape", "seed", "config"},
// is answered on stdout by one line holding the generation metadata and the grid (null on failure).
package main

import (
	"encoding/json"
	"fmt"
	"io"
	"os"

	"github.com/JayceeWU/EWFC/Go/wfc"
)

func stream(input io.Reader, output io.Writer) error {
	dec, enc := json.NewDecoder(input), json.NewEncoder(output)
	for {
		var req struct {
			Sample [][]int    `json:"sample"`
			Shape  [2]int     `json:"output_shape"`
			Seed   uint64     `json:"seed"`
			Config wfc.Config `json:"config"`
		}
		if err := dec.Decode(&req); err != nil {
			if err == io.EOF {
				return nil
			}
			return err
		}
		result, err := wfc.Generate(req.Sample, req.Shape[0], req.Shape[1], req.Seed, req.Config)
		if err != nil {
			return err
		}
		response := struct {
			wfc.Metadata
			Grid [][]int `json:"grid"`
		}{result.Metadata(), result.Grid}
		if err := enc.Encode(response); err != nil {
			return err
		}
	}
}

func main() {
	if len(os.Args) != 2 || os.Args[1] != "-stream" {
		fmt.Fprintln(os.Stderr, "usage: wfc -stream  (one JSON request per line on stdin)")
		os.Exit(2)
	}
	if err := stream(os.Stdin, os.Stdout); err != nil {
		fmt.Fprintln(os.Stderr, "wfc:", err)
		os.Exit(2)
	}
}
