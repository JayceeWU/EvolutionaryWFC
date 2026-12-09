// Package numpy reproduces, bit for bit, the parts of NumPy that EWFC's Python code relies on:
// np.random.default_rng (SeedSequence + PCG64) with the Generator methods used by Python.WFC and
// Python.EA, and the pairwise summation behind np.sum, np.mean and np.std on float64 arrays.
package numpy

import (
	"math"
	"math/bits"
)

const (
	seqInitA    uint32 = 0x43b0d7e5
	seqMultA    uint32 = 0x931e8875
	seqInitB    uint32 = 0x8b51f9dd
	seqMultB    uint32 = 0x58f38ded
	seqMixMultL uint32 = 0xca01f9dd
	seqMixMultR uint32 = 0x4973f715
	seqPoolSize        = 4

	pcgMultHigh uint64 = 2549297995355413924
	pcgMultLow  uint64 = 4865540595714422341
)

// SeedState is SeedSequence(seed).generate_state(n, np.uint64).
func SeedState(seed uint64, n int) []uint64 {
	hashConst := seqInitA
	hashmix := func(value uint32) uint32 {
		value ^= hashConst
		hashConst *= seqMultA
		value *= hashConst
		return value ^ value>>16
	}
	mix := func(x, y uint32) uint32 {
		result := seqMixMultL*x - seqMixMultR*y
		return result ^ result>>16
	}
	pool := [seqPoolSize]uint32{uint32(seed), uint32(seed >> 32)}
	for i, word := range pool {
		pool[i] = hashmix(word)
	}
	for src := range pool {
		for dst := range pool {
			if src != dst {
				pool[dst] = mix(pool[dst], hashmix(pool[src]))
			}
		}
	}
	out := make([]uint64, n)
	hashB := seqInitB
	for i := range 2 * n {
		value := pool[i%seqPoolSize] ^ hashB
		hashB *= seqMultB
		value *= hashB
		value ^= value >> 16
		out[i/2] |= uint64(value) << (32 * (i % 2))
	}
	return out
}

// Generator is np.random.default_rng(seed): PCG64 seeded through SeedSequence.
type Generator struct {
	stateHigh, stateLow, incHigh, incLow uint64
	hasUint32                            bool // PCG64 hands out the high half of a 64-bit draw on the next 32-bit call
	uinteger                             uint32
}

func NewGenerator(seed uint64) *Generator {
	s := SeedState(seed, 4)
	g := &Generator{incHigh: s[2]<<1 | s[3]>>63, incLow: s[3]<<1 | 1}
	g.step()
	var carry uint64
	g.stateLow, carry = bits.Add64(g.stateLow, s[1], 0)
	g.stateHigh, _ = bits.Add64(g.stateHigh, s[0], carry)
	g.step()
	return g
}

func (g *Generator) step() {
	high, low := bits.Mul64(g.stateLow, pcgMultLow)
	high += g.stateHigh*pcgMultLow + g.stateLow*pcgMultHigh
	var carry uint64
	g.stateLow, carry = bits.Add64(low, g.incLow, 0)
	g.stateHigh, _ = bits.Add64(high, g.incHigh, carry)
}

// Uint64 is PCG64's XSL-RR output after advancing the state; it leaves the 32-bit buffer alone.
func (g *Generator) Uint64() uint64 {
	g.step()
	return bits.RotateLeft64(g.stateHigh^g.stateLow, -int(g.stateHigh>>58))
}

// Uint32 returns the low half of a fresh 64-bit draw, or the buffered high half of the previous one.
func (g *Generator) Uint32() uint32 {
	if g.hasUint32 {
		g.hasUint32 = false
		return g.uinteger
	}
	next := g.Uint64()
	g.hasUint32, g.uinteger = true, uint32(next>>32)
	return uint32(next)
}

// Float64 is Generator.random(): 53 random bits in [0, 1).
func (g *Generator) Float64() float64 {
	return float64(g.Uint64()>>11) * (1.0 / 9007199254740992.0)
}

// bounded is random_bounded_uint64 without masking: Lemire's method on [0, rng], using 32-bit draws
// when rng fits in 32 bits.
func (g *Generator) bounded(rng uint64) uint64 {
	switch {
	case rng == 0:
		return 0
	case rng == math.MaxUint32:
		return uint64(g.Uint32())
	case rng < math.MaxUint32:
		excl := uint32(rng) + 1
		m := uint64(g.Uint32()) * uint64(excl)
		if uint32(m) < excl {
			threshold := -excl % excl // (2^32 - excl) % excl
			for uint32(m) < threshold {
				m = uint64(g.Uint32()) * uint64(excl)
			}
		}
		return m >> 32
	case rng == math.MaxUint64:
		return g.Uint64()
	default:
		excl := rng + 1
		high, low := bits.Mul64(g.Uint64(), excl)
		if low < excl {
			threshold := -excl % excl
			for low < threshold {
				high, low = bits.Mul64(g.Uint64(), excl)
			}
		}
		return high
	}
}

// Integers is Generator.integers(high) for one value in [0, high); high must be positive.
// Generator.choice(seq) with replacement draws its index the same way.
func (g *Generator) Integers(high uint64) uint64 {
	return g.bounded(high - 1)
}

// Choice is Generator.choice(n, size=k, replace=False) for 0 <= k <= n when n <= 10000 or k <= n/50, the
// cases where NumPy uses Floyd's algorithm, followed by the default Fisher-Yates shuffle of the sample,
// which also draws with Lemire's method.
func (g *Generator) Choice(n, k int) []int {
	idx := make([]int, k)
	taken := make([]bool, n)
	for j := n - k; j < n; j++ {
		v := int(g.bounded(uint64(j)))
		if taken[v] {
			v = j
		}
		taken[v] = true
		idx[j-(n-k)] = v
	}
	for i := k - 1; i >= 1; i-- {
		j := g.bounded(uint64(i))
		idx[i], idx[j] = idx[j], idx[i]
	}
	return idx
}

// PairwiseSum adds in NumPy's add.reduce order for a contiguous float64 array: 8 accumulators per
// block of at most 128 values, blocks split recursively.
func PairwiseSum(a []float64) float64 {
	n := len(a)
	if n < 8 {
		res := 0.0
		for _, v := range a {
			res += v
		}
		return res
	}
	if n <= 128 {
		var r [8]float64
		copy(r[:], a[:8])
		i := 8
		for ; i < n-n%8; i += 8 {
			for j := range r {
				r[j] += a[i+j]
			}
		}
		res := ((r[0] + r[1]) + (r[2] + r[3])) + ((r[4] + r[5]) + (r[6] + r[7]))
		for ; i < n; i++ {
			res += a[i]
		}
		return res
	}
	n2 := n / 2
	n2 -= n2 % 8
	return PairwiseSum(a[:n2]) + PairwiseSum(a[n2:])
}

// Mean is np.mean on a 1-D float64 array.
func Mean(a []float64) float64 {
	return PairwiseSum(a) / float64(len(a))
}

// Std is np.std (ddof=0): squared deviations from Mean, summed pairwise.
func Std(a []float64) float64 {
	mean := Mean(a)
	squares := make([]float64, len(a))
	for i, v := range a {
		d := v - mean
		squares[i] = float64(d * d) // the conversion forbids fusing into an FMA, which NumPy never does
	}
	return math.Sqrt(PairwiseSum(squares) / float64(len(a)))
}
