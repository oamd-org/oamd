"""Draw every picture in this folder. Standard library only. Run: python docs/images/make.py

`session.txt` holds the unedited output of a real run, which becomes the terminal picture.
Each picture comes in a light and a dark version on a transparent ground.
"""

import re
import sys
import tomllib
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
SANS = "Inter, system-ui, -apple-system, 'Segoe UI', sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'DejaVu Sans Mono', monospace"
THEMES = {
    "light": dict(
        ink="#14181d",
        grey="#5b6470",
        line="#8a94a1",
        card="#f6f8fa",
        edge="#cfd5dc",
        blue="#257de0",
        orange="#f47230",
        aqua="#00b894",
        good="#0b7a3b",
    ),
    "dark": dict(
        ink="#eceef0",
        grey="#a3abb5",
        line="#77818d",
        card="#171c23",
        edge="#39424d",
        blue="#338ced",
        orange="#e76624",
        aqua="#00a888",
        good="#4cc27d",
    ),
}


def svg(name, width, height, title, body, theme):
    c = THEMES[theme]
    arrows = "".join(
        f'<marker id="{name}-{kind}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="8" '
        f'markerHeight="8" markerUnits="userSpaceOnUse" orient="auto-start-reverse">'
        f'<path d="M1 1 9 5 1 9" fill="none" stroke="{c[colour]}" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round"/></marker>'
        for kind, colour in (("arrow", "line"), ("back", "orange"))
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" aria-labelledby="{name}-title">\n'
        f'<title id="{name}-title">{escape(title)}</title>\n<defs>{arrows}</defs>\n'
        + "\n".join(body)
        + "\n</svg>\n"
    )


def text(x, y, words, colour, size=15, weight=400, anchor="start", font=SANS):
    return (
        f'<text x="{x}" y="{y}" fill="{colour}" font-family="{font}" font-size="{size}" '
        f'font-weight="{weight}" text-anchor="{anchor}">{escape(words)}</text>'
    )


def card(x, y, width, height, c, accent=None, dashed=False):
    dash = ' stroke-dasharray="6 5"' if dashed else ""
    fill = "none" if dashed else c["card"]
    shape = (
        f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="10" fill="{fill}" '
        f'stroke="{c["edge"]}" stroke-width="1.5"{dash}/>'
    )
    if accent:
        shape += (
            f'<path d="M{x + 20} {y + 22}h28" stroke="{accent}" stroke-width="5" '
            'stroke-linecap="round"/>'
        )
    return shape


def path(d, colour, head, start=False, dashed=False, width=2):
    dash = ' stroke-dasharray="6 5"' if dashed else ""
    tail = f' marker-start="url(#{head})"' if start else ""
    return (
        f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="{width}"{dash} '
        f'stroke-linecap="round" stroke-linejoin="round" marker-end="url(#{head})"{tail}/>'
    )


def loop(theme):
    c = THEMES[theme]
    body = []
    stations = (
        (20, "Your agent proposes", "a precise claim and a proof", "blue"),
        (344, "Lean checks", "the main results, in a sandbox", "aqua"),
        (668, "Separate AI review", "without the author's reasoning", "orange"),
    )
    for x, head, line, colour in stations:
        body += [
            card(x, 96, 272, 112, c, c[colour]),
            text(x + 20, 156, head, c["ink"], 18, 600),
            text(x + 20, 184, line, c["grey"]),
            path(f"M{x + 136} 216V282", c["line"], "loop-arrow", width=1.5),
        ]
    body += [
        path("M298 152H338", c["line"], "loop-arrow"),
        path("M622 152H662", c["line"], "loop-arrow"),
        path("M480 88V64Q480 52 468 52H198Q186 52 186 64V88", c["line"], "loop-arrow", dashed=True),
        path("M804 88V32Q804 20 792 20H138Q126 20 126 32V88", c["line"], "loop-arrow", dashed=True),
        text(333, 76, "rejected", c["grey"], anchor="middle"),
        text(642, 44, "objection or missing assumption", c["grey"], anchor="middle"),
        card(20, 290, 920, 84, c),
        text(480, 325, "The record keeps everything", c["ink"], 19, 600, "middle"),
        text(
            480,
            353,
            "claims, failed attempts, proofs, logs, objections and corrections, on your "
            "own computer",
            c["grey"],
            anchor="middle",
        ),
    ]
    return svg(
        "loop",
        960,
        390,
        "Your agent proposes a claim and a proof, Lean checks the main results, separate "
        "AI sessions review them. Rejections and objections go back to the agent. A record on your own "
        "computer keeps everything.",
        body,
        theme,
    )


