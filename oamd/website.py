"""Stdlib static site builder for OAMD."""

import json
import re
from datetime import datetime, timezone
from email.utils import format_datetime
from html import escape
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape as xml_escape

from .discovery import DOMAINS as CONFIG

DOMAINS = tuple(d["name"] for d in CONFIG)
CSS = "*{box-sizing:border-box}body{overflow-wrap:anywhere}header{gap:1rem;flex-wrap:wrap}dt{font-weight:bold}dd{margin:0 0 .7em}h1,h2{font-family:Georgia,serif;font-weight:400}main{min-height:65vh}.hero{border-top:3px solid #146a4d}.hero p:first-child{font-weight:600;color:#146a4d}article h2{line-height:1.25}a{text-underline-offset:.2em}body{margin:0;background:#f7f8f5;color:#19231e;font:16px/1.65 system-ui}a{color:#12664b}header,main,footer{max-width:1050px;margin:auto;padding:1.2rem}header{display:flex;justify-content:space-between;border-bottom:1px solid #ddd}nav{display:flex;gap:1rem;flex-wrap:wrap}.hero{padding:3.5rem 0}.hero h1{letter-spacing:-.035em;margin:.3em 0}.hero p{max-width:40rem}.guide{border-block:1px solid #c7d5cd;padding-block:1.2rem;margin-bottom:2rem}.guide p{max-width:70ch}h2{font-size:1.65rem}a:focus-visible{outline:3px solid #146a4d;outline-offset:4px}@media(max-width:520px){.hero{padding:2rem 0}nav{gap:.5rem 1rem}header{align-items:flex-start}}h1{font-size:clamp(2.5rem,8vw,5rem);line-height:1.05;max-width:850px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:1rem}article{background:white;border:1px solid #ddd;border-radius:10px;padding:1.2rem}.muted{color:#59645e}.notice{background:#fff0ca;padding:1rem}pre{overflow:auto;background:#19231e;color:white;padding:1rem}footer{border-top:1px solid #ddd;margin-top:3rem}"


