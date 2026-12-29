#!/usr/bin/env python3
"""Merge the stock RMX3834 vendor ramdisk into TARGET_RECOVERY_ROOT_OUT.

Design / merge order
====================

1. Decode the stock ramdisk (default: ``prebuilt/vendor_ramdisk00.lz4``) with
   :mod:`lz4_legacy` into a temporary staging directory.  A raw newc CPIO
   passed via ``--cpio`` is also accepted.  The staged CPIO is parsed and
   safely extracted into ``<staging>/stock`` with :mod:`extract_ramdisk`.
   The staging directory is always removed, on success and on error.
2. Merge stock entries into the target root **without clobbering** anything
   that already exists (AOSP/TWRP/OrangeFox generated files and the device
   overlay pre-copied by TWRP on 12.1).  Existing directories are reused
   untouched; missing ones are created with the stock safe mode/mtime.
   Target parent components are opened with O_NOFOLLOW; a symlink in a target
   parent path is never traversed and fails the run.
3. Stock properties are merged into the generated ``prop.default``:
   ordinary stock ``key=value`` lines whose key is not already present are
   appended, so generated values win.  Exception: the explicit
   ``KEYMINT_PATCHLEVEL_OVERRIDES`` mapping always sets the recovery KeyMint
   patchlevels to the installed Android 17 ROM values that own ``/data``:
   ``ro.build.version.security_patch=2026-11-01`` and
   ``ro.vendor.build.security_patch=2026-07-01``.  These two keys end up
   with the override values regardless of generated or stock values
   (including stale, mismatched, or empty values and the older stock ramdisk
   values ``2026-05-01``): existing lines are replaced in place and missing
   keys are appended.  KeyMint stores the OS/vendor patchlevels in key blobs
   and rejects a blob whose stored patchlevel is newer than the configured
   value (``KM_ERROR_INVALID_KEY_BLOB`` / -33), so recovery must match the
   installed ROM's real keyblob patchlevels instead of stale/empty generated
   defaults or older stock values.  Both override and append are idempotent
   (a second run changes/appends nothing).  If the generated
   ``prop.default`` is absent, the stock file is copied, the same overrides
   are applied, and this is noted.  ``default.prop`` is preserved if
   present; if absent a ``default.prop -> prop.default`` symlink is created.
4. Apply the curated device overlay (default: ``recovery/root``) on top.
   Overlay files/symlinks intentionally replace same-path stock/AOSP files,
   including the device-owned ``system/etc/recovery.fstab`` and
   ``system/etc/twrp.flags``.  Overlay writes are atomic per file and skip
   rewriting when content/type/mode/mtime already match, so repeated runs
   leave the tree identical (including mtimes).

Protection policy (never violated)
----------------------------------

Stock merge NEVER overwrites / introduces these paths (skipped/reported):
  * ``system/bin/recovery`` (OrangeFox/TWRP generated binary)
  * ``res`` and everything under ``res/`` (recovery resources)
  * ``prop.default`` and ``default.prop`` (handled specially, see above)
  * ``system/etc/recovery.fstab`` and ``system/etc/recovery.wipe``
    (AOSP copies the designated fstab/flags before prepare)
  * top-level ``init.rc`` and top-level ``init*.rc`` that is not
    ``init.recovery.*.rc`` (AOSP intentionally removes these; stock only
    ships ``init.recovery.common.rc`` plus the ``init`` symlink, and stock
    ``init`` is only copied when the target lacks one)
  * staging/generated root artifacts: ``ramdisk-files.txt``,
    ``ramdisk-files.sha256sum``, ``ramdisk-files.*``, root
    ``*.sha256sum``, ``vendor-bootconfig.img``, ``bootconfig``

In addition, ordinary stock no-clobber means any path already present in
the target is skipped (AOSP-generated ``init.recovery.*.rc``, overlay files
already copied by TWRP, etc.).

The device overlay MAY intentionally replace normal stock/AOSP files,
including:
  * ``system/etc/recovery.fstab`` and ``system/etc/twrp.flags`` (curated
    device fstab/flags intentionally replace AOSP's generated fstab)
  * root ``init.recovery.*.rc`` (e.g. ``init.recovery.ums9230_hulk.rc`` and
    a curated ``init.recovery.common.rc``)

The device overlay is still blocked from replacing:
  * ``system/bin/recovery`` st. the generated recovery binary always wins
  * ``res`` / ``res/`` (OrangeFox resources)
  * ``prop.default`` / ``default.prop`` (generated/merged properties)
  * top-level ``init`` symlink (AOSP-created ``init -> /system/bin/init``)
  * top-level ``init.rc`` / non-recovery ``init*.rc``
  * staging/generated root artifacts listed above

CLI
---

    prepare_recovery.py --root TARGET_RECOVERY_ROOT_OUT
                        [--cpio path] [--overlay path] [--device-dir path]
                        [--staging-base dir] [--cap BYTES]
                        [--lz4-method auto|ctypes|python] [--quiet]

Defaults: ``--cpio <device>/prebuilt/vendor_ramdisk00.lz4``,
``--overlay <device>/recovery/root``.  ``--root`` falls back to the
``TARGET_RECOVERY_ROOT_OUT`` environment variable.  The shell wrapper
``prepare_recovery.sh`` forwards its first argument (AOSP invokes
``$(BOARD_RECOVERY_IMAGE_PREPARE)`` with no make arguments) as ``--root``.
"""

