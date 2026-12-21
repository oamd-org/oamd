"""Deliver versioned Git trees to dedicated records and gh-pages branches.

The private pilot leaves live delivery disabled. Only a repository bearing
the ownership manifest can be advanced. Repeated deliveries use fast-forward
updates and immutable tags. Never modify the operator's main branches.
"""

import base64
import hashlib
import json
import os
import re
import stat
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

_MARKER = ".oamd-publication.json"
_BRANCH = "heads/gh-pages"
_MAX_FILES = 2000
_MAX_FILE = 25 * 1024 * 1024
_MAX_TOTAL = 100 * 1024 * 1024
# Bound the escaped JSON text included in a single tree request.
_INLINE_BUDGET = 2 * 1024 * 1024
_SHA = re.compile(r"[0-9a-f]{40}")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class PublishError(RuntimeError):
    """GitHub publication failed safely; rerun the same release to resume."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class _API:
    def __init__(self, repo, token):
        self.base = "https://api.github.com/repos/" + repo
        self.headers = {
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "OAMD",
        }
        self.opener = build_opener(ProxyHandler({}), _NoRedirect())

    def call(self, method, path, data=None, *, missing=False):
        request = Request(
            self.base + path,
            method=method,
            headers=self.headers,
            data=json.dumps(data).encode() if data is not None else None,
        )
        try:
            with self.opener.open(request, timeout=30) as response:
                content = response.read(16 * 1024 * 1024 + 1)
        except HTTPError as error:
            code = error.code
            error.close()
            if code == 404 and missing:
                return None
            raise PublishError(f"GitHub {method} failed (HTTP {code})") from None
        except (URLError, OSError, TimeoutError):
            raise PublishError(f"GitHub {method} request failed") from None
        if len(content) > 16 * 1024 * 1024:
            raise PublishError("GitHub response exceeded size limit")
        try:
            result = json.loads(content)
        except ValueError:
            raise PublishError("Invalid GitHub response") from None
        if not isinstance(result, dict):
            raise PublishError("Unexpected GitHub response")
        return result


def _object_sha(value):
    if not isinstance(value, str) or not _SHA.fullmatch(value):
        raise PublishError("GitHub returned an invalid object ID")
    return value


def _blob_sha(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def _valid_path(path):
    if path == ".nojekyll":
        return True
    for part in path.split("/"):
        lower = part.lower()
        if (
            not _NAME.fullmatch(part)
            or part.endswith(".")
            or lower
            in (
                "credentials",
                "credentials.json",
                "secrets",
                "secrets.json",
                "id_rsa",
                "id_ed25519",
            )
            or lower.endswith((".pem", ".key", ".p12", ".pfx"))
        ):
            return False
    return True


def _site_files(site):
    site = Path(site)
    if site.is_symlink() or not site.is_dir():
        raise PublishError("Site must be a real directory")
    files = {}
    total = 0

    def unreadable(_):
        raise PublishError("Site contains an unreadable directory")

    for folder, dirs, names in os.walk(site, followlinks=False, onerror=unreadable):
        for name in dirs + names:
            path = Path(folder) / name
            relative = path.relative_to(site).as_posix()
            mode = path.lstat().st_mode
            if not _valid_path(relative) or stat.S_ISLNK(mode):
                raise PublishError("Site contains a hidden, invalid, or symbolic-link path")
            if name in dirs:
                if not stat.S_ISDIR(mode) or relative == ".nojekyll":
                    raise PublishError("Site contains an invalid directory")
                continue
            if not stat.S_ISREG(mode):
                raise PublishError("Site contains a special file")
            with path.open("rb") as handle:
                data = handle.read(_MAX_FILE + 1)
            total += len(data)
            if len(data) > _MAX_FILE or total > _MAX_TOTAL or len(files) >= _MAX_FILES:
                raise PublishError("Site exceeds publication size limit")
            files[relative] = data
    if "index.html" not in files:
        raise PublishError("Site is missing index.html")
    files[".nojekyll"] = b""
    return files


def _manifest(files, tag, title, summary):
    return {
        "format": "oamd-publication-v1",
        "tag": tag,
        "title": title,
        "summary_sha256": hashlib.sha256(summary.encode()).hexdigest(),
        "files": {path: _blob_sha(data) for path, data in files.items()},
    }


def _ref(api, ref):
    result = api.call("GET", "/git/ref/" + ref, missing=True)
    if result is None:
        return None
    if result.get("ref") != "refs/" + ref or result.get("object", {}).get("type") != "commit":
        raise PublishError("Existing Git ref is not a matching lightweight commit reference")
    return _object_sha(result["object"].get("sha"))


def _tree_manifest(api, commit):
    record = api.call("GET", "/git/commits/" + commit)
    tree_sha = _object_sha(record.get("tree", {}).get("sha"))
    tree = api.call("GET", "/git/trees/" + tree_sha + "?recursive=1")
    if tree.get("truncated") or not isinstance(tree.get("tree"), list):
        raise PublishError("Unable to verify complete managed tree")
    blobs = {}
    for entry in tree["tree"]:
        path = entry.get("path")
        if not isinstance(path, str):
            raise PublishError("Invalid Git tree path")
        if entry.get("type") == "tree" and entry.get("mode") == "040000":
            if not _valid_path(path):
                raise PublishError("Unowned path in Git tree")
            continue
        if entry.get("type") != "blob" or entry.get("mode") != "100644":
            raise PublishError("Unexpected file mode in Git tree")
        if path in blobs or (path != _MARKER and not _valid_path(path)):
            raise PublishError("Unowned path in Git tree")
        blobs[path] = _object_sha(entry.get("sha"))
    marker = blobs.pop(_MARKER, None)
    if marker is None:
        raise PublishError("Existing branch or tag has no OAMD ownership manifest")
    response = api.call("GET", "/git/blobs/" + marker)
    try:
        data = base64.b64decode(response["content"], validate=False)
        manifest = json.loads(data)
    except (KeyError, ValueError, TypeError):
        raise PublishError("Invalid OAMD ownership manifest") from None
    if (
        response.get("encoding") != "base64"
        or _blob_sha(data) != marker
        or not isinstance(manifest, dict)
        or manifest.get("format") != "oamd-publication-v1"
        or manifest.get("files") != blobs
        or ".nojekyll" not in blobs
    ):
        raise PublishError("Git tree diverged from the OAMD ownership manifest")
    return manifest


def _create_snapshot(api, files, manifest, parent, prior=None):
    files = dict(files)
    files[_MARKER] = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    entries = []
    available = _INLINE_BUDGET
    # Only reuse objects from a verified parent in this same repository.
    known = set(prior["files"].values()) if prior is not None else set()
    for path, content in sorted(files.items()):
        entry = {"path": path, "mode": "100644", "type": "blob"}
        sha = _blob_sha(content)
        if sha not in known and len(content) <= available and b"\0" not in content:
            try:
                text = content.decode("utf-8")
            except UnicodeDecodeError:
                pass
            else:
                size = len(json.dumps(text))
                if size <= available:
                    available -= size
                    entries.append(dict(entry, content=text))
                    continue
        if sha not in known:
            result = api.call(
                "POST",
                "/git/blobs",
                {"encoding": "base64", "content": base64.b64encode(content).decode("ascii")},
            )
            if _object_sha(result.get("sha")) != sha:
                raise PublishError("GitHub returned an unexpected blob hash")
            known.add(sha)
        entries.append(dict(entry, sha=sha))
    tree = api.call("POST", "/git/trees", {"tree": entries})
    commit = api.call(
        "POST",
        "/git/commits",
        {
            "message": "OAMD publication " + manifest["tag"],
            "tree": _object_sha(tree.get("sha")),
            "parents": [parent] if parent else [],
        },
    )
    return _object_sha(commit.get("sha"))


def _validate_release(release, tag, title, summary, expected_url):
    if (
        release.get("tag_name") != tag
        or release.get("name") != title
        or release.get("body") != summary
        or release.get("draft") is not False
        or release.get("prerelease") is not False
        or release.get("html_url") != expected_url
    ):
        raise PublishError("Existing release differs from the requested publication")
    return expected_url


def _validate_target(repo, tag, title, summary):
    if not isinstance(repo, str) or not re.fullmatch(
        r"[A-Za-z0-9-]+/[A-Za-z0-9][A-Za-z0-9._-]*", repo
    ):
        raise ValueError("repo must be owner/name")
    if repo.lower().endswith(".git") or repo.endswith("."):
        raise ValueError("repo must be owner/name")
    if (
        not isinstance(tag, str)
        or not _NAME.fullmatch(tag)
        or ".." in tag
        or tag.endswith((".", ".lock"))
        or len(tag) > 128
    ):
        raise ValueError("invalid release tag")
    if not isinstance(title, str) or not title.strip() or not isinstance(summary, str):
        raise ValueError("release title and summary must be text")


def _prepare(files, repo, tag, title, summary, token, branch, release):
    """Perform read-only preflight first. The returned function advances one target."""
    _validate_target(repo, tag, title, summary)
    if not token:
        raise PublishError("missing dedicated repository credential")
    manifest = _manifest(files, tag, title, summary)
    api = _API(repo, token)
    tag_ref = "tags/" + quote(tag, safe="")
    expected_url = "https://github.com/" + repo + "/releases/tag/" + tag
    existing = api.call("GET", "/releases/" + tag_ref, missing=True) if release else None
    tagged = _ref(api, tag_ref)
    if tagged and _tree_manifest(api, tagged) != manifest:
        raise PublishError("Existing tag differs from the requested publication")
    if existing is not None:
        if not tagged:
            raise PublishError("Existing release is missing its expected commit tag")
        _validate_release(existing, tag, title, summary, expected_url)
    head = _ref(api, branch)
    current = _tree_manifest(api, head) if head else None
    if current and current.get("tag") == tag and current != manifest:
        raise PublishError("Existing branch publication has the same tag but different content")
    if existing and not head:
        raise PublishError("Managed branch is missing for an existing release")
    older = False
    if tagged and head and head != tagged:
        comparison = api.call("GET", "/compare/" + tagged + "..." + head)
        if comparison.get("status") not in ("ahead", "behind"):
            raise PublishError("Tag and branch do not share a linear history")
        older = comparison["status"] == "ahead"
    if branch == "heads/records" and current and not older:
        # Never drop another note or silently change its versioned downloads, e.g.
        # after restoring an old local database or upgrading the renderer.
        changed_id = tag.rsplit("-v", 1)[0]
        prefix = "research/" + changed_id + "/"
        for path, sha in current["files"].items():
            if path.startswith("research/") and not path.startswith(prefix):
                if manifest["files"].get(path) != sha:
                    raise PublishError("An earlier research package changed without a revision")
    if current == manifest and tagged and head != tagged:
        raise PublishError("Unexpected tag commit")

    def commit():
        if _ref(api, branch) != head:
            raise PublishError("Managed branch changed during preflight")
        target = tagged
        if not target:
            target = head if current == manifest else _create_snapshot(api, files, manifest, head, current)
            if _tree_manifest(api, target) != manifest:
                raise PublishError("Created tree does not match local content")
            api.call("POST", "/git/refs", {"ref": "refs/" + tag_ref, "sha": target})
        if head is None:
            api.call("POST", "/git/refs", {"ref": "refs/" + branch, "sha": target})
        elif head != target and not older:
            api.call("PATCH", "/git/refs/" + branch, {"sha": target, "force": False})
        if _ref(api, tag_ref) != target or _ref(api, branch) != (head if older else target):
            raise PublishError("Managed reference changed during publication")
        if not release:
            return target
        if existing is None:
            response = api.call(
                "POST",
                "/releases",
                dict(
                    tag_name=tag,
                    target_commitish=target,
                    name=title,
                    body=summary,
                    draft=False,
                    prerelease=False,
                ),
            )
            _validate_release(response, tag, title, summary, expected_url)
        return expected_url

    return current["tag"] if current else None, commit


def publish_pair(records, pages, repo, tag, title, summary):
    """Research precedes Pages. Resume a partial delivery with the identical pair."""
    from .snapshots import compare

    compare(records, pages, tag, shadow=False)
    site_repo = os.environ.get("OAMD_SITE_REPO", "")
    archive_token = os.environ.get("OAMD_GITHUB_TOKEN", "").strip()
    site_token = os.environ.get("OAMD_SITE_TOKEN", "").strip()
    _validate_target(repo, tag, title, summary)
    _validate_target(site_repo, tag, title, summary)
    if (
        repo.casefold() == site_repo.casefold()
        or not site_token
        or not archive_token
        or site_token == archive_token
    ):
        raise PublishError("Distinct archive and site targets and credentials required")
    old_archive, deliver = _prepare(
        records, repo, tag, title, summary, archive_token, "heads/records", True
    )
    old_pages, deploy = _prepare(pages, site_repo, tag, title, summary, site_token, _BRANCH, False)
    if old_archive != old_pages and old_archive != tag:
        raise PublishError("Finish the interrupted archive revision before another release")
    url = deliver()
    deploy()
    return url
