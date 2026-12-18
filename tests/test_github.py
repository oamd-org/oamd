import base64
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from oamd import github


class FakeGitHub:
    """In-memory Git database and release registry with fast-forward checking."""

    def __init__(self):
        self.refs = {}
        self.blobs = {}
        self.trees = {}
        self.commits = {}
        self.releases = {}
        self.calls = []
        self.fail_release = False
        self.fail_branch = False

    @staticmethod
    def sha(content):
        return hashlib.sha1(json.dumps(content, sort_keys=True).encode()).hexdigest()

    def ancestor(self, ancestor, commit):
        if ancestor == commit:
            return True
        return any(self.ancestor(ancestor, parent) for parent in self.commits[commit]["parents"])

    def call(self, method, path, data=None, *, missing=False):
        self.calls.append((method, path, data))
        if method == "GET":
            if path.startswith("/releases/tags/"):
                return self.releases.get(path.rsplit("/", 1)[1])
            if path.startswith("/git/ref/"):
                ref = "refs/" + path[len("/git/ref/") :]
                return (
                    {"ref": ref, "object": {"type": "commit", "sha": self.refs[ref]}}
                    if ref in self.refs
                    else None
                )
            if path.startswith("/git/commits/"):
                commit = self.commits[path.rsplit("/", 1)[1]]
                return {"tree": {"sha": commit["tree"]}}
            if path.startswith("/git/trees/"):
                sha = path.rsplit("/", 1)[1].split("?")[0]
                return {"tree": self.trees[sha], "truncated": False}
            if path.startswith("/git/blobs/"):
                return {"content": self.blobs[path.rsplit("/", 1)[1]], "encoding": "base64"}
            if path.startswith("/compare/"):
                old, new = path.rsplit("/", 1)[1].split("...")
                status = (
                    "ahead"
                    if self.ancestor(old, new)
                    else "behind"
                    if self.ancestor(new, old)
                    else "diverged"
                )
                return {"status": status}
        if method == "POST":
            if path == "/git/blobs":
                sha = github._blob_sha(base64.b64decode(data["content"]))
                self.blobs[sha] = data["content"]
                return {"sha": sha}
            if path == "/git/trees":
                sha = self.sha(data)
                self.trees[sha] = data["tree"]
                return {"sha": sha}
            if path == "/git/commits":
                sha = self.sha(data)
                self.commits[sha] = data
                return {"sha": sha}
            if path == "/git/refs":
                if self.fail_branch and data["ref"] == "refs/heads/gh-pages":
                    raise github.PublishError("interrupted branch update")
                if data["ref"] in self.refs:
                    raise github.PublishError("ref already exists")
                self.refs[data["ref"]] = data["sha"]
                return {}
            if path == "/releases":
                if self.fail_release:
                    raise github.PublishError("interrupted")
                release = dict(
                    data,
                    html_url="https://github.com/example/project/releases/tag/" + data["tag_name"],
                )
                self.releases[data["tag_name"]] = release
                return release
        if method == "PATCH" and path in ("/git/refs/heads/gh-pages", "/git/refs/heads/records"):
            assert data["force"] is False
            ref = path.removeprefix("/git/")
            if not self.ancestor(self.refs[ref], data["sha"]):
                raise github.PublishError("not a fast-forward")
            self.refs[ref] = data["sha"]
            return {}
        raise AssertionError((method, path))


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(self.temp.cleanup)
        self.site = Path(self.temp.name)
        (self.site / "index.html").write_text("example")
        (self.site / "research").mkdir()
        (self.site / "research" / "proof.lean").write_text("theorem example : True := trivial")
        self.api = FakeGitHub()
        self.addCleanup(patch.stopall)
        patch.object(github, "_API", return_value=self.api).start()
        patch.dict(os.environ, {"OAMD_GITHUB_TOKEN": "fixture-only"}, clear=True).start()

    def publish(self, tag="v1", title="Title", summary="Summary", repo="example/project"):
        _, send = github._prepare(
            github._site_files(self.site),
            repo,
            tag,
            title,
            summary,
            "fixture-only",
            "heads/gh-pages",
            True,
        )
        return send()

    def test_first_publish_and_retry(self):
        url = self.publish()
        self.assertEqual(url, "https://github.com/example/project/releases/tag/v1")
        sha = self.api.refs["refs/tags/v1"]
        self.assertEqual(self.api.refs["refs/heads/gh-pages"], sha)
        tree = self.api.trees[self.api.commits[sha]["tree"]]
        self.assertEqual(
            {x["path"] for x in tree},
            {"index.html", "research/proof.lean", ".nojekyll", github._MARKER},
        )
        self.api.calls.clear()
        self.assertEqual(self.publish(), url)
        self.assertTrue(all(method == "GET" for method, *_ in self.api.calls))

    def test_update_and_old_tag_retry(self):
        self.publish()
        sha1 = self.api.refs["refs/tags/v1"]
        (self.site / "index.html").write_text("new version")
        self.publish("v2")
        sha2 = self.api.refs["refs/tags/v2"]
        self.assertEqual(self.api.commits[sha2]["parents"], [sha1])
        self.assertEqual(self.api.refs["refs/heads/gh-pages"], sha2)
        (self.site / "index.html").write_text("example")
        self.publish()
        self.assertEqual(self.api.refs["refs/heads/gh-pages"], sha2)

    def test_resume_interrupted_release(self):
        self.api.fail_release = True
        with self.assertRaisesRegex(github.PublishError, "interrupted"):
            self.publish()
        sha = self.api.refs["refs/tags/v1"]
        self.api.fail_release = False
        self.assertTrue(self.publish().endswith("/v1"))
        self.assertEqual(self.api.refs["refs/heads/gh-pages"], sha)
        self.assertEqual(len(self.api.commits), 1)

    def test_resume_after_tag_created(self):
        self.api.fail_branch = True
        with self.assertRaisesRegex(github.PublishError, "interrupted branch update"):
            self.publish()
        self.assertNotIn("refs/heads/gh-pages", self.api.refs)
        self.assertIn("refs/tags/v1", self.api.refs)
        self.api.fail_branch = False
        self.publish()
        self.assertEqual(self.api.refs["refs/heads/gh-pages"], self.api.refs["refs/tags/v1"])
        self.assertEqual(len(self.api.commits), 1)

    def test_tag_mismatch(self):
        self.publish()
        (self.site / "index.html").write_text("different")
        with self.assertRaisesRegex(github.PublishError, "Existing tag differs"):
            self.publish()
        self.assertEqual(len(self.api.releases), 1)

    def test_unowned_branch_or_changed_tree(self):
        self.publish()
        head = self.api.refs["refs/heads/gh-pages"]
        tree = self.api.trees[self.api.commits[head]["tree"]]
        tree.append(
            {
                "path": "outside.html",
                "mode": "100644",
                "type": "blob",
                "sha": github._blob_sha(b"unrelated"),
            }
        )
        with self.assertRaisesRegex(github.PublishError, "diverged"):
            self.publish("v2")
        tree[:] = [entry for entry in tree if entry["path"] != github._MARKER]
        with self.assertRaisesRegex(github.PublishError, "no OAMD ownership"):
            self.publish("v3")
        self.assertEqual(self.api.refs["refs/heads/gh-pages"], head)

    def test_release_mismatch(self):
        self.publish()
        self.api.releases["v1"]["body"] = "changed outside OAMD"
        with self.assertRaisesRegex(github.PublishError, "Existing release differs"):
            self.publish()

    def test_hidden_and_symlink_blocked_before_network(self):
        secret = self.site / ".env"
        secret.write_text("mock secret")
        with self.assertRaisesRegex(github.PublishError, "hidden"):
            self.publish()
        secret.unlink()
        (self.site / "linked").symlink_to(self.site / "index.html")
        with self.assertRaisesRegex(github.PublishError, "symbolic-link"):
            self.publish()
        self.assertEqual(self.api.calls, [])

    def test_invalid_repo_and_tag(self):
        for repo in ("https://github.com/x/y", "x/../y", "x/y.git"):
            with self.assertRaises(ValueError):
                self.publish(repo=repo)
        for tag in ("../tag", "bad/tag", "invalid.lock", "with spaces"):
            with self.assertRaises(ValueError):
                self.publish(tag)
        self.assertEqual(self.api.calls, [])


if __name__ == "__main__":
    unittest.main()