from __future__ import annotations

import argparse
import os
import shutil
import stat
import sys
import tempfile
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

import extract_ramdisk as cpio  # noqa: E402
import lz4_legacy  # noqa: E402


class PrepareError(Exception):
    """Raised when the ramdisk merge cannot be completed safely."""


@dataclass
class PrepareReport:
    root: str = ""
    stock_cpio: str = ""
    stock_format: str = ""
    stock_entries: int = 0
    stock_created: int = 0
    stock_files_created: int = 0
    stock_symlinks_created: int = 0
    stock_dirs_created: int = 0
    stock_skipped_existing: int = 0
    stock_skipped_protected: int = 0
    stock_skipped_special: int = 0
    props_target_existed: bool = False
    props_appended: int = 0
    props_overridden: int = 0
    props_created_from_stock: bool = False
    default_prop_created_symlink: bool = False
    overlay_path: str = ""
    overlay_present: bool = False
    overlay_applied: int = 0
    overlay_unchanged: int = 0
    overlay_dirs_created: int = 0
    overlay_skipped_protected: int = 0
    overlay_skipped_special: int = 0
    staging_dir: str = ""
    notes: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Protection policy


def _is_root_staging_artifact(rel: str) -> bool:
    if "/" in rel:
        return False
    if rel in (
        "ramdisk-files.txt",
        "ramdisk-files.sha256sum",
        "ramdisk-files.json",
        "vendor-bootconfig.img",
        "bootconfig",
    ):
        return True
    if rel.startswith("ramdisk-files."):
        return True
    if rel.endswith(".sha256sum"):
        return True
    return False


def _is_top_level_nonrecovery_init(rel: str) -> bool:
    if "/" in rel:
        return False
    if not rel.startswith("init") or not rel.endswith(".rc"):
        return False
    return not rel.startswith("init.recovery.")


def stock_is_protected(rel: str, kind: str) -> bool:
    """Paths stock merge must never copy/clobber (special props excluded)."""
    if rel == "res" or rel.startswith("res/"):
        return True
    if rel == "system/bin/recovery":
        return True
    if rel in ("prop.default", "default.prop"):
        return True
    if rel in ("system/etc/recovery.fstab", "system/etc/recovery.wipe"):
        return True
    if _is_root_staging_artifact(rel):
        return True
    if _is_top_level_nonrecovery_init(rel):
        return True
    # Stock top-level `init` is only acceptable as the standard symlink and
    # only copied when missing (ordinary no-clobber protects AOSP's link).
    if rel == "init" and kind != "symlink":
        return True
    return False


def overlay_is_protected(rel: str, kind: str) -> bool:
    """Paths the curated overlay must not replace (generated-owned paths)."""
    if rel == "res" or rel.startswith("res/"):
        return True
    if rel == "system/bin/recovery":
        return True
    if rel in ("prop.default", "default.prop"):
        return True
    if _is_root_staging_artifact(rel):
        return True
    if _is_top_level_nonrecovery_init(rel):
        return True
    # AOSP-generated init symlink; overlay owns init.recovery.*.rc instead.
    if rel == "init":
        return True
    # system/etc/recovery.fstab and system/etc/twrp.flags are intentionally
    # allowed through: they are the curated device overlay files.
    return False


# ---------------------------------------------------------------------------
# Cleanup / fs helpers


def cleanup_tree(path: str) -> None:
    """Recursively remove ``path`` without following symlinks, fixing modes."""
    if not path or not os.path.lexists(path):
        return

    def make_dirs_writable(p: str) -> None:
        try:
            st = os.lstat(p)
        except OSError:
            return
        if not stat.S_ISDIR(st.st_mode):
            return
        try:
            os.chmod(p, 0o700)
        except OSError:
            pass
        try:
            names = os.listdir(p)
        except OSError:
            return
        for name in names:
            make_dirs_writable(os.path.join(p, name))

    make_dirs_writable(path)

    def _onerror(func, failed_path, exc_info):
        try:
            parent = os.path.dirname(failed_path)
            if parent:
                os.chmod(parent, 0o700)
            os.chmod(failed_path, 0o700)
        except OSError:
            pass
        try:
            func(failed_path)
        except OSError:
            pass

    try:
        shutil.rmtree(path, onerror=_onerror)
    except TypeError:
        # Python >=3.12 also accepts onerror (still valid); fallback safety.
        shutil.rmtree(path, ignore_errors=False)


def _create_staging(base: Optional[str]) -> str:
    if base is None:
        base = os.environ.get("TMPDIR") or tempfile.gettempdir()
    base = os.path.abspath(base)
    try:
        os.makedirs(base, exist_ok=True)
    except OSError as exc:
        raise PrepareError("cannot create staging base %r: %s" % (base, exc))
    try:
        return tempfile.mkdtemp(prefix="rmx3834-prepare-", dir=base)
    except OSError as exc:
        raise PrepareError("cannot create staging directory under %r: %s" % (base, exc))


