"""Generate an offline research draft and its supporting documentation."""

import json
import textwrap
from html import escape
from pathlib import Path


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.rstrip() + "\n", encoding="utf-8")


def _printable(value: str) -> str:
    return value.encode("ascii", "backslashreplace").decode("ascii")


def _tex(value: str) -> str:
    replacements = {
        "\\": r"\textbackslash{}",
        "{": r"\{",
        "}": r"\}",
        "$": r"\$",
        "&": r"\&",
        "#": r"\#",
        "_": r"\_",
        "%": r"\%",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
        "<": r"\textless{}",
        ">": r"\textgreater{}",
        "|": r"\textbar{}",
    }
    return "".join(replacements.get(char, char) for char in _printable(value))


def _pdf_literal(value: str) -> bytes:
    return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("ascii")


def _write_pdf(path: Path, title: str, sections: list[tuple[str, str]], released=False) -> None:
    """Create a paginated PDF with embedded text and standard PDF fonts."""
    lines = [(True, "OAMD RESEARCH NOTE" if released else "OAMD RESEARCH DRAFT"), (False, "")]
    for line in textwrap.wrap(_printable(title), width=64):
        lines.append((True, line))
    lines.append((False, ""))

    for heading, body in sections:
        lines.append((True, heading))
        for paragraph in _printable(body).splitlines():
            lines.extend((False, line) for line in textwrap.wrap(paragraph, width=86))
            if paragraph != body.splitlines()[-1]:
                lines.append((False, ""))

    pages = []
    # Keep section headings with at least one subsequent line.
    while lines:
        count = min(45, len(lines))
        if count < len(lines) and lines[count - 1][0]:
            count -= 1
        pages.append(lines[:count])
        lines = lines[count:]

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold >>",
    ]
    page_ids = []

    for number, page in enumerate(pages, 1):
        page_id = len(objects) + 1
        page_ids.append(page_id)
        stream = b"BT\n"
        for index, (heading, line) in enumerate(page):
            font = b"F2" if heading else b"F1"
            stream += (
                b"/"
                + font
                + b" 10 Tf\n"
                + f"1 0 0 1 48 {744 - index * 15} Tm\n(".encode("ascii")
                + _pdf_literal(line)
                + b") Tj\n"
            )
        stream += f"/F1 9 Tf\n1 0 0 1 48 40 Tm\n({'NOTE' if released else 'DRAFT'} - Page {number} of {len(pages)}) Tj\nET\n".encode(
            "ascii"
        )
        objects.extend(
            [
                (
                    f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                    f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
                    f"/Contents {page_id + 1} 0 R >>"
                ).encode("ascii"),
                f"<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"endstream",
            ]
        )

    kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
    objects[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode("ascii")

    pdf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{index} 0 obj\n".encode("ascii") + obj + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    pdf.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode(
            "ascii"
        )
    )
    path.write_bytes(pdf)


def build_package(dest: Path, item: dict, report: dict) -> None:
    """Write draft artifacts for a controlled research item.

    The caller provides the separate Lean theorem and verification logs.
    This function never executes a compiler or a proof assistant.
    """
    title = item["title"]
    status = report["status"]
    kind = item["kind"]
    if status not in {"verified", "blocked", "failed"}:
        raise ValueError(f"Unknown verification status: {status}")
    if kind not in {"reproduction", "candidate"}:
        raise ValueError(f"Unknown research item kind: {kind}")

    released = item.get("published") is True
    if released and (status != "verified" or kind != "candidate"):
        raise ValueError("release requires a verified candidate")
    label = "Research note" if released else "Research draft"
    qualification = {
        "verified": "The local verification report records a successful machine check of the supplied formal proposition. Its scope is the proposition and the recorded axioms.",
        "blocked": "Machine verification is blocked. The proposition remains unverified.",
        "failed": "Machine verification failed. The proposition remains unverified.",
    }[status]
    scope = {
        "reproduction": "Reproduction exercise of an established result. No claim of original discovery.",
        "candidate": "Candidate contribution. Novelty assessed automatically and uncertain.",
    }[kind]
    axioms = ", ".join(report["axioms"]) or "None reported"
    proof_status = (
        f"Status: {status}. {qualification}\nReason: {report['reason']}\nRecorded axioms: {axioms}"
    )
    disclosure = (
        f"Generated autonomously by AI using {item['model']}. "
        "No human review or peer review. "
        "Lean checks only the specified formal statement and its assumptions. It cannot establish novelty, scientific significance or correctness of the prose."
    )
    statement = item["statement"]
    optimal_mapping = ""
    if item.get("optimal_statement"):
        statement += " " + item["optimal_statement"]
        optimal_mapping = (
            "## Uniform multiplier theorem · oamd_optimal\n\n"
            + item["optimal_statement"]
            + "\n\n```lean\n"
            + item["optimal_lean"]
            + "\n```\n\n"
        )
    sections = [
        ("Abstract", item["motivation"] + " " + statement),
        (
            "Research scope",
            f"Domain: {item['domain']}. {scope}\n"
            f"Item: {item['id']}. Revision: {item['revision']}. Date: {item['date']}.",
        ),
        ("Motivation", item["motivation"]),
        ("Statement", statement),
        ("Derivation", item["derivation"]),
        ("Formal verification", proof_status),
        ("Limitations", item["limitations"]),
        ("Novelty assessment", item["novelty"] + "\n" + scope),
        ("Reference", f"{item['reference']}\n{item['url']}"),
        ("AI disclosure", disclosure),
    ]

    if item.get("notice"):
        sections.insert(0, ("Editorial notice", item["notice"]))
    dest.mkdir(parents=True, exist_ok=True)
    _write(
        dest / "metadata.json",
        json.dumps(
            {
                "item": item,
                "verification": report,
                "release_status": "published" if released else "draft",
            },
            ensure_ascii=False,
            indent=2,
        ),
    )
    _write(
        dest / "README.md",
        f"""# {title}

**{label}** | Revision {item["revision"]} | Verification: {status}

{scope}

{qualification}

- [Manuscript (PDF)](paper/main.pdf)
- [Manuscript (HTML)](paper/main.html)
- [LaTeX source](paper/main.tex)
- [Derivation](derivations/README.md)
- [Theorem mapping](theorem_mapping.md)
- [Novelty assessment](novelty_assessment.md)
- [AI disclosure](AI_DISCLOSURE.md)
- [Verification scope](tests/README.md)
- [Machine-readable metadata](metadata.json)
- [License notice](LICENSE)

The formal source and verification records supplied by the research pipeline belong in `lean/` and `verification/`.
""",
    )
    tex = [
        r"\documentclass[11pt]{article}",
        r"\usepackage[T1]{fontenc}",
        r"\usepackage[margin=1in]{geometry}",
        r"\usepackage{url}",
        r"\setlength{\parindent}{0pt}",
        r"\setlength{\parskip}{0.6em}",
        r"\title{" + label + " — " + _tex(title) + "}",
        r"\author{OAMD research workflow}",
        r"\date{" + _tex(item["date"]) + "}",
        r"\begin{document}",
        r"\maketitle",
    ]
    for heading, body in sections:
        tex.append(r"\section*{" + _tex(heading) + "}")
        if heading == "Statement" and item.get("math_tex"):
            tex.append(r"\[" + item["math_tex"] + r"\]")
        tex.extend(_tex(line) + "\n" for line in body.splitlines())
    tex.append(r"\end{document}")
    _write(dest / "paper/main.tex", "\n".join(tex))
    _write_pdf(dest / "paper/main.pdf", title, sections, released)
    html_sections = "\n".join(
        f"<section><h2>{escape(heading)}</h2>"
        + "".join(f"<p>{escape(line)}</p>" for line in body.splitlines())
        + "</section>"
        for heading, body in sections
    )
    _write(
        dest / "paper/main.html",
        f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} | {label}</title>
