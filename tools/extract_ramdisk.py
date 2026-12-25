#!/usr/bin/env python3
"""Safe parser/extractor for newc CPIO archives (Android ramdisks).

Supported entry types: regular files, directories, symlinks and newc
hardlink groups.  Device nodes, FIFOs and sockets are skipped and reported
(never created).  The parser supports both ``070701`` (newc) and ``070702``
(newc with CRC, verified when present).

Safety model
------------
* Entry names are decoded as UTF-8 and normalized lexically.  Absolute
  names and any ``..`` component are rejected; leading ``./`` and redundant
  ``/`` components are normalized away.
* Entry paths are extracted using directory file descriptors opened with
  ``O_NOFOLLOW``.  No parent component may be a symlink in the destination,
  so an archive (or a pre-existing destination) cannot redirect writes
  outside the extraction root.  Existing leaf symlinks are unlinked, never
  followed.
* Symlink *targets* are allowed to be absolute (stock ramdisks contain
  ``bin -> /system/bin``, ``etc -> /system/etc``, etc.), because in the
  extracted root those paths are interpreted relative to that root.  They
  are validated lexically: resolving target relative to the link's directory
  (or from the virtual root for absolute targets) must not escape above the
  virtual root.  Extraction itself never follows symlink targets.
* Duplicate paths are resolved deterministically last-wins and reported.
* Hardlink groups (same inode with nlink > 1) share the group's non-empty
  data; each path is extracted as an independent regular file with that
  content.
* Setuid/setgid bits are stripped.  File/directory modes and mtimes are
  preserved where reasonable; symlink mtimes are set best-effort.
* Limits guard against unreasonable archive metadata: configurable max
  per-file size, total data size, entry count, path length and component
  length.

CLI:

    extract_ramdisk.py extract <cpio> <dest> [--max-file-size ...] [--no-mtime]

Python API is used by ``prepare_recovery.py``.
"""

from __future__ import annotations

import argparse
import errno
import os
import stat
import struct
import sys
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterator, List, Optional, Tuple

CPIO_MAGICS = (b"070701", b"070702")
DEFAULT_MAX_FILE_SIZE = 1024 * 1024 * 1024  # 1 GiB
DEFAULT_MAX_TOTAL_SIZE = 4 * 1024 * 1024 * 1024  # 4 GiB
DEFAULT_MAX_ENTRIES = 1_000_000
MAX_PATH_BYTES = 4096
MAX_NAME_FIELD = 65536
MAX_COMPONENT_BYTES = 255


class CpioError(Exception):
    """Base class for CPIO parse/extraction errors."""


class MalformedCpioError(CpioError):
    """The CPIO archive is structurally invalid."""


class UnsafePathError(CpioError):
    """An archive path or filesystem traversal would be unsafe."""


@dataclass
class CpioEntry:
    path: str
    kind: str  # 'file', 'dir', 'symlink', 'hardlink'
    mode: int
    mtime: int
    data: bytes = b""
    link_target: str = ""
    is_hardlink: bool = False
    ino: int = 0
    uid: int = 0
    gid: int = 0


@dataclass
class ParseReport:
    raw_entries: int = 0
    entries: int = 0
    duplicates: List[str] = field(default_factory=list)
    duplicate_overrides: int = 0
    hardlink_groups: int = 0
    skipped_specials: List[Tuple[str, str]] = field(default_factory=list)
    root_entries_ignored: int = 0
    trailing_zero_bytes: int = 0


@dataclass
class CpioArchive:
    entries: List[CpioEntry]
    report: ParseReport


@dataclass
class ExtractReport:
    files: int = 0
    hardlinks: int = 0
    symlinks: int = 0
    dirs: int = 0
    implicit_dirs: int = 0
    skipped_specials: int = 0
    duplicates: int = 0


@dataclass
class _RawEntry:
    path: Optional[str]
    kind: str  # 'file', 'dir', 'symlink', 'special'
    special: str
    mode: int
    mtime: int
    nlink: int
    ino: int
    devmajor: int
    devminor: int
    uid: int
    gid: int
    data: bytes
    link_target: str


# ---------------------------------------------------------------------------
# Path / symlink validation


