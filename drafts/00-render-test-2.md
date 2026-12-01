# Render test 2: math syntax fixes

Replace the old draft's content with this file (raw Markdown mode), save, and preview.

## A. Inline math with `\\( … \\)`

The optimal number of hash functions is \\(k^* = \frac{m}{n}\ln 2 \approx 0.693\\,b\\), where \\(b = m/n\\) is bits per key.

> ✅ if both formulas sit inside the sentence.

## B. Spacing commands with doubled backslash

$$
\varepsilon \\;\approx\\; \left(1 - e^{-kn/m}\right)^{k}
$$

> ✅ if there's no stray `;` either side of ≈.

## C. Multi-line aligned derivation, `\\\\` for line breaks

$$
\begin{aligned}
\frac{\varepsilon_i}{\varepsilon_L} &= \frac{n_i}{n_L} = T^{-(L-i)} \\\\
b_i - b_L &= 1.44\\,\log_2\\!\frac{\varepsilon_L}{\varepsilon_i} \\\\
b_i &= b_L + 1.44\\,(L-i)\log_2 T
\end{aligned}
$$

> ✅ if three lines, lined up on `=`.

## D. Cases

$$
\text{space amp} =
\begin{cases}
1 + \dfrac{1}{T-1} & \text{leveled} \\\\
T - 1 & \text{tiered}
\end{cases}
$$

> ✅ if two rows inside the brace.

## E. Math inside a table

| Strategy | Write amp | Space amp |
|---|---|---|
| Leveled | \\(T \cdot L\\) | \\(1 + \frac{1}{T-1}\\) |
| Tiered | \\(L\\) | \\(T - 1\\) |

> ✅ if the cells show rendered math.
