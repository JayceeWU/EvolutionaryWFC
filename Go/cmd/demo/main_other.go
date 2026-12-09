//go:build !(js && wasm)

package main

import (
	"fmt"
	"os"
)

func main() {
	fmt.Fprintln(os.Stderr, "build for the browser: see Go/demo/README.md (GOOS=js GOARCH=wasm)")
	os.Exit(2)
}