def normalize_cpio_path(raw_name: str) -> Optional[str]:
    """Normalize an archive path; return None for the archive root ``.``.

    Rejects absolute names, ``..`` components, empty/invalid UTF-8 names
    (decoding is done by the caller) and unreasonable lengths.
    """
    if raw_name.startswith("/"):
        raise UnsafePathError("absolute archive path rejected: %r" % (raw_name,))
    if "\x00" in raw_name:
        raise UnsafePathError("NUL byte in archive path rejected: %r" % (raw_name,))
    parts: List[str] = []
    for comp in raw_name.split("/"):
        if comp == "" or comp == ".":
            continue
        if comp == "..":
            raise UnsafePathError(
                "path traversal component '..' rejected: %r" % (raw_name,)
            )
        parts.append(comp)
    if not parts:
        return None
    encoded = raw_name.encode("utf-8")
    path = "/".join(parts)
    if len(path.encode("utf-8")) > MAX_PATH_BYTES:
        raise UnsafePathError(
            "archive path exceeds %d bytes: %r" % (MAX_PATH_BYTES, path[:200])
        )
    for part in parts:
        if len(part.encode("utf-8")) > MAX_COMPONENT_BYTES:
            raise UnsafePathError(
                "archive path component exceeds %d bytes: %r"
                % (MAX_COMPONENT_BYTES, part[:80])
            )
    del encoded
    return path


def validate_symlink_target(link_path: Optional[str], target: str) -> str:
    """Validate a symlink target lexically within the extracted root.

    Absolute targets (starting with ``/``) are anchored at the virtual
    extraction root, matching Android ramdisk semantics (``bin -> /system/bin``
    refers to the ramdisk's own ``/system/bin``).  ``..`` components may not
    escape above that virtual root.  Returns the original target on success.
    """
    if target == "":
        raise UnsafePathError("empty symlink target for %r" % (link_path or ".",))
    if "\x00" in target:
        raise UnsafePathError("NUL byte in symlink target for %r" % (link_path or ".",))
    try:
        target.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise UnsafePathError("invalid symlink target encoding: %s" % exc)
    if len(target.encode("utf-8")) > MAX_PATH_BYTES:
        raise UnsafePathError(
            "symlink target too long for %r: %d bytes" % (link_path or ".", len(target))
        )
    if target.startswith("/"):
        stack: List[str] = []
    else:
        if link_path:
            stack = [p for p in link_path.split("/")[:-1] if p]
        else:
            stack = []
    for comp in target.split("/"):
        if comp == "" or comp == ".":
            continue
        if comp == "..":
            if not stack:
                raise UnsafePathError(
                    "symlink target escapes extraction root: %r -> %r"
                    % (link_path or ".", target)
                )
            stack.pop()
            continue
        stack.append(comp)
    return target


# ---------------------------------------------------------------------------
# CPIO parsing


def _align4(value: int) -> int:
    return (value + 3) & ~3


def _special_kind(mode: int) -> str:
    ftype = mode & 0o170000
    if ftype in (stat.S_IFCHR, stat.S_IFBLK):
        return "device"
    if ftype == stat.S_IFIFO:
        return "fifo"
    if ftype == stat.S_IFSOCK:
        return "socket"
    return "special(%o)" % ftype