def _open_target_root(root: str) -> int:
    root = os.path.abspath(root)
    if os.path.lexists(root):
        st = os.lstat(root)
        if not stat.S_ISDIR(st.st_mode):
            raise PrepareError(
                "target recovery root must be a real directory (not symlink/file): %s"
                % root
            )
    else:
        try:
            os.makedirs(root, mode=0o755)
        except OSError as exc:
            raise PrepareError("cannot create target recovery root %s: %s" % (root, exc))
    try:
        return os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError as exc:
        raise PrepareError("cannot open target recovery root %s: %s" % (root, exc))


def _copy_fd_to_fd(src_fd: int, dst_fd: int) -> None:
    while True:
        chunk = os.read(src_fd, 1024 * 1024)
        if not chunk:
            break
        cpio.write_all_fd(dst_fd, chunk)


def _create_file_bytes(
    parent_fd: int,
    leaf: str,
    data: bytes,
    mode: int,
    mtime_ns: int,
) -> None:
    fd = os.open(
        leaf,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
        0o600,
        dir_fd=parent_fd,
    )
    try:
        cpio.write_all_fd(fd, data)
        os.fchmod(fd, mode)
        os.utime(fd, ns=(mtime_ns, mtime_ns))
    except BaseException:
        try:
            os.close(fd)
        finally:
            fd = -1
        try:
            os.unlink(leaf, dir_fd=parent_fd)
        except OSError:
            pass
        raise
    finally:
        if fd >= 0:
            os.close(fd)