<style>
body {{ max-width: 720px; margin: 3rem auto; padding: 0 1.2rem; color: #212529; font: 18px/1.65 Georgia, serif; overflow-wrap: anywhere; }}
h1, h2 {{ line-height: 1.25; }}
h2 {{ margin-top: 2rem; font-size: 1.3em; }}
.draft {{ font: bold 14px system-ui, sans-serif; letter-spacing: .08em; color: #784519; }}
</style>
<main>
<p class="draft">OAMD {label.upper()}</p>
<h1>{escape(title)}</h1>
{html_sections}
</main>
</html>""",
    )
    _write(
        dest / "paper/references.bib",
        f"""@misc{{source,
  title = {{{_tex(item["reference"])}}},
  howpublished = {{{_tex(item["url"])}}},
  note = {{Source recorded by research workflow; bibliography metadata requires review}}
}}""",
    )
    _write(
        dest / "derivations/README.md",
        f"""# Derivation

**{label}** | {status}

## Statement

{statement}

## Argument

{item["derivation"]}

## Limitations

{item["limitations"]}

{qualification}
""",
    )
    _write(
        dest / "theorem_mapping.md",
        f"""# Theorem mapping

## Manuscript statement

{item["statement"]}

## Formal proposition supplied to the verifier

```lean
{item["lean_statement"]}
```

{optimal_mapping}Review the formal source in `lean/` and the recorded invocation in `verification/` for the exact declaration, dependencies, and proof scope.

## Verification

{proof_status}

The main declaration is oamd_main. The same coefficients and quantifiers are rendered in both statements. Human semantic review has not occurred.
""",
    )
    _write(
        dest / "novelty_assessment.md",
        f"""# Novelty assessment

{scope}

{item["novelty"]}

## Recorded source

{item["reference"]}

{item["url"]}

The recorded reference does not constitute an exhaustive literature search. Novelty remains subject to independent review.
""",
    )
    _write(dest / "AI_DISCLOSURE.md", f"# AI disclosure\n\n{disclosure}")
    # JSON quoted strings are a valid YAML subset for the CFF scalar fields.
    _write(
        dest / "CITATION.cff",
        f"""cff-version: 1.2.0
message: "Cite the specific revision of this OAMD {label}."
title: {json.dumps(title)}
type: dataset
authors:
  - name: "OAMD research workflow"
version: {json.dumps(str(item["revision"]))}
# Generation date: {item["date"]}
license:
  - CC-BY-4.0
  - Apache-2.0
""",
    )
    _write(
        dest / "LICENSE",
        """# License notice

Research text, derivations, and manuscript artifacts are designated
CC BY 4.0 (Creative Commons Attribution 4.0 International).
https://creativecommons.org/licenses/by/4.0/legalcode

Original code and formal source are designated Apache-2.0 (Apache License,
Version 2.0).
https://www.apache.org/licenses/LICENSE-2.0

These notices apply to original contributions only. Third-party sources and
dependencies retain their respective terms.
""",
    )
    _write(
        dest / "tests/README.md",
        f"""# Verification scope

{proof_status}

The formal source and verifier records are provided separately by the pipeline
in `lean/` and `verification/`. The report records the machine-check status
for the supplied proposition only. The mathematical interpretation,
bibliography, and novelty assessment remain subject to independent review.
""",
    )
