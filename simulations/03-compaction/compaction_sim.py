#!/usr/bin/env python3
"""Article 3: compaction strategies (leveled vs tiered vs hybrid).

Simulates three compaction strategies on real sorted runs of keys and measures,
for the same stream of writes:

  - write amplification: entries written to disk (flush + compaction) per
    entry inserted
  - read cost: sorted runs a point lookup may have to check (sampled after
    every flush)
  - space amplification: entries on disk / live keys (old versions count)
  - peak disk: the most disk ever in use, including a compaction's output
    while its inputs still exist, relative to live data

Strategies (each with its common production default):

  leveled  RocksDB-style. L0 collects flushed files; at 4 files they merge
           into L1. L1 target = 4 memtables, each level 10x the one above.
           An over-full level pushes ONE file (round-robin by key range)
           into the overlapping files of the next level.

  tiered   Cassandra STCS-style. Runs are bucketed by size (within 0.5x-1.5x
           of the bucket average); once a bucket holds 4 runs, they are
           merged into one bigger run. Nothing is ever merged into a run
           that is much bigger than itself.

  hybrid   Lazy leveling (Dostoevsky, Dayan & Idreos, SIGMOD 2018):
           size-tiered for the small runs, but the largest level is ONE run.
           A tier merge whose output reaches 1/10 of the last run is merged
           into the last run instead.

Two workloads:
  insert   4M unique random keys (no overwrites)
  update   4M writes over 400K keys (every key overwritten ~10x)

Run:  python3 compaction_sim.py      (needs numpy; ~1 min)
"""
import bisect

import numpy as np

MEM = 8_192                 # memtable size, in entries
FILE = MEM                  # SSTable file size for leveled, in entries
L0_TRIGGER = 4              # RocksDB level0_file_num_compaction_trigger
LEVEL_RATIO = 10            # RocksDB max_bytes_for_level_multiplier
L1_TARGET = 4 * MEM         # RocksDB max_bytes_for_level_base / write_buffer_size
STCS_MIN = 4                # Cassandra STCS min_threshold
STCS_MAX = 32               # Cassandra STCS max_threshold


def merge(runs):
    """Merge sorted runs, newest first. Keeps only the newest version of a key."""
    if len(runs) == 1:
        return runs[0]
    # Values aren't modelled, so keeping one copy of each key is enough.
    return np.unique(np.concatenate(runs))


class Stats:
    """Peak disk and merge sizes are measured against the live data at that
    moment, so an early merge isn't flattered by data that arrives later."""

    def __init__(self):
        self.inserted = 0
        self.live = 1
        self.written = 0
        self.peak = 0.0
        self.biggest = 0.0
        self.run_samples = []
        self.space_samples = []
        self.compactions = 0
        self.steady = False   # only measure once the DB has warmed up

    def note_peak(self, disk):
        if self.steady:
            self.peak = max(self.peak, disk / self.live)

    def note_merge(self, inputs):
        if self.steady:
            self.biggest = max(self.biggest, inputs / self.live)


