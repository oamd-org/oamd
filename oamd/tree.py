"""Compare a nested directory under a trusted, single-writer parent."""

import os
import pathlib
import stat


def _bad_part(part):
    return not part or part in (".", "..") or "\\" in part or "\x00" in part


def _build_tree(expected):
    if type(expected) is not dict or not expected:
        raise ValueError("expected must be a nonempty plain dict")

    tree = {}
    for key, value in expected.items():
        if type(key) is not str or not key:
            raise ValueError("invalid expected key")
        if type(value) is not bytes:
            raise ValueError("expected values must be plain bytes")

        parts = key.split("/")
        node = tree
        for part in parts[:-1]:
            if _bad_part(part):
                raise ValueError("invalid expected key")
            if part not in node:
                node[part] = {}
            elif type(node[part]) is bytes:
                raise ValueError("file/directory collision")
            node = node[part]

        last = parts[-1]
        if _bad_part(last) or last in node:
            raise ValueError("invalid expected key or file/directory collision")
        node[last] = value

    return tree


def _check_file(path, expected):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("expected regular single-link file")

        limit = len(expected) + 1
        data = bytearray()
        while len(data) < limit:
            chunk = os.read(fd, limit - len(data))
            if not chunk:
                break
            data.extend(chunk)
    finally:
        os.close(fd)

    if data != expected:
        raise ValueError("file contents differ")


def _walk(root, tree):
    stack = [(root, os.lstat(root), tree)]
    while stack:
        path, info, node = stack.pop()
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("not a directory")

        with os.scandir(path) as scan:
            entries = list(scan)

        extra = sorted(entry.name for entry in entries if entry.name not in node)
        if extra:
            raise ValueError(f"unexpected file or folder: {extra[0]!r}")
        if len(entries) != len(node):
            raise ValueError("missing directory entry")

        for entry in entries:
            name = entry.name
            child = node[name]
            child_info = entry.stat(follow_symlinks=False)
            child_path = os.path.join(path, name)

            if type(child) is dict:
                if not stat.S_ISDIR(child_info.st_mode):
                    raise ValueError("expected directory")
                stack.append((child_path, child_info, child))
            else:
                if not stat.S_ISREG(child_info.st_mode) or child_info.st_nlink != 1:
                    raise ValueError("expected regular single-link file")
                _check_file(child_path, child)


def check_tree(root: pathlib.Path, expected: dict[str, bytes]) -> None:
    try:
        tree = _build_tree(expected)
        _walk(root, tree)
    except OSError as exc:
        raise ValueError(f"filesystem error: {exc}") from exc
