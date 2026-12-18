"""Bounded scholarly metadata discovery and preliminary novelty screening.

API references:
https://info.arxiv.org/help/api/user-manual.html
https://www.crossref.org/documentation/retrieve-metadata/rest-api
https://help.openalex.org/api/authentication/
https://help.openalex.org/data/works/attributes/

Abstracts may be copyrighted. Reported work licenses describe provider
metadata and do not establish permission to reproduce an abstract.
"""

import json
import os
import re
import threading
import time
import warnings
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

SOURCES = ("arxiv", "crossref", "openalex")
_ENDPOINTS = {
    "arxiv": "https://export.arxiv.org/api/query",
    "crossref": "https://api.crossref.org/works",
    "openalex": "https://api.openalex.org/works",
}
_INTERVALS = {"arxiv": 3.0, "crossref": 1.0, "openalex": 1.0}
_LOCKS = {source: threading.Lock() for source in SOURCES}
_LAST_REQUEST = {}
_MAX_BYTES = 8 * 1024 * 1024
_ATOM = "{http://www.w3.org/2005/Atom}"
_ARXIV = "{http://arxiv.org/schemas/atom}"


class LiteratureError(RuntimeError):
    """Provider search could not be completed."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never forward authentication or contact information to another host.
        return None


def _retry_delay(headers, attempt):
    value = headers.get("Retry-After") if headers else None
    if value:
        try:
            return max(0, int(value))
        except ValueError:
            try:
                date = parsedate_to_datetime(value)
                return max(0, (date - datetime.now(timezone.utc)).total_seconds())
            except (ValueError, TypeError):
                pass
    return 2**attempt


def _get(source, params, headers):
    request = Request(
        _ENDPOINTS[source] + "?" + urlencode(params),
        headers={"User-Agent": "OAMD/0.1 scholarly metadata research", **headers},
    )
    opener = build_opener(_NoRedirect())
    # Serialize each provider's requests and space them from completion.
    with _LOCKS[source]:
        for attempt in range(3):
            elapsed = time.monotonic() - _LAST_REQUEST.get(source, -float("inf"))
            time.sleep(max(0, _INTERVALS[source] - elapsed))
            try:
                with opener.open(request, timeout=20) as response:
                    data = response.read(_MAX_BYTES + 1)
                if len(data) > _MAX_BYTES:
                    raise LiteratureError(f"{source}: response exceeds size limit")
                return data
            except HTTPError as exc:
                delay = _retry_delay(exc.headers, attempt)
                code = exc.code
                exc.close()
                if code not in (429, 500, 502, 503, 504) or attempt == 2 or delay > 30:
                    raise LiteratureError(f"{source}: HTTP {code}") from None
            except (URLError, TimeoutError, OSError):
                if attempt == 2:
                    raise LiteratureError(f"{source}: network request failed") from None
                delay = 2**attempt
            finally:
                _LAST_REQUEST[source] = time.monotonic()
            time.sleep(delay)
    raise LiteratureError(f"{source}: request failed")


def _plain(value):
    if not isinstance(value, str):
        return ""
    # Crossref abstracts may contain JATS/XML markup.
    value = re.sub(r"</?[A-Za-z][^<>]*>", " ", value)
    return " ".join(unescape(value).split())


def _url(value):
    if isinstance(value, str):
        try:
            parsed = urlsplit(value)
            if parsed.scheme in ("https", "http") and parsed.hostname and not parsed.username:
                return value
        except ValueError:
            pass
    return ""


def _record(source, identifier, title, url, abstract, license_, doi=""):
    return {
        "source": source,
        "id": _plain(identifier),
        "title": _plain(title),
        "url": _url(url),
        "abstract": _plain(abstract),
        "license": _plain(license_) or None,
        "doi": _plain(doi) or None,
    }


def _arxiv(data):
    root = ET.fromstring(data)
    if root.tag != _ATOM + "feed":
        raise ValueError("unexpected Atom root")
    for entry in root.findall(_ATOM + "entry"):

        def field(name):
            return entry.findtext(_ATOM + name, default="")

        identifier = field("id")
        if "/api/errors" in identifier:
            raise LiteratureError("arxiv: API rejected the query")
        license_node = entry.find(_ARXIV + "license")
        license_ = license_node.text if license_node is not None else None
        if license_node is not None and not license_:
            license_ = license_node.get("href")
        yield _record(
            "arxiv",
            identifier,
            field("title"),
            identifier,
            field("summary"),
            license_,
            entry.findtext(_ARXIV + "doi"),
        )


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _list(value):
    return value if isinstance(value, list) else []


def _crossref(data):
    response = json.loads(data)
    items = _mapping(_mapping(response).get("message")).get("items")
    if not isinstance(items, list):
        raise ValueError("missing Crossref items")
    for item in items:
        item = _mapping(item)
        doi = item.get("DOI")
        titles = _list(item.get("title"))
        licenses = _list(item.get("license"))
        license_ = next((_mapping(x).get("URL") for x in licenses if _mapping(x).get("URL")), None)
        url = item.get("URL") or ("https://doi.org/" + doi if isinstance(doi, str) else "")
        yield _record(
            "crossref", doi, titles[0] if titles else "", url, item.get("abstract"), license_, doi
        )


def _abstract(index):
    words = {}
    for word, positions in _mapping(index).items():
        for position in _list(positions):
            if isinstance(word, str) and type(position) is int and 0 <= position < 100_000:
                words[position] = word
    return " ".join(words[position] for position in sorted(words))


def _openalex(data):
    response = json.loads(data)
    items = _mapping(response).get("results")
    if not isinstance(items, list):
        raise ValueError("missing OpenAlex results")
    for item in items:
        item = _mapping(item)
        location = _mapping(item.get("best_oa_location") or item.get("primary_location"))
        doi = item.get("doi")
        identifier = item.get("id")
        yield _record(
            "openalex",
            identifier,
            item.get("title") or item.get("display_name"),
            doi or location.get("landing_page_url") or identifier,
            _abstract(item.get("abstract_inverted_index")),
            location.get("license"),
            doi,
        )


def search(query: str, *, sources=SOURCES, limit: int = 5) -> list[dict]:
    """Fetch at most limit records per selected provider, from one page each.

    Returns metadata dictionaries containing source, id, title, url, abstract,
    license (nullable), and doi (nullable). Missing abstracts are empty strings.
    Records from distinct providers retain independent provenance. A partial
    provider failure emits a warning, while total failure raises LiteratureError.
    OAMD_CONTACT is an optional Crossref contact email. OPENALEX_API_KEY is an
    optional OpenAlex bearer token. Only call with a free-use account/budget.
    No full-text files are downloaded.
    """
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query must be nonempty text")
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("limit must be an integer between 1 and 100")
    sources = tuple(dict.fromkeys(sources))
    if not sources or any(source not in SOURCES for source in sources):
        raise ValueError("select at least one known literature source")

    contact = os.getenv("OAMD_CONTACT", "").strip()
    key = os.getenv("OPENALEX_API_KEY", "").strip()
    records = []
    successful = 0
    failures = []
    for source in sources:
        params = {}
        headers = {}
        if source == "arxiv":
            # Combine plain search terms without injecting query operators.
            phrase = re.sub(r'["\\]', " ", query)
            params = {
                "search_query": " AND ".join(f'all:"{word}"' for word in phrase.split()[:7]),
                "start": 0,
                "max_results": limit,
            }
            parser = _arxiv
        elif source == "crossref":
            params = {"query.bibliographic": query, "rows": limit}
            if contact:
                params["mailto"] = contact
            parser = _crossref
        else:
            params = {
                "search": query,
                "per_page": limit,
                "select": "id,doi,title,abstract_inverted_index,best_oa_location,primary_location",
            }
            if key:
                headers["Authorization"] = "Bearer " + key
            parser = _openalex
        try:
            parsed = list(parser(_get(source, params, headers)))
        except LiteratureError as exc:
            failures.append(str(exc))
        except (ValueError, ET.ParseError, RecursionError):
            failures.append(f"{source}: invalid metadata response")
        else:
            successful += 1
            records.extend(
                [record for record in parsed if record["title"] and record["url"]][:limit]
            )
    if not successful:
        raise LiteratureError("; ".join(failures))
    for failure in failures:
        warnings.warn(failure, RuntimeWarning, stacklevel=2)
    return records


_SIGNALS = (
    (
        re.compile(
            r"\b(open problem|open question|remains? (?:open|unknown|unresolved)|unsolved)\b", re.I
        ),
        3,
        "Explicit unresolved issue",
    ),
    (re.compile(r"\b(conjectur\w*|hypothesi[sz]\w*)\b", re.I), 2, "Conjecture or hypothesis"),
    (
        re.compile(r"\b(future work|further research|limitation\w*|challenge\w*|lack of)\b", re.I),
        1,
        "Potential limitation or research direction",
    ),
)


_CLAIMS_SOLUTION = re.compile(
    r"\b(?:we (?:prove|disprove|settle|resolve|refute)|(?:this|which) (?:resolves|settles|disproves)|(?:was|is|has been) (?:proved|resolved|settled)|resolving|settling)\b",
    re.I,
)
_STILL_OPEN = re.compile(
    r"\b(?:still|remains?|remain|unresolved|unsolved|open question|open problem)\b", re.I
)
_NEXT_ANSWER = re.compile(
    r"^(?:in (?:this|the present) (?:paper|work|note),? )?we (?:now )?"
    r"(?:give|find|establish|determine|prove|obtain) (?:the )?(?:optimal|sharp|best possible) constant\b",
    re.I,
)


def resolved_mention(sentence, following, title=False):
    """Skip specific author claims of resolution, without adjudicating validity."""
    if _STILL_OPEN.search(sentence):
        return bool(re.search(r"\bconstant\b", sentence, re.I) and _NEXT_ANSWER.search(following))
    if re.search(r"\bconjecture\b", sentence, re.I) and re.match(
        r"^this conjecture (?:was|is|has been) (?:settled|proved|resolved)\b", following, re.I
    ):
        return not re.search(
            r"\b(?:partial|only|special case|if|under|assuming)\b", following, re.I
        )
    if re.search(r"\bconjecture\b", sentence, re.I) and re.search(
        r"\bconjecture (?:turns out to be |is )(?:incorrect|false)\b",
        sentence + " " + following,
        re.I,
    ):
        return True
    if _CLAIMS_SOLUTION.search(sentence) and re.search(r"\bconjectur\w*\b", sentence, re.I):
        return not re.search(
            r"\b(?:special case|partial|conditionally|assuming|provided|if|under)\b", sentence, re.I
        )
    if title and re.search(r"\bconjecture\b", sentence, re.I):
        # Suppress a title only when the opening sentence names the same conjecture.
        for who in re.findall(r"([\w-]+)(?:'s|’s) conjecture\b", sentence, re.I):
            if re.search(
                r"\bwe (?:prove|settle|resolve|disprove) "
                + re.escape(who)
                + r"(?:'s|’s) conjecture\b",
                following,
                re.I,
            ):
                return not re.search(r"\b(?:if|under|assuming|case|partial)\b", following, re.I)
    return False


def opportunities(records: list[dict]) -> list[dict]:
    """Rank candidate questions suggested by titles and abstract sentences.

    Scores sum matched signal weights (3 explicit unresolved issue, 2
    conjecture, 1 limitation); only one match per category counts. These are
    deterministic leads for manual validation, with source attribution.
    """
    candidates = []
    for record in records:
        title = _plain(record.get("title"))
        abstract = _plain(record.get("abstract"))
        sentences = [title] + re.split(r"(?<=[.!?])\s+", abstract)
        seen = set()
        for i, sentence in enumerate(sentences):
            following = sentences[i + 1] if i + 1 < len(sentences) else ""
            if sentence in seen or resolved_mention(sentence, following, i == 0):
                continue
            seen.add(sentence)
            matches = [
                (weight, label) for pattern, weight, label in _SIGNALS if pattern.search(sentence)
            ]
            if matches:
                candidates.append(
                    {
                        "problem": f"Can the issue in this statement be resolved or clarified? {sentence}",
                        "evidence": sentence,
                        "score": sum(weight for weight, _ in matches),
                        "following": following[:500],
                        "rationale": ", ".join(label for _, label in matches)
                        + ". Verify against the paper and subsequent work.",
                        "title": title,
                        "url": record.get("url"),
                        "source": record.get("source"),
                        "license": record.get("license"),
                    }
                )
    return sorted(
        candidates,
        key=lambda c: (-c["score"], c["title"], c["url"] or "", c["source"] or "", c["evidence"]),
    )


_STOP = frozenset("a an the for of and or in on to by with is are how what whether does do".split())


def _terms(text):
    return set(re.findall(r"[^\W_]+", text.casefold())) - _STOP


def assess(query: str, records: list[dict]) -> dict:
    """Screen supplied metadata for lexical overlap; never establishes novelty.

    Returns query coverage, ranked related evidence, observed source names,
    and a conservative status requiring a deeper literature investigation.
    """
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query must be nonempty text")
    terms = _terms(query)
    related = []
    for record in records:
        text = _plain(record.get("title")) + " " + _plain(record.get("abstract"))
        shared = sorted(terms & _terms(text))
        if shared:
            related.append(
                {
                    "title": record.get("title"),
                    "url": record.get("url"),
                    "source": record.get("source"),
                    "matched_terms": shared,
                    "query_coverage": len(shared) / len(terms),
                }
            )
    related.sort(
        key=lambda row: (
            -row["query_coverage"],
            row["title"] or "",
            row["url"] or "",
            row["source"] or "",
        )
    )
    return {
        "query": query,
        "status": "prior_work_to_review" if related else "insufficient_evidence",
        "novelty_established": False,
        "records_examined": len(records),
        "sources": sorted({r["source"] for r in records if r.get("source")}),
        "related": related,
        "rationale": (
            "Lexical overlap is a lead for manual comparison of results and assumptions. "
            "A bounded metadata search cannot establish novelty or absence of prior work."
        ),
    }
