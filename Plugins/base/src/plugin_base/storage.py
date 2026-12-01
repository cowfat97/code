"""Strict JSON and cooperative transactions within an explicit POSIX workspace."""

from __future__ import annotations

import hashlib
import json
import math
import os
import stat
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator


class BaseError(Exception):
    """Stable code and safe message; underlying OS errors remain chained locally."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


def _encode(value: Any) -> bytes:
    # Reject lossy coercion (integer keys, tuples) as well as non-finite numbers.
    def check(item: Any, active: set[int]) -> None:
        if type(item) in (dict, list):
            if id(item) in active:
                raise ValueError
            active.add(id(item))
            if type(item) is dict:
                if any(type(key) is not str for key in item):
                    raise ValueError
                children = item.values()
            else:
                children = item
            for child in children:
                check(child, active)
            active.remove(id(item))
        elif type(item) not in (str, int, float, bool, type(None)):
            raise ValueError
        elif type(item) is float and not math.isfinite(item):
            raise ValueError

    try:
        check(value, set())
        return (json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")
    except (ValueError, TypeError, UnicodeError, RecursionError) as exc:
        raise BaseError("invalid_json", "Expected finite, acyclic JSON values with string keys") from exc


def _decode(raw: bytes) -> Any:
    def pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in items:
            if key in result:
                raise ValueError
            result[key] = value
        return result

    def reject(_: str) -> None:
        raise ValueError

    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=reject)
        _encode(value)  # Also rejects overflow such as 1e999 and invalid Unicode.
        return value
    except (ValueError, UnicodeError, RecursionError, BaseError) as exc:
        raise BaseError("invalid_json", "File is not strict UTF-8 JSON") from exc


def _read(fd: int, name: str) -> bytes:
    descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    try:
        info = os.fstat(descriptor)
        # An open old inode can have zero links after a concurrent atomic replace.
        if not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
            raise BaseError("invalid_path", "Expected a regular file without hard links")
    except BaseException:
        os.close(descriptor)
        raise
    with os.fdopen(descriptor, "rb") as stream:
        return stream.read()


class Workspace:
    """Explicit existing root; every operation walks relative directories without links."""

    def __init__(self, root: str | Path) -> None:
        if os.name != "posix":
            raise BaseError("unsupported_platform", "API 1 requires POSIX file operations")
        if root == "":
            raise BaseError("invalid_path", "Workspace root must be explicit")
        try:
            self._root = Path(root).resolve(strict=True)
            if not self._root.is_dir():
                raise BaseError("invalid_path", "Workspace root must be a directory")
        except (OSError, ValueError, TypeError, RuntimeError) as exc:
            raise BaseError("invalid_path", "Workspace root must exist") from exc

    @contextmanager
    def _parent(self, relative: str | Path) -> Iterator[tuple[int, str]]:
        try:
            path = Path(relative)
            if path.is_absolute() or not path.parts or any(p in ("..", ".") for p in path.parts):
                raise BaseError("invalid_path", "Expected a relative path within the workspace")
            if "\0" in str(path):
                raise BaseError("invalid_path", "Invalid path")
            if any(part.startswith(".plugin-base-") for part in path.parts):
                raise BaseError("invalid_path", "Reserved persistence filename")
            descriptor = os.open(self._root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                for part in path.parts[:-1]:
                    child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor)
                    os.close(descriptor)
                    descriptor = child
                yield descriptor, path.name
            finally:
                os.close(descriptor)
        except FileNotFoundError as exc:
            raise BaseError("not_found", "File or parent directory does not exist") from exc
        except (OSError, ValueError, TypeError) as exc:
            raise BaseError("io_error", "Workspace operation failed") from exc

    def read_json(self, relative: str | Path) -> Any:
        """Read configuration JSON without changing or claiming ownership of it."""
        with self._parent(relative) as (fd, name):
            return _decode(_read(fd, name))


@dataclass(frozen=True)
class Snapshot:
    """Detached JSON payload and opaque exact-file revision for a later save."""

    data: Any
    revision: str


def _snapshot(raw: bytes) -> Snapshot:
    record = _decode(raw)
    if (type(record) is not dict or set(record) != {"format", "data"}
            or record["format"] != "plugin-base/json-v1"):
        raise BaseError("unknown_format", "Expected a plugin-base/json-v1 state file")
    return Snapshot(record["data"], hashlib.sha256(raw).hexdigest())


class JsonStore:
    """Managed JSON state only; no record schema or business status semantics."""

    def __init__(self, workspace: Workspace) -> None:
        self._workspace = workspace

    def load(self, relative: str | Path) -> Snapshot:
        with self._workspace._parent(relative) as (fd, name):
            return _snapshot(_read(fd, name))

    def save(self, relative: str | Path, data: Any, *, expected_revision: str | None) -> Snapshot:
        """Create with None, or replace exactly the revision read by the caller."""
        if expected_revision is not None and (
            type(expected_revision) is not str or len(expected_revision) != 64
            or any(c not in "0123456789abcdef" for c in expected_revision)
        ):
            raise BaseError("invalid_revision", "Expected an opaque revision returned by load/save")
        raw = _encode({"format": "plugin-base/json-v1", "data": data})
        with self._workspace._parent(relative) as (fd, name):
            # Stable sidecar inode: deleting it would split competing writers' locks.
            import fcntl

            lock_name = ".plugin-base-" + hashlib.sha256(name.encode()).hexdigest() + ".lock"
            lock_fd = os.open(lock_name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                              0o600, dir_fd=fd)
            with os.fdopen(lock_fd, "r+b") as lock:
                info = os.fstat(lock.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise BaseError("invalid_path", "Invalid state lock file")
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError as exc:
                    raise BaseError("locked", "Another writer holds this state lock; retry later") from exc
                try:
                    try:
                        previous = _read(fd, name)
                    except FileNotFoundError:
                        previous = None
                    if previous is not None:
                        _snapshot(previous)  # Never overwrite damaged or foreign documents.
                    actual = hashlib.sha256(previous).hexdigest() if previous is not None else None
                    if actual != expected_revision:
                        raise BaseError("conflict", "State changed; reload before saving")
                    temporary = ".plugin-base-" + uuid.uuid4().hex + ".tmp"
                    try:
                        out = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                                      0o600, dir_fd=fd)
                        with os.fdopen(out, "wb") as stream:
                            stream.write(raw)
                            stream.flush()
                            os.fsync(stream.fileno())
                        os.replace(temporary, name, src_dir_fd=fd, dst_dir_fd=fd)
                    finally:
                        try:
                            os.unlink(temporary, dir_fd=fd)
                        except FileNotFoundError:
                            pass
                    try:
                        os.fsync(fd)
                    except OSError as exc:
                        # Rename already committed: callers must reload, not blindly retry.
                        raise BaseError("durability_error", "State replaced, but directory sync failed; reload") from exc
                finally:
                    fcntl.flock(lock, fcntl.LOCK_UN)
        return _snapshot(raw)


def result_json(data: Any = None, *, error: BaseError | None = None) -> str:
    """Serialize one script response; never include chained exceptions or traceback."""
    if error is not None and not isinstance(error, BaseError):
        raise TypeError("error must be BaseError or None")
    return _encode({"api_version": 1, "ok": error is None,
                    "data": data if error is None else None,
                    "error": None if error is None else {"code": error.code, "message": str(error)}}).decode()