def places(theme):
    c = THEMES[theme]
    body = [
        card(222, 14, 726, 464, c, dashed=True),
        text(242, 44, "Your computer", c["ink"], 17, 600),
    ]

    def box(x, y, width, height, head, lines, accent=None, font=SANS):
        body.append(card(x, y, width, height, c))
        body.append(text(x + 16, y + 32, head, c["ink"], 16, 600, font=font))
        for i, line in enumerate(lines):
            body.append(text(x + 16, y + 56 + 21 * i, line, c["grey"]))

    box(8, 62, 184, 92, "Your AI provider", ["sees what your", "agent reads"])
    box(8, 200, 184, 92, "GitHub", ["published studies"])
    box(8, 368, 184, 92, "arXiv and Crossref", ["get search terms, only", "if you turn this on"])
    box(242, 62, 190, 92, "Your coding agent", ["does the thinking"])
    box(242, 200, 190, 92, "oamd-research/", ["your copy of the", "published studies"], font=MONO)
    body.append(card(482, 62, 226, 230, c))
    body.append(text(498, 94, "oamd/", c["ink"], 16, 600, font=MONO))
    for i, (name, line) in enumerate(
        (
            ("START.md", "guides the agent"),
            ("bin/oamd", "the command"),
            ("lean/", "fixed versions"),
            ("build/", "pages to read"),
        )
    ):
        body.append(text(498, 126 + 43 * i, name, c["ink"], 15, font=MONO))
        body.append(text(498, 145 + 43 * i, line, c["grey"]))
    box(
        758,
        62,
        174,
        230,
        "Sandbox",
        ["Lean and Mathlib", "check each proof", "", "no network", "no access to", "your files"],
    )
    box(
        482,
        368,
        450,
        92,
        "~/data/oamd",
        ["the private record: tasks, answers, proofs, logs"],
        font=MONO,
    )
    arrow, both = "places-arrow", dict(start=True)
    body += [
        path("M200 108H234", c["line"], arrow, **both),
        path("M200 246H234", c["line"], arrow),
        path("M440 108H474", c["line"], arrow, **both),
        path("M440 246H474", c["line"], arrow),
        path("M716 177H750", c["line"], arrow, **both),
        path("M595 300V360", c["line"], arrow, **both),
        path(
            "M520 300V320Q520 332 508 332H457Q445 332 445 344V402Q445 414 433 414H200",
            c["line"],
            arrow,
            dashed=True,
        ),
    ]
    return svg(
        "places",
        960,
        492,
        "Where things are. Your coding agent works in the oamd folder and may send what "
        "it reads to its provider. The oamd command passes proofs to a sandbox without network access and "
        "keeps a private record in your data folder. Published studies come from GitHub. Search terms go "
        "to arXiv and Crossref only if you turn that on.",
        body,
        theme,
    )


def session(theme):
    c = THEMES[theme]
    lines = (HERE / "session.txt").read_text().rstrip("\n").split("\n")
    step, top = 22, 62
    height = top + step * len(lines) + 14
    body = [
        card(1, 1, 958, height - 2, c),
        *(f'<circle cx="{24 + 20 * i}" cy="24" r="5.5" fill="{c["edge"]}"/>' for i in range(3)),
    ]
    for i, line in enumerate(lines):
        y = top + step * i
        if line.startswith("$ "):
            body.append(text(24, y, line, c["ink"], 15, 600, font=MONO))
        elif line.startswith("PASS "):
            body.append(
                f'<text x="24" y="{y}" fill="{c["ink"]}" font-family="{MONO}" font-size="15" '
                f'xml:space="preserve"><tspan fill="{c["good"]}" font-weight="700">PASS</tspan>'
                f"{escape(line[4:])}</text>"
            )
        elif line:
            progress = re.match(r" *\d+:\d\d  | {8}", line)
            row = text(24, y, line, c["grey" if progress else "ink"], font=MONO)
            body.append(row.replace("<text ", '<text xml:space="preserve" '))
    return svg(
        "session",
        960,
        height,
        "A terminal session: bin/oamd recheck runs the proofs of study "
        "OAMD-2026-0003 again and prints PASS.",
        body,
        theme,
    )


def badge(label, value, colour):
    left, right = 7 * len(label) + 14, 7 * len(value) + 14
    font = 'font-family="Verdana, DejaVu Sans, sans-serif" font-size="11" text-anchor="middle" fill="#fff"'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{left + right}" height="20" role="img" '
        f'aria-label="{label}: {value}"><title>{label}: {value}</title>'
        f'<clipPath id="r"><rect width="{left + right}" height="20" rx="3"/></clipPath>'
        f'<g clip-path="url(#r)"><path fill="#3a424d" d="M0 0h{left}v20H0z"/>'
        f'<path fill="{colour}" d="M{left} 0h{right}v20H{left}z"/></g>'
        f'<g {font}><text x="{left / 2}" y="14">{label}</text>'
        f'<text x="{left + right / 2}" y="14">{value}</text></g></svg>\n'
    )


def pictures():
    project = tomllib.loads((HERE.parents[1] / "pyproject.toml").read_text())["project"]
    files = {
        f"{name}-{theme}.svg": draw(theme)
        for theme in THEMES
        for name, draw in (("loop", loop), ("places", places), ("session", session))
    }
    files["badge-version.svg"] = badge("version", project["version"], "#1f5fd0")
    files["badge-licence.svg"] = badge("licence", project["license"], "#1f5fd0")
    return files


if __name__ == "__main__":
    for name, data in pictures().items():
        (HERE / name).write_text(data)
        print(name, len(data), file=sys.stderr)
