import html
import re
from html.parser import HTMLParser

_ALLOWED_TAGS = frozenset(
    "article h1 h2 h3 p ol ul li em strong code table tbody thead tr th td "
    "math mi mn mo mfrac mrow msqrt mspace msub msup msubsup munder mtext "
    "mtable mtr mtd mstyle".split()
)
_ALLOWED_ATTRS = frozenset(
    "class display fence form mathvariant maxsize minsize stretchy width "
    "columnalign displaystyle scriptlevel".split()
)
_ATTR_VALUE_RE = re.compile(r"[A-Za-z0-9. -]{1,60}")
_XMLNS_URL = "http://www.w3.org/1998/Math/MathML"
_OPEN = {tag: "<" + tag for tag in _ALLOWED_TAGS}
_CLOSE = {tag: "</" + tag + ">" for tag in _ALLOWED_TAGS}


class _ArticleParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.seen_article = False
        self.inside = False
        self.finished = False
        self.stack = []
        self.parts = []
        self.has_h1 = False
        self.has_content = False

    def _check_attrs(self, tag, attrs):
        seen = set()
        checked = []
        for name, value in attrs:
            if not isinstance(name, str):
                raise ValueError("invalid attribute name")
            if name in seen:
                raise ValueError("duplicate attribute")
            seen.add(name)

            if name == "xmlns":
                if tag != "math" or value != _XMLNS_URL:
                    raise ValueError("invalid xmlns attribute")
            elif name in _ALLOWED_ATTRS:
                if not isinstance(value, str) or _ATTR_VALUE_RE.fullmatch(value) is None:
                    raise ValueError("invalid attribute value")
            else:
                raise ValueError("disallowed attribute")

            checked.append((name, value))
        return checked

    @staticmethod
    def _render_attrs(attrs):
        return "".join(
            ' ' + name + '="' + html.escape(value, quote=True) + '"'
            for name, value in attrs
        )

    def handle_starttag(self, tag, attrs):
        if not self.inside:
            if tag == "article":
                if self.seen_article:
                    raise ValueError("duplicate article")
                clean_attrs = self._check_attrs(tag, attrs)
                self.seen_article = True
                self.inside = True
                self.stack = ["article"]
                self.parts.append(
                    _OPEN["article"] + self._render_attrs(clean_attrs) + ">"
                )
            return

        if tag == "article":
            raise ValueError("nested article")
        if tag == "a":
            # Keep the citation label as plain text in the offline mirror.
            if ("a" in self.stack or len(attrs) != 1 or attrs[0][0] != "href"
                    or not re.fullmatch(r"https://[A-Za-z0-9.-]+/[A-Za-z0-9._/#=-]+",
                                        attrs[0][1] or "")):
                raise ValueError("invalid citation")
            self.stack.append(tag)
            return
        if tag == "mstyle" and "math" not in self.stack:
            raise ValueError("mstyle outside math")
        if tag not in _ALLOWED_TAGS:
            raise ValueError("disallowed tag")

        clean_attrs = self._check_attrs(tag, attrs)
        self.stack.append(tag)
        self.parts.append(_OPEN[tag] + self._render_attrs(clean_attrs) + ">")

    def handle_startendtag(self, tag, attrs):
        if not self.inside:
            if tag == "article":
                raise ValueError("self-closing article")
            return

        if tag != "mspace":
            raise ValueError("only mspace may self-close")
        clean_attrs = self._check_attrs(tag, attrs)
        self.parts.append(_OPEN[tag] + self._render_attrs(clean_attrs) + "/>")

    def handle_endtag(self, tag):
        if not self.inside:
            if tag == "article":
                raise ValueError("unexpected closing article")
            return

        if tag == "a" and self.stack and self.stack[-1] == tag:
            self.stack.pop()
            return
        if tag not in _ALLOWED_TAGS:
            raise ValueError("disallowed closing tag")

        if tag == "article":
            if self.stack != ["article"]:
                raise ValueError("mismatched article closing tag")
            if not self.has_h1:
                raise ValueError("missing h1")
            if not self.has_content:
                raise ValueError("empty article")
            self.stack.pop()
            self.inside = False
            self.finished = True
            self.parts.append(_CLOSE["article"])
            return

        if not self.stack or self.stack[-1] != tag:
            raise ValueError("mismatched closing tag")
        self.stack.pop()
        self.parts.append(_CLOSE[tag])

    def handle_data(self, data):
        if self.inside:
            if data.strip():
                self.has_content = True
                if "h1" in self.stack:
                    self.has_h1 = True
            self.parts.append(html.escape(data, quote=False))

    def handle_comment(self, data):
        if self.inside:
            raise ValueError("comment inside article")

    def handle_decl(self, decl):
        if self.inside:
            raise ValueError("declaration inside article")

    def handle_pi(self, data):
        if self.inside:
            raise ValueError("processing instruction inside article")

    def unknown_decl(self, data):
        if self.inside:
            raise ValueError("declaration inside article")

    def handle_entityref(self, name):
        if self.inside:
            self.has_content = True
            self.parts.append(html.escape("&" + name + ";", quote=False))

    def handle_charref(self, name):
        if self.inside:
            self.has_content = True
            self.parts.append(html.escape("&#" + name + ";", quote=False))


def article(source: bytes) -> bytes:
    if not isinstance(source, (bytes, bytearray)):
        raise ValueError("source must be bytes")
    try:
        text = source.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise ValueError("invalid UTF-8") from exc

    parser = _ArticleParser()
    try:
        parser.feed(text)
        parser.close()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("HTML parsing failed") from exc

    if not parser.seen_article:
        raise ValueError("missing article")
    if parser.inside or not parser.finished or parser.stack:
        raise ValueError("unclosed article")

    return "".join(parser.parts).encode("utf-8")