# ---------------------------------------------------------------- leveled
class Leveled:
    """RocksDB leveled compaction.

    dynamic=True  sizes levels from the bottom up, like RocksDB's
                  level_compaction_dynamic_level_bytes (the default today):
                  the last level is whatever size the data is, each level
                  above is 10x smaller, and L0 merges into the first level
                  whose target is at least L1_TARGET.
    dynamic=False fixed targets from the top: L1 = L1_TARGET, then x10.
    """
    NUM_LEVELS = 7

    def __init__(self, dynamic=True):
        self.name = "leveled" if dynamic else "leveled (static sizes)"
        self.dynamic = dynamic
        self.l0 = []          # list of runs, newest first
        self.levels = [[] for _ in range(self.NUM_LEVELS)]   # lists of files
        self.cursor = [-1] * self.NUM_LEVELS                 # round-robin key
        self.s = Stats()

    def size(self, i):
        return sum(len(f) for f in self.levels[i])

    def stored(self):
        return sum(len(r) for r in self.l0) + sum(self.size(i) for i in range(self.NUM_LEVELS))

    def runs(self):
        return len(self.l0) + sum(1 for lv in self.levels if lv)

    def targets(self):
        """Return (base level, target size per level)."""
        n = self.NUM_LEVELS
        if not self.dynamic:
            return 1, [0] + [L1_TARGET * LEVEL_RATIO ** (i - 1) for i in range(1, n)]
        t = [0] * n
        t[n - 1] = max(self.size(n - 1), L1_TARGET)
        for i in range(n - 2, 0, -1):
            t[i] = t[i + 1] / LEVEL_RATIO
        base = n - 1
        while base > 1 and t[base - 1] >= L1_TARGET:
            base -= 1
        return base, t

    def _write(self, out, inputs):
        self.s.written += len(out)
        self.s.note_peak(self.stored() + len(out))
        self.s.compactions += 1
        self.s.note_merge(inputs)

    @staticmethod
    def _split(run):
        return [run[i:i + FILE] for i in range(0, len(run), FILE)]

    def flush(self, run):
        self.s.written += len(run)
        self.s.note_peak(self.stored() + len(run))
        self.l0.insert(0, run)
        if len(self.l0) < L0_TRIGGER:
            return
        base, _ = self.targets()
        dst = self.levels[base]
        inputs = self.l0 + ([np.concatenate(dst)] if dst else [])
        out = merge(inputs)
        self._write(out, sum(len(r) for r in inputs))
        self.l0 = []
        self.levels[base] = self._split(out)
        self._cascade()

    def _cascade(self):
        base, target = self.targets()
        for i in range(base, self.NUM_LEVELS - 1):
            while self.size(i) > target[i]:
                self._push_one_file(i)
                base, target = self.targets()

    def _push_one_file(self, i):
        src = self.levels[i]
        mins = [f[0] for f in src]
        j = bisect.bisect_right(mins, self.cursor[i])   # round-robin by key
        if j >= len(src):
            j = 0
        pick = src.pop(j)
        self.cursor[i] = pick[0]
        lo, hi = pick[0], pick[-1]
        keep, overlap = [], []
        for f in self.levels[i + 1]:
            (overlap if (f[-1] >= lo and f[0] <= hi) else keep).append(f)
        out = merge([pick] + overlap)
        self._write(out, len(pick) + sum(len(f) for f in overlap))
        new = keep + self._split(out)
        new.sort(key=lambda f: f[0])
        self.levels[i + 1] = new


# ---------------------------------------------------------------- tiered
class Tiered:
    name = "tiered"

    def __init__(self):
        self.runs_ = []       # list of (seq, run); higher seq = newer
        self.seq = 0
        self.s = Stats()

    def stored(self):
        return sum(len(r) for _, r in self.runs_)

    def runs(self):
        return len(self.runs_)

    def _buckets(self):
        rs = sorted(self.runs_, key=lambda x: len(x[1]))
        buckets = []
        for item in rs:
            if buckets:
                b = buckets[-1]
                avg = sum(len(r) for _, r in b) / len(b)
                if 0.5 * avg <= len(item[1]) <= 1.5 * avg:
                    b.append(item)
                    continue
            buckets.append([item])
        return buckets

    def _merge_into(self, items, extra=None):
        items = sorted(items, key=lambda x: -x[0])       # newest first
        inputs = [r for _, r in items] + ([extra[1]] if extra is not None else [])
        out = merge(inputs)
        self.s.written += len(out)
        self.s.note_peak(self.stored() + len(out))
        self.s.compactions += 1
        self.s.note_merge(sum(len(r) for r in inputs))
        gone = {id(r) for r in inputs}
        self.runs_ = [(q, r) for q, r in self.runs_ if id(r) not in gone]
        return max(q for q, _ in items), out

    def flush(self, run):
        self.s.written += len(run)
        self.s.note_peak(self.stored() + len(run))
        self.seq += 1
        self.runs_.append((self.seq, run))
        self._compact()

    def _compact(self):
        while True:
            ready = [b for b in self._buckets() if len(b) >= STCS_MIN]
            if not ready:
                return
            b = ready[0][:STCS_MAX]   # smallest ready bucket first
            q, out = self._merge_into(b)
            self.runs_.append((q, out))


