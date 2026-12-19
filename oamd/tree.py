"""Compare a flat directory under a trusted, single-writer parent."""

import os
import stat
from pathlib import Path


def check_tree(root: Path, expected: dict[str, bytes]) -> None:
    try:
        if not stat.S_ISDIR(os.lstat(root).st_mode):
            raise ValueError("root is not a directory")
        if set(os.listdir(root)) != set(expected):
            raise ValueError("missing or extra entry")
        for name, want in expected.items():
            p = root / name
            lst = os.lstat(p)
            if not stat.S_ISREG(lst.st_mode) or lst.st_nlink != 1:
                raise ValueError("invalid entry")
            fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW)
            try:
                limit = len(want) + 1
                data = b""
                while len(data) < limit and (chunk := os.read(fd, limit - len(data))):
                    data += chunk
            finally:
                os.close(fd)
            if data != want:
                raise ValueError("altered entry")
    except OSError as exc:
        raise ValueError("invalid tree") from exc
