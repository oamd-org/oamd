"""Publish an already sanitized static site to a dedicated GitHub Pages branch.

Requires an initialized repository, Pages configured for gh-pages root, and
OAMD_GITHUB_TOKEN with contents/write permission for that repository. The
publisher owns gh-pages only if it created the ownership manifest and the
branch contents still match that manifest. Tags point to complete site
snapshots, which GitHub archives as source tarballs.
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
        raise PublishError("Unable to verify complete gh-pages tree")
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
        raise PublishError("Existing gh-pages or tag has no OAMD ownership manifest")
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


def _create_snapshot(api, files, manifest, parent):
    files = dict(files)
    files[_MARKER] = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    entries = []
    for path, content in sorted(files.items()):
        result = api.call(
            "POST",
            "/git/blobs",
            {"encoding": "base64", "content": base64.b64encode(content).decode("ascii")},
        )
        sha = _object_sha(result.get("sha"))
        if sha != _blob_sha(content):
            raise PublishError("GitHub returned an unexpected blob hash")
        entries.append({"path": path, "mode": "100644", "type": "blob", "sha": sha})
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


def publish(site: Path, repo: str, tag: str, title: str, summary: str) -> str:
    """Publish an immutable tag and a GitHub release, returning its release URL.

    The dedicated gh-pages branch is updated only by fast-forward. Existing
    tags, releases and branch files must match OAMD's ownership metadata.
    Rerun with the identical site and release fields after interrupted calls.
    Publication assumes the site was generated and checked for public sharing.
    No repository creation, Pages settings changes, or workflow updates occur.
    """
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
    files = _site_files(site)
    manifest = _manifest(files, tag, title, summary)
    token = os.getenv("OAMD_GITHUB_TOKEN", "").strip()
    if not token:
        raise PublishError("OAMD_GITHUB_TOKEN is required")
    api = _API(repo, token)
    tag_ref = "tags/" + quote(tag, safe="")
    release_path = "/releases/tags/" + quote(tag, safe="")
    expected_url = "https://github.com/" + repo + "/releases/tag/" + quote(tag, safe="")
    release = api.call("GET", release_path, missing=True)
    tagged = _ref(api, tag_ref)
    if tagged and _tree_manifest(api, tagged) != manifest:
        raise PublishError("Existing tag differs from the requested publication")
    if release is not None:
        if tagged is None:
            raise PublishError("Existing release is missing its expected commit tag")
        return _validate_release(release, tag, title, summary, expected_url)

    head = _ref(api, _BRANCH)
    current = _tree_manifest(api, head) if head else None
    if tagged is None:
        if current and current.get("tag") == tag and current != manifest:
            raise PublishError("Existing branch publication has the same tag but different content")
        tagged = head if current == manifest else _create_snapshot(api, files, manifest, head)
        api.call("POST", "/git/refs", {"ref": "refs/" + tag_ref, "sha": tagged})
    if head is None:
        api.call("POST", "/git/refs", {"ref": "refs/" + _BRANCH, "sha": tagged})
    elif head != tagged:
        comparison = api.call("GET", "/compare/" + tagged + "..." + head)
        if comparison.get("status") not in ("ahead", "identical"):
            # GitHub enforces fast-forward atomically, including concurrent updates.
            api.call("PATCH", "/git/refs/" + _BRANCH, {"sha": tagged, "force": False})
    if _ref(api, tag_ref) != tagged:
        raise PublishError("Release tag changed during publication")
    release = api.call(
        "POST",
        "/releases",
        {
            "tag_name": tag,
            "target_commitish": tagged,
            "name": title,
            "body": summary,
            "draft": False,
            "prerelease": False,
        },
    )
    return _validate_release(release, tag, title, summary, expected_url)
