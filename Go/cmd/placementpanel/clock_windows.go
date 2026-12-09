package main

import (
	"syscall"
	"unsafe"
)

var (
	kernel32     = syscall.NewLazyDLL("kernel32.dll")
	queryCounter = kernel32.NewProc("QueryPerformanceCounter")
	counterHz    = performanceCounter(kernel32.NewProc("QueryPerformanceFrequency"))
)

// performanceCounter calls QueryPerformanceCounter or QueryPerformanceFrequency, which cannot fail on
// Windows XP and later.
func performanceCounter(proc *syscall.LazyProc) int64 {
	var value int64
	proc.Call(uintptr(unsafe.Pointer(&value)))
	return value
}

// Go's normal Windows clock can leave many sub-millisecond attempts with zero elapsed time.
// QPC gives a monotonic interval with sufficient resolution to compare direct and WFC generation.
func clockNS() int64 {
	ticks := performanceCounter(queryCounter)
	const nsPerSecond = 1_000_000_000
	return ticks/counterHz*nsPerSecond + (ticks%counterHz)*nsPerSecond/counterHz
}
