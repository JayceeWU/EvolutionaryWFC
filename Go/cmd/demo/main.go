//go:build js && wasm

// Command demo is the browser demo's WebAssembly entry point. It defines the global JavaScript
// function ewfcRun(paramsJSON[, onGeneration]) that returns {"run": ...} or {"error": ...} as a JSON string.
// With onGeneration, each generation is passed to it as JSON while the search runs, and the returned run
// omits the generations it already streamed.
// ewfcReplayE24(condition, seed) returns a detailed Table 3 run in the same JSON envelope.
package main

import (
	"encoding/json"
	"math"
	"syscall/js"

	"github.com/JayceeWU/EWFC/Go/demo"
)

func reply(v any) string {
	data, _ := json.Marshal(v)
	return string(data)
}

func run(_ js.Value, args []js.Value) any {
	if len(args) < 1 || len(args) > 2 || args[0].Type() != js.TypeString ||
		(len(args) == 2 && args[1].Type() != js.TypeFunction) {
		return reply(map[string]string{"error": "ewfcRun expects a JSON string and an optional callback"})
	}
	var observe func(demo.Generation)
	if len(args) == 2 {
		callback := args[1]
		observe = func(g demo.Generation) {
			data, _ := json.Marshal(g)
			callback.Invoke(string(data))
		}
	}
	var p demo.Params
	if err := json.Unmarshal([]byte(args[0].String()), &p); err != nil {
		return reply(map[string]string{"error": err.Error()})
	}
	r, err := demo.ExecuteObserved(p, observe)
	if err != nil {
		return reply(map[string]string{"error": err.Error()})
	}
	if observe != nil {
		r.Generations = nil // already streamed
	}
	return reply(map[string]any{"run": r})
}

func replayE24(_ js.Value, args []js.Value) any {
	if len(args) != 2 || args[0].Type() != js.TypeString || args[1].Type() != js.TypeNumber {
		return reply(map[string]string{"error": "ewfcReplayE24 expects a condition and a search seed"})
	}
	seed := args[1].Float()
	if !(seed >= 0 && seed <= (1<<53)-1) || seed != math.Trunc(seed) {
		return reply(map[string]string{"error": "E24 search seed must be a non-negative integer"})
	}
	r, err := demo.RecordE24(args[0].String(), uint64(seed), true)
	if err != nil {
		return reply(map[string]string{"error": err.Error()})
	}
	return reply(map[string]any{"run": r})
}

func main() {
	js.Global().Set("ewfcRun", js.FuncOf(run))
	js.Global().Set("ewfcReplayE24", js.FuncOf(replayE24))
	js.Global().Call("dispatchEvent", js.Global().Get("Event").New("ewfc-ready"))
	select {} // keep the Go runtime alive for later calls
}