def _copy_file_from_source(
    parent_fd: int,
    leaf: str,
    src_path: str,
    mode: int,
    mtime_ns: int,
) -> None:
    """Copy a staged source regular file into a new leaf (no symlink follow)."""
    src_fd = os.open(src_path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        dst_fd = os.open(
            leaf,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o600,
            dir_fd=parent_fd,
        )
        try:
            try:
                _copy_fd_to_fd(src_fd, dst_fd)
                os.fchmod(dst_fd, mode)
                os.utime(dst_fd, ns=(mtime_ns, mtime_ns))
            except BaseException:
                try:
                    os.close(dst_fd)
                finally:
                    dst_fd = -1
                try:
                    os.unlink(leaf, dir_fd=parent_fd)
                except OSError:
                    pass
                raise
        finally:
            if dst_fd >= 0:
                os.close(dst_fd)
    finally:
        os.close(src_fd)


def _regular_files_equal(parent_fd: int, leaf: str, src_path: str) -> bool:
    """Compare an existing regular target leaf with a source file safely."""
    target_fd = os.open(leaf, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent_fd)
    try:
        if not stat.S_ISREG(os.fstat(target_fd).st_mode):
            return False
        src_fd = os.open(src_path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            while True:
                a = os.read(target_fd, 1024 * 1024)
                b = os.read(src_fd, 1024 * 1024)
                if a != b:
                    return False
                if not a:
                    return True
        finally:
            os.close(src_fd)
    finally:
        os.close(target_fd)


# ---------------------------------------------------------------------------
# Stock property merge

# KeyMint binds the OS/vendor patchlevels into key blobs.  Run-13 showed the
# installed Android 17 ROM that owns /data uses keyblob tags OS patchlevel
# 202611 and vendor patchlevel 20260701, while the older stock recovery
# ramdisk carries 2026-05-01 and the generated recovery prop.default can carry
# stale/empty values.  Recovery must configure these exact real installed-ROM
# patchlevels or KeyMint rejects the keyblob with KM_ERROR_INVALID_KEY_BLOB
# (-33).  These values always win over generated and stock property values.
KEYMINT_PATCHLEVEL_OVERRIDES = {
    b"ro.build.version.security_patch": b"2026-11-01",
    b"ro.vendor.build.security_patch": b"2026-07-01",
}


def _parse_prop_line(line: bytes) -> Optional[Tuple[bytes, bytes]]:
    """Return (key, value) for a property line body, else None."""
    stripped = line.strip()
    if not stripped or stripped.startswith(b"#"):
        return None
    if stripped.startswith(b"import ") or b"=" not in stripped:
        return None
    key, value = stripped.split(b"=", 1)
    key = key.strip()
    if not key:
        return None
    return key, value.strip()


def _parse_stock_props(stock_data: bytes) -> List[Tuple[bytes, bytes]]:
    """Parse stock prop.default safely.

    Returns first-occurrence (key, raw_line) pairs in stock order for the
    existing missing-key append behavior (duplicates are ignored).  Blank
    lines, comments, imports and non-property lines are ignored.
    """
    append_lines: List[Tuple[bytes, bytes]] = []
    seen_stock = set()
    for raw_line in stock_data.splitlines():
        line = raw_line.rstrip(b"\r")
        parsed = _parse_prop_line(line)
        if parsed is None:
            continue
        key, _value = parsed
        if key in seen_stock:
            continue
        seen_stock.add(key)
        append_lines.append((key, line))
    return append_lines


def _merge_prop_data(
    existing: bytes, stock_data: bytes
) -> Tuple[bytes, List[str], List[str]]:
    """Merge stock properties and KeyMint patchlevel overrides into props.

    Ordinary stock keys only append when missing.  The two keys in
    KEYMINT_PATCHLEVEL_OVERRIDES always end up at their override values
    regardless of generated or stock values (including empty values): existing
    lines are replaced in place preserving line endings and a missing final
    newline, and missing keys are appended.  Returns (merged_bytes,
    appended_keys, overridden_keys); merged_bytes is byte-identical to
    existing when nothing changes.
    """
    stock_lines = _parse_stock_props(stock_data)
    existing_keys = set()
    for raw_line in existing.splitlines():
        parsed = _parse_prop_line(raw_line)
        if parsed is not None:
            existing_keys.add(parsed[0])

    out_lines: List[bytes] = []
    overridden_bytes: List[bytes] = []
    changed_keys = set()
    for raw_line in existing.splitlines(keepends=True):
        body = raw_line
        ending = b""
        if body.endswith(b"\r\n"):
            body, ending = body[:-2], b"\r\n"
        elif body.endswith(b"\n") or body.endswith(b"\r"):
            body, ending = body[:-1], body[-1:]
        parsed = _parse_prop_line(body)
        if parsed is not None:
            key, value = parsed
            new_value = KEYMINT_PATCHLEVEL_OVERRIDES.get(key)
            if new_value is not None and value != new_value:
                out_lines.append(key + b"=" + new_value + ending)
                if key not in changed_keys:
                    changed_keys.add(key)
                    overridden_bytes.append(key)
                continue
        out_lines.append(raw_line)
    merged = b"".join(out_lines)

    missing_lines: List[bytes] = []
    missing_keys: List[str] = []
    for key, line in stock_lines:
        if key in existing_keys or key in KEYMINT_PATCHLEVEL_OVERRIDES:
            continue
        missing_lines.append(line)
        missing_keys.append(key.decode("utf-8", "replace"))
    for key, value in KEYMINT_PATCHLEVEL_OVERRIDES.items():
        if key in existing_keys:
            continue
        missing_lines.append(key + b"=" + value)
        missing_keys.append(key.decode("utf-8", "replace"))
    if missing_lines:
        append = bytearray()
        if merged and not merged.endswith(b"\n"):
            append += b"\n"
        append += (
            b"# Stock properties merged by prepare_recovery.py "
            b"(missing keys and KeyMint patchlevel overrides)\n"
        )
        append += b"\n".join(missing_lines) + b"\n"
        merged += bytes(append)

    overridden = [key.decode("utf-8", "replace") for key in overridden_bytes]
    return merged, missing_keys, overridden


def _merge_props(
    root_fd: int,
    stock_prop: Optional[Tuple[bytes, int, int]],
    report: PrepareReport,
) -> None:
    pfd = cpio.open_dir_chain(root_fd, [], create=False)
    try:
        prop_st = cpio.safe_lstat(pfd, "prop.default")
        if prop_st is None:
            if stock_prop is not None:
                data, mode, mtime_ns = stock_prop
                merged, appended, overridden = _merge_prop_data(data, b"")
                _create_file_bytes(pfd, "prop.default", merged, mode, mtime_ns)
                report.props_created_from_stock = True
                report.props_appended = len(appended)
                report.props_overridden = len(overridden)
                report.notes.append(
                    "generated prop.default absent; copied stock prop.default"
                )
                if appended:
                    report.notes.append(
                        "merged %d missing stock property key(s) into "
                        "prop.default" % len(appended)
                    )
                if overridden:
                    report.notes.append(
                        "overrode %d KeyMint patchlevel property value(s) in "
                        "prop.default: %s"
                        % (len(overridden), ", ".join(overridden))
                    )
            else:
                report.notes.append("neither generated nor stock prop.default exists")
        elif stat.S_ISREG(prop_st.st_mode):
            report.props_target_existed = True
            if stock_prop is not None:
                stock_data = stock_prop[0]
                read_fd = os.open(
                    "prop.default",
                    os.O_RDONLY | os.O_NOFOLLOW,
                    dir_fd=pfd,
                )
                try:
                    if not stat.S_ISREG(os.fstat(read_fd).st_mode):
                        raise PrepareError("target prop.default is not a regular file")
                    existing = cpio.read_fd_all(read_fd)
                finally:
                    os.close(read_fd)
                merged, appended, overridden = _merge_prop_data(
                    existing, stock_data
                )
                report.props_appended = len(appended)
                report.props_overridden = len(overridden)
                if merged != existing:
                    fd = os.open(
                        "prop.default",
                        os.O_WRONLY | os.O_TRUNC | os.O_NOFOLLOW,
                        dir_fd=pfd,
                    )
                    try:
                        if not stat.S_ISREG(os.fstat(fd).st_mode):
                            raise PrepareError(
                                "target prop.default is not a regular file"
                            )
                        cpio.write_all_fd(fd, merged)
                    finally:
                        os.close(fd)
                if appended:
                    report.notes.append(
                        "merged %d missing stock property key(s) into prop.default"
                        % len(appended)
                    )
                if overridden:
                    report.notes.append(
                        "overrode %d KeyMint patchlevel property value(s) in "
                        "prop.default: %s"
                        % (len(overridden), ", ".join(overridden))
                    )
        else:
            report.notes.append(
                "target prop.default is not a regular file; protected, not modified"
            )
        # Preserve an existing default.prop (AOSP creates the symlink).  Only
        # create the standard symlink when it is absent and prop.default is a
        # real generated/merged file.
        dprop_st = cpio.safe_lstat(pfd, "default.prop")
        prop_st2 = cpio.safe_lstat(pfd, "prop.default")
        if (
            dprop_st is None
            and prop_st2 is not None
            and stat.S_ISREG(prop_st2.st_mode)
        ):
            os.symlink("prop.default", "default.prop", dir_fd=pfd)
            report.default_prop_created_symlink = True
            report.notes.append("created default.prop -> prop.default symlink")
    finally:
        os.close(pfd)


# ---------------------------------------------------------------------------
# Stock merge


def _merge_stock(
    root_fd: int,
    stock_dir: str,
    archive: cpio.CpioArchive,
    deferred_dirs: Dict[str, Tuple[int, int]],
    report: PrepareReport,
) -> Optional[Tuple[bytes, int, int]]:
    # Count protected archive entries for report (skip decision happens during
    # the walk below; res/ subtree is not descended).
    protected_count = 0
    for entry in archive.entries:
        if stock_is_protected(entry.path, entry.kind):
            protected_count += 1
    report.stock_skipped_protected = protected_count
    report.stock_skipped_special = len(archive.report.skipped_specials)

    stock_prop: Optional[Tuple[bytes, int, int]] = None
    skipped_prefixes: List[str] = []

    def under_skipped(rel: str) -> bool:
        for prefix in skipped_prefixes:
            if rel == prefix or rel.startswith(prefix + "/"):
                return True
        return False

    def skip_dir(rel: str) -> bool:
        if rel == "res":
            return True
        return under_skipped(rel)

    for rel, kind, full_path, st in cpio.iter_tree(stock_dir, skip_dir=skip_dir):
        if under_skipped(rel):
            continue
        if kind == "dir":
            if stock_is_protected(rel, kind):
                # res/ subtree: directory itself is protected.
                continue
            parts = rel.split("/")
            leaf = parts[-1]
            pfd = cpio.open_dir_chain(root_fd, parts[:-1], create=True, create_mode=0o755)
            try:
                lst = cpio.safe_lstat(pfd, leaf)
                if lst is None:
                    os.mkdir(leaf, 0o700, dir_fd=pfd)
                    deferred_dirs[rel] = (
                        cpio.safe_dir_mode(st.st_mode),
                        st.st_mtime_ns,
                    )
                    report.stock_created += 1
                    report.stock_dirs_created += 1
                elif stat.S_ISDIR(lst.st_mode):
                    # Existing directory: reuse untouched (no chmod/chown).
                    report.stock_skipped_existing += 1
                else:
                    # Existing symlink/file where stock expects a directory:
                    # never traverse or chmod it; skip the stock subtree.
                    skipped_prefixes.append(rel)
                    report.stock_skipped_existing += 1
                    report.notes.append(
                        "stock directory %r conflicts with existing non-directory; skipped subtree"
                        % rel
                    )
            finally:
                os.close(pfd)
            continue

        if rel == "prop.default":
            if kind == "file":
                src_fd = os.open(full_path, os.O_RDONLY | os.O_NOFOLLOW)
                try:
                    data = cpio.read_fd_all(src_fd)
                finally:
                    os.close(src_fd)
                stock_prop = (data, cpio.safe_regular_mode(st.st_mode), st.st_mtime_ns)
            else:
                report.notes.append("stock prop.default is not a regular file; ignored")
            continue
        if rel == "default.prop":
            # Stock symlink; handled via _merge_props protected logic.
            continue
        if stock_is_protected(rel, kind):
            continue
        if rel == "init":
            # Only allow the standard stock symlink, and only if target lacks
            # one (no-clobber below protects AOSP-generated init).
            if kind != "symlink":
                continue
            try:
                target = os.readlink(full_path)
            except OSError:
                continue
            if target != "/system/bin/init":
                report.notes.append(
                    "stock init symlink target %r is non-standard; skipped" % target
                )
                continue
        if kind == "special":
            report.stock_skipped_special += 1
            continue

        parts = rel.split("/")
        leaf = parts[-1]
        pfd = cpio.open_dir_chain(root_fd, parts[:-1], create=True, create_mode=0o755)
        try:
            lst = cpio.safe_lstat(pfd, leaf)
            if lst is not None:
                report.stock_skipped_existing += 1
                continue
            if kind == "file":
                _copy_file_from_source(
                    pfd,
                    leaf,
                    full_path,
                    cpio.safe_regular_mode(st.st_mode),
                    st.st_mtime_ns,
                )
                report.stock_created += 1
                report.stock_files_created += 1
            elif kind == "symlink":
                target = os.readlink(full_path)
                cpio.validate_symlink_target(rel, target)
                os.symlink(target, leaf, dir_fd=pfd)
                cpio.set_symlink_mtime(pfd, leaf, int(st.st_mtime))
                report.stock_created += 1
                report.stock_symlinks_created += 1
        finally:
            os.close(pfd)
    return stock_prop


# ---------------------------------------------------------------------------
# Overlay merge


def _make_temp_and_replace(
    parent_fd: int,
    leaf: str,
    src_path: str,
    mode: int,
    mtime_ns: int,
) -> None:
    src_fd = os.open(src_path, os.O_RDONLY | os.O_NOFOLLOW)
    tmp_name = None
    tmp_fd = -1
    try:
        for _attempt in range(100):
            candidate = ".prepare_recovery_tmp_%d_%s" % (
                os.getpid(),
                os.urandom(6).hex(),
            )
            try:
                tmp_fd = os.open(
                    candidate,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                    0o600,
                    dir_fd=parent_fd,
                )
            except FileExistsError:
                continue
            tmp_name = candidate
            break
        else:
            raise PrepareError("could not create temporary file in target directory")
        try:
            _copy_fd_to_fd(src_fd, tmp_fd)
            os.fchmod(tmp_fd, mode)
            os.utime(tmp_fd, ns=(mtime_ns, mtime_ns))
            os.close(tmp_fd)
            tmp_fd = -1
        except BaseException:
            if tmp_fd >= 0:
                os.close(tmp_fd)
                tmp_fd = -1
            raise
        os.replace(tmp_name, leaf, src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
        tmp_name = None
    finally:
        if tmp_fd >= 0:
            try:
                os.close(tmp_fd)
            except OSError:
                pass
        os.close(src_fd)
        if tmp_name is not None:
            try:
                os.unlink(tmp_name, dir_fd=parent_fd)
            except OSError:
                pass


def _overlay_regular_file(
    parent_fd: int,
    leaf: str,
    rel: str,
    src_path: str,
    src_st: os.stat_result,
    report: PrepareReport,
) -> None:
    mode = cpio.safe_regular_mode(src_st.st_mode)
    mtime_ns = src_st.st_mtime_ns
    lst = cpio.safe_lstat(parent_fd, leaf)
    if lst is not None and stat.S_ISDIR(lst.st_mode):
        raise PrepareError("overlay file %r conflicts with existing target directory" % rel)
    if lst is not None and stat.S_ISREG(lst.st_mode):
        same_content = False
        if lst.st_size == src_st.st_size:
            same_content = _regular_files_equal(parent_fd, leaf, src_path)
        if same_content:
            if (lst.st_mode & 0o777) == mode and lst.st_mtime_ns == mtime_ns:
                report.overlay_unchanged += 1
                return
            fd = os.open(leaf, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent_fd)
            try:
                if stat.S_ISREG(os.fstat(fd).st_mode):
                    os.fchmod(fd, mode)
                    os.utime(fd, ns=(mtime_ns, mtime_ns))
                    report.overlay_applied += 1
                    return
            finally:
                os.close(fd)
    _make_temp_and_replace(parent_fd, leaf, src_path, mode, mtime_ns)
    report.overlay_applied += 1


def _overlay_symlink(
    parent_fd: int,
    leaf: str,
    rel: str,
    src_path: str,
    src_st: os.stat_result,
    report: PrepareReport,
) -> None:
    target = os.readlink(src_path)
    cpio.validate_symlink_target(rel, target)
    lst = cpio.safe_lstat(parent_fd, leaf)
    if lst is not None and stat.S_ISDIR(lst.st_mode):
        raise PrepareError("overlay symlink %r conflicts with existing target directory" % rel)
    if lst is not None and stat.S_ISLNK(lst.st_mode):
        try:
            existing_target = os.readlink(leaf, dir_fd=parent_fd)
        except OSError:
            existing_target = None
        if existing_target == target:
            report.overlay_unchanged += 1
            return
        os.unlink(leaf, dir_fd=parent_fd)
    elif lst is not None:
        # Intentional overlay replacement of a regular file.
        os.unlink(leaf, dir_fd=parent_fd)
    os.symlink(target, leaf, dir_fd=parent_fd)
    cpio.set_symlink_mtime(parent_fd, leaf, int(src_st.st_mtime))
    report.overlay_applied += 1


def _merge_overlay(
    root_fd: int,
    overlay_dir: str,
    deferred_dirs: Dict[str, Tuple[int, int]],
    report: PrepareReport,
) -> None:
    if not os.path.lexists(overlay_dir):
        report.overlay_present = False
        report.notes.append("overlay directory %r not present; skipped" % overlay_dir)
        return
    ost = os.lstat(overlay_dir)
    if not stat.S_ISDIR(ost.st_mode):
        raise PrepareError(
            "overlay path must be a real directory (not symlink/file): %s" % overlay_dir
        )
    report.overlay_present = True

    def skip_dir(rel: str) -> bool:
        return rel == "res"

    for rel, kind, full_path, st in cpio.iter_tree(overlay_dir, skip_dir=skip_dir):
        if overlay_is_protected(rel, kind):
            report.overlay_skipped_protected += 1
            continue
        if kind == "special":
            report.overlay_skipped_special += 1
            report.notes.append("overlay special file %r skipped" % rel)
            continue
        parts = rel.split("/")
        leaf = parts[-1]
        if kind == "dir":
            pfd = cpio.open_dir_chain(
                root_fd, parts[:-1], create=True, create_mode=0o755
            )
            try:
                lst = cpio.safe_lstat(pfd, leaf)
                if lst is None:
                    os.mkdir(leaf, 0o700, dir_fd=pfd)
                    # Preserve stock metadata if this dir was already created
                    # from stock in this run; otherwise use overlay metadata.
                    if rel not in deferred_dirs:
                        deferred_dirs[rel] = (
                            cpio.safe_dir_mode(st.st_mode),
                            st.st_mtime_ns,
                        )
                    report.overlay_dirs_created += 1
                elif stat.S_ISDIR(lst.st_mode):
                    pass
                else:
                    raise PrepareError(
                        "overlay directory %r conflicts with existing non-directory"
                        % rel
                    )
            finally:
                os.close(pfd)
            continue
        pfd = cpio.open_dir_chain(
            root_fd, parts[:-1], create=True, create_mode=0o755
        )
        try:
            if kind == "file":
                _overlay_regular_file(pfd, leaf, rel, full_path, st, report)
            elif kind == "symlink":
                _overlay_symlink(pfd, leaf, rel, full_path, st, report)
        finally:
            os.close(pfd)


def _apply_deferred_dirs(
    root_fd: int, deferred_dirs: Dict[str, Tuple[int, int]]
) -> None:
    """Apply final modes/mtimes to directories created during the merge."""
    for rel in sorted(
        deferred_dirs, key=lambda p: (p.count("/"), p), reverse=True
    ):
        mode, mtime_ns = deferred_dirs[rel]
        parts = rel.split("/")
        pfd = cpio.open_dir_chain(root_fd, parts[:-1], create=False)
        try:
            fd = os.open(
                parts[-1],
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                dir_fd=pfd,
            )
            try:
                os.fchmod(fd, mode)
                os.utime(fd, ns=(mtime_ns, mtime_ns))
            finally:
                os.close(fd)
        finally:
            os.close(pfd)


# ---------------------------------------------------------------------------
# Main prepare flow


def _read_magic(path: str, size: int = 6) -> bytes:
    with open(path, "rb") as f:
        return f.read(size)


def prepare(
    root: str,
    *,
    cpio_path: Optional[str] = None,
    overlay_path: Optional[str] = None,
    device_dir: Optional[str] = None,
    staging_base: Optional[str] = None,
    lz4_cap: int = lz4_legacy.DEFAULT_CAP,
    lz4_method: str = "auto",
) -> PrepareReport:
    """Run the full stock merge + overlay into ``root`` (idempotent)."""
    report = PrepareReport(root=os.path.abspath(root))
    if device_dir is None:
        device_dir = os.path.dirname(_TOOLS_DIR)
    device_dir = os.path.abspath(device_dir)
    if cpio_path is None:
        cpio_path = os.path.join(device_dir, "prebuilt", "vendor_ramdisk00.lz4")
    if overlay_path is None:
        overlay_path = os.path.join(device_dir, "recovery", "root")
    report.overlay_path = os.path.abspath(overlay_path)

    staging = _create_staging(staging_base)
    report.staging_dir = staging
    root_fd = -1
    try:
        if not os.path.isfile(cpio_path):
            raise PrepareError("stock ramdisk input not found: %s" % cpio_path)
        magic = _read_magic(cpio_path)
        if magic.startswith(lz4_legacy.LEGACY_MAGIC_BYTES):
            report.stock_cpio = os.path.abspath(cpio_path)
            report.stock_format = "lz4-legacy"
            decoded = os.path.join(staging, "ramdisk.cpio")
            info = lz4_legacy.decode_file(
                cpio_path,
                decoded,
                cap=lz4_cap,
                method=lz4_method,
            )
            report.notes.append(
                "decoded LZ4 legacy ramdisk: %d bytes in %d block(s), method=%s"
                % (info.output_size, info.blocks, info.method)
            )
            cpio_file = decoded
        elif magic[:6] in cpio.CPIO_MAGICS:
            report.stock_cpio = os.path.abspath(cpio_path)
            report.stock_format = "newc-cpio"
            cpio_file = cpio_path
        else:
            raise PrepareError(
                "unrecognized ramdisk format for %s: magic %s (expected LZ4 legacy "
                "0x184C2102 or newc CPIO 070701/070702)"
                % (cpio_path, magic.hex())
            )
        archive = cpio.parse_cpio_file(cpio_file)
        report.stock_entries = len(archive.entries)
        if archive.report.duplicates:
            report.notes.append(
                "stock CPIO duplicates resolved last-wins: %d override(s) (%s)"
                % (
                    archive.report.duplicate_overrides,
                    ", ".join(archive.report.duplicates[:5])
                    + ("..." if len(archive.report.duplicates) > 5 else ""),
                )
            )
        if archive.report.hardlink_groups:
            report.notes.append(
                "stock CPIO hardlink groups materialized as regular files: %d"
                % archive.report.hardlink_groups
            )
        stock_dir = os.path.join(staging, "stock")
        os.mkdir(stock_dir, 0o700)
        cpio.extract_archive(archive, stock_dir)

        root_fd = _open_target_root(root)
        deferred_dirs: Dict[str, Tuple[int, int]] = {}
        stock_prop = _merge_stock(root_fd, stock_dir, archive, deferred_dirs, report)
        _merge_props(root_fd, stock_prop, report)
        _merge_overlay(root_fd, overlay_path, deferred_dirs, report)
        _apply_deferred_dirs(root_fd, deferred_dirs)
    finally:
        if root_fd >= 0:
            try:
                os.close(root_fd)
            except OSError:
                pass
        try:
            cleanup_tree(staging)
        except OSError:
            pass
    return report


def print_report(report: PrepareReport) -> None:
    print("prepare_recovery: root=%s" % report.root)
    print(
        "  stock (%s, %d entries): created=%d (files=%d symlinks=%d dirs=%d) "
        "skipped_existing=%d skipped_protected=%d skipped_special=%d"
        % (
            report.stock_format,
            report.stock_entries,
            report.stock_created,
            report.stock_files_created,
            report.stock_symlinks_created,
            report.stock_dirs_created,
            report.stock_skipped_existing,
            report.stock_skipped_protected,
            report.stock_skipped_special,
        )
    )
    print(
        "  props: target_existed=%s appended=%d overridden=%d "
        "created_from_stock=%s default_prop_symlink_created=%s"
        % (
            report.props_target_existed,
            report.props_appended,
            report.props_overridden,
            report.props_created_from_stock,
            report.default_prop_created_symlink,
        )
    )
    print(
        "  overlay (%s, present=%s): applied=%d unchanged=%d dirs_created=%d "
        "skipped_protected=%d skipped_special=%d"
        % (
            report.overlay_path,
            report.overlay_present,
            report.overlay_applied,
            report.overlay_unchanged,
            report.overlay_dirs_created,
            report.overlay_skipped_protected,
            report.overlay_skipped_special,
        )
    )
    for note in report.notes:
        print("  note: %s" % note)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="prepare_recovery.py",
        description="Merge stock RMX3834 vendor ramdisk into TARGET_RECOVERY_ROOT_OUT.",
    )
    parser.add_argument(
        "--root",
        default=os.environ.get("TARGET_RECOVERY_ROOT_OUT"),
        help="TARGET_RECOVERY_ROOT_OUT (default: env TARGET_RECOVERY_ROOT_OUT)",
    )
    parser.add_argument(
        "--cpio",
        default=None,
        help="stock ramdisk: .lz4 legacy frame or raw newc CPIO "
        "(default: <device>/prebuilt/vendor_ramdisk00.lz4)",
    )
    parser.add_argument(
        "--overlay",
        default=None,
        help="curated device overlay dir (default: <device>/recovery/root)",
    )
    parser.add_argument(
        "--device-dir",
        default=None,
        help="device tree root used for default --cpio/--overlay paths",
    )
    parser.add_argument(
        "--staging-base",
        default=None,
        help="directory under which temporary staging is created "
        "(default: $TMPDIR or system temp; always removed)",
    )
    parser.add_argument(
        "--cap",
        default=str(lz4_legacy.DEFAULT_CAP),
        help="decoded LZ4 output cap (default 256 MiB; K/M/G suffix allowed)",
    )
    parser.add_argument(
        "--lz4-method",
        choices=("auto", "ctypes", "python"),
        default="auto",
        help="LZ4 decoder implementation (default: auto)",
    )
    parser.add_argument("--quiet", action="store_true", help="suppress report")
    parser.add_argument(
        "root_arg",
        nargs="?",
        metavar="TARGET_RECOVERY_ROOT_OUT",
        help="target recovery root (positional alternative to --root)",
    )
    args = parser.parse_args(argv)
    root = args.root or args.root_arg
    if not root:
        parser.error(
            "target root is required (positional argument or --root, "
            "or set TARGET_RECOVERY_ROOT_OUT)"
        )
    try:
        cap = lz4_legacy.parse_size(str(args.cap))
        report = prepare(
            root,
            cpio_path=args.cpio,
            overlay_path=args.overlay,
            device_dir=args.device_dir,
            staging_base=args.staging_base,
            lz4_cap=cap,
            lz4_method=args.lz4_method,
        )
    except (
        PrepareError,
        cpio.CpioError,
        lz4_legacy.Lz4Error,
        OSError,
        ValueError,
    ) as exc:
        print("prepare_recovery: error: %s" % exc, file=sys.stderr)
        return 1
    if not args.quiet:
        print_report(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
