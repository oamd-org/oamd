from __future__ import annotations

import os
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

_ALLOWED_SCHEMES = {"https", "mailto"}


class _Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name in {"href", "src"}:
                self.links.append(value or "")


def _check(root: Path, page: Path, raw: str) -> None:
    def bad(reason: str) -> None:
        raise ValueError(f"{page}: invalid link {raw!r}: {reason}")

    link = raw.strip()
    if "\\" in link:
        bad("backslash in link")

    try:
        parts = urlsplit(link)
    except ValueError:
        bad("malformed URL")

    scheme = parts.scheme.lower()
    if scheme:
        if scheme in _ALLOWED_SCHEMES and (scheme != "https" or parts.hostname):
            return
        bad(f"unsafe URL scheme {scheme!r}")

    if link.startswith("//") or parts.netloc:
        bad("protocol-relative link")

    try:
        path = unquote(parts.path, encoding="utf-8", errors="strict")
    except UnicodeDecodeError:
        bad("invalid UTF-8 percent escape")

    if "\\" in path:
        bad("backslash in link")
    if path.startswith("//"):
        bad("protocol-relative link")
    if "\x00" in path:
        bad("NUL in link")
    if not path:
        return

    candidate = root / path[1:] if path.startswith("/") else page.parent / path
    lex = Path(os.path.normpath(str(candidate)))

    try:
        lex.relative_to(root)
    except ValueError:
        bad("link escapes site root")

    try:
        resolved = lex.resolve(strict=False)
    except (OSError, RuntimeError):
        bad("unresolvable local path")

    try:
        resolved.relative_to(root)
    except ValueError:
        bad("symlink escape")

    if resolved.is_dir():
        resolved = resolved / "index.html"
        try:
            resolved = resolved.resolve(strict=False)
            resolved.relative_to(root)
        except (OSError, RuntimeError, ValueError):
            bad("symlink escape or unresolvable index")

    if not resolved.is_file():
        bad("missing local target")


def check_site(root: Path) -> int:
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError(f"site root is not a directory: {root}")

    if not (root / "index.html").is_file():
        raise ValueError("Missing site index")
    for entry in root.rglob("*"):
        if entry.is_symlink():
            raise ValueError(f"Symlink in static site: {entry}")
    pages = sorted(
        p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in (".html", ".htm")
    )
    checked = 0

    for page in pages:
        try:
            page.resolve(strict=True).relative_to(root)
        except (OSError, RuntimeError, ValueError):
            raise ValueError(f"{page}: HTML file escapes site root") from None

        parser = _Links()
        parser.feed(page.read_text(encoding="utf-8"))
        parser.close()

        for link in parser.links:
            _check(root, page, link)
            checked += 1

    return checked
