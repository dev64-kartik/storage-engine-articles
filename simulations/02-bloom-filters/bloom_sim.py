#!/usr/bin/env python3
"""Article 2: Bloom filters in LSM trees.

Builds real Bloom filters (bit arrays + k hash probes) and measures:

  1. False positive rate vs bits per key (with the best number of hashes).
  2. For a fixed 10 bits/key, how the number of hashes changes the false
     positive rate, and how full the bit array ends up.
  3. A 4-level LSM tree (size ratio T = 10). Same total filter memory,
     spent two ways:
        - uniform: every level gets 10 bits/key (what RocksDB does)
        - tuned:   fewer bits on the big last level, more on the small ones
                   (the "Monkey" allocation, Dayan et al., SIGMOD 2017)
     Then 1M lookups for keys that don't exist, counting wasted disk reads.
  4. The same comparison computed for 3..7 levels.

Hashing: double hashing (Kirsch & Mitzenmacher), probe_i = h1 + i*h2.

Run:  python3 bloom_sim.py        (needs numpy; ~20 s, ~300 MB RAM)
"""
import math

import numpy as np

rng = np.random.default_rng(7)
LN2 = math.log(2)
MASK = np.uint64(0xFFFFFFFFFFFFFFFF)


def mix(x):
    """splitmix64 finaliser: turns any uint64 into a well-spread hash."""
    x = (x ^ (x >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
    x = (x ^ (x >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
    return x ^ (x >> np.uint64(31))


class Bloom:
    def __init__(self, n_keys, bits_per_key, k=None):
        self.m = max(64, int(n_keys * bits_per_key))
        self.k = k if k is not None else max(1, round(bits_per_key * LN2))
        self.bits = np.zeros(self.m, dtype=bool)

    def _probes(self, keys, i):
        h1 = mix(keys)
        h2 = mix(keys ^ np.uint64(0x9E3779B97F4A7C15)) | np.uint64(1)
        return ((h1 + np.uint64(i) * h2) % np.uint64(self.m)).astype(np.int64)

    def add(self, keys):
        for i in range(self.k):
            self.bits[self._probes(keys, i)] = True

    def maybe_contains(self, keys):
        out = np.ones(len(keys), dtype=bool)
        for i in range(self.k):
            out &= self.bits[self._probes(keys, i)]
        return out

    def fill(self):
        return self.bits.mean()


def keys(n):
    return rng.integers(0, 2**63, size=n, dtype=np.uint64)


def fpr(bloom, n_queries=1_000_000):
    return bloom.maybe_contains(keys(n_queries)).mean()


# ---------------------------------------------------------------------------
print("=" * 70)
print("1. False positive rate vs bits per key (best k), 1M keys")
print("=" * 70)
print(f"{'bits/key':>9} {'hashes k':>9} {'measured FP':>12} {'rule 0.6185^b':>14}")
base = keys(1_000_000)
for b in [4, 6, 8, 10, 12, 14, 16, 20]:
    bf = Bloom(len(base), b)
    bf.add(base)
    print(f"{b:>9} {bf.k:>9} {fpr(bf):>11.3%} {0.6185**b:>13.3%}")

# ---------------------------------------------------------------------------
print()
print("=" * 70)
print("2. 10 bits/key, varying the number of hashes")
print("=" * 70)
print(f"{'hashes k':>9} {'bits set':>9} {'measured FP':>12}")
for k in [1, 2, 3, 4, 5, 6, 7, 8, 10, 12, 16]:
    bf = Bloom(len(base), 10, k=k)
    bf.add(base)
    print(f"{k:>9} {bf.fill():>8.1%} {fpr(bf):>11.3%}")

# ---------------------------------------------------------------------------
def tuned_bits(sizes, avg_bits):
    """Spend sum(n_i * b_i) = avg_bits * sum(n_i) bits so that the SUM of
    false positive rates is as small as possible. The optimum makes each
    level's FP rate proportional to its size (fp_i = c * n_i), capped at 1
    (= no filter). Find c by bisection."""
    total = avg_bits * sum(sizes)

    def bits_used(c):
        used = 0.0
        for n in sizes:
            fp = min(1.0, c * n)
            used += n * (-math.log(fp) / LN2**2) if fp < 1 else 0.0
        return used

    lo, hi = 1e-30, 1.0 / min(sizes)
    for _ in range(200):
        mid = math.sqrt(lo * hi)
        if bits_used(mid) > total:
            lo = mid
        else:
            hi = mid
    c = hi
    return [(-math.log(min(1.0, c * n)) / LN2**2) if c * n < 1 else 0.0
            for n in sizes]


def theory_fp(b):
    return 1.0 if b <= 0 else 0.5 ** (b * LN2)


print()
print("=" * 70)
print("3. 4-level LSM tree, T = 10, same memory (10 bits/key on average)")
print("=" * 70)
sizes = [10_000, 100_000, 1_000_000, 10_000_000]
levels = [keys(n) for n in sizes]
misses = keys(1_000_000)

for name, profile in [("uniform", [10.0] * 4),
                      ("tuned", tuned_bits(sizes, 10.0))]:
    print(f"\n  {name}")
    print(f"  {'level':>6} {'keys':>11} {'bits/key':>9} {'filter MB':>10} {'measured FP':>12}")
    wasted = np.zeros(len(misses))
    mem = 0.0
    for i, (lvl, b) in enumerate(zip(levels, profile), start=1):
        if b <= 0:
            fp_i = 1.0
            wasted += 1
        else:
            bf = Bloom(len(lvl), b)
            bf.add(lvl)
            hit = bf.maybe_contains(misses)
            wasted += hit
            fp_i = hit.mean()
        mb = len(lvl) * b / 8 / 1e6
        mem += mb
        print(f"  L{i:>5} {len(lvl):>11,} {b:>9.2f} {mb:>10.2f} {fp_i:>11.3%}")
    print(f"  total filter memory: {mem:.2f} MB")
    print(f"  wasted disk reads per lookup of a missing key: {wasted.mean():.4f}")

# ---------------------------------------------------------------------------
print()
print("=" * 70)
print("4. Wasted reads per missing-key lookup vs number of levels")
print("   (T = 10, 10 bits/key on average, theory)")
print("=" * 70)
print(f"{'levels':>7} {'uniform':>9} {'tuned':>9} {'tuned bits/key, L1 -> last':>32}")
for L in range(3, 8):
    s = [10 ** i for i in range(L)]
    uni = L * theory_fp(10)
    prof = tuned_bits(s, 10.0)
    tun = sum(theory_fp(b) for b in prof)
    print(f"{L:>7} {uni:>9.4f} {tun:>9.4f}   " + " ".join(f"{b:.1f}" for b in prof))

# ---------------------------------------------------------------------------
print()
print("=" * 70)
print("5. Skipping the last level's filter (RocksDB optimize_filters_for_hits)")
print("=" * 70)
share = sizes[-1] / sum(sizes)
print(f"  last level holds {share:.1%} of keys -> filter memory saved: {share:.1%}")
upper = sum(theory_fp(10) for _ in sizes[:-1])
print(f"  key that exists (in last level): wasted reads {upper:.3f} -> {upper:.3f} (unchanged)")
print(f"  key that doesn't exist:          wasted reads {4*theory_fp(10):.3f} -> {upper + 1:.3f}")
