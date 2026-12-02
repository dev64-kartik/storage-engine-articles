<!-- Published 2026-12-02: https://kartikpatel.hashnode.dev/bloom-filters-in-lsm-trees (series: LSM Trees from First Principles) -->
---
title: "Bloom Filters in LSM Trees: How Databases Make \"Not Found\" Cheap"
subtitle: "A few bits per key turn eight disk reads into almost none. Then a smarter split of the same memory cuts the waste by another 3x."
slug: bloom-filters-in-lsm-trees
tags: databases, system-design, distributed-systems, backend, data-structures
series: LSM trees from first principles
---

Picture an event pipeline that deduplicates by event ID. Every incoming event asks the store one question: *have I seen this ID before?* At 40,000 events per second, that's 40,000 lookups per second, and about 99% of them get the same answer: **no**.

On a B+tree, "no" is cheap: walk one path from root to leaf and you're done. On an LSM tree, "no" is the **most expensive answer there is**. And yet RocksDB, Cassandra and ScyllaDB answer it with almost no disk reads at all.

The trick is a Bloom filter. This article covers why LSM trees need one, how to size it, and one idea most production setups leave on the table: spending the same filter memory **unevenly** across levels makes "not found" about **3× cheaper** again.

Everything here is backed by one Python script you can run (link at the end).

---

## 1. Why "not found" is the worst-case read

