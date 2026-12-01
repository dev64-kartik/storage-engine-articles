#!/usr/bin/env python3
"""Article 1: Why LSM trees exist.

Simulates the write path of two storage engines on the same workload and
counts what each one asks the disk to do:

  * B+tree with a buffer pool (LRU, write-back): every insert lands on a leaf
    page. If the page isn't cached it must be read (random I/O); when a dirty
    page is evicted it must be written back whole (random I/O, 16 KB).
  * LSM tree with leveled compaction: inserts go to a memtable, which is
    flushed as a sorted run; compaction merges runs level by level. Every
    disk write is a large sequential stream.

Both engines also write a WAL. It's sequential and the same size for both,
so it's reported separately rather than hidden inside either number.

Simplifications (stated in the article): B+tree page splits and internal
pages are ignored (they would only make the B+tree look worse); the LSM
model uses whole-level L0->L1 merges and file-at-a-time compaction below.

Run:  python3 write_cost_sim.py
"""
from collections import OrderedDict

import numpy as np

ROW = 200                 # bytes per row (an event / message / index entry)
PAGE = 16 * 1024          # InnoDB default page size
ROWS_PER_PAGE = PAGE // ROW
SEQ_IO = 1 << 20          # LSM flush/compaction I/O size: 1 MB sequential
N_INSERTS = 2_000_000
rng = np.random.default_rng(42)


# --------------------------------------------------------------------------
# B+tree: leaf pages + LRU buffer pool
# --------------------------------------------------------------------------
def btree(n_inserts, table_pages, pool_pages, key_pattern):
    pool = OrderedDict()            # page_id -> dirty?
    reads = writes = 0
    next_page, fill = table_pages, 0   # for monotonic keys: the right edge

    def touch(pid):
        nonlocal reads, writes
        if pid in pool:
            pool.move_to_end(pid)
        else:
            reads += 1                             # random read of the page
            if len(pool) >= pool_pages:
                _, dirty = pool.popitem(last=False)
                writes += dirty                    # random write-back
        pool[pid] = True                           # now dirty

    pages = rng.integers(0, table_pages, n_inserts) if key_pattern == "random" else None
    for i in range(n_inserts):
        if key_pattern == "random":
            touch(int(pages[i]))
        else:                                      # auto-increment / timestamp
            if fill == ROWS_PER_PAGE:
                next_page, fill = next_page + 1, 0
            if next_page not in pool:              # brand-new page: no read
                if len(pool) >= pool_pages:
                    _, dirty = pool.popitem(last=False)
                    writes += dirty
                pool[next_page] = True
            else:
                pool.move_to_end(next_page)
            fill += 1
    writes += sum(pool.values())                   # final checkpoint
    return reads, writes


# --------------------------------------------------------------------------
# LSM: memtable -> L0 runs -> leveled compaction (T = 10)
# --------------------------------------------------------------------------
def lsm(n_inserts, memtable_rows=20_000, l0_trigger=4, l1_rows=80_000, T=10,
        file_rows=20_000):
    keys = rng.integers(0, 2**63, n_inserts, dtype=np.int64)
    l0, levels, cursors = [], [np.empty(0, np.int64)], [0]
    written = 0                                    # rows written to disk

    def cap(i):                                    # level i (1-based) capacity
        return l1_rows * T ** (i - 1)

    for start in range(0, n_inserts, memtable_rows):
        run = np.sort(keys[start:start + memtable_rows])
        l0.append(run)
        written += len(run)                        # flush
        if len(l0) >= l0_trigger:                  # L0 -> L1: merge everything
            merged = np.unique(np.concatenate(l0 + [levels[0]]))
            written += len(merged)
            levels[0], l0 = merged, []
            i = 0
            while len(levels[i]) > cap(i + 1):     # Li -> Li+1, file at a time
                if i + 1 == len(levels):
                    levels.append(np.empty(0, np.int64)); cursors.append(0)
                src, dst = levels[i], levels[i + 1]
                while len(src) > cap(i + 1):
                    c = cursors[i] % len(src)
                    chunk = src[c:c + file_rows]
                    lo, hi = chunk[0], chunk[-1]
                    a, b = np.searchsorted(dst, lo), np.searchsorted(dst, hi, "right")
                    merged = np.union1d(chunk, dst[a:b])
                    written += len(merged)          # rewrite overlap + chunk
                    dst = np.concatenate([dst[:a], merged, dst[b:]])
                    src = np.concatenate([src[:c], src[c + len(chunk):]])
                    cursors[i] = c
                levels[i], levels[i + 1] = src, dst
                i += 1
    return written, [len(l) for l in levels]


def main():
    user_bytes = N_INSERTS * ROW
    table_pages = 400_000            # ~6.5 GB of leaf pages already on disk
    pool_pages = 20_000              # buffer pool = 5% of the table

    print(f"Workload: {N_INSERTS:,} inserts x {ROW} B = {user_bytes/2**20:,.0f} MB of user data")
    print(f"WAL (both engines, sequential): ~{user_bytes/2**20:,.0f} MB\n")

    for pattern in ("random", "monotonic"):
        r, w = btree(N_INSERTS, table_pages, pool_pages, pattern)
        print(f"B+tree, {pattern:9} keys: {r:>9,} random page reads, {w:>9,} random page writes")
        print(f"   bytes written per byte inserted: {w*PAGE/user_bytes:6.1f}x"
              f"   | random write I/Os per insert: {w/N_INSERTS:.3f}")

    written_rows, sizes = lsm(N_INSERTS)
    lsm_bytes = written_rows * ROW
    ios = lsm_bytes / SEQ_IO
    print(f"\nLSM (leveled, T=10), random keys: level sizes {sizes}")
    print(f"   bytes written per byte inserted: {lsm_bytes/user_bytes:6.1f}x"
          f"   | 1 MB sequential write I/Os per insert: {ios/N_INSERTS:.4f}")

    # What that costs on a spinning disk: ~10 ms per random I/O, ~200 MB/s streaming.
    r, w = btree(N_INSERTS, table_pages, pool_pages, "random")
    hdd_btree = (r + w) * 0.010
    hdd_lsm = 2 * lsm_bytes / (200 * 2**20)        # compaction reads ~= writes
    print("\nOn one 7,200 rpm disk (10 ms per random I/O, 200 MB/s sequential):")
    print(f"   B+tree, random keys: {hdd_btree/3600:6.1f} hours  -> {N_INSERTS/hdd_btree:>8,.0f} inserts/s")
    print(f"   LSM,    random keys: {hdd_lsm/3600:6.2f} hours  -> {N_INSERTS/hdd_lsm:>8,.0f} inserts/s")


if __name__ == "__main__":
    main()
