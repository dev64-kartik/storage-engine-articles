#!/usr/bin/env python3
"""Article 1: how much does I/O *size* matter on an SSD?

Writes the same 64 MB with different I/O sizes, at random offsets and
sequentially, using O_DIRECT so the page cache can't hide the device.
Reports the median of 3 trials.

Linux only (O_DIRECT). Needs ~1 GB of free space in the target directory.

Run:  python3 io_size_bench.py [/path/on/the/disk/to/test]
"""
import mmap
import os
import random
import statistics
import sys
import time

TARGET = os.path.join(sys.argv[1] if len(sys.argv) > 1 else "/tmp", "io_bench.bin")
FILE_SIZE = 1 << 30
TOTAL = 64 << 20
SIZES = [16 << 10, 64 << 10, 256 << 10, 1 << 20, 4 << 20]


def run(fd, bs, random_offsets):
    buf = mmap.mmap(-1, bs)                 # page-aligned, as O_DIRECT needs
    buf.write(os.urandom(bs))
    n = TOTAL // bs
    offs = ([random.randrange(FILE_SIZE // bs) * bs for _ in range(n)]
            if random_offsets else [i * bs for i in range(n)])
    t = time.perf_counter()
    for o in offs:
        os.pwrite(fd, buf, o)
    os.fdatasync(fd)
    return TOTAL / (time.perf_counter() - t) / 2**20


def main():
    fd = os.open(TARGET, os.O_RDWR | os.O_CREAT | os.O_DIRECT)
    os.ftruncate(fd, FILE_SIZE)
    print(f"{'I/O size':>9} | {'random MB/s':>11} | {'sequential MB/s':>15} | I/Os for 64 MB")
    for bs in SIZES:
        rnd = statistics.median(run(fd, bs, True) for _ in range(3))
        seq = statistics.median(run(fd, bs, False) for _ in range(3))
        print(f"{bs >> 10:>6} KB | {rnd:>11.0f} | {seq:>15.0f} | {TOTAL // bs:>6,}")
    os.close(fd)
    os.remove(TARGET)


if __name__ == "__main__":
    main()