In [Part 1](https://kartikpatel.hashnode.dev/why-lsm-trees-exist) we built an LSM tree: writes go to a memtable, get flushed as sorted SSTable files, and compaction merges them down through levels that grow 10× each step.

That design makes writes cheap by making **reads** look in many places. A key could be in:

```
memtable                     (RAM)
L0: file 1, file 2, file 3, file 4   ← overlapping, check each one
L1, L2, L3, L4               ← one sorted run per level, check one file each
```

A lookup checks newest to oldest and **stops at the first hit**. So a key that exists is usually found early. A key that *doesn't* exist never gets a hit. It has to check every place, all the way to the bottom.

Even with every SSTable's index cached in memory, checking a file still means reading one data block from disk. With 4 L0 files and 4 levels, that's **8 random reads to say "no"**.

For the dedup pipeline: 40,000 × 99% × 8 ≈ **317,000 random reads per second**, spent on answering "this key isn't here". That's a big share of what even a fast NVMe drive can deliver, and none of it returns any data.

What we want is a way to ask each file *"could this key be in you?"* **without touching the disk**.

---

## 2. A Bloom filter in 60 seconds

A Bloom filter is a bit array plus a few hash functions. One filter per SSTable, built when the file is written, kept in memory.

**Adding a key:** hash it k times, and set those k bits to 1.

**Looking up a key:** hash it the same k times, and check those bits.

```
bit array:   0 0 1 0 0 0 0 1 0 0 0 0 0 1 0 0
             0 1 2 3 4 5 6 7 8 9 ...

add("evt:42")     → bits 2, 7, 13   → set to 1

lookup("evt:42")  → bits 2, 7, 13   → all 1   → MAYBE here  (go read the file)
lookup("evt:99")  → bits 4, 7, 11   → bit 4 is 0 → DEFINITELY NOT here (skip the file)
```

Two properties make it a perfect fit:

- **It never says "no" to a key that's there.** If the key was added, its bits are 1. So skipping a file on "no" is always safe.
- **It sometimes says "maybe" to a key that isn't there**, because other keys happened to set the same bits. That's a **false positive**, and it costs one wasted disk read.

There's also a reason Bloom filters suit LSM trees better than almost any other structure: **you can't delete from a Bloom filter**, but you never need to. SSTables are immutable. When compaction rewrites files, it builds fresh filters for the new files and throws the old ones away.

---

## 3. How many bits per key?

The only knob that really matters is **bits per key**: how much memory you give the filter for each key in the file. I built real filters with 1 million keys and queried them with 1 million keys that weren't in them:

| Bits per key | Hash functions | False positive rate |
|---|---|---|
| 4 | 3 | 14.7% |
| 6 | 4 | 5.6% |
| 8 | 6 | 2.2% |
| **10** | **7** | **0.81%** |
| 12 | 8 | 0.32% |
| 16 | 11 | 0.05% |
| 20 | 14 | 0.007% |

Two rules come out of this table, and they're the only ones you need to remember:

> **10 bits per key ≈ 1% false positives.**
> **Every extra ~5 bits per key cuts false positives by 10×.**

If you want it as one formula, with b = bits per key:

$$
\text{false positive rate} \approx 0.6185^{b}
$$

That's not a fitted curve. Both rules fall out of it, and it matched every measured row above to within a few percent.

That's why 10 bits per key is the standard RocksDB setting: it's the knee of the curve. Going from 10 to 20 bits doubles the memory to save less than 1% of reads.

### How many hash functions? Aim for half full

For a fixed 10 bits per key, I varied the number of hash functions:

| Hash functions | Bits set to 1 | False positive rate |
|---|---|---|
| 1 | 10% | 9.5% |
| 3 | 26% | 1.7% |
| 5 | 39% | 0.95% |
| **7** | **50%** | **0.83%** |
| 10 | 63% | 1.0% |
| 16 | 80% | 2.7% |

Too few hashes, and each lookup checks too few bits, so a random key passes easily. Too many, and the array fills up with 1s, so every check passes. The sweet spot is exactly where **half the bits are 1**: each probe is a coin flip, and a missing key has to win every flip. That works out to about **0.7 × bits per key** hash functions (7 for 10 bits).

---

## 4. Same memory, smarter split

Here's where it gets interesting. Bloom filters cost real memory. At 10 bits per key, **1 billion keys need 1.25 GB of RAM** per node, just for filters. Memory is the budget, so the question becomes: are we spending it well?

RocksDB, by default, gives **every level the same bits per key**. Let's look at what that buys in a 4-level tree where each level is 10× bigger than the one above:

| Level | Share of keys | Share of filter memory | False positive rate |
|---|---|---|---|
| L1 | 0.09% | 0.09% | 0.8% |
| L2 | 0.9% | 0.9% | 0.8% |
| L3 | 9% | 9% | 0.8% |
| L4 | 90% | **90%** | 0.8% |

A missing key gets checked against all four levels, so the wasted reads **add up**: 4 × 0.82% ≈ **3.3% of a disk read** per lookup.

Now notice the imbalance. L4 eats 90% of the memory but contributes only a quarter of the wasted reads. L1 contributes the same quarter for 0.09% of the memory.

**Memory is priced per key, so a bit per key is 1,000× cheaper on L1 than on L4.** That suggests a trade: take a tiny bit of memory from the huge last level, and give it to the small levels, where it buys a lot.

That's exactly what the **Monkey** paper (Dayan, Athanassoulis and Idreos, SIGMOD 2017) worked out. The best split makes each level's false positive rate **proportional to its size**: the big level keeps a slightly higher rate, and the small levels get very low ones. I ran both splits on real filters, with the same total memory, and 1 million lookups for missing keys:

| Level | Uniform bits/key | Tuned bits/key | Tuned false positive rate |
|---|---|---|---|
| L1 | 10 | 23.9 | 0.001% |
| L2 | 10 | 19.1 | 0.01% |
| L3 | 10 | 14.3 | 0.11% |
| L4 | 10 | **9.5** | 1.05% |
| **Wasted reads per missing key** | **0.0327** | | **0.0117** |

L4 gave up just **half a bit per key** (10 → 9.5). Its false positive rate barely moved (0.8% → 1.05%). But because L4 is so large, that half bit paid for **4 to 14 extra bits per key** on every level above it, and those levels' false positives practically vanished.

Same RAM. **2.8× fewer wasted disk reads.**

And it gets better as the tree grows. Every new level adds another 0.8% of waste under the uniform split. Under the tuned split, new levels are small and cheap to protect, so the total stays flat:

| Levels | Uniform (wasted reads per lookup) | Tuned |
|---|---|---|
| 3 | 0.025 | 0.012 |
| 5 | 0.041 | 0.012 |
| 7 | 0.057 | 0.012 |

> **With uniform bits per key, the cost of "not found" grows with the number of levels. With a size-proportional split, it doesn't.**

---

## 5. What production engines actually do

**RocksDB**

- **10 bits per key** is the usual starting point (`NewBloomFilterPolicy(10)`), giving about 1% false positives.
- Since `format_version=5` (the default in modern RocksDB), its Bloom filter keeps all of a key's probes **inside one 64-byte CPU cache line**. A lookup costs one cache miss instead of up to seven, at the price of a slightly higher false positive rate.
- **`optimize_filters_for_hits`** skips building filters for the last level entirely. In our 4-level tree that saves **90% of filter memory**. It's a great trade *when lookups almost always find their key*: the key is in the last level anyway, so its filter would only ever say "maybe". It's a terrible trade for the dedup pipeline. Every missing key would now pay a full disk read at the last level: wasted reads go from 0.033 to 1.03 per lookup, **about 30× worse**. Know your hit ratio before you flip this switch.
- **Ribbon filters** (`NewRibbonFilterPolicy`) are a drop-in alternative that saves about **30% of filter memory** for the same false positive rate, but uses 3–4× more CPU, mostly while building the filter. Filters for the lower levels are built in background compaction and then live for a long time, so the common setup is a hybrid: fast Bloom filters for freshly flushed files, Ribbon for the levels below.
- RocksDB uses the same bits per key on every level by default, so the tuned split from section 4 isn't built in. Its filter policy API is told which level a file is being built for, though, so you can implement the split yourself.

**Cassandra**

Cassandra sets a false positive target per table with `bloom_filter_fp_chance`, and the default depends on the compaction strategy: **0.01 for size-tiered, 0.1 for leveled**. That's section 4's lesson in a config default. A read under leveled compaction touches few SSTables, so each one can afford a looser filter. Size-tiered compaction leaves many overlapping SSTables per read, and every one of them adds its false positives to the total. Cassandra's docs also warn that memory grows non-linearly as you push the target lower, which is the same knee you saw in section 3.

**Watch it in production.** Don't guess your false positive rate; measure it. RocksDB exposes it through the `BLOOM_FILTER_USEFUL`, `BLOOM_FILTER_FULL_POSITIVE` and `BLOOM_FILTER_FULL_TRUE_POSITIVE` statistics. Cassandra reports it per table in `nodetool tablestats`, alongside the filter's memory use.

---

## 6. What a Bloom filter can't do

- **It doesn't help range scans.** "Give me all events between 10:00 and 10:05" can't be answered by hashing one key. RocksDB's partial answer is a **prefix Bloom filter**: with a prefix extractor configured, it can skip files for scans like "all keys starting with `user:42:`".
- **It doesn't make hits cheaper.** A key that exists still costs one real read. The filter only removes the *wasted* reads before it.
- **It needs to stay in memory.** If filters get evicted from the block cache, checking a filter becomes a disk read itself, and the whole point is lost. This is why filter memory is the budget everything in section 4 is optimising.

---

## The short version

1. In an LSM tree, a key that doesn't exist has to be checked in **every** level and every L0 file. Without help, "not found" costs one disk read per place.
2. A Bloom filter per SSTable answers "definitely not here" from memory. It never misses a real key; it sometimes says "maybe" to a missing one.
3. **10 bits per key ≈ 1% false positives**, and every ~5 more bits cut that by 10×. Use about 0.7 × bits per key hash functions, which leaves the filter half full.
4. Giving every level the same bits per key wastes memory on the huge last level. A **size-proportional split** of the same memory cut wasted reads **2.8×** in our 4-level test, and keeps the cost flat as the tree grows.
5. In production: know your hit ratio before using `optimize_filters_for_hits`, consider Ribbon filters to save memory, and measure the real false positive rate.

---

## What's next

This is part 2 of **LSM trees from first principles**. Next up: **compaction strategies**, leveled vs tiered, and how one dial trades write amplification against read cost and disk space.

**Code for this article:**
- [`bloom_sim.py`](https://github.com/dev64-kartik/storage-engine-articles/blob/main/simulations/02-bloom-filters/bloom_sim.py): real Bloom filters, the bits-per-key and hash-count sweeps, and the uniform vs tuned split across LSM levels

**Further reading**
- Bloom, *Space/Time Trade-offs in Hash Coding with Allowable Errors*, Communications of the ACM, 1970
- Dayan, Athanassoulis, Idreos, *Monkey: Optimal Navigable Key-Value Store*, SIGMOD 2017
- Dillinger, Walzer, *Ribbon filter: practically smaller than Bloom and Xor*, 2021
- RocksDB blog, *Ribbon Filter*, 2021
- Apache Cassandra docs, *Bloom Filters*
