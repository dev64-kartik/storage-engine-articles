# Writing conventions for Hashnode

Verified against the public preview on 2026-12-01 (`drafts/00-render-test*.md`).

## Math

Write normal LaTeX in `drafts/`. Before pasting into Hashnode, run:

```bash
python3 tools/to_hashnode.py drafts/<article>.md > /tmp/hashnode.md
```

What the converter does, and why:

| You write | Hashnode needs | Reason |
|---|---|---|
| `$x$` inline | `\\(x\\)` | Hashnode doesn't recognise single-dollar math |
| `$$ … $$` block | unchanged | Works as-is |
| `\,` `\;` `\!` `\{` `\}` | `\\,` `\\;` … | The Markdown parser eats one backslash before punctuation |
| `\\` line break | `\\\\` | Same reason |
| `\frac`, `\varepsilon`, … | unchanged | Letter commands aren't affected |

Math inside table cells works with inline `\\( … \\)`.

**The published page is stricter than the preview.** Inline math with no command and no operator (`$T$`, `$O(n)$`, `$4.17$`) shows as raw `$T$` on the live post even though the preview renders it. The converter wraps the first character in `\mathit{}` (`\mathit{T}`, `\mathit{O}(n)`), which looks identical and makes it render. Always check the **live** post after publishing.

Editing in Hashnode's Rich mode rewrites the Markdown (e.g. `## 1.` becomes `## 1\.`). It's harmless, but make text edits in Markdown mode where possible.

## Checking a draft

- **Use the public preview URL** (`kartikpatel.hashnode.dev/preview/<id>`).
- **Don't trust the editor's own preview pane.** It uses a different renderer and shows spacing commands wrongly.

## Diagrams

Mermaid is **not** rendered. Keep the source in `assets/*.mmd`, export it to SVG or PNG, and upload the image through Hashnode's image uploader.

## Per-article settings (set in the editor)

Title, subtitle, slug, cover image, up to 5 tags, series, SEO title and description, and a canonical URL when cross-posting.