def parse_cpio(
    data: bytes,
    *,
    max_file_size: int = DEFAULT_MAX_FILE_SIZE,
    max_total_size: int = DEFAULT_MAX_TOTAL_SIZE,
    max_entries: int = DEFAULT_MAX_ENTRIES,
    special_policy: str = "skip",
) -> CpioArchive:
    """Parse newc CPIO data and resolve duplicates/hardlinks.

    ``special_policy`` may be ``"skip"`` (default, report skipped device
    nodes/FIFOs/sockets) or ``"error"``.
    """
    if special_policy not in ("skip", "error"):
        raise ValueError("special_policy must be 'skip' or 'error'")
    n = len(data)
    pos = 0
    raw_entries: List[_RawEntry] = []
    raw_count = 0
    total_data = 0
    trailer = False
    report = ParseReport()
    while True:
        if pos + 110 > n:
            raise MalformedCpioError(
                "truncated CPIO header at offset %d (need 110 bytes, have %d)"
                % (pos, n - pos)
            )
        magic = data[pos:pos + 6]
        if magic not in CPIO_MAGICS:
            raise MalformedCpioError(
                "bad CPIO magic %r at offset %d (expected 070701 or 070702)"
                % (magic, pos)
            )
        fields_hex = data[pos + 6:pos + 110]
        try:
            fields = [
                int(fields_hex[i * 8:(i + 1) * 8], 16) for i in range(13)
            ]
        except ValueError:
            raise MalformedCpioError("invalid hex field in CPIO header at offset %d" % pos)
        (
            ino,
            mode,
            uid,
            gid,
            nlink,
            mtime,
            filesize,
            devmajor,
            devminor,
            rdevmajor,
            rdevminor,
            namesize,
            check,
        ) = fields
        del rdevmajor, rdevminor
        header_offset = pos
        name_start = pos + 110
        if namesize < 1 or namesize > MAX_NAME_FIELD:
            raise MalformedCpioError(
                "invalid CPIO name size %d at offset %d" % (namesize, header_offset)
            )
        if name_start + namesize > n:
            raise MalformedCpioError(
                "truncated CPIO name at offset %d (name size %d)" % (header_offset, namesize)
            )
        name_field = data[name_start:name_start + namesize]
        if name_field[-1:] != b"\x00":
            raise MalformedCpioError(
                "CPIO name not NUL-terminated at offset %d" % header_offset
            )
        if b"\x00" in name_field[:-1]:
            raise MalformedCpioError(
                "embedded NUL in CPIO name at offset %d" % header_offset
            )
        try:
            raw_name = name_field[:-1].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise MalformedCpioError(
                "CPIO name is not valid UTF-8 at offset %d: %s" % (header_offset, exc)
            )
        pos = _align4(name_start + namesize)
        if pos > n:
            raise MalformedCpioError("truncated CPIO name padding at offset %d" % header_offset)
        if raw_name == "TRAILER!!!":
            if filesize != 0:
                raise MalformedCpioError(
                    "TRAILER!!! entry at offset %d has non-zero size %d"
                    % (header_offset, filesize)
                )
            trailer = True
            break
        if raw_count >= max_entries:
            raise MalformedCpioError("CPIO entry count exceeds limit %d" % max_entries)
        raw_count += 1
        if filesize > max_file_size:
            raise MalformedCpioError(
                "CPIO entry %r size %d exceeds max_file_size %d"
                % (raw_name, filesize, max_file_size)
            )
        total_data += filesize
        if total_data > max_total_size:
            raise MalformedCpioError(
                "CPIO total data size exceeds max_total_size %d" % max_total_size
            )
        if pos + filesize > n:
            raise MalformedCpioError(
                "truncated CPIO data for %r at offset %d: need %d bytes, have %d"
                % (raw_name, pos, filesize, n - pos)
            )
        body = data[pos:pos + filesize]
        pos = _align4(pos + filesize)
        if pos > n:
            raise MalformedCpioError("truncated CPIO data padding for %r" % raw_name)
        if magic == b"070702":
            actual = sum(body) & 0xFFFFFFFF
            if actual != check:
                raise MalformedCpioError(
                    "CPIO CRC mismatch for %r: header %08x, computed %08x"
                    % (raw_name, check, actual)
                )
        path = normalize_cpio_path(raw_name)
        ftype = mode & 0o170000
        if path is None:
            if ftype != stat.S_IFDIR:
                raise MalformedCpioError(
                    "archive root entry %r is not a directory (mode %o)"
                    % (raw_name, mode)
                )
            report.root_entries_ignored += 1
            continue
        if ftype == stat.S_IFREG:
            entry = _RawEntry(
                path=path,
                kind="file",
                special="",
                mode=mode,
                mtime=mtime,
                nlink=nlink,
                ino=ino,
                devmajor=devmajor,
                devminor=devminor,
                uid=uid,
                gid=gid,
                data=body,
                link_target="",
            )
        elif ftype == stat.S_IFDIR:
            if filesize != 0:
                raise MalformedCpioError(
                    "directory entry %r has non-zero size %d" % (path, filesize)
                )
            entry = _RawEntry(
                path=path,
                kind="dir",
                special="",
                mode=mode,
                mtime=mtime,
                nlink=nlink,
                ino=ino,
                devmajor=devmajor,
                devminor=devminor,
                uid=uid,
                gid=gid,
                data=b"",
                link_target="",
            )
        elif ftype == stat.S_IFLNK:
            try:
                target = body.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise MalformedCpioError(
                    "symlink target for %r is not valid UTF-8: %s" % (path, exc)
                )
            validate_symlink_target(path, target)
            entry = _RawEntry(
                path=path,
                kind="symlink",
                special="",
                mode=mode,
                mtime=mtime,
                nlink=nlink,
                ino=ino,
                devmajor=devmajor,
                devminor=devminor,
                uid=uid,
                gid=gid,
                data=b"",
                link_target=target,
            )
        else:
            skind = _special_kind(mode)
            if special_policy == "error":
                raise MalformedCpioError(
                    "unsupported CPIO entry type %s at %r" % (skind, path)
                )
            entry = _RawEntry(
                path=path,
                kind="special",
                special=skind,
                mode=mode,
                mtime=mtime,
                nlink=nlink,
                ino=ino,
                devmajor=devmajor,
                devminor=devminor,
                uid=uid,
                gid=gid,
                data=b"",
                link_target="",
            )
        raw_entries.append(entry)
    if not trailer:
        raise MalformedCpioError("CPIO archive missing TRAILER!!! entry")
    trailing = data[pos:]
    if trailing and any(trailing):
        raise MalformedCpioError(
            "non-zero trailing bytes after CPIO TRAILER!!! at offset %d" % pos
        )
    report.trailing_zero_bytes = len(trailing)
    # Counts every non-trailer CPIO header, including ignored "." root
    # directory entries and entries later skipped as special files.
    report.raw_entries = raw_count

    # Resolve newc hardlink groups: same (ino, dev) with nlink > 1; the
    # data typically appears in the last entry of the group, but accept data
    # in any member as long as non-empty members agree.
    groups: Dict[Tuple[int, int, int], List[_RawEntry]] = {}
    for entry in raw_entries:
        if entry.kind == "file" and entry.nlink > 1:
            groups.setdefault((entry.ino, entry.devmajor, entry.devminor), []).append(entry)
    for key, members in groups.items():
        if len(members) < 2:
            continue
        nonempty = [m for m in members if len(m.data) > 0]
        if nonempty:
            content = nonempty[0].data
            for other in nonempty[1:]:
                if other.data != content:
                    raise MalformedCpioError(
                        "hardlink group ino=%d has conflicting file contents" % key[0]
                    )
        else:
            content = b""
        for m in members:
            m.kind = "hardlink"
            m.data = content
        report.hardlink_groups += 1

    # Deduplicate by normalized path: last occurrence wins.
    counts = Counter(e.path for e in raw_entries if e.path is not None)
    duplicates = sorted(p for p, count in counts.items() if count > 1)
    report.duplicates = duplicates
    report.duplicate_overrides = sum(count - 1 for count in counts.values() if count > 1)
    last_index: Dict[str, int] = {}
    for idx, entry in enumerate(raw_entries):
        if entry.path is not None:
            last_index[entry.path] = idx

    final_entries: List[CpioEntry] = []
    for idx in sorted(last_index.values()):
        raw = raw_entries[idx]
        assert raw.path is not None
        if raw.kind == "special":
            report.skipped_specials.append((raw.path, raw.special))
            continue
        final_entries.append(
            CpioEntry(
                path=raw.path,
                kind=raw.kind,
                mode=raw.mode,
                mtime=raw.mtime,
                data=raw.data,
                link_target=raw.link_target,
                is_hardlink=(raw.kind == "hardlink"),
                ino=raw.ino,
                uid=raw.uid,
                gid=raw.gid,
            )
        )

    # Reject malformed trees where a path is nested beneath a non-directory
    # final entry (e.g. symlink `foo` plus `foo/bar`, or file `foo` plus
    # `foo/bar`).  Such nesting is also what write-through-symlink attacks
    # rely on; rejecting up-front keeps extraction deterministic.
    kind_by_path = {e.path: e.kind for e in final_entries}
    for entry in final_entries:
        parts = entry.path.split("/")
        for i in range(1, len(parts)):
            ancestor = "/".join(parts[:i])
            other = kind_by_path.get(ancestor)
            if other is not None and other != "dir":
                raise MalformedCpioError(
                    "entry %r is nested beneath non-directory %r (%s)"
                    % (entry.path, ancestor, other)
                )

    report.entries = len(final_entries)
    return CpioArchive(entries=final_entries, report=report)