# ---------------------------------------------------------------- hybrid
class Hybrid(Tiered):
    """Lazy leveling: tiered on top, the largest level kept as ONE run."""
    name = "hybrid"

    def __init__(self):
        super().__init__()
        self.last = None      # (seq, run): the single bottom run

    def stored(self):
        return super().stored() + (len(self.last[1]) if self.last else 0)

    def runs(self):
        return super().runs() + (1 if self.last else 0)

    def _compact(self):
        while True:
            ready = [b for b in self._buckets() if len(b) >= STCS_MIN]
            if not ready:
                return
            b = ready[0][:STCS_MAX]
            size = sum(len(r) for _, r in b)
            if self.last is None or size * LEVEL_RATIO >= len(self.last[1]):
                # big enough to matter: fold into the bottom run (leveled)
                q, out = self._merge_into(b, extra=self.last)
                self.last = (0, out)     # bottom run is always the oldest
            else:
                q, out = self._merge_into(b)
                self.runs_.append((q, out))


# ---------------------------------------------------------------- driver
def run(engine, writes, keyspace=None):
    rng = np.random.default_rng(11)
    if keyspace is None:
        stream = rng.choice(np.iinfo(np.int64).max, size=writes, replace=False)
    else:
        stream = rng.integers(0, keyspace, size=writes)
        seen = np.zeros(keyspace, dtype=bool)
    s = engine.s
    for start in range(0, writes, MEM):
        batch = stream[start:start + MEM]
        s.inserted += len(batch)
        if keyspace is None:
            s.live = s.inserted
        else:
            seen[batch] = True
            s.live = int(seen.sum())
        s.steady = start >= writes // 4
        engine.flush(np.unique(batch))
        s.run_samples.append(engine.runs())
        if start >= writes // 2:
            s.space_samples.append(engine.stored() / s.live)
    return {
        "name": engine.name,
        "wa": s.written / s.inserted,
        "runs_avg": float(np.mean(s.run_samples)),
        "runs_max": int(np.max(s.run_samples)),
        "space_avg": float(np.mean(s.space_samples)),
        "peak": s.peak,
        "biggest": s.biggest,
        "compactions": s.compactions,
    }


def table(title, rows):
    print(f"\n{title}")
    print(f"{'strategy':<23} {'write amp':>9} {'runs avg':>9} {'runs max':>9} "
          f"{'space avg':>10} {'peak disk':>10} {'biggest merge':>14}")
    for r in rows:
        print(f"{r['name']:<23} {r['wa']:>8.1f}x {r['runs_avg']:>9.1f} {r['runs_max']:>9d} "
              f"{r['space_avg']:>9.2f}x {r['peak']:>9.2f}x {r['biggest']*100:>13.0f}%")


if __name__ == "__main__":
    N = 4_000_000
    KEYS = 400_000
    engines = lambda: [Leveled(), Tiered(), Hybrid(), Leveled(dynamic=False)]
    table(f"INSERT-ONLY: {N:,} unique random keys, memtable {MEM:,} entries",
          [run(e, N) for e in engines()])
    table(f"UPDATE-HEAVY: {N:,} writes over {KEYS:,} keys (~{N // KEYS}x overwrites each)",
          [run(e, N, keyspace=KEYS) for e in engines()])
    print("\nruns = sorted runs a lookup may check (L0 files + non-empty levels)")
    print("space = entries on disk / live keys, averaged over the second half")
    print("peak disk = most disk in use after warm-up (first 25% of writes) (incl. compaction output) / live data at that moment")
    print("biggest merge = largest single compaction's input after warm-up, as % of live data at that moment")
