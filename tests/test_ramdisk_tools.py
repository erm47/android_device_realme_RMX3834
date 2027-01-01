#!/usr/bin/env python3
"""Tests for RMX3834 ramdisk tools (stdlib unittest, no third-party deps).

Covers:
  * LZ4 legacy decoder: embedded known frame through ctypes and pure-Python
    paths, overlap/RLE handling, cap enforcement, malformed frames, CLI flags,
    and full stock prebuilt decode (if present).
  * Safe newc CPIO parser/extractor: regular files, dirs, symlinks, absolute
    symlinks, hardlinks, duplicates last-wins, special entries skipped, path
    traversal / absolute path rejection, symlink write-through prevention,
    CRC format, malformed archive errors.
  * prepare_recovery: stock no-clobber, protected paths, prop merge (missing
    keys appended, ordinary generated values win, KeyMint patchlevel
    overrides always applied to the installed Android 17 values), overlay
    priority and protections, boot HAL compatibility libs
    (system/lib64/boot-compat libc++.so/libbase.so copied byte-exact from
    stock, fail-closed on missing/invalid stock libs, protected from
    overlay, idempotent with no inode/mode/mtime churn), overlay replacement
    of an empty vendor_hwservice_contexts target with the exact hwservice
    label line,
    idempotency (including mtimes/modes), staging cleanup on success/error,
    shell wrapper, default LZ4 path, and full stock CPIO merge counts with
    temp data under /opt/rmx3834 (cleaned up).

Run:
    python3 tests/test_ramdisk_tools.py -v
Environment:
    RMX3834_TEST_TMPDIR  override temp root (defaults to
                         /opt/rmx3834/rmx3834-test-tmp when available)
    RMX3834_SKIP_STOCK_TESTS=1  skip tests needing the stock 75 MB fixture
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import os
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
DEVICE_DIR = os.path.dirname(TESTS_DIR)
TOOLS_DIR = os.path.join(DEVICE_DIR, "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import extract_ramdisk as cpio  # noqa: E402
import lz4_legacy  # noqa: E402
import prepare_recovery  # noqa: E402

# All potentially large test data goes under /opt/rmx3834 on this host.
_CREATED_TEST_ROOT = False
_TEST_TMP_ROOT = os.environ.get("RMX3834_TEST_TMPDIR")
if not _TEST_TMP_ROOT:
    if os.path.isdir("/opt/rmx3834") and os.access("/opt/rmx3834", os.W_OK):
        _TEST_TMP_ROOT = "/opt/rmx3834/rmx3834-test-tmp"
        _CREATED_TEST_ROOT = not os.path.exists(_TEST_TMP_ROOT)
    else:
        _TEST_TMP_ROOT = os.path.join(tempfile.gettempdir(), "rmx3834-test-tmp")
        _CREATED_TEST_ROOT = not os.path.exists(_TEST_TMP_ROOT)
os.makedirs(_TEST_TMP_ROOT, exist_ok=True)

STOCK_CPIO = "/tmp/rmx3834/vendor_ramdisk_cli.cpio"
STOCK_CPIO_SHA256 = "63cab3c4c268e9040468d7d448326c45c3c58b46369622593feb6b1817664ce4"
STOCK_CPIO_SIZE = 75779072
PREBUILT_LZ4 = os.path.join(DEVICE_DIR, "prebuilt", "vendor_ramdisk00.lz4")
REFERENCE_TREE = "/opt/rmx3834/rmx3834-work/unpack/vendor_rd"
SKIP_STOCK = os.environ.get("RMX3834_SKIP_STOCK_TESTS") == "1"

# LZ4 legacy fixture produced by `lz4 -l` (block from LZ4_compress_default)
# for the expected payload below.
FIXTURE_DATA = (b"hello legacy lz4 frame! " * 40) + bytes(range(64)) * 4 + b"END"
FIXTURE_FRAME_HEX = (
    "02214c186b000000"
    "ff0968656c6c6f206c6567616379206c7a34206672616d6521201800ffffff"
    "98ff31000102030405060708090a0b0c0d0e0f101112131415161718191a"
    "1b1c1d1e1f202122232425262728292a2b2c2d2e2f303132333435363738"
    "393a3b3c3d3e3f4000ab503e3f454e44"
)
FIXTURE_FRAME = bytes.fromhex(FIXTURE_FRAME_HEX)
FIXTURE_SHA256 = "2fa5356dad935b896fba29e5bcd9e6f77a53301b40bf19921d0b1bce01b177bc"


def tearDownModule():
    if _CREATED_TEST_ROOT:
        try:
            os.rmdir(_TEST_TMP_ROOT)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Helpers


def cpio_entry(
    name,
    mode,
    data=b"",
    *,
    ino=0,
    nlink=1,
    mtime=0,
    uid=0,
    gid=0,
    rdevmajor=0,
    rdevminor=0,
    magic=b"070701",
    check=None,
):
    name_b = name.encode("utf-8") + b"\x00"
    if check is None:
        check = (sum(data) & 0xFFFFFFFF) if magic == b"070702" else 0
    fields = [
        ino,
        mode,
        uid,
        gid,
        nlink,
        mtime,
        len(data),
        0,
        0,
        rdevmajor,
        rdevminor,
        len(name_b),
        check,
    ]
    out = bytearray(magic)
    for value in fields:
        out += ("%08x" % (value & 0xFFFFFFFF)).encode("ascii")
    out += name_b
    while len(out) % 4:
        out.append(0)
    out += data
    while len(out) % 4:
        out.append(0)
    return bytes(out)


def build_cpio(entries, *, magic=b"070701", trailer=True, trailing=b"\x00" * 8):
    out = b"".join(entries)
    if trailer:
        out += cpio_entry("TRAILER!!!", 0, b"", magic=magic, check=0)
    return out + trailing


def make_symlink_entry(name, target, *, mtime=0, mode=0o120777):
    return cpio_entry(name, mode, target.encode("utf-8"), mtime=mtime)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def count_tree_lstat(root):
    files = symlinks = dirs = 0
    dirs = 1  # root itself
    for _rel, kind, _path, _st in cpio.iter_tree(root):
        if kind == "dir":
            dirs += 1
        elif kind == "symlink":
            symlinks += 1
        elif kind == "file":
            files += 1
    return files, symlinks, dirs


def tree_manifest(root):
    """Snapshot type/mode/mtime/content of every entry including root."""
    manifest = {}
    st = os.lstat(root)
    manifest["."] = ("dir", stat.S_IMODE(st.st_mode), st.st_mtime_ns)
    for rel, kind, path, st in cpio.iter_tree(root):
        if kind == "dir":
            manifest[rel] = ("dir", stat.S_IMODE(st.st_mode), st.st_mtime_ns)
        elif kind == "symlink":
            manifest[rel] = (
                "symlink",
                os.readlink(path),
                st.st_mtime_ns,
            )
        elif kind == "file":
            manifest[rel] = (
                "file",
                stat.S_IMODE(st.st_mode),
                st.st_mtime_ns,
                st.st_size,
                sha256_file(path),
            )
        else:
            manifest[rel] = ("special", st.st_mode)
    return manifest


def write_file(path, data, mode=0o644):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    os.chmod(path, mode)


def make_symlink(target, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    os.symlink(target, path)


BOOT_COMPAT_LIBCXX_DATA = b"\x7fELF-STOCK-LIBCXX\x00libc++compat\xff" * 8
BOOT_COMPAT_LIBBASE_DATA = b"\x7fELF-STOCK-LIBBASE\x00libbasecompat\xfe" * 6


def boot_compat_stock_entries(*, include_system=True, mtime=1234):
    """Plausible stock system/lib64 libc++.so/libbase.so CPIO entries."""
    entries = []
    if include_system:
        entries.append(cpio_entry("system", stat.S_IFDIR | 0o755, mtime=500))
    entries.extend(
        [
            cpio_entry("system/lib64", stat.S_IFDIR | 0o755, mtime=500),
            cpio_entry(
                "system/lib64/libc++.so",
                stat.S_IFREG | 0o644,
                BOOT_COMPAT_LIBCXX_DATA,
                mtime=mtime,
            ),
            cpio_entry(
                "system/lib64/libbase.so",
                stat.S_IFREG | 0o644,
                BOOT_COMPAT_LIBBASE_DATA,
                mtime=mtime,
            ),
        ]
    )
    return entries


def run_cli(script, args, **kwargs):
    return subprocess.run(
        [sys.executable, os.path.join(TOOLS_DIR, script)] + list(args),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        **kwargs,
    )


class TmpCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rmx3834-test-", dir=_TEST_TMP_ROOT)

    def tearDown(self):
        prepare_recovery.cleanup_tree(self.tmp)


# ---------------------------------------------------------------------------
# LZ4 legacy tests


class Lz4LegacyTests(TmpCase):
    def methods(self):
        methods = ["python"]
        if lz4_legacy.load_liblz4() is not None:
            methods.append("ctypes")
        return methods

    def test_known_frame_both_methods_and_rle_overlap(self):
        for method in self.methods():
            with self.subTest(method=method):
                out = lz4_legacy.decode_legacy(FIXTURE_FRAME, method=method)
                self.assertEqual(out, FIXTURE_DATA)
                self.assertEqual(len(out), 1219)
                self.assertEqual(hashlib.sha256(out).hexdigest(), FIXTURE_SHA256)
                # Optional zero-size end marker plus zero padding is accepted.
                terminated = FIXTURE_FRAME + struct.pack("<I", 0) + b"\x00" * 8
                self.assertEqual(
                    lz4_legacy.decode_legacy(terminated, method=method), FIXTURE_DATA
                )
                # Valid LZ4 block (produced by liblz4 for b"A" * 1000)
                # exercising an overlapping match (offset 1, long length)
                # plus the mandatory trailing literal run.
                rle_block = bytes.fromhex("1f410100ffffffd2504141414141")
                rle_frame = (
                    lz4_legacy.LEGACY_MAGIC_BYTES
                    + struct.pack("<I", len(rle_block))
                    + rle_block
                )
                self.assertEqual(
                    lz4_legacy.decode_legacy(rle_frame, method=method), b"A" * 1000
                )

    def test_ctypes_explicit_availability(self):
        if lz4_legacy.load_liblz4() is None:
            self.skipTest("liblz4.so.1 not available on this host")
        out = lz4_legacy.decode_legacy(FIXTURE_FRAME, method="ctypes")
        self.assertEqual(out, FIXTURE_DATA)
        with self.assertRaises(lz4_legacy.OutputCapError):
            lz4_legacy.decode_legacy(FIXTURE_FRAME, cap=10, method="ctypes")
        # Explicit ctypes request must fail clearly if lib is truly missing:
        # test library-not-found path by temporarily clearing cached handle.
        saved = lz4_legacy._liblz4_cache
        try:
            lz4_legacy._liblz4_cache = False
            # Explicit ctypes fails clearly; a second cached lookup must also
            # return None (not the False sentinel treated as a library).
            self.assertIsNone(lz4_legacy.load_liblz4())
            self.assertIsNone(lz4_legacy.load_liblz4())
            with self.assertRaises(lz4_legacy.LibraryNotFoundError):
                lz4_legacy.decode_legacy(FIXTURE_FRAME, method="ctypes")
            out = io.BytesIO()
            info = lz4_legacy.decode_stream(
                io.BytesIO(FIXTURE_FRAME), out, method="auto"
            )
            self.assertEqual(info.method, "python")
            self.assertEqual(out.getvalue(), FIXTURE_DATA)
            self.assertEqual(
                lz4_legacy.decode_legacy(FIXTURE_FRAME, method="auto"), FIXTURE_DATA
            )
        finally:
            lz4_legacy._liblz4_cache = saved

    def test_cap_enforced(self):
        for method in self.methods():
            with self.subTest(method=method):
                with self.assertRaises(lz4_legacy.OutputCapError):
                    lz4_legacy.decode_legacy(
                        FIXTURE_FRAME, cap=len(FIXTURE_DATA) - 1, method=method
                    )
                self.assertEqual(
                    lz4_legacy.decode_legacy(
                        FIXTURE_FRAME, cap=len(FIXTURE_DATA), method=method
                    ),
                    FIXTURE_DATA,
                )
                with self.assertRaises(lz4_legacy.OutputCapError):
                    lz4_legacy.decode_legacy(FIXTURE_FRAME, cap=0, method=method)

    def test_malformed_frames(self):
        magic = lz4_legacy.LEGACY_MAGIC_BYTES
        cases = {
            "bad_magic": b"XXXX" + FIXTURE_FRAME[4:],
            "truncated_magic": b"\x02\x21",
            "truncated_size": magic + b"\x01\x02",
            "truncated_block": magic + struct.pack("<I", 20) + b"\x00\x01",
            "corrupt_block": magic + struct.pack("<I", 1) + b"\x10",
            "zero_offset": magic
            + struct.pack("<I", 3)
            + bytes([0x10, 0x41, 0x00]),
            "offset_beyond_output": magic
            + struct.pack("<I", 4)
            + bytes([0x10, 0x41, 0x05, 0x00]),
            "trailing_nonzero_after_marker": magic
            + struct.pack("<I", 0)
            + b"junk",
            "ends_with_match_no_final_literals": magic
            + struct.pack("<I", 4)
            + bytes([0x16, 0x41, 0x01, 0x00]),
            "huge_block_size": magic + struct.pack("<I", 0x7FFFFFFF),
        }
        for name, data in cases.items():
            for method in self.methods():
                with self.subTest(case=name, method=method):
                    with self.assertRaises(lz4_legacy.Lz4Error):
                        lz4_legacy.decode_legacy(data, method=method)

    def test_cli_decode_check_and_atomic_failure(self):
        frame_path = os.path.join(self.tmp, "fixture.lz4")
        out_path = os.path.join(self.tmp, "fixture.raw")
        write_file(frame_path, FIXTURE_FRAME)
        result = run_cli(
            "lz4_legacy.py",
            [
                "decode",
                frame_path,
                out_path,
                "--method",
                "python",
                "--check",
                "--expected-size",
                str(len(FIXTURE_DATA)),
                "--expected-sha256",
                FIXTURE_SHA256,
            ],
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("check: written output verified", result.stdout)
        with open(out_path, "rb") as f:
            self.assertEqual(f.read(), FIXTURE_DATA)

        # Wrong expected hash fails and leaves pre-existing output untouched.
        sentinel = os.path.join(self.tmp, "sentinel.bin")
        write_file(sentinel, b"KEEP-ME")
        bad = run_cli(
            "lz4_legacy.py",
            [
                "decode",
                frame_path,
                sentinel,
                "--method",
                "ctypes",
                "--expected-sha256",
                "0" * 64,
            ],
        )
        self.assertNotEqual(bad.returncode, 0)
        with open(sentinel, "rb") as f:
            self.assertEqual(f.read(), b"KEEP-ME")
        self.assertEqual(
            [n for n in os.listdir(self.tmp) if n.startswith(".lz4_decode_")], []
        )

        # Cap failure leaves no output / no temp files.
        cap_out = os.path.join(self.tmp, "too-small.raw")
        capped = run_cli(
            "lz4_legacy.py",
            ["decode", frame_path, cap_out, "--cap", "10", "--method", "python"],
        )
        self.assertNotEqual(capped.returncode, 0)
        self.assertIn("cap", capped.stderr)
        self.assertFalse(os.path.exists(cap_out))

        # `check` subcommand validates without writing.
        chk = run_cli(
            "lz4_legacy.py",
            [
                "check",
                frame_path,
                "--method",
                "python",
                "--expected-sha256",
                FIXTURE_SHA256,
            ],
        )
        self.assertEqual(chk.returncode, 0, chk.stderr)
        self.assertIn("ok:", chk.stdout)

    @unittest.skipUnless(
        os.path.isfile(PREBUILT_LZ4) and not SKIP_STOCK,
        "prebuilt/vendor_ramdisk00.lz4 not present or stock tests disabled",
    )
    def test_stock_prebuilt_lz4_cli_and_decode(self):
        chk = run_cli(
            "lz4_legacy.py",
            [
                "check",
                PREBUILT_LZ4,
                "--expected-size",
                str(STOCK_CPIO_SIZE),
                "--expected-sha256",
                STOCK_CPIO_SHA256,
                "--quiet",
            ],
        )
        self.assertEqual(chk.returncode, 0, chk.stderr)
        cli_out_path = os.path.join(self.tmp, "cli-decoded.cpio")
        dec = run_cli(
            "lz4_legacy.py",
            [
                "decode",
                PREBUILT_LZ4,
                cli_out_path,
                "--check",
                "--expected-size",
                str(STOCK_CPIO_SIZE),
                "--expected-sha256",
                STOCK_CPIO_SHA256,
                "--quiet",
            ],
        )
        self.assertEqual(dec.returncode, 0, dec.stderr)
        self.assertEqual(os.path.getsize(cli_out_path), STOCK_CPIO_SIZE)
        self.assertEqual(sha256_file(cli_out_path), STOCK_CPIO_SHA256)
        out_path = os.path.join(self.tmp, "decoded.cpio")
        info = lz4_legacy.decode_file(
            PREBUILT_LZ4, out_path, cap=lz4_legacy.DEFAULT_CAP, method="auto"
        )
        self.assertEqual(info.output_size, STOCK_CPIO_SIZE)
        self.assertEqual(info.blocks, 10)
        self.assertEqual(info.sha256, STOCK_CPIO_SHA256)
        self.assertEqual(os.path.getsize(out_path), STOCK_CPIO_SIZE)
        if os.path.isfile(STOCK_CPIO):
            self.assertEqual(sha256_file(out_path), sha256_file(STOCK_CPIO))


# ---------------------------------------------------------------------------
# CPIO parser/extractor tests


class CpioTests(TmpCase):
    def test_extract_all_types_modes_mtimes_and_hardlinks(self):
        entries = [
            cpio_entry(".", stat.S_IFDIR | 0o755, mtime=10),
            cpio_entry("system", stat.S_IFDIR | 0o755, mtime=1234),
            cpio_entry("system/bin", stat.S_IFDIR | 0o751, mtime=1234),
            cpio_entry(
                "system/bin/tool", stat.S_IFREG | 0o755, b"toolbytes", mtime=1234
            ),
            cpio_entry(
                "system/bin/suid", stat.S_IFREG | 0o4755, b"suidbytes", mtime=1234
            ),
            cpio_entry("data.txt", stat.S_IFREG | 0o640, b"data", mtime=100),
            make_symlink_entry("bin", "/system/bin", mtime=111),
            make_symlink_entry("system/bin/rel-link", "tool", mtime=111),
            cpio_entry("hard", stat.S_IFDIR | 0o755),
            # Hardlink group: data on last member, first member empty.
            cpio_entry("hard/a", stat.S_IFREG | 0o600, b"", ino=42, nlink=2),
            cpio_entry(
                "hard/b", stat.S_IFREG | 0o600, b"shared-hardlink", ino=42, nlink=2
            ),
            cpio_entry("ro", stat.S_IFDIR | 0o555, mtime=222),
            cpio_entry("ro/item", stat.S_IFREG | 0o644, b"readonly", mtime=222),
            cpio_entry(
                "dev/null",
                stat.S_IFCHR | 0o666,
                rdevmajor=1,
                rdevminor=3,
            ),
            cpio_entry("pipe", stat.S_IFIFO | 0o644),
            # Leading ./ and redundant slashes normalize cleanly.
            cpio_entry("./normalized//file", stat.S_IFREG | 0o644, b"norm"),
        ]
        archive = cpio.parse_cpio(build_cpio(entries))
        self.assertEqual(archive.report.raw_entries, len(entries))
        self.assertEqual(archive.report.root_entries_ignored, 1)
        self.assertEqual(
            archive.report.skipped_specials,
            [("dev/null", "device"), ("pipe", "fifo")],
        )
        self.assertEqual(archive.report.duplicates, [])
        self.assertEqual(archive.report.hardlink_groups, 1)

        dest = os.path.join(self.tmp, "root")
        report = cpio.extract_archive(archive, dest)
        # Regular non-hardlink files: system/bin/tool, system/bin/suid,
        # data.txt, ro/item, normalized/file.
        self.assertEqual(report.files, 5)
        self.assertEqual(report.hardlinks, 2)
        self.assertEqual(report.symlinks, 2)
        self.assertEqual(report.dirs, 4)  # system, system/bin, hard, ro
        self.assertEqual(report.implicit_dirs, 1)  # normalized
        self.assertEqual(report.skipped_specials, 2)

        def read(rel):
            with open(os.path.join(dest, rel), "rb") as f:
                return f.read()

        self.assertEqual(read("system/bin/tool"), b"toolbytes")
        self.assertEqual(read("system/bin/suid"), b"suidbytes")
        self.assertEqual(read("data.txt"), b"data")
        self.assertEqual(read("hard/a"), b"shared-hardlink")
        self.assertEqual(read("hard/b"), b"shared-hardlink")
        self.assertEqual(read("ro/item"), b"readonly")
        self.assertEqual(read("normalized/file"), b"norm")

        self.assertEqual(os.readlink(os.path.join(dest, "bin")), "/system/bin")
        self.assertEqual(
            os.readlink(os.path.join(dest, "system/bin/rel-link")), "tool"
        )
        self.assertEqual(
            stat.S_IMODE(os.lstat(os.path.join(dest, "system/bin/tool")).st_mode), 0o755
        )
        # setuid bit stripped
        self.assertEqual(
            stat.S_IMODE(os.lstat(os.path.join(dest, "system/bin/suid")).st_mode),
            0o755,
        )
        self.assertEqual(
            stat.S_IMODE(os.lstat(os.path.join(dest, "data.txt")).st_mode), 0o640
        )
        self.assertEqual(
            stat.S_IMODE(os.lstat(os.path.join(dest, "system/bin")).st_mode), 0o751
        )
        self.assertEqual(
            stat.S_IMODE(os.lstat(os.path.join(dest, "ro")).st_mode), 0o555
        )
        self.assertEqual(int(os.lstat(os.path.join(dest, "system/bin/tool")).st_mtime), 1234)
        self.assertEqual(int(os.lstat(os.path.join(dest, "ro")).st_mtime), 222)
        self.assertEqual(int(os.lstat(os.path.join(dest, "bin")).st_mtime), 111)
        self.assertFalse(os.path.lexists(os.path.join(dest, "dev/null")))
        self.assertFalse(os.path.lexists(os.path.join(dest, "pipe")))

        # CLI extract works on a synthetic archive and rejects unsafe archive.
        cpio_path = os.path.join(self.tmp, "synthetic.cpio")
        write_file(cpio_path, build_cpio(entries))
        cli_dest = os.path.join(self.tmp, "cli-dest")
        result = run_cli("extract_ramdisk.py", ["extract", cpio_path, cli_dest])
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(os.path.join(cli_dest, "system/bin/tool"), "rb") as f:
            self.assertEqual(f.read(), b"toolbytes")
        self.assertTrue(os.path.islink(os.path.join(cli_dest, "bin")))
        self.assertEqual(
            stat.S_IMODE(os.lstat(os.path.join(cli_dest, "ro")).st_mode), 0o555
        )

    def test_duplicates_last_wins_and_reported(self):
        entries = [
            cpio_entry("dup.txt", stat.S_IFREG | 0o644, b"first", mtime=1),
            cpio_entry("dup.txt", stat.S_IFREG | 0o600, b"second", mtime=2),
            make_symlink_entry("kind", "/a"),
            cpio_entry("kind", stat.S_IFREG | 0o644, b"now-a-file"),
            cpio_entry("gone", stat.S_IFREG | 0o644, b"regular-earlier"),
            cpio_entry("gone", stat.S_IFIFO | 0o644),  # last is skipped special
            cpio_entry("dirdup", stat.S_IFDIR | 0o755),
            cpio_entry("dirdup", stat.S_IFDIR | 0o700, mtime=33),
            cpio_entry("keep", stat.S_IFREG | 0o644, b"keep"),
        ]
        archive = cpio.parse_cpio(build_cpio(entries))
        self.assertEqual(
            archive.report.duplicates, ["dirdup", "dup.txt", "gone", "kind"]
        )
        self.assertEqual(archive.report.duplicate_overrides, 4)
        self.assertEqual(archive.report.skipped_specials, [("gone", "fifo")])
        dest = os.path.join(self.tmp, "dups")
        report = cpio.extract_archive(archive, dest)
        self.assertEqual(report.duplicates, 4)
        with open(os.path.join(dest, "dup.txt"), "rb") as f:
            self.assertEqual(f.read(), b"second")
        self.assertEqual(
            stat.S_IMODE(os.lstat(os.path.join(dest, "dup.txt")).st_mode), 0o600
        )
        with open(os.path.join(dest, "kind"), "rb") as f:
            self.assertEqual(f.read(), b"now-a-file")
        self.assertFalse(os.path.lexists(os.path.join(dest, "gone")))
        self.assertEqual(
            stat.S_IMODE(os.lstat(os.path.join(dest, "dirdup")).st_mode), 0o700
        )
        self.assertEqual(int(os.lstat(os.path.join(dest, "dirdup")).st_mtime), 33)

    def test_path_traversal_absolute_and_symlink_escape_rejected(self):
        bad_entries = {
            "dotdot": [cpio_entry("../evil", stat.S_IFREG | 0o644, b"x")],
            "nested_dotdot": [
                cpio_entry("a/../../evil", stat.S_IFREG | 0o644, b"x")
            ],
            "absolute": [cpio_entry("/etc/evil", stat.S_IFREG | 0o644, b"x")],
            "mixed_dotdot": [
                cpio_entry("a//../b", stat.S_IFREG | 0o644, b"x")
            ],
            "relative_symlink_escape": [make_symlink_entry("bad", "../../outside")],
            "nested_symlink_escape": [
                cpio_entry("a", stat.S_IFDIR | 0o755),
                cpio_entry("a/b", stat.S_IFDIR | 0o755),
                make_symlink_entry("a/b/bad", "../../../outside"),
            ],
            "absolute_symlink_escape": [
                make_symlink_entry("bad", "/../../etc/passwd")
            ],
            "symlink_write_through_in_archive": [
                make_symlink_entry("escape", "/tmp/whatever"),
                cpio_entry("escape/pwn", stat.S_IFREG | 0o644, b"owned"),
            ],
            "file_as_parent": [
                cpio_entry("f", stat.S_IFREG | 0o644, b"x"),
                cpio_entry("f/child", stat.S_IFREG | 0o644, b"y"),
            ],
        }
        for name, entries in bad_entries.items():
            with self.subTest(case=name):
                data = build_cpio(entries)
                with self.assertRaises(cpio.CpioError):
                    cpio.parse_cpio(data)
                # CLI rejects and does not create destination contents.
                cpio_path = os.path.join(self.tmp, name + ".cpio")
                dest = os.path.join(self.tmp, name + "-dest")
                write_file(cpio_path, data)
                res = run_cli("extract_ramdisk.py", ["extract", cpio_path, dest])
                self.assertNotEqual(res.returncode, 0)
                self.assertFalse(os.path.exists(os.path.join(dest, "evil")))
                self.assertFalse(os.path.exists(os.path.join(dest, "escape")))

        # Absolute symlink targets staying lexically in-tree are allowed.
        good = [
            make_symlink_entry("bin", "/system/bin"),
            make_symlink_entry("etc", "/system/etc"),
            make_symlink_entry("d", "/sys/kernel/debug"),
            make_symlink_entry("bugreports", "/data/user_de/0/x/y"),
            cpio_entry("system", stat.S_IFDIR | 0o755),
            cpio_entry("system/bin", stat.S_IFDIR | 0o755),
            make_symlink_entry("system/bin/up", "../.."),
        ]
        archive = cpio.parse_cpio(build_cpio(good))
        dest = os.path.join(self.tmp, "abs-symlinks")
        cpio.extract_archive(archive, dest)
        self.assertEqual(os.readlink(os.path.join(dest, "bin")), "/system/bin")
        self.assertEqual(
            os.readlink(os.path.join(dest, "system/bin/up")), "../.."
        )

    def test_preexisting_destination_symlink_write_through_blocked(self):
        outside = os.path.join(self.tmp, "outside")
        os.mkdir(outside)
        dest = os.path.join(self.tmp, "dest")
        os.mkdir(dest)
        os.symlink(outside, os.path.join(dest, "escape"))
        os.symlink(outside, os.path.join(dest, "dirlink"))
        archive = cpio.parse_cpio(
            build_cpio(
                [
                    cpio_entry("escape/pwn", stat.S_IFREG | 0o644, b"owned"),
                    cpio_entry("dirlink/sub/file", stat.S_IFREG | 0o644, b"x"),
                ]
            )
        )
        with self.assertRaises(cpio.UnsafePathError):
            cpio.extract_archive(archive, dest)
        self.assertFalse(os.path.exists(os.path.join(outside, "pwn")))
        self.assertFalse(os.path.lexists(os.path.join(outside, "sub")))
        # Pre-existing destination symlink itself must not be followed.
        dest_link = os.path.join(self.tmp, "dest-link")
        os.symlink(outside, dest_link)
        with self.assertRaises(cpio.UnsafePathError):
            cpio.extract_archive(
                cpio.parse_cpio(
                    build_cpio([cpio_entry("x", stat.S_IFREG | 0o644, b"1")])
                ),
                dest_link,
            )
        self.assertFalse(os.path.exists(os.path.join(outside, "x")))

    def test_crc_format_and_malformed_archives(self):
        data = b"crc-payload"
        good = build_cpio(
            [cpio_entry("crc.txt", stat.S_IFREG | 0o644, data, magic=b"070702")],
            magic=b"070702",
        )
        archive = cpio.parse_cpio(good)
        self.assertEqual(archive.entries[0].data, data)
        bad_crc = build_cpio(
            [
                cpio_entry(
                    "crc.txt",
                    stat.S_IFREG | 0o644,
                    data,
                    magic=b"070702",
                    check=0x12345678,
                )
            ],
            magic=b"070702",
        )
        with self.assertRaises(cpio.MalformedCpioError):
            cpio.parse_cpio(bad_crc)
        valid_small = build_cpio(
            [cpio_entry("a.txt", stat.S_IFREG | 0o644, b"abcd")]
        )
        with self.assertRaises(cpio.MalformedCpioError):
            cpio.parse_cpio(valid_small, max_file_size=3)
        cases = {
            "bad_magic": b"0707XX" + b"0" * 104,
            "truncated_header": b"070701" + b"0" * 20,
            "missing_trailer": build_cpio(
                [cpio_entry("a", stat.S_IFREG | 0o644, b"x")], trailer=False
            ),
            "nonzero_trailing": build_cpio([], trailing=b"\x00\x00\x00\x01"),
            "truncated_data": build_cpio(
                [cpio_entry("a", stat.S_IFREG | 0o644, b"0123456789")]
            )[:130],
            "bad_name_size_zero": (
                b"070701"
                + b"0" * 8
                + b"000081a4"
                + b"0" * 8
                + b"00000001"
                + b"0" * 8
                + b"00000000"
                + b"0" * 8
                + b"0" * 8
                + b"0" * 8
                + b"0" * 8
                + b"00000000"
                + b"0" * 8
            ),
        }
        for name, data in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(cpio.CpioError):
                    cpio.parse_cpio(data)


# ---------------------------------------------------------------------------
# prepare_recovery tests


class PrepareTests(TmpCase):
    def _stock_cpio(self):
        return build_cpio(
            [
                cpio_entry("system", stat.S_IFDIR | 0o755, mtime=500),
                cpio_entry("system/bin", stat.S_IFDIR | 0o751, mtime=500),
                cpio_entry("system/etc", stat.S_IFDIR | 0o755, mtime=500),
                *boot_compat_stock_entries(include_system=False),
                cpio_entry("res", stat.S_IFDIR | 0o755),
                cpio_entry("res/hdpi", stat.S_IFDIR | 0o755),
                cpio_entry("res/stock.png", stat.S_IFREG | 0o644, b"STOCK-RES"),
                cpio_entry("system/bin/recovery", stat.S_IFREG | 0o755, b"STOCK-RECOVERY"),
                cpio_entry("system/bin/toybox", stat.S_IFREG | 0o755, b"stock-toybox"),
                cpio_entry("system/etc/recovery.fstab", stat.S_IFREG | 0o644, b"STOCK-FSTAB"),
                cpio_entry("system/etc/other.conf", stat.S_IFREG | 0o644, b"STOCK-OTHER"),
                cpio_entry("system/etc/new.conf", stat.S_IFREG | 0o644, b"STOCK-NEW"),
                cpio_entry("init.recovery.common.rc", stat.S_IFREG | 0o750, b"STOCK-COMMON"),
                cpio_entry("init.rc", stat.S_IFREG | 0o644, b"STOCK-INIT-RC"),
                cpio_entry("ramdisk-files.txt", stat.S_IFREG | 0o644, b"STOCK-ARTIFACT"),
                cpio_entry("prop.default", stat.S_IFREG | 0o755,
                    b"ro.generated.keep=stock-value\n"
                    b"ro.stock.new=1\n"
                    b"ro.stock.dup=first\n"
                    b"ro.stock.dup=second\n"
                    b"import /stock/import\n"
                    b"# comment line\n"
                    b"ro.stock.imported=yes\n",
                    mtime=700,
                ),
                cpio_entry(
                    "first_stage_ramdisk",
                    stat.S_IFDIR | 0o751,
                    mtime=555,
                ),
                cpio_entry("first_stage_ramdisk/fstab.board", stat.S_IFREG | 0o644, b"STOCK-FIRST"),
                make_symlink_entry("bin", "/system/bin", mtime=600),
                make_symlink_entry("init", "/system/bin/init", mtime=600),
                make_symlink_entry("default.prop", "prop.default", mtime=600),
            ]
        )

    def test_prepare_stock_protections_prop_merge_overlay_and_idempotency(self):
        root = os.path.join(self.tmp, "root")
        stock_cpio = os.path.join(self.tmp, "stock.cpio")
        write_file(stock_cpio, self._stock_cpio())

        # Simulate AOSP-generated recovery root contents before prepare.
        outside = os.path.join(self.tmp, "outside")
        write_file(os.path.join(outside, "secret"), b"DO-NOT-TOUCH", 0o644)
        write_file(os.path.join(root, "system/bin/recovery"), b"GEN-RECOVERY", 0o755)
        write_file(os.path.join(root, "res/generated/keep.png"), b"GEN-RES", 0o644)
        write_file(os.path.join(root, "system/etc/recovery.fstab"), b"GEN-FSTAB", 0o644)
        write_file(os.path.join(root, "system/etc/other.conf"), b"GEN-OTHER", 0o644)
        # Existing symlink that the overlay must replace as a leaf, not follow.
        make_symlink(
            os.path.join(outside, "secret"),
            os.path.join(root, "system/etc/link-to-replace"),
        )
        # Existing generated files that the overlay intentionally replaces
        # (regular file replaced by symlink) or must leave alone.
        write_file(os.path.join(root, "etc2"), b"GEN-ETC2", 0o644)
        write_file(
            os.path.join(root, "init.recovery.generated.rc"),
            b"GEN-EXTRA-RC",
            0o750,
        )
        write_file(
            os.path.join(root, "prop.default"),
            b"ro.generated.keep=generated-value\nro.generated.extra=1",
            0o644,
        )
        make_symlink("prop.default", os.path.join(root, "default.prop"))
        make_symlink("/system/bin/init", os.path.join(root, "init"))
        write_file(os.path.join(root, "init.recovery.common.rc"), b"GEN-COMMON", 0o750)
        write_file(os.path.join(root, "ramdisk-files.txt"), b"GEN-RAMDISK-LIST", 0o644)
        write_file(
            os.path.join(root, "ramdisk-files.sha256sum"), b"GEN-HASH", 0o644
        )
        write_file(os.path.join(root, "bootconfig"), b"GEN-BOOTCONFIG", 0o644)
        write_file(
            os.path.join(root, "vendor-bootconfig.img"), b"GEN-VBOOTCONFIG", 0o644
        )

        overlay = os.path.join(self.tmp, "overlay")
        write_file(os.path.join(overlay, "system/etc/recovery.fstab"), b"OVERLAY-FSTAB", 0o644)
        write_file(os.path.join(overlay, "system/etc/twrp.flags"), b"OVERLAY-FLAGS", 0o644)
        write_file(os.path.join(overlay, "system/etc/other.conf"), b"OVERLAY-OTHER", 0o640)
        write_file(os.path.join(overlay, "system/bin/toybox"), b"OVERLAY-TOYBOX", 0o755)
        write_file(os.path.join(overlay, "init.recovery.common.rc"), b"OVERLAY-COMMON", 0o750)
        write_file(
            os.path.join(overlay, "init.recovery.ums9230_hulk.rc"),
            b"OVERLAY-BOARD-RC",
            0o750,
        )
        write_file(
            os.path.join(overlay, "system/etc/overlay-new.conf"), b"OVERLAY-NEW", 0o644
        )
        write_file(
            os.path.join(overlay, "system/etc/link-to-replace"),
            b"OVERLAY-REPLACED-LINK",
            0o640,
        )
        make_symlink("/system/etc", os.path.join(overlay, "etc2"))
        # Overlay-owned new directory: its mode/mtime must be deferred until
        # after children are written.
        curated_dir = os.path.join(overlay, "curated_dir")
        write_file(os.path.join(curated_dir, "inside.conf"), b"OVERLAY-INSIDE", 0o644)
        os.chmod(curated_dir, 0o750)
        os.utime(curated_dir, (777, 777))
        # Protected overlay entries that must be skipped.
        write_file(os.path.join(overlay, "res/evil.png"), b"EVIL-RES", 0o644)
        write_file(os.path.join(overlay, "res/generated/keep.png"), b"EVIL-RES2", 0o644)
        write_file(os.path.join(overlay, "system/bin/recovery"), b"EVIL-RECOVERY", 0o755)
        write_file(os.path.join(overlay, "prop.default"), b"ro.evil=1\n", 0o644)
        write_file(os.path.join(overlay, "default.prop"), b"EVIL", 0o644)
        write_file(os.path.join(overlay, "ramdisk-files.txt"), b"EVIL-ARTIFACT", 0o644)
        write_file(os.path.join(overlay, "init.rc"), b"on early-init evil\n", 0o644)
        make_symlink("/evil", os.path.join(overlay, "init"))

        staging_base = os.path.join(self.tmp, "staging")
        os.mkdir(staging_base)
        report = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        self.assertEqual(report.stock_entries, len(cpio.parse_cpio(self._stock_cpio()).entries))
        self.assertEqual(report.stock_format, "newc-cpio")
        self.assertTrue(report.overlay_present)
        self.assertEqual(os.listdir(staging_base), [])
        self.assertFalse(os.path.exists(report.staging_dir))

        def read(rel):
            with open(os.path.join(root, rel), "rb") as f:
                return f.read()

        self.assertEqual(read("system/bin/recovery"), b"GEN-RECOVERY")
        self.assertEqual(read("res/generated/keep.png"), b"GEN-RES")
        self.assertFalse(os.path.lexists(os.path.join(root, "res/stock.png")))
        self.assertFalse(os.path.lexists(os.path.join(root, "res/evil.png")))
        self.assertFalse(os.path.lexists(os.path.join(root, "res/hdpi")))
        # AOSP fstab protected from stock, but curated overlay fstab wins.
        self.assertEqual(read("system/etc/recovery.fstab"), b"OVERLAY-FSTAB")
        self.assertEqual(read("system/etc/twrp.flags"), b"OVERLAY-FLAGS")
        # Overlay replaces stock/other files; stock copies missing ones.
        self.assertEqual(read("system/etc/other.conf"), b"OVERLAY-OTHER")
        self.assertEqual(read("system/etc/new.conf"), b"STOCK-NEW")
        self.assertEqual(read("system/bin/toybox"), b"OVERLAY-TOYBOX")
        self.assertEqual(read("system/etc/overlay-new.conf"), b"OVERLAY-NEW")
        self.assertEqual(read("init.recovery.common.rc"), b"OVERLAY-COMMON")
        self.assertEqual(read("init.recovery.ums9230_hulk.rc"), b"OVERLAY-BOARD-RC")
        self.assertEqual(read("init.recovery.generated.rc"), b"GEN-EXTRA-RC")
        self.assertEqual(read("first_stage_ramdisk/fstab.board"), b"STOCK-FIRST")
        # Overlay regular file replaces an existing target symlink itself
        # (leaving the link's target untouched).
        self.assertFalse(os.path.islink(os.path.join(root, "system/etc/link-to-replace")))
        self.assertEqual(
            read("system/etc/link-to-replace"), b"OVERLAY-REPLACED-LINK"
        )
        self.assertEqual(
            stat.S_IMODE(
                os.lstat(os.path.join(root, "system/etc/link-to-replace")).st_mode
            ),
            0o640,
        )
        with open(os.path.join(outside, "secret"), "rb") as f:
            self.assertEqual(f.read(), b"DO-NOT-TOUCH")
        # Overlay-created directory keeps deferred mode/mtime after children.
        self.assertEqual(read("curated_dir/inside.conf"), b"OVERLAY-INSIDE")
        self.assertEqual(
            stat.S_IMODE(os.lstat(os.path.join(root, "curated_dir")).st_mode), 0o750
        )
        self.assertEqual(
            int(os.lstat(os.path.join(root, "curated_dir")).st_mtime), 777
        )
        # Overlay symlink replaces existing target regular file.
        self.assertTrue(os.path.islink(os.path.join(root, "etc2")))
        self.assertFalse(os.path.lexists(os.path.join(root, "init.rc")))
        self.assertEqual(read("ramdisk-files.txt"), b"GEN-RAMDISK-LIST")
        self.assertEqual(read("ramdisk-files.sha256sum"), b"GEN-HASH")
        self.assertEqual(read("bootconfig"), b"GEN-BOOTCONFIG")
        self.assertEqual(read("vendor-bootconfig.img"), b"GEN-VBOOTCONFIG")

        # Props: generated values win; missing stock keys appended once;
        # imports/comments/duplicates from stock not appended.
        prop_text = read("prop.default").decode("utf-8")
        self.assertIn("ro.generated.keep=generated-value\n", prop_text)
        self.assertIn("ro.generated.extra=1\n", prop_text)
        self.assertIn("ro.stock.new=1\n", prop_text)
        self.assertIn("ro.stock.imported=yes\n", prop_text)
        self.assertNotIn("ro.generated.keep=stock-value", prop_text)
        self.assertEqual(prop_text.count("ro.stock.dup="), 1)
        self.assertIn("ro.stock.dup=first\n", prop_text)
        self.assertNotIn("ro.stock.dup=second", prop_text)
        self.assertNotIn("import /stock/import", prop_text)
        self.assertNotIn("ro.evil", prop_text)
        # Missing KeyMint patchlevel keys are also appended with run-14 values.
        self.assertIn("ro.build.version.security_patch=2026-11-01\n", prop_text)
        self.assertIn("ro.vendor.build.security_patch=2026-07-01\n", prop_text)
        self.assertEqual(report.props_appended, 5)
        self.assertEqual(report.props_overridden, 0)

        # Symlinks: AOSP/preexisting default.prop and init protected; stock bin
        # copied; overlay etc2 applied; overlay init attack skipped.
        self.assertEqual(os.readlink(os.path.join(root, "default.prop")), "prop.default")
        self.assertEqual(os.readlink(os.path.join(root, "init")), "/system/bin/init")
        self.assertEqual(os.readlink(os.path.join(root, "bin")), "/system/bin")
        self.assertEqual(os.readlink(os.path.join(root, "etc2")), "/system/etc")
        self.assertFalse(os.path.islink(os.path.join(root, "init"))
                         and os.readlink(os.path.join(root, "init")) == "/evil")
        # Protected overlay entries actually visited: the skipped res/
        # subtree is counted at its protected root directory, plus
        # system/bin/recovery, prop.default, default.prop, ramdisk-files.txt,
        # init.rc and init.
        self.assertEqual(report.overlay_skipped_protected, 7)
        self.assertGreater(report.overlay_applied, 0)

        # Pre-existing AOSP directories are reused untouched (their mode is
        # not rewritten from stock); directories newly created from stock get
        # the stock safe mode and mtime.
        self.assertEqual(
            stat.S_IMODE(os.lstat(os.path.join(root, "system/bin")).st_mode), 0o755
        )
        self.assertEqual(
            stat.S_IMODE(
                os.lstat(os.path.join(root, "first_stage_ramdisk")).st_mode
            ),
            0o751,
        )
        self.assertEqual(
            int(os.lstat(os.path.join(root, "first_stage_ramdisk")).st_mtime), 555
        )

        first_manifest = tree_manifest(root)
        report2 = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        self.assertEqual(tree_manifest(root), first_manifest)
        self.assertEqual(os.listdir(staging_base), [])
        self.assertEqual(report2.stock_created, 0)
        self.assertEqual(report2.props_appended, 0)
        self.assertEqual(report2.props_overridden, 0)
        self.assertFalse(report2.props_created_from_stock)
        self.assertFalse(report2.default_prop_created_symlink)
        self.assertEqual(report2.overlay_applied, 0)
        self.assertEqual(report2.overlay_dirs_created, 0)
        self.assertGreater(report2.overlay_unchanged, 0)
        self.assertGreater(report2.stock_skipped_existing, 0)

    def test_prepare_boot_compat_libs_copied_exact_and_idempotent(self):
        root = os.path.join(self.tmp, "root-boot-compat")
        os.mkdir(root)
        stock_cpio = os.path.join(self.tmp, "stock-boot-compat.cpio")
        write_file(
            stock_cpio, build_cpio(boot_compat_stock_entries(mtime=2345))
        )
        overlay = os.path.join(self.tmp, "overlay-boot-compat")
        os.mkdir(overlay)
        staging_base = os.path.join(self.tmp, "staging-boot-compat")
        os.mkdir(staging_base)
        report = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        compat_dir = os.path.join(root, "system/lib64/boot-compat")
        st_dir = os.lstat(compat_dir)
        self.assertTrue(stat.S_ISDIR(st_dir.st_mode))
        self.assertFalse(os.path.islink(compat_dir))
        self.assertEqual(stat.S_IMODE(st_dir.st_mode), 0o755)
        expected = {
            "libc++.so": BOOT_COMPAT_LIBCXX_DATA,
            "libbase.so": BOOT_COMPAT_LIBBASE_DATA,
        }
        for name, data in expected.items():
            path = os.path.join(compat_dir, name)
            st = os.lstat(path)
            self.assertTrue(stat.S_ISREG(st.st_mode), name)
            self.assertFalse(os.path.islink(path))
            self.assertEqual(stat.S_IMODE(st.st_mode), 0o644, name)
            with open(path, "rb") as f:
                self.assertEqual(f.read(), data, name)
            self.assertEqual(st.st_mtime_ns, 2345 * 1_000_000_000, name)
        self.assertEqual(report.boot_compat_files_written, 2)
        self.assertEqual(report.boot_compat_files_unchanged, 0)
        self.assertTrue(
            any("populated system/lib64/boot-compat" in n for n in report.notes),
            report.notes,
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            prepare_recovery.print_report(report)
        self.assertIn(
            "boot-compat (system/lib64/boot-compat): written=2 unchanged=0",
            out.getvalue(),
        )

        first_stats = {
            name: os.lstat(os.path.join(compat_dir, name)) for name in expected
        }
        first_manifest = tree_manifest(root)
        report2 = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        # Repeated run leaves compat files untouched: no inode/mode/mtime
        # churn and byte-identical tree (including directory mtimes).
        for name in expected:
            st2 = os.lstat(os.path.join(compat_dir, name))
            self.assertEqual(
                (
                    st2.st_ino,
                    st2.st_mode,
                    st2.st_mtime_ns,
                    st2.st_size,
                ),
                (
                    first_stats[name].st_ino,
                    first_stats[name].st_mode,
                    first_stats[name].st_mtime_ns,
                    first_stats[name].st_size,
                ),
                name,
            )
        self.assertEqual(tree_manifest(root), first_manifest)
        self.assertEqual(report2.boot_compat_files_written, 0)
        self.assertEqual(report2.boot_compat_files_unchanged, 2)
        self.assertFalse(
            any("populated system/lib64/boot-compat" in n for n in report2.notes),
            report2.notes,
        )

    def test_prepare_boot_compat_missing_or_invalid_stock_lib_fails_closed(self):
        base_dirs = [
            cpio_entry("system", stat.S_IFDIR | 0o755),
            cpio_entry("system/lib64", stat.S_IFDIR | 0o755),
        ]
        libcxx = cpio_entry(
            "system/lib64/libc++.so",
            stat.S_IFREG | 0o644,
            BOOT_COMPAT_LIBCXX_DATA,
            mtime=100,
        )
        libbase = cpio_entry(
            "system/lib64/libbase.so",
            stat.S_IFREG | 0o644,
            BOOT_COMPAT_LIBBASE_DATA,
            mtime=100,
        )
        cases = {
            "missing_libcxx": (base_dirs + [libbase], "libc++.so"),
            "missing_libbase": (base_dirs + [libcxx], "libbase.so"),
            "symlink_libcxx": (
                base_dirs
                + [
                    make_symlink_entry(
                        "system/lib64/libc++.so", "/system/lib64/libbase.so"
                    ),
                    libbase,
                ],
                "libc++.so",
            ),
            "empty_libbase": (
                base_dirs
                + [
                    libcxx,
                    cpio_entry(
                        "system/lib64/libbase.so",
                        stat.S_IFREG | 0o644,
                        b"",
                        mtime=100,
                    ),
                ],
                "libbase.so",
            ),
        }
        for label, (entries, bad_name) in cases.items():
            with self.subTest(case=label):
                root = os.path.join(self.tmp, "root-boot-compat-fail-" + label)
                os.mkdir(root)
                stock_cpio = os.path.join(
                    self.tmp, "stock-boot-compat-fail-" + label + ".cpio"
                )
                write_file(stock_cpio, build_cpio(entries))
                overlay = os.path.join(
                    self.tmp, "overlay-boot-compat-fail-" + label
                )
                os.mkdir(overlay)
                staging_base = os.path.join(
                    self.tmp, "staging-boot-compat-fail-" + label
                )
                os.mkdir(staging_base)
                with self.assertRaises(prepare_recovery.PrepareError) as ctx:
                    prepare_recovery.prepare(
                        root,
                        cpio_path=stock_cpio,
                        overlay_path=overlay,
                        staging_base=staging_base,
                    )
                self.assertIn(bad_name, str(ctx.exception))
                self.assertFalse(
                    os.path.lexists(os.path.join(root, "system/lib64/boot-compat"))
                )
                self.assertEqual(os.listdir(staging_base), [])

    def test_prepare_overlay_cannot_replace_boot_compat_libs(self):
        self.assertTrue(
            prepare_recovery.overlay_is_protected(
                "system/lib64/boot-compat", "dir"
            )
        )
        self.assertTrue(
            prepare_recovery.overlay_is_protected(
                "system/lib64/boot-compat/libc++.so", "file"
            )
        )
        self.assertFalse(
            prepare_recovery.overlay_is_protected(
                "system/lib64/other.so", "file"
            )
        )
        root = os.path.join(self.tmp, "root-boot-compat-overlay")
        os.mkdir(root)
        stock_cpio = os.path.join(self.tmp, "stock-boot-compat-overlay.cpio")
        write_file(
            stock_cpio, build_cpio(boot_compat_stock_entries(mtime=3456))
        )
        overlay = os.path.join(self.tmp, "overlay-boot-compat-swap")
        write_file(
            os.path.join(overlay, "system/lib64/boot-compat/libc++.so"),
            b"EVIL-LIBCXX",
            0o644,
        )
        write_file(
            os.path.join(overlay, "system/lib64/boot-compat/libbase.so"),
            b"EVIL-LIBBASE",
            0o644,
        )
        write_file(
            os.path.join(overlay, "system/lib64/boot-compat/extra.so"),
            b"EVIL-EXTRA",
            0o644,
        )
        staging_base = os.path.join(self.tmp, "staging-boot-compat-overlay")
        os.mkdir(staging_base)
        report = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        compat_dir = os.path.join(root, "system/lib64/boot-compat")
        with open(os.path.join(compat_dir, "libc++.so"), "rb") as f:
            self.assertEqual(f.read(), BOOT_COMPAT_LIBCXX_DATA)
        with open(os.path.join(compat_dir, "libbase.so"), "rb") as f:
            self.assertEqual(f.read(), BOOT_COMPAT_LIBBASE_DATA)
        self.assertFalse(os.path.lexists(os.path.join(compat_dir, "extra.so")))
        self.assertEqual(report.overlay_skipped_protected, 4)
        self.assertEqual(report.overlay_applied, 0)
        self.assertEqual(report.boot_compat_files_written, 2)

    def test_prepare_prodproxy_rootfs_and_legacy_paths(self) -> None:
        self.assertTrue(
            prepare_recovery.stock_is_protected(
                "system/lib64/prodproxy", "dir"
            )
        )
        self.assertTrue(
            prepare_recovery.stock_is_protected(
                "system/lib64/prodproxy/libbase.so", "file"
            )
        )
        self.assertFalse(
            prepare_recovery.overlay_is_protected(
                "system/lib64/prodproxy/libbase.so", "file"
            )
        )
        self.assertTrue(
            prepare_recovery.stock_is_protected(
                "vendor/lib64/prodproxy/libbase.so", "file"
            )
        )
        self.assertTrue(
            prepare_recovery.overlay_is_protected(
                "vendor/lib64/prodproxy/libbase.so", "file"
            )
        )
        root = os.path.join(self.tmp, "root-prodproxy")
        os.mkdir(root)
        stock_cpio = os.path.join(self.tmp, "stock-prodproxy.cpio")
        write_file(
            stock_cpio,
            build_cpio(
                boot_compat_stock_entries(mtime=5678)
                + [
                    cpio_entry("system", stat.S_IFDIR | 0o755),
                    cpio_entry("system/lib64", stat.S_IFDIR | 0o755),
                    cpio_entry(
                        "system/lib64/prodproxy", stat.S_IFDIR | 0o755
                    ),
                    cpio_entry(
                        "system/lib64/prodproxy/libbase.so",
                        stat.S_IFREG | 0o644,
                        b"STOCK-PRODPROXY-LIBBASE",
                        mtime=5678,
                    ),
                    cpio_entry("vendor", stat.S_IFDIR | 0o755),
                    cpio_entry("vendor/lib64", stat.S_IFDIR | 0o755),
                    cpio_entry(
                        "vendor/lib64/prodproxy", stat.S_IFDIR | 0o755
                    ),
                    cpio_entry(
                        "vendor/lib64/prodproxy/libbase.so",
                        stat.S_IFREG | 0o644,
                        b"LEGACY-VENDOR-LIBBASE",
                        mtime=5678,
                    ),
                ]
            ),
        )
        overlay = os.path.join(self.tmp, "overlay-prodproxy")
        write_file(
            os.path.join(
                overlay, "system/lib64/prodproxy/libbase.so"
            ),
            b"OVERLAY-ROOTFS-LIBBASE",
            0o644,
        )
        write_file(
            os.path.join(overlay, "vendor/lib64/prodproxy/libbase.so"),
            b"OVERLAY-LEGACY-LIBBASE",
            0o644,
        )
        staging_base = os.path.join(self.tmp, "staging-prodproxy")
        os.mkdir(staging_base)
        report = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        rootfs_libbase = os.path.join(
            root, "system/lib64/prodproxy/libbase.so"
        )
        st = os.lstat(rootfs_libbase)
        self.assertTrue(stat.S_ISREG(st.st_mode))
        self.assertFalse(os.path.islink(rootfs_libbase))
        self.assertEqual(stat.S_IMODE(st.st_mode), 0o644)
        with open(rootfs_libbase, "rb") as handle:
            self.assertEqual(handle.read(), b"OVERLAY-ROOTFS-LIBBASE")
        self.assertFalse(
            os.path.lexists(os.path.join(root, "vendor/lib64/prodproxy"))
        )
        self.assertGreaterEqual(report.stock_skipped_protected, 4)
        self.assertGreaterEqual(report.overlay_skipped_protected, 2)

    def test_prepare_overlay_replaces_empty_vendor_hwservice_contexts(self):
        root = os.path.join(self.tmp, "root-hwsvc")
        os.mkdir(root)
        stock_cpio = os.path.join(self.tmp, "stock-hwsvc.cpio")
        label_line = (
            b"vendor.sprd.hardware.boot::IBootControl   "
            b"u:object_r:hal_bootctl_hwservice:s0\n"
        )
        write_file(
            stock_cpio,
            build_cpio(
                [
                    cpio_entry("vendor", stat.S_IFDIR | 0o755),
                    cpio_entry("vendor/etc", stat.S_IFDIR | 0o755),
                    cpio_entry("vendor/etc/selinux", stat.S_IFDIR | 0o755),
                    cpio_entry(
                        "vendor/etc/selinux/vendor_hwservice_contexts",
                        stat.S_IFREG | 0o644,
                        b"",
                        mtime=4321,
                    ),
                ]
                + boot_compat_stock_entries()
            ),
        )
        overlay = os.path.join(self.tmp, "overlay-hwsvc")
        write_file(
            os.path.join(
                overlay,
                "vendor/etc/selinux/vendor_hwservice_contexts",
            ),
            label_line,
            0o644,
        )
        staging_base = os.path.join(self.tmp, "staging-hwsvc")
        os.mkdir(staging_base)
        report = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        target = os.path.join(
            root,
            "vendor/etc/selinux/vendor_hwservice_contexts",
        )
        st = os.lstat(target)
        self.assertTrue(stat.S_ISREG(st.st_mode))
        self.assertFalse(os.path.islink(target))
        self.assertEqual(stat.S_IMODE(st.st_mode), 0o644)
        self.assertEqual(st.st_size, len(label_line))
        with open(target, "rb") as f:
            self.assertEqual(f.read(), label_line)
        self.assertEqual(report.overlay_applied, 1)
        self.assertEqual(report.overlay_unchanged, 0)

        report2 = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        with open(target, "rb") as f:
            self.assertEqual(f.read(), label_line)
        self.assertEqual(report2.overlay_applied, 0)
        self.assertEqual(report2.overlay_unchanged, 1)

    def test_prepare_prop_security_patch_overrides_and_idempotency(self):
        root = os.path.join(self.tmp, "root-patch-props")
        stock_cpio = os.path.join(self.tmp, "stock-patch-props.cpio")
        write_file(
            stock_cpio,
            build_cpio(
                [
                    cpio_entry(
                        "prop.default",
                        stat.S_IFREG | 0o644,
                        b"# stock comment\n"
                        b"\n"
                        b"import /stock/import\n"
                        b"ro.build.version.security_patch=2026-05-01\n"
                        b"ro.vendor.build.security_patch=2026-05-01\n"
                        b"ro.build.version.security_patch=2099-01-01\n"
                        b"ro.generated.keep=stock-value\n"
                        b"ro.stock.new=1\n"
                        b"ro.stock.dup=first\n"
                        b"ro.stock.dup=second\n",
                        mtime=700,
                    ),
                ]
                + boot_compat_stock_entries()
            ),
        )
        write_file(
            os.path.join(root, "prop.default"),
            b"# generated comment\n"
            b"ro.build.version.security_patch=2022-04-05\n"
            b"ro.vendor.build.security_patch=\n"
            b"ro.generated.keep=generated-value\n"
            b"ro.generated.extra=1\n",
            0o644,
        )
        overlay = os.path.join(self.tmp, "patch-props-overlay")
        os.mkdir(overlay)
        staging_base = os.path.join(self.tmp, "patch-props-staging")
        os.mkdir(staging_base)

        report = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        with open(os.path.join(root, "prop.default"), "rb") as f:
            first = f.read()
        text = first.decode("utf-8")
        # Run-14 fixed installed-ROM patchlevels replace stale/empty generated
        # values and also override the older stock 2026-05-01 values.
        self.assertIn("ro.build.version.security_patch=2026-11-01\n", text)
        self.assertIn("ro.vendor.build.security_patch=2026-07-01\n", text)
        self.assertNotIn("ro.build.version.security_patch=2022-04-05", text)
        self.assertNotIn("ro.vendor.build.security_patch=\n", text)
        self.assertNotIn("2026-05-01", text)
        self.assertNotIn("2099-01-01", text)
        self.assertEqual(text.count("ro.build.version.security_patch="), 1)
        self.assertEqual(text.count("ro.vendor.build.security_patch="), 1)
        # Non-allowlisted stock values still never override generated values.
        self.assertIn("ro.generated.keep=generated-value\n", text)
        self.assertNotIn("ro.generated.keep=stock-value", text)
        self.assertIn("ro.generated.extra=1\n", text)
        self.assertIn("# generated comment\n", text)
        # Missing stock keys keep the original append behavior/count.
        self.assertIn("ro.stock.new=1\n", text)
        self.assertEqual(text.count("ro.stock.dup="), 1)
        self.assertIn("ro.stock.dup=first\n", text)
        self.assertNotIn("ro.stock.dup=second", text)
        self.assertNotIn("import /stock/import", text)
        self.assertEqual(report.props_appended, 2)
        self.assertEqual(report.props_overridden, 2)
        self.assertTrue(
            any("overrode 2" in note for note in report.notes), report.notes
        )

        first_manifest = tree_manifest(root)
        report2 = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        with open(os.path.join(root, "prop.default"), "rb") as f:
            second = f.read()
        self.assertEqual(second, first)
        self.assertEqual(tree_manifest(root), first_manifest)
        self.assertEqual(report2.props_appended, 0)
        self.assertEqual(report2.props_overridden, 0)
        self.assertFalse(
            any("overrode" in note for note in report2.notes), report2.notes
        )

    def test_prepare_prop_override_independent_of_stock_values(self):
        generated = (
            b"ro.build.version.security_patch=2026-05-01\n"
            b"ro.vendor.build.security_patch=2026-05-01\n"
        )
        cases = {
            "empty": (
                b"ro.build.version.security_patch=\n"
                b"ro.vendor.build.security_patch=   \n"
            ),
            "missing": b"ro.other.stock=1\n",
        }
        for label, stock_props in cases.items():
            with self.subTest(case=label):
                root = os.path.join(self.tmp, "root-override-" + label)
                stock_cpio = os.path.join(
                    self.tmp, "stock-override-" + label + ".cpio"
                )
                write_file(
                    stock_cpio,
                    build_cpio(
                        [
                            cpio_entry(
                                "prop.default",
                                stat.S_IFREG | 0o644,
                                stock_props,
                            )
                        ]
                        + boot_compat_stock_entries()
                    ),
                )
                write_file(
                    os.path.join(root, "prop.default"), generated, 0o644
                )
                overlay = os.path.join(self.tmp, "overlay-override-" + label)
                os.mkdir(overlay)
                staging_base = os.path.join(
                    self.tmp, "staging-override-" + label
                )
                os.mkdir(staging_base)
                report = prepare_recovery.prepare(
                    root,
                    cpio_path=stock_cpio,
                    overlay_path=overlay,
                    staging_base=staging_base,
                )
                with open(os.path.join(root, "prop.default"), "rb") as f:
                    data = f.read()
                self.assertIn(
                    b"ro.build.version.security_patch=2026-11-01\n", data
                )
                self.assertIn(
                    b"ro.vendor.build.security_patch=2026-07-01\n", data
                )
                self.assertNotIn(b"2026-05-01", data)
                self.assertEqual(report.props_overridden, 2)
                self.assertEqual(
                    report.props_appended, 0 if label == "empty" else 1
                )
                if label == "missing":
                    self.assertIn(b"ro.other.stock=1\n", data)

    def test_prepare_prop_override_missing_keys_appended_and_idempotent(self):
        root = os.path.join(self.tmp, "root-prop-append")
        stock_cpio = os.path.join(self.tmp, "stock-prop-append.cpio")
        write_file(
            stock_cpio,
            build_cpio(
                [
                    cpio_entry(
                        "prop.default",
                        stat.S_IFREG | 0o644,
                        b"ro.build.version.security_patch=2026-05-01\n"
                        b"ro.vendor.build.security_patch=2026-05-01\n"
                        b"ro.stock.new=1\n"
                        b"ro.generated.keep=stock-value\n",
                    )
                ]
                + boot_compat_stock_entries()
            ),
        )
        write_file(
            os.path.join(root, "prop.default"),
            b"ro.generated.keep=generated-value\nro.generated.extra=1\n",
            0o644,
        )
        overlay = os.path.join(self.tmp, "overlay-prop-append")
        os.mkdir(overlay)
        staging_base = os.path.join(self.tmp, "staging-prop-append")
        os.mkdir(staging_base)

        report = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        with open(os.path.join(root, "prop.default"), "rb") as f:
            first = f.read()
        text = first.decode("utf-8")
        # Both override keys were missing and are appended at run-14 values,
        # not the older stock 2026-05-01 values.
        self.assertIn("ro.build.version.security_patch=2026-11-01\n", text)
        self.assertIn("ro.vendor.build.security_patch=2026-07-01\n", text)
        self.assertNotIn("2026-05-01", text)
        self.assertEqual(text.count("ro.build.version.security_patch="), 1)
        self.assertEqual(text.count("ro.vendor.build.security_patch="), 1)
        # Ordinary stock keys still append only when missing; generated wins.
        self.assertIn("ro.stock.new=1\n", text)
        self.assertIn("ro.generated.keep=generated-value\n", text)
        self.assertNotIn("ro.generated.keep=stock-value", text)
        self.assertIn("ro.generated.extra=1\n", text)
        self.assertEqual(report.props_appended, 3)
        self.assertEqual(report.props_overridden, 0)

        first_manifest = tree_manifest(root)
        report2 = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        with open(os.path.join(root, "prop.default"), "rb") as f:
            second = f.read()
        self.assertEqual(second, first)
        self.assertEqual(tree_manifest(root), first_manifest)
        self.assertEqual(report2.props_appended, 0)
        self.assertEqual(report2.props_overridden, 0)

    def test_prepare_prop_override_preserves_no_trailing_newline(self):
        root = os.path.join(self.tmp, "root-prop-no-newline")
        stock_cpio = os.path.join(self.tmp, "stock-prop-no-newline.cpio")
        write_file(
            stock_cpio,
            build_cpio(
                [
                    cpio_entry(
                        "prop.default",
                        stat.S_IFREG | 0o644,
                        b"ro.build.version.security_patch=2026-05-01\n"
                        b"ro.vendor.build.security_patch=2026-05-01\n",
                    )
                ]
                + boot_compat_stock_entries()
            ),
        )
        write_file(
            os.path.join(root, "prop.default"),
            b"ro.build.version.security_patch=2022-04-05\n"
            b"ro.vendor.build.security_patch=",
            0o644,
        )
        overlay = os.path.join(self.tmp, "overlay-prop-no-newline")
        os.mkdir(overlay)
        staging_base = os.path.join(self.tmp, "staging-prop-no-newline")
        os.mkdir(staging_base)
        report = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        expected = (
            b"ro.build.version.security_patch=2026-11-01\n"
            b"ro.vendor.build.security_patch=2026-07-01"
        )
        with open(os.path.join(root, "prop.default"), "rb") as f:
            data = f.read()
        self.assertEqual(data, expected)
        self.assertEqual(report.props_overridden, 2)
        self.assertEqual(report.props_appended, 0)

        report2 = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        with open(os.path.join(root, "prop.default"), "rb") as f:
            self.assertEqual(f.read(), expected)
        self.assertEqual(report2.props_overridden, 0)
        self.assertEqual(report2.props_appended, 0)

    def test_prepare_prop_default_absent_copies_stock_and_creates_symlink(self):
        root = os.path.join(self.tmp, "root")
        os.mkdir(root)
        stock_cpio = os.path.join(self.tmp, "stock.cpio")
        stock_data = b"ro.stock.one=1\nro.stock.two=2\n"
        write_file(
            stock_cpio,
            build_cpio(
                [
                    cpio_entry("prop.default", stat.S_IFREG | 0o755, stock_data, mtime=99),
                    make_symlink_entry("default.prop", "prop.default", mtime=99),
                ]
                + boot_compat_stock_entries()
            ),
        )
        overlay = os.path.join(self.tmp, "no-overlay")
        staging_base = os.path.join(self.tmp, "staging")
        os.mkdir(staging_base)
        report = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        self.assertTrue(report.props_created_from_stock)
        self.assertTrue(report.default_prop_created_symlink)
        self.assertEqual(report.props_target_existed, False)
        self.assertEqual(report.props_appended, 2)
        self.assertEqual(report.props_overridden, 0)
        expected = (
            stock_data
            + b"# Stock properties merged by prepare_recovery.py "
            b"(missing keys and KeyMint patchlevel overrides)\n"
            b"ro.build.version.security_patch=2026-11-01\n"
            b"ro.vendor.build.security_patch=2026-07-01\n"
        )
        with open(os.path.join(root, "prop.default"), "rb") as f:
            self.assertEqual(f.read(), expected)
        self.assertEqual(
            stat.S_IMODE(os.lstat(os.path.join(root, "prop.default")).st_mode), 0o755
        )
        self.assertEqual(int(os.lstat(os.path.join(root, "prop.default")).st_mtime), 99)
        self.assertEqual(os.readlink(os.path.join(root, "default.prop")), "prop.default")
        self.assertEqual(os.listdir(staging_base), [])
        manifest = tree_manifest(root)
        report2 = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        self.assertEqual(tree_manifest(root), manifest)
        self.assertFalse(report2.props_created_from_stock)
        self.assertFalse(report2.default_prop_created_symlink)
        self.assertEqual(report2.props_appended, 0)
        self.assertEqual(report2.props_overridden, 0)
        self.assertTrue(report2.props_target_existed)

    def test_prepare_cleanup_on_error_and_symlink_safety(self):
        staging_base = os.path.join(self.tmp, "staging")
        os.mkdir(staging_base)
        overlay = os.path.join(self.tmp, "overlay")
        empty_overlay = os.path.join(self.tmp, "empty-overlay")
        os.mkdir(empty_overlay)

        # 1. Malformed stock CPIO fails, staging cleanup, target untouched.
        bad_cpio = os.path.join(self.tmp, "bad.cpio")
        write_file(bad_cpio, b"070701" + b"0" * 20)
        root = os.path.join(self.tmp, "root-bad")
        os.mkdir(root)
        result = run_cli(
            "prepare_recovery.py",
            [
                "--root",
                root,
                "--cpio",
                bad_cpio,
                "--overlay",
                empty_overlay,
                "--staging-base",
                staging_base,
            ],
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("prepare_recovery: error:", result.stderr)
        self.assertEqual(os.listdir(staging_base), [])
        self.assertEqual(os.listdir(root), [])

        # 2. Malformed LZ4 magic path fails cleanly with staging cleanup.
        bad_lz4 = os.path.join(self.tmp, "bad.lz4")
        write_file(bad_lz4, lz4_legacy.LEGACY_MAGIC_BYTES + b"\x01\x02")
        result = run_cli(
            "prepare_recovery.py",
            [
                "--root",
                root,
                "--cpio",
                bad_lz4,
                "--overlay",
                empty_overlay,
                "--staging-base",
                staging_base,
            ],
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(os.listdir(staging_base), [])

        # 3. Stock conflict with a pre-existing target symlink is skipped
        #    safely, never traversed, and reported; outside stays untouched.
        outside = os.path.join(self.tmp, "outside")
        os.mkdir(outside)
        root2 = os.path.join(self.tmp, "root-symlink")
        os.mkdir(root2)
        os.symlink(outside, os.path.join(root2, "escape"))
        stock_cpio = os.path.join(self.tmp, "stock-escape.cpio")
        write_file(
            stock_cpio,
            build_cpio(
                [
                    cpio_entry("escape", stat.S_IFDIR | 0o755),
                    cpio_entry("escape/pwn", stat.S_IFREG | 0o644, b"owned"),
                    cpio_entry("safe.txt", stat.S_IFREG | 0o644, b"safe"),
                ]
                + boot_compat_stock_entries()
            ),
        )
        report = prepare_recovery.prepare(
            root2,
            cpio_path=stock_cpio,
            overlay_path=empty_overlay,
            staging_base=staging_base,
        )
        self.assertTrue(os.path.islink(os.path.join(root2, "escape")))
        self.assertFalse(os.path.exists(os.path.join(outside, "pwn")))
        with open(os.path.join(root2, "safe.txt"), "rb") as f:
            self.assertEqual(f.read(), b"safe")
        self.assertGreaterEqual(report.stock_skipped_existing, 1)
        self.assertEqual(os.listdir(staging_base), [])

        # 4. Overlay directory conflicting with target symlink fails loudly,
        #    does not write outside, and cleans staging.
        os.makedirs(os.path.join(overlay, "escape"))
        write_file(os.path.join(overlay, "escape/pwn"), b"overlay-owned", 0o644)
        with self.assertRaises(prepare_recovery.PrepareError):
            prepare_recovery.prepare(
                root2,
                cpio_path=stock_cpio,
                overlay_path=overlay,
                staging_base=staging_base,
            )
        self.assertFalse(os.path.exists(os.path.join(outside, "pwn")))
        self.assertEqual(os.listdir(staging_base), [])

    def test_prepare_wrapper(self):
        root = os.path.join(self.tmp, "wrapper-root")
        stock_cpio = os.path.join(self.tmp, "wrapper-stock.cpio")
        write_file(
            stock_cpio,
            build_cpio(
                [
                    cpio_entry("system", stat.S_IFDIR | 0o755),
                    cpio_entry("system/bin", stat.S_IFDIR | 0o755),
                    cpio_entry("hello.txt", stat.S_IFREG | 0o644, b"hello"),
                ]
                + boot_compat_stock_entries(include_system=False)
            ),
        )
        overlay = os.path.join(self.tmp, "wrapper-overlay")
        os.mkdir(overlay)
        staging_base = os.path.join(self.tmp, "staging")
        os.mkdir(staging_base)
        wrapper = os.path.join(TOOLS_DIR, "prepare_recovery.sh")
        self.assertTrue(os.access(wrapper, os.X_OK))
        result = subprocess.run(
            [
                wrapper,
                root,
                "--cpio",
                stock_cpio,
                "--overlay",
                overlay,
                "--staging-base",
                staging_base,
                "--quiet",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(os.path.join(root, "hello.txt"), "rb") as f:
            self.assertEqual(f.read(), b"hello")
        self.assertEqual(os.listdir(staging_base), [])
        # prepare_recovery.py also accepts the root positionally (AOSP-style).
        root_pos = os.path.join(self.tmp, "wrapper-root-pos")
        os.mkdir(root_pos)
        pos = run_cli(
            "prepare_recovery.py",
            [
                root_pos,
                "--cpio",
                stock_cpio,
                "--overlay",
                overlay,
                "--staging-base",
                staging_base,
                "--quiet",
            ],
        )
        self.assertEqual(pos.returncode, 0, pos.stderr)
        with open(os.path.join(root_pos, "hello.txt"), "rb") as f:
            self.assertEqual(f.read(), b"hello")
        self.assertEqual(os.listdir(staging_base), [])
        # Missing root argument is a usage error.
        noargs = subprocess.run(
            [wrapper],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(noargs.returncode, 2)

    @unittest.skipUnless(
        os.path.isfile(STOCK_CPIO) and not SKIP_STOCK,
        "stock CPIO fixture not present or stock tests disabled",
    )
    def test_prepare_stock_cpio_full_counts_and_idempotency(self):
        staging_base = os.path.join(self.tmp, "staging")
        os.mkdir(staging_base)
        root = os.path.join(self.tmp, "recovery-root")
        os.mkdir(root)
        overlay = os.path.join(self.tmp, "empty-overlay")
        os.mkdir(overlay)

        report = prepare_recovery.prepare(
            root,
            cpio_path=STOCK_CPIO,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        self.assertEqual(report.stock_format, "newc-cpio")
        self.assertEqual(report.stock_entries, 1136)
        self.assertEqual(report.stock_files_created, 329)
        self.assertEqual(report.stock_symlinks_created, 222)
        self.assertEqual(report.stock_dirs_created, 45)
        self.assertEqual(report.stock_created, 596)
        self.assertEqual(report.stock_skipped_existing, 0)
        self.assertEqual(
            report.stock_created
            + report.stock_skipped_existing
            + report.stock_skipped_protected
            + report.stock_skipped_special,
            report.stock_entries,
        )
        self.assertEqual(report.props_created_from_stock, True)
        self.assertEqual(report.default_prop_created_symlink, True)
        self.assertEqual(os.listdir(staging_base), [])
        self.assertFalse(os.path.exists(report.staging_dir))

        files, symlinks, dirs = count_tree_lstat(root)
        # Stock merge counts plus default.prop symlink/prop.default copy plus
        # two boot-compat libs and their boot-compat directory.
        self.assertEqual((files, symlinks, dirs), (332, 223, 47))
        self.assertEqual(
            (report.stock_files_created + 1 + 2,
             report.stock_symlinks_created + 1,
             report.stock_dirs_created + 1 + 1),
            (files, symlinks, dirs),
        )
        self.assertEqual(report.boot_compat_files_written, 2)
        self.assertEqual(report.boot_compat_files_unchanged, 0)

        # Protected paths from stock must not have been introduced into a
        # fresh target (AOSP creates/handles these before prepare).
        for absent in (
            "res",
            "system/bin/recovery",
            "system/etc/recovery.fstab",
        ):
            self.assertFalse(
                os.path.lexists(os.path.join(root, absent)),
                "protected stock path unexpectedly present: " + absent,
            )

        # Stock symlinks including absolute targets preserved exactly.
        self.assertEqual(os.readlink(os.path.join(root, "bin")), "/system/bin")
        self.assertEqual(os.readlink(os.path.join(root, "etc")), "/system/etc")
        self.assertEqual(os.readlink(os.path.join(root, "init")), "/system/bin/init")
        self.assertEqual(os.readlink(os.path.join(root, "default.prop")), "prop.default")
        self.assertEqual(
            os.readlink(os.path.join(root, "system/bin/ueventd")), "init"
        )
        # Module tree count matches stock (171 files under lib/modules).
        module_files = sum(
            1
            for _rel, kind, _p, _st in cpio.iter_tree(os.path.join(root, "lib/modules"))
            if kind == "file"
        )
        self.assertEqual(module_files, 171)

        # Verify every non-protected stock entry exists with the right type
        # and sample contents/hashes match; verify no unsafe path names exist.
        archive = cpio.parse_cpio_file(STOCK_CPIO)
        stock_prop_data = None
        for entry in archive.entries:
            if entry.path == "prop.default":
                stock_prop_data = entry.data
                continue
            if entry.path == "default.prop":
                continue
            if prepare_recovery.stock_is_protected(entry.path, entry.kind):
                continue
            target = os.path.join(root, entry.path)
            st = os.lstat(target)
            if entry.kind == "dir":
                self.assertTrue(stat.S_ISDIR(st.st_mode), entry.path)
            elif entry.kind == "symlink":
                self.assertTrue(stat.S_ISLNK(st.st_mode), entry.path)
                self.assertEqual(os.readlink(target), entry.link_target, entry.path)
            else:
                self.assertTrue(stat.S_ISREG(st.st_mode), entry.path)
                self.assertEqual(st.st_size, len(entry.data), entry.path)
        self.assertIsNotNone(stock_prop_data)
        # Copied stock props get the same run-14 KeyMint overrides.
        self.assertEqual(report.props_overridden, 2)
        expected_prop_data = stock_prop_data
        for old, new in (
            (
                b"ro.build.version.security_patch=2026-05-01",
                b"ro.build.version.security_patch=2026-11-01",
            ),
            (
                b"ro.vendor.build.security_patch=2026-05-01",
                b"ro.vendor.build.security_patch=2026-07-01",
            ),
        ):
            self.assertEqual(stock_prop_data.count(old), 1)
            expected_prop_data = expected_prop_data.replace(old, new)
        with open(os.path.join(root, "prop.default"), "rb") as f:
            self.assertEqual(f.read(), expected_prop_data)
        with open(os.path.join(root, "system/bin/init"), "rb") as f:
            init_bytes = f.read()
        init_entry = next(e for e in archive.entries if e.path == "system/bin/init")
        self.assertEqual(hashlib.sha256(init_bytes).hexdigest(),
                         hashlib.sha256(init_entry.data).hexdigest())
        self.assertEqual(
            stat.S_IMODE(os.lstat(os.path.join(root, "system/bin")).st_mode), 0o751
        )
        # All extracted paths are relative normalized paths under root
        # (iter_tree returns the absolute full path separately).
        root_prefix = os.path.abspath(root) + os.sep
        for rel, _kind, path, _st in cpio.iter_tree(root):
            self.assertFalse(os.path.isabs(rel))
            self.assertNotIn("..", rel.split("/"))
            self.assertEqual(rel.split("/"), [p for p in rel.split("/") if p])
            self.assertTrue(os.path.abspath(path).startswith(root_prefix))

        snapshot = tree_manifest(root)
        report2 = prepare_recovery.prepare(
            root,
            cpio_path=STOCK_CPIO,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        self.assertEqual(tree_manifest(root), snapshot)
        self.assertEqual(os.listdir(staging_base), [])
        self.assertEqual(report2.stock_created, 0)
        self.assertEqual(report2.props_appended, 0)
        self.assertEqual(report2.props_overridden, 0)
        self.assertFalse(report2.props_created_from_stock)
        self.assertFalse(report2.default_prop_created_symlink)
        self.assertGreater(report2.stock_skipped_existing, 0)
        self.assertEqual(report2.boot_compat_files_written, 0)
        self.assertEqual(report2.boot_compat_files_unchanged, 2)
        # Every non-protected entry is either newly created or reported as
        # skipped existing; pre-existing stock directories must be counted.
        self.assertEqual(report2.stock_skipped_existing, 596)
        self.assertEqual(
            report2.stock_created
            + report2.stock_skipped_existing
            + report2.stock_skipped_protected
            + report2.stock_skipped_special,
            report2.stock_entries,
        )

    def test_prepare_existing_stock_directories_counted_in_report(self):
        root = os.path.join(self.tmp, "root-preexisting-dirs")
        os.makedirs(os.path.join(root, "a/b"))
        stock_cpio = os.path.join(self.tmp, "stock-dirs.cpio")
        write_file(
            stock_cpio,
            build_cpio(
                [
                    cpio_entry("a", stat.S_IFDIR | 0o755),
                    cpio_entry("a/b", stat.S_IFDIR | 0o750),
                    cpio_entry("a/b/file.txt", stat.S_IFREG | 0o644, b"value"),
                    cpio_entry("a/new", stat.S_IFDIR | 0o755),
                    cpio_entry("top.txt", stat.S_IFREG | 0o644, b"top"),
                ]
                + boot_compat_stock_entries()
            ),
        )
        overlay = os.path.join(self.tmp, "overlay-preexisting-dirs")
        os.mkdir(overlay)
        staging_base = os.path.join(self.tmp, "staging-preexisting-dirs")
        os.mkdir(staging_base)
        report = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        self.assertEqual(report.stock_entries, 9)
        self.assertEqual(report.stock_skipped_existing, 2)
        self.assertEqual(report.stock_dirs_created, 3)
        self.assertEqual(report.stock_files_created, 4)
        self.assertEqual(report.stock_created, 7)
        self.assertEqual(
            report.stock_created
            + report.stock_skipped_existing
            + report.stock_skipped_protected
            + report.stock_skipped_special,
            report.stock_entries,
        )
        # Pre-existing directory modes remain untouched.
        self.assertEqual(
            stat.S_IMODE(os.lstat(os.path.join(root, "a/b")).st_mode), 0o755
        )
        with open(os.path.join(root, "a/b/file.txt"), "rb") as f:
            self.assertEqual(f.read(), b"value")
        self.assertEqual(os.listdir(staging_base), [])

    @unittest.skipUnless(
        os.path.isfile(PREBUILT_LZ4) and not SKIP_STOCK,
        "prebuilt/vendor_ramdisk00.lz4 not present or stock tests disabled",
    )
    def test_prepare_default_lz4_prebuilt(self):
        staging_base = os.path.join(self.tmp, "staging")
        os.mkdir(staging_base)
        root = os.path.join(self.tmp, "recovery-root-lz4")
        os.mkdir(root)
        overlay = os.path.join(self.tmp, "empty-overlay")
        os.mkdir(overlay)
        report = prepare_recovery.prepare(
            root,
            cpio_path=None,
            overlay_path=overlay,
            staging_base=staging_base,
            lz4_method="auto",
        )
        self.assertEqual(report.stock_format, "lz4-legacy")
        self.assertEqual(report.stock_entries, 1136)
        self.assertEqual(count_tree_lstat(root), (332, 223, 47))
        self.assertEqual(report.boot_compat_files_written, 2)
        self.assertEqual(report.boot_compat_files_unchanged, 0)
        self.assertEqual(os.listdir(staging_base), [])
        self.assertTrue(
            any("decoded LZ4 legacy ramdisk" in n for n in report.notes),
            report.notes,
        )

    @unittest.skipUnless(
        os.path.isfile(STOCK_CPIO) and not SKIP_STOCK,
        "stock CPIO fixture not present or stock tests disabled",
    )
    def test_extract_stock_cpio_counts_and_reference_match(self):
        dest = os.path.join(self.tmp, "stock-extracted")
        archive = cpio.parse_cpio_file(STOCK_CPIO)
        report = cpio.extract_archive(archive, dest)
        self.assertEqual(archive.report.duplicates, [])
        self.assertEqual(archive.report.skipped_specials, [])
        self.assertEqual(archive.report.hardlink_groups, 0)
        self.assertEqual(archive.report.trailing_zero_bytes, 80)
        self.assertEqual(report.files, 857)
        self.assertEqual(report.hardlinks, 0)
        self.assertEqual(report.symlinks, 223)
        self.assertEqual(report.dirs, 56)  # explicit dirs; + root = 57 on disk
        self.assertEqual(count_tree_lstat(dest), (857, 223, 57))
        self.assertEqual(
            os.readlink(os.path.join(dest, "bin")), "/system/bin"
        )
        self.assertEqual(
            os.readlink(os.path.join(dest, "system/bin/ueventd")), "init"
        )
        self.assertTrue(os.path.isfile(os.path.join(dest, "system/bin/recovery")))
        self.assertTrue(os.path.isfile(os.path.join(dest, "system/etc/recovery.fstab")))
        self.assertEqual(
            report.files + report.symlinks + report.dirs + 1, 1137
        )  # 1136 entries + destination root directory
        # Compare with the already-extracted stock reference tree when present.
        if os.path.isdir(REFERENCE_TREE):
            for rel, kind, path, st in cpio.iter_tree(REFERENCE_TREE):
                ref_path = os.path.join(dest, rel)
                self.assertTrue(os.path.lexists(ref_path), rel)
                if kind == "symlink":
                    self.assertEqual(os.readlink(ref_path), os.readlink(path), rel)
                elif kind == "file":
                    self.assertEqual(
                        os.path.getsize(ref_path), st.st_size, rel
                    )
                    self.assertEqual(
                        sha256_file(ref_path), sha256_file(path), rel
                    )
                elif kind == "dir":
                    self.assertTrue(os.path.isdir(ref_path), rel)


if __name__ == "__main__":
    unittest.main(verbosity=2)
