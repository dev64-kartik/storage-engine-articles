# Render test: math, diagrams, code

Paste this whole file into Hashnode's editor in **raw Markdown mode**, save it as a draft, and preview it. Don't publish it. Check each numbered section against the note under it.

---

## 1. Inline math, single dollar

The optimal number of hash functions is $k^* = \frac{m}{n}\ln 2 \approx 0.693\,b$, where $b = m/n$ is bits per key.

> ✅ if the formula renders inline, mid-sentence. ❌ if you see raw `$` signs.

## 2. Inline math, double dollar

Leveled write amplification is $$W_{\text{leveled}} \approx T \cdot L$$ while tiered is $$W_{\text{tiered}} \approx L$$.

> Hashnode's inline syntax may be either single or double dollars. Note which one (section 1 or 2) renders inline.

## 3. Display math block

$$
\varepsilon \;\approx\; \left(1 - e^{-kn/m}\right)^{k}
$$

> ✅ if it renders centred on its own line.

## 4. Multi-line aligned derivation (the hardest case)

$$
\begin{aligned}
\frac{\varepsilon_i}{\varepsilon_L} &= \frac{n_i}{n_L} = T^{-(L-i)} \\[4pt]
b_i - b_L &= 1.44\,\log_2\!\frac{\varepsilon_L}{\varepsilon_i} \\[4pt]
b_i &= b_L + 1.44\,(L-i)\log_2 T
\end{aligned}
$$

> ✅ if the three lines line up on `=`. This is the bits-per-key profile from the Monkey derivation, so it has to work.

## 5. Sums, subscripts, cases

$$
C_{\text{total}} = \sum_{i=1}^{L} M \cdot T^{i}
\qquad
\text{space amp} =
\begin{cases}
1 + \dfrac{1}{T-1} & \text{leveled} \\[6pt]
T - 1 & \text{tiered}
\end{cases}
$$

## 6. Mermaid diagram

```mermaid
flowchart LR
    W[Write] --> WAL[(WAL)]
    W --> MT[Memtable]
    MT -- full --> IMM[Immutable memtable]
    IMM -- flush --> L0[L0 SSTables]
    L0 -- compaction --> L1[L1]
    L1 -- compaction --> L2[L2 ...]
```

> ✅ if this renders as a diagram rather than a code block.

## 7. Code block with highlighting

```python
import math

def optimal_k(bits_per_key: float) -> int:
    """Number of hash functions that minimises the false-positive rate."""
    return max(1, round(bits_per_key * math.log(2)))

for b in (5, 10, 15):
    k = optimal_k(b)
    fpr = (1 - math.exp(-k / b)) ** k
    print(f"b={b:>2}  k={k}  FPR={fpr:.4%}")
```

## 8. Table

| Strategy | Write amp | Space amp | Runs per level |
|---|---|---|---|
| Leveled | $T \cdot L$ | $1 + \frac{1}{T-1}$ | 1 |
| Tiered | $L$ | $T - 1$ | $T - 1$ |
| Lazy leveling | $T + L$ | $\approx 1 + \frac{1}{T}$ | $T-1$ (last: 1) |

> ✅ if the math inside table cells renders too. Some renderers skip it.

---

**Send me back:** which of sections 1–8 rendered correctly, and which syntax was used for inline math. I'll write every article to match whatever works.
