# Storage Engine Internals: articles

Source for my article series on database storage engines, published at **[kartikpatel.hashnode.dev](https://kartikpatel.hashnode.dev)**.

Every article works out a design from physical constraints (disk I/O, memory, the maths of amplification) instead of just describing it. Each one has Python simulations that check the theory against measured numbers.

## Series

| # | Series | Status |
|---|---|---|
| 1 | [LSM Trees from First Principles](https://kartikpatel.hashnode.dev/series/lsm-trees) | 2 published |
| 2 | Inside a B+tree storage engine | planned |
| 3 | Data structures behind storage engines (Bloom filters, skip lists) | planned |

## Layout

```
drafts/        articles in progress (Markdown, written for Hashnode's editor)
published/     final version of each article as published
simulations/   Python code behind every number and chart in the articles
assets/        diagrams and images
```

## Publishing workflow

1. Write the article in `drafts/` and run its simulations in `simulations/`.
2. Convert it with `python3 tools/to_hashnode.py drafts/<article>.md` (see [WRITING.md](WRITING.md)), paste the output into Hashnode's editor in raw Markdown mode, then set the series, tags and cover image.
3. Publish, then move the file to `published/` with the live URL added at the top.