def render(
    dest: Path, items: list[dict], stats: dict, *, preview: bool = True, repo: str = ""
) -> None:
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)

    def esc(x):
        return escape(str(x if x is not None else ""), quote=True)

    def valid(i):
        ident = str(i.get("id", ""))
        return bool(
            ident
            and ident not in (".", "..")
            and re.fullmatch(r"[A-Za-z0-9._-]+", ident)
            and Path(ident).name == ident
        )

    rows = [
        i
        for i in items
        if valid(i)
        and (
            preview
            or (
                i.get("published") is True
                and i.get("kind") == "candidate"
                and i.get("status") == "verified"
            )
        )
    ]
    repo_url = (
        "https://github.com/" + repo.strip("/")
        if re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo)
        else ""
    )
    nav = " ".join(
        f'<a href="/{p.lower()}.html">{p}</a>'
        for p in ("Research", "Domains", "Library", "Methodology", "Statistics", "About")
    )

    def shell(title, body):
        return f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{esc(title)} · OAMD</title><link rel="stylesheet" href="/style.css"></head><body><header><a href="/index.html"><b>OAMD</b></a><nav>{nav}</nav></header><main>{"<p class=notice>Preview build: unpublished work may be visible.</p>" if preview else ""}{body}</main><footer>Open Autonomous Mathematical Discovery · Discover. Verify. Release. Repeat.</footer></body></html>'

    def card(i):
        return f'<article><strong>{esc(i.get("notice"))}</strong><p>{esc(i.get("domain"))} · {esc(i.get("kind"))}</p><h2><a href="/research/{quote(str(i["id"]), safe="")}/index.html">{esc(i.get("title"))}</a></h2><p>{esc(i.get("statement"))}</p><p class="muted">{esc(i.get("status"))} · {esc(i.get("date"))}</p></article>'

    library = [
        i
        for i in rows
        if i.get("status") == "verified" and not i.get("notice", "").startswith("RETRACTED")
    ]
    pages = {
        "index.html": shell(
            "OAMD",
            '<section class="hero"><p>Open Autonomous Mathematical Discovery</p><h1>Discover. Verify. Release. Repeat.</h1><p>Explore mathematical research notes, inspect the Lean proofs and download the evidence for each result.</p><a href="/research.html">Explore research →</a></section>'
            + '<section class="guide"><h2>Reading the collection</h2><p>Each note pairs a derivation with a precise theorem statement. The verification report records which statements Lean checked. Novelty is assessed separately.</p><p><a href="/methodology.html">How we check a result</a> · <a href="/catalogue.json">JSON catalogue</a> · <a href="/rss.xml">RSS</a></p></section>'
            + (
                '<div class="grid">' + "".join(map(card, rows[:6])) + "</div>"
                if rows
                else "<p>No research entries are currently available.</p>"
            ),
        ),
        "research.html": shell(
            "Research",
            "<h1>Research</h1>"
            + (
                '<div class="grid">' + "".join(map(card, rows)) + "</div>"
                if rows
                else "<p>No research entries are currently available.</p>"
            ),
        ),
        "domains.html": shell(
            "Domains",
            '<h1>Domains</h1><div class="grid">'
            + "".join(
                f"<article><h2>{esc(d)}</h2><p>{sum(i.get('domain') == d for i in rows)} entries</p></article>"
                for d in DOMAINS
            )
            + "</div>",
        ),
        "library.html": shell(
            "Library",
            "<h1>Library</h1>"
            + (
                '<p><a href="/Library.lean">Combined Lean source</a>. Each result has a separate verification report. The combined file has no separate verification claim.</p>'
                if library and not preview
                else ""
            )
            + ("".join(map(card, library)) if library else "<p>The library is empty.</p>"),
        ),
        "methodology.html": shell(
            "Methodology",
            "<h1>Methodology</h1><p>Records separate the mathematical claim, motivation, derivation, and limitations. A Lean statement and verification report are linked when provided. Verification status describes the recorded tool run; it does not establish novelty, correctness of informal exposition, or independent reproduction.</p><p>Human review and peer review are reported as distinct record fields. Candidate status is not a publication or proof of significance. Reproductions document attempts to recover existing results.</p>",
        ),
        "statistics.html": shell(
            "Statistics",
            "<h1>Statistics</h1>"
            + ("<p>No published statistics yet.</p>" if not stats else "")
            + "<dl>"
            + "".join(
                f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>"
                for k, v in stats.items()
                if isinstance(v, (int, float))
            )
            + "</dl>",
        ),
        "about.html": shell(
            "About",
            "<h1>About OAMD</h1><p>Open Autonomous Mathematical Discovery explores workflows for proposing, formalising, and checking mathematical results.</p><p>Automated discovery and formal checking have limits: formalisation can omit intended assumptions, tools can have bugs, and checking a statement does not establish that it is new or useful. Each record should be read with its derivation, evidence, review state, and limitations.</p>"
            + (
                f'<p><a href="{esc(repo_url)}">GitHub source</a> · <a href="{esc(repo_url + "/issues")}">Issues</a></p>'
                if repo_url
                else "<p>Source repository information has not been configured.</p>"
            ),
        ),
    }
    for i in rows:
        ident = quote(str(i["id"]), safe="")
        base = f"research/{ident}"
        fields = ("statement", "derivation", "motivation", "limitations", "novelty")
        sections = "".join(
            f"<section><h2>{f.replace('_', ' ').title()}</h2><p>{esc(i.get(f))}</p></section>"
            for f in fields
        )
        links = (
            "paper/main.pdf",
            "paper/main.html",
            "paper/main.tex",
            "theorem_mapping.md",
            "novelty_assessment.md",
            "AI_DISCLOSURE.md",
            "lean/Main.lean",
            "lean/lean-toolchain",
            "lean/lakefile.toml",
            "verification/build.log",
            "verification/axioms.log",
            "verification/report.json",
            "CITATION.cff",
            "metadata.json",
        )
        if i.get("status") == "verified":
            links += ("lean/lake-manifest.json",)
        if not preview:
            links += ("verification/review.json", "lean/Audit.lean", "LICENSE")
        linkhtml = " · ".join(f'<a href="/{base}/{quote(x, safe="/")}">{esc(x)}</a>' for x in links)
        metadata = (
            "id",
            "date",
            "revision",
            "kind",
            "status",
            "human_review_status",
            "peer_review_status",
            "formal_status",
            "novelty_status",
            "model",
            "reference",
            "url",
        )
        meta = (
            "<dl>"
            + "".join(
                f"<dt>{esc(k.replace('_', ' '))}</dt><dd>{esc(i.get(k, 'Not reported'))}</dd>"
                for k in metadata
            )
            + "</dl>"
        )
        if repo_url and not preview:
            version = f"{ident}-v{quote(str(i['revision']), safe='')}"
            linkhtml += f' · <a href="{repo_url}/tree/{version}/{base}">GitHub source</a> · <a href="{repo_url}/issues/new">Report a correction</a> · <a href="{repo_url}/releases/tag/{version}">Version {esc(i["revision"])}</a> · <a href="{repo_url}/releases">Revisions</a>'
        if i.get("optimal_statement"):
            sections += f"<section><h2>Sharpness</h2><p>{esc(i['optimal_statement'])}</p><pre>{esc(i['optimal_lean'])}</pre></section>"
        math = f"<pre>{esc(i.get('lean_statement'))}</pre>" if i.get("lean_statement") else ""
        if i.get("math_tex") and re.fullmatch(r"[0-9a-z+^= (),/\\-]+", i["math_tex"]):
            math += (
                r"<p>\["
                + esc(i["math_tex"])
                + r'\]</p><script defer src="https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-chtml.js"></script>'
            )
        pages[base + "/index.html"] = shell(
            i.get("title", "Research"),
            f"<strong>{esc(i.get('notice'))}</strong><h1>{esc(i.get('title'))}</h1><h2>Abstract</h2><p>{esc(i.get('motivation'))} {esc(i.get('statement'))}</p>{meta}{sections}{math}<p>{linkhtml}</p>",
        )
    (dest / "style.css").write_text(CSS, encoding="utf8")
    for name, body in pages.items():
        if preview:
            prefix = "../" * (len(Path(name).parts) - 1)
            body = body.replace('href="/', 'href="' + prefix)
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf8")
    (dest / "catalogue.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8"
    )
    origin = "https://oamd-org.github.io" if not preview else "https://preview.invalid"
    urls = [
        "index.html",
        "research.html",
        "domains.html",
        "library.html",
        "methodology.html",
        "statistics.html",
        "about.html",
    ] + [f"research/{quote(str(i['id']), safe='')}/" for i in rows]
    sitemap = "".join(f"<url><loc>{xml_escape(origin + '/' + u)}</loc></url>" for u in urls)
    (dest / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + sitemap
        + "</urlset>",
        encoding="utf8",
    )
    rss = "".join(
        f'<item><title>{xml_escape(str(i.get("title", "")))}</title><link>{xml_escape(origin + "/research/" + quote(str(i["id"]), safe="") + "/")}</link><guid isPermaLink="true">{xml_escape(origin + "/research/" + quote(str(i["id"]), safe="") + "/")}</guid><description>{xml_escape(str(i.get("statement", "")))}</description><pubDate>{format_datetime(datetime.fromisoformat(i["date"]).replace(tzinfo=timezone.utc), usegmt=True)}</pubDate></item>'
        for i in rows
    )
    (dest / "rss.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>OAMD Research</title><link>'
        + xml_escape(origin)
        + "</link><description>Research records from OAMD</description>"
        + rss
        + "</channel></rss>",
        encoding="utf8",
    )
