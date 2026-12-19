import hashlib
import os
import pathlib
import re
import stat

_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_HEX_RE = re.compile(r"[0-9a-f]{64}")
_MANIFEST = "SHA256SUMS"
_MIB = 1024 * 1024
_MAX_FILE = 16 * _MIB
_MAX_TOTAL = 64 * _MIB
_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
_FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0)


def _read_entry(dir_fd, name, expected):
    dev, ino, size = expected
    fd = os.open(name, _FILE_FLAGS, dir_fd=dir_fd)
    try:
        st = os.fstat(fd)
        if (
            not stat.S_ISREG(st.st_mode)
            or st.st_nlink != 1
            or (st.st_dev, st.st_ino) != (dev, ino)
            or st.st_size != size
            or not (1 <= st.st_size <= _MAX_FILE)
        ):
            raise ValueError("invalid file")
        chunks = []
        remaining = size
        while remaining:
            chunk = os.read(fd, min(65536, remaining))
            if not chunk:
                raise ValueError("short read")
            chunks.append(chunk)
            remaining -= len(chunk)
        if os.fstat(fd).st_size != size:
            raise ValueError("size changed")
        data = b"".join(chunks)
        if len(data) != size:
            raise ValueError("size mismatch")
        return data
    finally:
        try:
            os.close(fd)
        except OSError:
            pass


def load_verified(folder: pathlib.Path, digest: str, names: set[str]) -> dict[str, bytes]:
    if not isinstance(names, set) or not names:
        raise ValueError("invalid names")
    payload_names = set()
    for name in names:
        if (
            not isinstance(name, str)
            or name == _MANIFEST
            or _NAME_RE.fullmatch(name) is None
        ):
            raise ValueError("invalid name")
        payload_names.add(name)

    if not isinstance(digest, str) or _HEX_RE.fullmatch(digest) is None:
        raise ValueError("invalid digest")

    sorted_names = sorted(payload_names)
    expected_manifest_size = sum(67 + len(name) for name in sorted_names)
    if not (1 <= expected_manifest_size <= _MAX_FILE):
        raise ValueError("invalid manifest size")

    dir_fd = None
    try:
        dir_fd = os.open(folder, _DIR_FLAGS)
        if set(os.listdir(dir_fd)) != payload_names | {_MANIFEST}:
            raise ValueError("directory entries mismatch")

        expected = {}
        total = 0
        for name in sorted_names + [_MANIFEST]:
            st = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                raise ValueError("not a single-link regular file")
            if name == _MANIFEST:
                if st.st_size != expected_manifest_size:
                    raise ValueError("invalid manifest size")
            else:
                if not (1 <= st.st_size <= _MAX_FILE):
                    raise ValueError("invalid payload size")
                total += st.st_size
                if total > _MAX_TOTAL:
                    raise ValueError("payload total too large")
            expected[name] = (st.st_dev, st.st_ino, st.st_size)

        manifest = _read_entry(dir_fd, _MANIFEST, expected[_MANIFEST])
        if hashlib.sha256(manifest).hexdigest() != digest:
            raise ValueError("manifest digest mismatch")
        try:
            text = manifest.decode("ascii")
        except UnicodeDecodeError as exc:
            raise ValueError("manifest not ASCII") from exc
        if not text.endswith("\n"):
            raise ValueError("manifest missing LF")
        lines = text[:-1].split("\n")
        if len(lines) != len(sorted_names):
            raise ValueError("manifest line count")
        hashes = {}
        for line in lines:
            if len(line) < 67:
                raise ValueError("short manifest line")
            h = line[:64]
            if (
                _HEX_RE.fullmatch(h) is None
                or line[64:66] != "  "
                or line[66:] not in payload_names
                or line[66:] in hashes
            ):
                raise ValueError("invalid manifest line")
            hashes[line[66:]] = h
        canonical = "".join(
            f"{hashes[name]}  {name}\n" for name in sorted_names
        ).encode("ascii")
        if canonical != manifest:
            raise ValueError("manifest not canonical")

        payloads = {}
        for name in sorted_names:
            data = _read_entry(dir_fd, name, expected[name])
            if hashlib.sha256(data).hexdigest() != hashes[name]:
                raise ValueError("payload digest mismatch")
            payloads[name] = data
        return payloads
    except OSError as exc:
        raise ValueError("filesystem error") from exc
    finally:
        if dir_fd is not None:
            try:
                os.close(dir_fd)
            except OSError:
                pass
