"""Inspect or exclusively publish a UTF-8 artifact inside an isolated workspace."""

from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
from functools import lru_cache
import hashlib
import os
from pathlib import Path
import re
import stat
from uuid import uuid4


SHA256 = re.compile(r"[0-9a-f]{64}\Z")
DEVICE_NAME = re.compile(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|CLOCK\$|(?:COM|LPT)[1-9¹²³]\Z")
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
DIRECTORY = getattr(stat, "FILE_ATTRIBUTE_DIRECTORY", 0x10)
IS_WINDOWS = os.name == "nt"


def _relative_parts(path: str) -> list[str]:
    parts = path.split("/")
    for part in parts:
        if (not part or part in {".", ".."} or part.endswith((" ", "."))
                or any(ord(char) < 32 or char in '\\:<>\"|?*' for char in part)
                or DEVICE_NAME.fullmatch(part.split(".", 1)[0].rstrip().upper())):
            raise ValueError("Use a relative POSIX path to an ordinary file")
    return parts


@lru_cache
def _windows_kernel():
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.GetFileInformationByHandleEx.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
    ]
    kernel.GetFileInformationByHandleEx.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    return kernel


def _windows_open(path: Path, *, directory: bool) -> int:
    import ctypes
    from ctypes import wintypes

    kernel = _windows_kernel()
    list_directory, read_attributes, generic_read = 1, 0x80, 0x80000000
    share_read, share_write = 1, 2
    existing = 3
    backup_semantics, open_reparse_point = 0x02000000, 0x00200000
    file_attribute_tag_info = 9
    handle = kernel.CreateFileW(
        str(path),
        list_directory | read_attributes if directory else generic_read,
        share_read | share_write if directory else share_read,
        None, existing, backup_semantics | open_reparse_point, None,
    )
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        attributes = (wintypes.DWORD * 2)()
        if not kernel.GetFileInformationByHandleEx(
            handle, file_attribute_tag_info, ctypes.byref(attributes), ctypes.sizeof(attributes)
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        if attributes[0] & REPARSE:
            raise ValueError("Workspace paths cannot contain reparse points")
        if bool(attributes[0] & DIRECTORY) != directory:
            raise ValueError("Expected a directory parent and an ordinary target file")
        return handle
    except BaseException:
        kernel.CloseHandle(handle)
        raise


def _fingerprint(metadata: os.stat_result) -> tuple[int, ...]:
    return (metadata.st_dev, metadata.st_ino, metadata.st_size, metadata.st_mtime_ns, metadata.st_ctime_ns)


class _Parent:
    def __init__(self, path: Path, fd: int | None):
        self.path = path
        self.fd = fd

    def entry(self, name: str) -> str | Path:
        return self.path / name if self.fd is None else name

    def read_hash(self, name: str) -> str | None:
        try:
            if IS_WINDOWS:
                import msvcrt

                handle = _windows_open(self.path / name, directory=False)
                try:
                    fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
                except BaseException:
                    _windows_kernel().CloseHandle(handle)
                    raise
            else:
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=self.fd)
        except FileNotFoundError:
            return None

        with os.fdopen(fd, "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise ValueError("Expected an ordinary target file")
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            after = os.fstat(stream.fileno())
            # Windows holds the file handle without sharing writes or deletion.
            # POSIX readers must also confirm that the name still denotes the same file.
            current = after if IS_WINDOWS else os.stat(name, dir_fd=self.fd, follow_symlinks=False)
            if (not stat.S_ISREG(current.st_mode) or _fingerprint(before) != _fingerprint(after)
                    or _fingerprint(after) != _fingerprint(current)):
                raise OSError("The target changed while its bytes were being checked")
            return digest

    def create_exclusive(self, name: str, data: bytes) -> bool:
        staged = self.entry(f".pilot-artifact-{uuid4().hex}.tmp")
        fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                     0o600, dir_fd=self.fd)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.link(staged, self.entry(name), src_dir_fd=self.fd, dst_dir_fd=self.fd)
            except FileExistsError:
                return False
            return True
        finally:
            os.unlink(staged, dir_fd=self.fd)
            if self.fd is not None:
                os.fsync(self.fd)


