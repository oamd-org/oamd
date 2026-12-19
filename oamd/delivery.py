"""Round-trip a verified, flat preview through two disposable local Git tags."""

import re
import tempfile
from pathlib import Path

from . import shadow
from .study import digest, manifest, require

_WEB = {"index.html", "style.css"}
_SUMS = "SHA256SUMS"


def _flat(files):
    require(type(files) is dict and all(
        type(k) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", k)
        and type(v) is bytes for k, v in files.items()
    ), "invalid flat file set")


def _payload(files):
    _flat(files)
    data = {k: v for k, v in files.items() if k != _SUMS}
    require(data and files.get(_SUMS) == manifest(data), "incomplete or stale manifest")
    return data


def compare(records, pages):
    """Check a records manifest plus its web view, before the web manifest is added."""
    _payload(records)
    _flat(pages)
    require(not _WEB.intersection(records) and set(pages) == set(records) | _WEB,
            "unexpected web or record files")
    require(all(pages[k] == v for k, v in records.items()), "changed downloads")
    return len(records)


def rehearse(output):
    # Names are controller-owned. Never extract the submitted archive into Git.
    data = _payload(output)
    records = {k: v for k, v in data.items() if k not in _WEB}
    records[_SUMS] = manifest(records)
    compare(records, {**data, _SUMS: records[_SUMS]})
    tag = "private-study-" + digest(output[_SUMS])
    with tempfile.TemporaryDirectory() as tmp:
        archive, site = Path(tmp) / "archive", Path(tmp) / "site"
        first = shadow._install(archive, "records", records, tag)
        require(not site.exists(), "unexpected site before archive restart")
        # Begin the second phase from the tagged bytes, as after an interruption.
        require(shadow._install(archive, "records", records, tag) == first, "archive changed")
        _, saved = shadow._read(archive, "records", tag)
        require(saved == records, "archive differs")
        second = shadow._install(site, "gh-pages", output, tag)
        require(shadow._install(site, "gh-pages", output, tag) == second, "site changed")
        _, retrieved = shadow._read(site, "gh-pages", tag)
        require(retrieved == output, "site differs")
        # The web manifest covers the two additional files. Check both manifests.
        shared = compare(saved, {**_payload(retrieved), _SUMS: saved[_SUMS]}) - 1
    return dict(mode="offline-git", tag=tag, shared_files=shared,
                records_manifest=digest(records[_SUMS]), archive_reused=True,
                site_reused=True, published=False, release_ready=False)