def parse_cpio_file(path: str, **kwargs) -> CpioArchive:
    with open(path, "rb") as f:
        data = f.read()
    return parse_cpio(data, **kwargs)


# ---------------------------------------------------------------------------
# Safe filesystem helpers (also used by prepare_recovery.py)


def safe_regular_mode(mode: int) -> int:
    """Permissions for regular files/symlinks: strip setuid/setgid/sticky."""
    return mode & 0o777


def safe_dir_mode(mode: int) -> int:
    """Permissions for directories: preserve sticky, strip setuid/setgid."""
    return mode & 0o1777


def open_dir_chain(
    root_fd: int,
    parts: List[str],
    *,
    create: bool = False,
    create_mode: int = 0o700,
) -> int:
    """Open a directory relative to ``root_fd`` without following symlinks.

    Returns a new file descriptor (caller closes) for ``parts`` below root.
    If ``create`` is true, missing components are created with
    ``create_mode``.  Any symlink or non-directory component raises
    :class:`UnsafePathError`; existing destination symlinks are never
    followed.
    """
    cur = os.dup(root_fd)
    traversed: List[str] = []
    try:
        for comp in parts:
            if comp in ("", ".", "..") or "/" in comp or "\x00" in comp:
                raise UnsafePathError("invalid path component %r" % (comp,))
            traversed.append(comp)
            try:
                try:
                    nxt = os.open(
                        comp,
                        os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                        dir_fd=cur,
                    )
                except FileNotFoundError:
                    if not create:
                        raise
                    try:
                        os.mkdir(comp, create_mode, dir_fd=cur)
                    except FileExistsError:
                        pass
                    nxt = os.open(
                        comp,
                        os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                        dir_fd=cur,
                    )
            except OSError as exc:
                if exc.errno in (errno.ELOOP, errno.ENOTDIR):
                    raise UnsafePathError(
                        "refusing to traverse symlink/non-directory at %r: %s"
                        % ("/".join(traversed), exc.strerror)
                    ) from exc
                raise
            os.close(cur)
            cur = nxt
        result = cur
        cur = -1
        return result
    finally:
        if cur >= 0:
            os.close(cur)