@contextmanager
def _target(root: Path, path: str):
    parts = _relative_parts(path)
    root = Path(root)
    if not root.is_absolute() or len(root.parts) < 2 or ".." in root.parts:
        raise ValueError("Configure an absolute, isolated workspace directory")
    if IS_WINDOWS and root.anchor.startswith("\\\\"):
        raise ValueError("Configure an isolated workspace on a local drive")
    parents = [*root.parts[1:], *parts[:-1]]
    current = Path(root.anchor)
    with ExitStack() as stack:
        if IS_WINDOWS:
            kernel = _windows_kernel()
            for part in parents:
                current /= part
                # Keep each directory open without sharing deletion until all I/O ends.
                stack.callback(kernel.CloseHandle, _windows_open(current, directory=True))
            fd = None
        else:
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY
            fd = os.open(current, flags)
            stack.callback(os.close, fd)
            for part in parents:
                fd = os.open(part, flags, dir_fd=fd)
                stack.callback(os.close, fd)
                current /= part
        yield _Parent(current, fd), parts[-1]


def artifact_status(root: Path, path: str) -> dict:
    """Return an observed hash, or an error without a hash when the path is ambiguous."""
    try:
        with _target(root, path) as (parent, name):
            digest = parent.read_hash(name)
        return {"status": "ok", "path": path, "sha256": digest}
    except (OSError, ValueError) as error:
        return {"status": "error", "path": path, "error": str(error)}


def artifact_publish(root: Path, path: str, content: str, expected_sha256: str,
                     previous_sha256: str | None = None) -> dict:
    """Publish an absent file without overwriting a concurrent writer.

    An existing file with the requested bytes is an idempotent success. Replacing
    other bytes requires an atomic compare-and-replace operation, which this pilot
    does not provide. Even an existing file matching the prior hash is preserved.
    """
    try:
        if not SHA256.fullmatch(expected_sha256) or (
            previous_sha256 is not None and not SHA256.fullmatch(previous_sha256)
        ):
            raise ValueError("SHA-256 values must be lowercase hexadecimal")
        data = content.encode("utf-8")
        if hashlib.sha256(data).hexdigest() != expected_sha256:
            raise ValueError("Artifact content does not match its expected SHA-256")
        with _target(root, path) as (parent, name):
            observed = parent.read_hash(name)
            if observed == expected_sha256:
                return {"status": "ok", "path": path, "sha256": observed, "published": False}
            if observed is not None or previous_sha256 is not None:
                return {"status": "conflict", "path": path, "sha256": observed,
                        "error": "Existing or previously observed artifacts cannot be replaced"}
            created = parent.create_exclusive(name, data)
            observed = parent.read_hash(name)
        if observed == expected_sha256:
            return {"status": "ok", "path": path, "sha256": observed, "published": created}
        return {"status": "conflict", "path": path, "sha256": observed,
                "error": "The target changed during publication"}
    except (OSError, ValueError) as error:
        return {"status": "error", "path": path, "error": str(error)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="absolute isolated workspace directory")
    args = parser.parse_args()
    try:
        # Validate the workspace itself without requiring an artifact to exist.
        with _target(args.root, "_pilot_root_probe"):
            pass
    except (OSError, ValueError) as error:
        parser.error(str(error))

    from mcp.server.fastmcp import FastMCP

    server = FastMCP("Pilot artifact delivery")

    @server.tool(name="artifact_status")
    def status_tool(path: str) -> dict:
        """Observe the SHA-256 of an ordinary file, or null for a missing file."""
        return artifact_status(args.root, path)

    @server.tool(name="artifact_publish")
    def publish_tool(path: str, content: str, expected_sha256: str,
                     previous_sha256: str | None = None) -> dict:
        """Publish exact UTF-8 bytes exclusively, or acknowledge identical bytes."""
        return artifact_publish(args.root, path, content, expected_sha256, previous_sha256)

    server.run(transport="stdio")


if __name__ == "__main__":
    main()
