#!/usr/bin/env python3
"""Convert standard-LaTeX Markdown into the form Hashnode renders correctly.

Write articles with normal math:
    inline   $k^* = \\frac{m}{n}\\ln 2$
    display  $$ ... $$  (on their own lines)

Hashnode runs its Markdown parser before KaTeX, and that parser eats one
backslash in front of any punctuation character. So inside math:
    \\,  \\;  \\!  \\{  \\}  \\|      ->  doubled
    \\\\ (line break)           ->  \\\\\\\\
Commands made of letters (\\frac, \\varepsilon) pass through untouched.

Inline math must use \\\\( ... \\\\) because Hashnode ignores single-dollar math.
Code blocks and inline code are left alone.

Verified against the public preview on 2026-12-01 (render test 2).
Note: the editor's own preview pane uses a different renderer and is NOT
reliable. Always check the public /preview/ URL.

Usage:
    python3 tools/to_hashnode.py drafts/my-article.md > /tmp/hashnode.md
    python3 tools/to_hashnode.py drafts/my-article.md --copy   # macOS pbcopy
"""
import re
import subprocess
import sys

# Backslash followed by a non-letter: \, \; \! \\ \{ \} \| \  etc.
ESCAPE = re.compile(r"\\([^A-Za-z])")


def fix_math(tex: str) -> str:
    return ESCAPE.sub(lambda m: "\\\\" + ("\\\\" if m.group(1) == "\\" else m.group(1)), tex)


# The *published* page (unlike the preview) leaves "simple" inline math such as
# \(T\), \(O(n)\) or \(4.17\) as raw "$T$" text. Math that contains a command
# or an operator renders. Wrapping the first character in \mathit{} (\mathit{T},
# \mathit{O}(n)) looks identical and makes it render. Verified on the live post
# on 2026-12-01.
SIMPLE_INLINE = re.compile(r"^[^\\/=+\-^_<>]*$")


def fix_inline(tex: str) -> str:
    if SIMPLE_INLINE.match(tex):
        tex = "\\mathit{" + tex[0] + "}" + tex[1:]
    return fix_math(tex)


def convert_text(text: str) -> str:
    """Convert a chunk of prose (no fenced code) — display and inline math."""
    # Protect inline code spans.
    spans = []

    def stash(m):
        spans.append(m.group(0))
        return f"\x00{len(spans) - 1}\x00"

    text = re.sub(r"`[^`\n]+`", stash, text)

    # Display math: $$ ... $$ (may span lines).
    text = re.sub(r"\$\$(.+?)\$\$", lambda m: "$$" + fix_math(m.group(1)) + "$$", text, flags=re.S)

    # Inline math: $ ... $ (single line, not $$).
    text = re.sub(
        r"(?<![\$\\])\$(?!\$)([^\$\n]+?)(?<!\\)\$(?!\$)",
        lambda m: "\\\\(" + fix_inline(m.group(1)) + "\\\\)",
        text,
    )

    return re.sub(r"\x00(\d+)\x00", lambda m: spans[int(m.group(1))], text)


def convert(md: str) -> str:
    # Split on fenced code blocks; odd indices are code and stay untouched.
    parts = re.split(r"(^```.*?^```[^\n]*$)", md, flags=re.S | re.M)
    return "".join(p if i % 2 else convert_text(p) for i, p in enumerate(parts))


if __name__ == "__main__":
    src = open(sys.argv[1], encoding="utf-8").read()
    out = convert(src)
    if "--copy" in sys.argv:
        subprocess.run(["pbcopy"], input=out.encode(), check=True)
        print("Copied to clipboard.", file=sys.stderr)
    else:
        sys.stdout.write(out)