def safe_lstat(parent_fd: int, name: str) -> Optional[os.stat_result]:
    """lstat ``name`` inside ``parent_fd``; return None if absent."""
    try:
        return os.lstat(name, dir_fd=parent_fd)
    except FileNotFoundError:
        return None


def read_fd_all(fd: int, chunk_size: int = 1024 * 1024) -> bytes:
    chunks = []
    while True:
        chunk = os.read(fd, chunk_size)
        if not chunk:
            break
        chunks.append(chunk)
    return b"".join(chunks)


def write_all_fd(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise OSError("short write to file descriptor")
        view = view[written:]


def set_symlink_mtime(parent_fd: int, name: str, mtime: int) -> None:
    try:
        os.utime(
            name,
            (mtime, mtime),
            dir_fd=parent_fd,
            follow_symlinks=False,
        )
    except (NotImplementedError, OSError):
        # lutimes may be unsupported on some filesystems; timestamp
        # preservation for symlinks is best-effort.
        pass


def _open_or_create_dest(dest: str) -> int:
    if os.path.lexists(dest):
        st = os.lstat(dest)
        if not stat.S_ISDIR(st.st_mode):
            raise UnsafePathError(
                "extraction destination must be a real directory (not a symlink/file): %s"
                % dest
            )
    else:
        os.makedirs(dest, mode=0o700)
    return os.open(dest, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)


def iter_tree(
    root_dir: str,
    skip_dir: Optional[Callable[[str], bool]] = None,
) -> Iterator[Tuple[str, str, str, os.stat_result]]:
    """Yield ``(rel_path, kind, full_path, lstat)`` for a local tree.

    Never follows symlinks.  Directories are yielded before their contents
    in sorted order.  ``kind`` is ``dir``, ``file``, ``symlink`` or
    ``special``.  If ``skip_dir(rel)`` is true the directory is yielded but
    its subtree is not descended.
    """
    def walk(cur: str, prefix: str):
        with os.scandir(cur) as it:
            dirents = sorted(it, key=lambda e: e.name)
        for entry in dirents:
            rel = entry.name if not prefix else prefix + "/" + entry.name
            st = entry.stat(follow_symlinks=False)
            mode = st.st_mode
            if stat.S_ISDIR(mode):
                yield rel, "dir", entry.path, st
                if skip_dir is not None and skip_dir(rel):
                    continue
                yield from walk(entry.path, rel)
            elif stat.S_ISREG(mode):
                yield rel, "file", entry.path, st
            elif stat.S_ISLNK(mode):
                yield rel, "symlink", entry.path, st
            else:
                yield rel, "special", entry.path, st

    yield from walk(root_dir, "")


# ---------------------------------------------------------------------------
# Extraction


def extract_archive(
    archive: CpioArchive,
    dest: str,
    *,
    preserve_modes: bool = True,
    preserve_mtime: bool = True,
) -> ExtractReport:
    """Safely extract ``archive`` into directory ``dest``.

    Existing destination paths that are directories are merged; existing
    leaf files/symlinks are replaced (never followed).  Any pre-existing
    symlink in a parent component causes :class:`UnsafePathError`.
    """
    report = ExtractReport()
    report.skipped_specials = len(archive.report.skipped_specials)
    report.duplicates = archive.report.duplicate_overrides
    root_fd = _open_or_create_dest(dest)
    try:
        entries = archive.entries
        explicit_dir_meta: Dict[str, CpioEntry] = {}
        needed_dirs = set()
        for entry in entries:
            if entry.kind == "dir":
                explicit_dir_meta[entry.path] = entry
                needed_dirs.add(entry.path)
            parts = entry.path.split("/")
            for i in range(1, len(parts)):
                needed_dirs.add("/".join(parts[:i]))
        implicit_dirs = needed_dirs - set(explicit_dir_meta)

        # 1. Create all directories (explicit and implicit) with restrictive
        #    temporary permissions so children can be written before final
        #    modes (which may be read-only) are applied.
        for path in sorted(needed_dirs, key=lambda p: (p.count("/"), p)):
            parts = path.split("/")
            pfd = open_dir_chain(root_fd, parts[:-1], create=True, create_mode=0o700)
            try:
                leaf = parts[-1]
                st = safe_lstat(pfd, leaf)
                if st is None:
                    os.mkdir(leaf, 0o700, dir_fd=pfd)
                elif not stat.S_ISDIR(st.st_mode):
                    raise UnsafePathError(
                        "extraction path %r conflicts with existing non-directory" % path
                    )
            finally:
                os.close(pfd)

        # 2. Create leaf entries in archive order.
        for entry in entries:
            if entry.kind == "dir":
                continue
            parts = entry.path.split("/")
            leaf = parts[-1]
            pfd = open_dir_chain(root_fd, parts[:-1], create=True, create_mode=0o700)
            try:
                st = safe_lstat(pfd, leaf)
                if st is not None:
                    if stat.S_ISDIR(st.st_mode):
                        raise UnsafePathError(
                            "extraction path %r conflicts with an existing directory"
                            % entry.path
                        )
                    # Unlink file/symlink leaf itself; never follow symlink.
                    os.unlink(leaf, dir_fd=pfd)
                if entry.kind == "symlink":
                    os.symlink(entry.link_target, leaf, dir_fd=pfd)
                    if preserve_mtime:
                        set_symlink_mtime(pfd, leaf, entry.mtime)
                    report.symlinks += 1
                else:
                    fd = os.open(
                        leaf,
                        os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                        0o600,
                        dir_fd=pfd,
                    )
                    try:
                        write_all_fd(fd, entry.data)
                        if preserve_modes:
                            os.fchmod(fd, safe_regular_mode(entry.mode))
                        if preserve_mtime:
                            os.utime(fd, (entry.mtime, entry.mtime))
                    finally:
                        os.close(fd)
                    if entry.kind == "hardlink":
                        report.hardlinks += 1
                    else:
                        report.files += 1
            finally:
                os.close(pfd)

        # 3. Apply directory metadata deepest-first so parent mtimes stay set.
        report.dirs = len(explicit_dir_meta)
        report.implicit_dirs = len(implicit_dirs)
        all_dirs = sorted(needed_dirs, key=lambda p: (p.count("/"), p), reverse=True)
        for path in all_dirs:
            entry = explicit_dir_meta.get(path)
            parts = path.split("/")
            pfd = open_dir_chain(root_fd, parts[:-1], create=False)
            try:
                fd = os.open(
                    parts[-1],
                    os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                    dir_fd=pfd,
                )
                try:
                    if preserve_modes:
                        mode = (
                            safe_dir_mode(entry.mode) if entry is not None else 0o755
                        )
                        os.fchmod(fd, mode)
                    if preserve_mtime and entry is not None:
                        os.utime(fd, (entry.mtime, entry.mtime))
                finally:
                    os.close(fd)
            finally:
                os.close(pfd)
    finally:
        os.close(root_fd)
    return report


def extract_cpio_file(cpio_path: str, dest: str, **kwargs) -> Tuple[CpioArchive, ExtractReport]:
    archive = parse_cpio_file(cpio_path, **{k: v for k, v in kwargs.items() if k in (
        "max_file_size", "max_total_size", "max_entries", "special_policy"
    )})
    extract_kwargs = {k: v for k, v in kwargs.items() if k in (
        "preserve_modes", "preserve_mtime"
    )}
    er = extract_archive(archive, dest, **extract_kwargs)
    return archive, er


def _parse_size_arg(text: str) -> int:
    s = text.strip()
    suffix = s[-1].lower() if s else ""
    mult = 1
    if suffix in ("k", "m", "g"):
        mult = {"k": 1024, "m": 1024 ** 2, "g": 1024 ** 3}[suffix]
        s = s[:-1]
    value = int(s, 0)
    if value < 0:
        raise argparse.ArgumentTypeError("size must not be negative")
    return value * mult


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="extract_ramdisk.py",
        description="Safely parse and extract newc CPIO Android ramdisk archives.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p_ext = sub.add_parser("extract", help="extract CPIO archive into destination dir")
    p_ext.add_argument("cpio", help="input newc CPIO file")
    p_ext.add_argument("dest", help="destination directory (created if missing)")
    p_ext.add_argument("--max-file-size", type=_parse_size_arg, default=DEFAULT_MAX_FILE_SIZE)
    p_ext.add_argument("--max-total-size", type=_parse_size_arg, default=DEFAULT_MAX_TOTAL_SIZE)
    p_ext.add_argument("--max-entries", type=int, default=DEFAULT_MAX_ENTRIES)
    p_ext.add_argument("--no-mtime", action="store_true", help="do not restore mtimes")
    p_ext.add_argument("--no-modes", action="store_true", help="do not restore modes")
    p_ext.add_argument(
        "--special",
        choices=("skip", "error"),
        default="skip",
        help="how to treat device/FIFO/socket entries (default: skip)",
    )
    p_ext.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    try:
        archive, report = extract_cpio_file(
            args.cpio,
            args.dest,
            max_file_size=args.max_file_size,
            max_total_size=args.max_total_size,
            max_entries=args.max_entries,
            special_policy=args.special,
            preserve_modes=not args.no_modes,
            preserve_mtime=not args.no_mtime,
        )
        if not args.quiet:
            pr = archive.report
            print(
                "parsed %d raw entries -> %d unique (%d duplicate path(s), %d override(s), "
                "%d hardlink group(s), %d special skipped, %d trailing zero bytes)"
                % (
                    pr.raw_entries,
                    pr.entries,
                    len(pr.duplicates),
                    pr.duplicate_overrides,
                    pr.hardlink_groups,
                    len(pr.skipped_specials),
                    pr.trailing_zero_bytes,
                )
            )
            print(
                "extracted to %s: %d file(s), %d hardlink(s), %d symlink(s), %d dir(s), "
                "%d implicit dir(s)"
                % (
                    args.dest,
                    report.files,
                    report.hardlinks,
                    report.symlinks,
                    report.dirs,
                    report.implicit_dirs,
                )
            )
        return 0
    except (CpioError, OSError, ValueError) as exc:
        print("extract_ramdisk: error: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
