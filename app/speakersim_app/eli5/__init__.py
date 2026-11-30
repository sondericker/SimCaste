"""Deep ELI5 content: an informative one-line tooltip (TIP) and a long, thorough explanation (DEEP)
for every explainable topic. The short title/plain text stays in explain_kb.T.

Markup for DEEP texts (kept simple so the content is easy to write and review):
    ## Heading            section heading
    - item                bullet
    blank line            new paragraph
    **bold**              bold
"""
from __future__ import annotations

import html
import re

TIP: dict[str, str] = {}
DEEP: dict[str, str] = {}


def add(key: str, tip: str, deep: str = "") -> None:
    TIP[key] = tip.strip()
    if deep:
        DEEP[key] = deep.strip()


def to_html(text: str, accent: str, dim: str) -> str:
    """Render the DEEP markup to Qt rich text."""
    out, para, bullets = [], [], []

    def inline(s):
        s = html.escape(s)
        return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)

    def flush():
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para.clear()
        if bullets:
            out.append("<ul style='margin-left:-18px'>" + "".join(f"<li style='margin-bottom:4px'>{inline(b)}</li>"
                                                                  for b in bullets) + "</ul>")
            bullets.clear()

    for line in text.splitlines():
        s = line.strip()
        if not s:
            flush()
        elif s.startswith("## "):
            flush()
            out.append(f"<h3 style='color:{accent}; margin-top:14px; margin-bottom:4px'>{inline(s[3:])}</h3>")
        elif s.startswith("- "):
            if para:
                flush()
            bullets.append(s[2:])
        else:
            if bullets:
                flush()
            para.append(s)
    flush()
    return "\n".join(out)


# content modules register themselves through add()
from . import design, graphs, params, ui  # noqa: E402,F401
