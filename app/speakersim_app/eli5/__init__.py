"""Deep ELI5 content: a short, informative one-line tooltip (TIP) and a long, teaching explanation (DEEP)
for every explainable topic. The short title/plain text stays in explain_kb.T. The Help Center
(helpcenter.py) shows DEEP pages in a large window with images and cross-links.

Markup for DEEP texts (kept simple so the content is easy to write and review):
    ## Heading            section heading
    - item                bullet
    blank line            new paragraph
    **bold**              bold
    [[key]]               link to another topic (shows its title)
    [[key|text]]          link to another topic with your own text
    @img name | caption   an illustration from theme/help/<name>.png (or theme/tour/<name>.png)
    > text                a highlighted "try this" / tip box (consecutive > lines join)
"""
from __future__ import annotations

import html
import re
from pathlib import Path

TIP: dict[str, str] = {}
DEEP: dict[str, str] = {}
IMAGES: dict[str, list[tuple[str, str]]] = {}   # key -> [(image name, caption)] shown near the top of the page
RELATED: dict[str, list[str]] = {}              # key -> related topic keys ("See also")

HELP_DIR = Path(__file__).resolve().parent.parent / "theme" / "help"
TOUR_DIR = Path(__file__).resolve().parent.parent / "theme" / "tour"


def add(key: str, tip: str, deep: str = "") -> None:
    TIP[key] = tip.strip()
    if deep:
        DEEP[key] = deep.strip()


def deep(key: str, text: str) -> None:
    """Replace a topic's long explanation (its tooltip stays)."""
    DEEP[key] = text.strip()


def img(key: str, *items: tuple[str, str]) -> None:
    IMAGES.setdefault(key, []).extend(items)


def related(key: str, *keys: str) -> None:
    cur = RELATED.setdefault(key, [])
    cur += [k for k in keys if k not in cur and k != key]


EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"


def image_path(name: str) -> Path | None:
    if name.startswith("ex_"):  # an example project's thumbnail: ex_<example folder>
        p = EXAMPLES_DIR / name[3:] / "thumb.png"
        return p if p.exists() else None
    for d in (HELP_DIR, TOUR_DIR):
        p = d / f"{name}.png"
        if p.exists():
            return p
    return None


def figure_html(name: str, caption: str, width: int, dim: str) -> str:
    p = image_path(name)
    if p is None:
        return ""
    cap = f"<br><span style='color:{dim}; font-size:9.5pt'>{_inline(caption)}</span>" if caption else ""
    return (f"<p align='center' style='margin-top:10px; margin-bottom:12px'>"
            f"<img src='{p.as_posix()}' width='{width}'>{cap}</p>")


def _title(key: str) -> str:
    from ..explain_kb import T
    return T[key][0] if key in T else key.split(":", 1)[-1]


def _inline(s: str) -> str:
    s = html.escape(s, quote=False)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])", r"<i>\1</i>", s)   # *italic*

    def link(m):
        key, _, text = m.group(1).partition("|")
        return f"<a href='topic:{key.strip()}'>{text.strip() or html.escape(_title(key.strip()))}</a>"
    return re.sub(r"\[\[(.+?)\]\]", link, s)


def to_html(text: str, accent: str, dim: str, img_width: int = 640, tip_bg: str = "rgba(242,68,154,0.12)") -> str:
    """Render the DEEP markup to Qt rich text."""
    out, para, bullets, tip = [], [], [], []

    def flush():
        if para:
            out.append(f"<p>{_inline(' '.join(para))}</p>")
            para.clear()
        if bullets:
            out.append("<ul style='margin-left:-18px'>" + "".join(
                f"<li style='margin-bottom:4px'>{_inline(b)}</li>" for b in bullets) + "</ul>")
            bullets.clear()
        if tip:
            out.append(f"<table width='100%' cellpadding='10' style='margin-top:8px; margin-bottom:8px'>"
                       f"<tr><td style='background:{tip_bg}; border-left:3px solid {accent}'>"
                       f"{_inline(' '.join(tip))}</td></tr></table>")
            tip.clear()

    for line in text.splitlines():
        s = line.strip()
        if not s:
            flush()
        elif line[:1] in " \t" and not s.startswith(("- ", "> ", "## ", "@img ")) and (bullets or tip):
            # an indented line goes on with the bullet (or tip) above it
            (bullets if bullets else tip)[-1] += " " + s
        elif s.startswith("## "):
            flush()
            out.append(f"<h3 style='color:{accent}; margin-top:16px; margin-bottom:4px'>{_inline(s[3:])}</h3>")
        elif s.startswith("@img "):
            flush()
            name, _, cap = s[5:].partition("|")
            out.append(figure_html(name.strip(), cap.strip(), img_width, dim))
        elif s.startswith("> "):
            if para or bullets:
                flush()
            tip.append(s[2:])
        elif s.startswith("- "):
            if para or tip:
                flush()
            bullets.append(s[2:])
        else:
            if bullets or tip:
                flush()
            para.append(s)
    flush()
    return "\n".join(out)


# content modules register themselves through add(); later modules refine earlier ones
from . import design, graphs, params, ui  # noqa: E402,F401
from . import theory, teach_graphs, teach_params, teach_controls, new_topics, multiway, simulate, crossover, links  # noqa: E402,F401
from . import sim_guide  # noqa: E402,F401  (workflow pages; loaded last so it refines the others)
from . import damping  # noqa: E402,F401  (box damping: lining and fill)
from . import solvers  # noqa: E402,F401  (solver engines and box resonances)
from . import engines  # noqa: E402,F401  (solver configurations, transient solver, Sound in motion)
from . import roles  # noqa: E402,F401  (speaker role, its metrics, the load graph; Design | Simulation | Analysis)
from . import exchange  # noqa: E402,F401  (Phase 5: DSP blocks and export, SOFA / CLF exports, mesh import)
from . import large_signal  # noqa: E402,F401  (Phase 2: large-signal analysis, data, port compression, cavities)
from . import wizard_elements  # noqa: E402,F401  (the wizard's element list, ways, ports, placement)
from . import devices_theory  # noqa: E402,F401  (loading devices: theory pages, designer read-outs)
