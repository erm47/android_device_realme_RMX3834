#!/usr/bin/env python3
"""Tests for tools/verify_diag_image.py and overlay mode preservation.

Synthetic tiny vendor_boot v4 images are built in temporary directories.
LZ4-dependent tests skip cleanly when the ``lz4`` CLI is not on PATH.
"""

from __future__ import annotations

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

import prepare_recovery  # noqa: E402

VERIFY_TOOL = os.path.join(TOOLS_DIR, "verify_diag_image.py")
LZ4 = shutil.which("lz4")
HAVE_LZ4 = LZ4 is not None

DEFAULT_CMDLINE = "console=ttyS1,115200n8 ignore_loglevel bootconfig bootconfig"
DIAG_SCRIPT_DATA = (
    b"#!/system/bin/sh\n"
    b"# RMX3834_DIAG_BEGIN\n"
    b"echo diagnostic\n"
    b"# RMX3834_DIAG_END\n"
)
COMMON_RC_TEXT = """# synthetic recovery rc
on init
    mount configfs none /config
    mkdir /config/usb_gadget/g1/functions/ffs.adb 0770 shell shell
    setprop sys.usb.configfs 1

service rmx3834-diag /system/bin/rmx3834-diag.sh
    user root
    group root
    seclabel u:r:recovery:s0
    oneshot

on boot
    start rmx3834-diag
"""
USB_RC_TEXT = """# Replaces legacy /sys/class/android_usb/android0 interface in a comment.
on property:sys.usb.config=sideload
    start adbd
"""


def cpio_entry(name: str, mode: int, data: bytes) -> bytes:
    name_b = name.encode("utf-8") + b"\0"
    fields = [0, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(name_b), 0]
    out = bytearray(b"070701")
    for value in fields:
        out += ("%08x" % (value & 0xFFFFFFFF)).encode("ascii")
    out += name_b
    while len(out) % 4:
        out.append(0)
    out += data
    while len(out) % 4:
        out.append(0)
    return bytes(out)


def build_cpio(entries) -> bytes:
    body = b"".join(entries)
    trailer = cpio_entry("TRAILER!!!", 0, b"")
    return body + trailer + b"\0" * 8


def make_diag_cpio(
    *,
    script_mode: int = 0o755,
    script_data: bytes = DIAG_SCRIPT_DATA,
    include_script: bool = True,
    common_rc_text: str = COMMON_RC_TEXT,
    usb_rc_text: str = USB_RC_TEXT,
    include_usb_rc: bool = True,
    recovery_data: bytes = b"synthetic-recovery-binary",
) -> bytes:
    entries = []
    if include_script:
        entries.append(
            cpio_entry(
                "./system/bin/rmx3834-diag.sh",
                stat.S_IFREG | script_mode,
                script_data,
            )
        )
    entries.append(
        cpio_entry(
            "./init.recovery.common.rc",
            stat.S_IFREG | 0o644,
            common_rc_text.encode("utf-8"),
        )
    )
    if include_usb_rc:
        entries.append(
            cpio_entry(
                "./init.recovery.usb.rc",
                stat.S_IFREG | 0o644,
                usb_rc_text.encode("utf-8"),
            )
        )
    entries.append(
        cpio_entry(
            "./system/bin/recovery",
            stat.S_IFREG | 0o755,
            recovery_data,
        )
    )
    entries.append(
        cpio_entry(
            "./init",
            stat.S_IFLNK | 0o777,
            b"/system/bin/init",
        )
    )
    return build_cpio(entries)


def lz4_compress_legacy(data: bytes) -> bytes:
    if not HAVE_LZ4:
        raise unittest.SkipTest("lz4 binary unavailable")
    result = subprocess.run(
        [LZ4, "-l", "-c"],
        input=data,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if result.returncode != 0:
        raise AssertionError(
            "lz4 -l -c failed: %s" % result.stderr.decode("utf-8", "replace")
        )
    return result.stdout


def _pad(data: bytes, alignment: int) -> bytes:
    rem = len(data) % alignment
    if rem == 0:
        return data
    return data + b"\0" * (alignment - rem)


def build_vendor_boot(
    recovery_ramdisk: bytes,
    *,
    cmdline: str = DEFAULT_CMDLINE,
    page_size: int = 4096,
    version: int = 4,
    magic: bytes = b"VNDRBOOT",
    header_size: int = 2128,
    table_entry_size: int = 108,
    fragments=None,
    dtb: bytes = b"\xd0\x0d\xfe\xed",
    bootconfig: bytes = b"androidboot.hardware=ums9230_hulk\n",
) -> bytes:
    if fragments is None:
        fragments = [
            (1, "", b"plat"),
            (2, "recovery", recovery_ramdisk),
        ]
    ramdisk_bytes = b"".join(data for _typ, _name, data in fragments)
    table_parts = []
    offset = 0
    for ramdisk_type, name, data in fragments:
        name_b = name.encode("utf-8")[:32].ljust(32, b"\0")
        table_parts.append(
            struct.pack(
                "<III32s16I",
                len(data),
                offset,
                ramdisk_type,
                name_b,
                *([0] * 16),
            )
        )
        offset += len(data)
    table = b"".join(table_parts)

    header = bytearray(2128)
    header[0:8] = magic
    struct.pack_into("<I", header, 8, version)
    struct.pack_into("<I", header, 12, page_size)
    struct.pack_into("<I", header, 16, 0x00008000)
    struct.pack_into("<I", header, 20, 0x05400000)
    struct.pack_into("<I", header, 24, len(ramdisk_bytes))
    cmdline_b = cmdline.encode("utf-8")
    if len(cmdline_b) > 2048:
        raise AssertionError("synthetic cmdline too long")
    header[28:28 + len(cmdline_b)] = cmdline_b
    struct.pack_into("<I", header, 2076, 0x00000100)
    header[2080:2080 + 8] = b"RMX3834\0"
    struct.pack_into("<I", header, 2096, header_size)
    struct.pack_into("<I", header, 2100, len(dtb))
    struct.pack_into("<Q", header, 2104, 0x01F00000)
    struct.pack_into("<I", header, 2112, len(table))
    struct.pack_into("<I", header, 2116, len(fragments))
    struct.pack_into("<I", header, 2120, table_entry_size)
    struct.pack_into("<I", header, 2124, len(bootconfig))

    out = bytearray()
    out += _pad(bytes(header), page_size)
    out += _pad(ramdisk_bytes, page_size)
    out += _pad(dtb, page_size)
    out += _pad(table, page_size)
    out += _pad(bootconfig, page_size)
    return bytes(out)


class VerifyDiagImageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rmx3834-verify-diag-")

    def tearDown(self):
        prepare_recovery.cleanup_tree(self.tmp)

    def write_image(self, data: bytes, name: str = "vendor_boot.img") -> str:
        path = os.path.join(self.tmp, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def build_diag_image(self, **cpio_kwargs) -> bytes:
        cpio_data = make_diag_cpio(**cpio_kwargs)
        compressed = lz4_compress_legacy(cpio_data)
        return build_vendor_boot(compressed)

    def run_verify(self, image_path: str, summary_path=None, env=None):
        args = [sys.executable, VERIFY_TOOL, image_path]
        if summary_path is not None:
            args += ["--summary", summary_path]
        return subprocess.run(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )

    def assert_fails_with(self, image_path: str, expected_substring: str):
        result = self.run_verify(image_path)
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, msg=combined)
        self.assertIn("FAIL", combined)
        self.assertIn(expected_substring, combined)
        return result

    def test_missing_ignore_loglevel_fails_without_lz4(self):
        # Header cmdline validation happens before fragment decompression.
        for cmdline in (
            "console=ttyS1,115200n8 bootconfig bootconfig",
            "console=ttyS1,115200n8 not_ignore_loglevel bootconfig",
            "console=ttyS1,115200n8 ignore_loglevel=1 bootconfig",
        ):
            with self.subTest(cmdline=cmdline):
                image = build_vendor_boot(
                    b"not-lz4-and-never-decompressed",
                    cmdline=cmdline,
                )
                path = self.write_image(image)
                self.assert_fails_with(path, "ignore_loglevel")

    def test_missing_lz4_binary_fails_clearly(self):
        image = build_vendor_boot(b"not-lz4-payload")
        path = self.write_image(image)
        empty_path = os.path.join(self.tmp, "empty-path")
        os.mkdir(empty_path)
        env = dict(os.environ)
        env["PATH"] = empty_path
        result = self.run_verify(path, env=env)
        combined = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, msg=combined)
        self.assertIn("FAIL", combined)
        self.assertIn("lz4 binary not found", combined)

    def test_missing_recovery_fragment_fails_before_lz4(self):
        image = build_vendor_boot(
            b"",
            fragments=[
                (1, "vendor_ramdisk00", b"plat"),
                (2, "recovery", b""),
            ],
        )
        path = self.write_image(image)
        self.assert_fails_with(path, "no non-empty RECOVERY fragment")

    def test_invalid_header_and_table_geometry_fail(self):
        dummy = b"fragment-not-used"
        truncated = build_vendor_boot(dummy)[:4096]
        cases = {
            "bad_magic": (
                build_vendor_boot(dummy, magic=b"ANDROID!"),
                "magic",
            ),
            "wrong_version": (
                build_vendor_boot(dummy, version=3),
                "version",
            ),
            "bad_page_size": (
                build_vendor_boot(dummy, page_size=1024),
                "page_size",
            ),
            "bad_header_size": (
                build_vendor_boot(dummy, header_size=2112),
                "header_size",
            ),
            "bad_table_entry_size": (
                build_vendor_boot(dummy, table_entry_size=96),
                "entry_size",
            ),
            "truncated_sections": (
                truncated,
                "out of bounds",
            ),
        }
        for name, (image, expected) in cases.items():
            with self.subTest(case=name):
                path = self.write_image(image, name + ".img")
                self.assert_fails_with(path, expected)

    def test_table_size_mismatch_fails(self):
        image = bytearray(build_vendor_boot(b"fragment-not-used"))
        struct.pack_into("<I", image, 2112, 0)
        path = self.write_image(bytes(image), "table-size-mismatch.img")
        self.assert_fails_with(path, "table geometry")

    @unittest.skipUnless(HAVE_LZ4, "lz4 binary unavailable")
    def test_valid_synthetic_image_passes_and_writes_summary(self):
        compressed = lz4_compress_legacy(make_diag_cpio())
        image = build_vendor_boot(compressed)
        path = self.write_image(image)
        summary_path = os.path.join(self.tmp, "nested", "out", "summary.txt")
        result = self.run_verify(path, summary_path=summary_path)
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        self.assertTrue(result.stdout.startswith("PASS:"))
        self.assertEqual(result.stderr, "")
        self.assertIn("cmdline: " + DEFAULT_CMDLINE, result.stdout)
        self.assertIn(
            "recovery fragment: size=%d bytes" % len(compressed), result.stdout
        )
        self.assertIn("type=2", result.stdout)
        self.assertIn("name=recovery", result.stdout)
        self.assertIn(
            "diag script: mode=0755 size=%d bytes" % len(DIAG_SCRIPT_DATA),
            result.stdout,
        )
        self.assertIn("checks passed: 9/9", result.stdout)
        self.assertTrue(os.path.isfile(summary_path))
        with open(summary_path, "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), result.stdout)

    @unittest.skipUnless(HAVE_LZ4, "lz4 binary unavailable")
    def test_named_recovery_fragment_fallback_passes(self):
        compressed = lz4_compress_legacy(make_diag_cpio())
        image = build_vendor_boot(
            compressed,
            fragments=[
                (1, "platform", b"plat"),
                (0, "recovery", compressed),
            ],
        )
        path = self.write_image(image)
        result = self.run_verify(path)
        self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
        self.assertIn("type=0, name=recovery", result.stdout)

    @unittest.skipUnless(HAVE_LZ4, "lz4 binary unavailable")
    def test_invalid_lz4_fragment_fails(self):
        image = build_vendor_boot(b"not-an-lz4-frame")
        path = self.write_image(image)
        self.assert_fails_with(path, "lz4 -dc failed")

    @unittest.skipUnless(HAVE_LZ4, "lz4 binary unavailable")
    def test_diag_script_empty_fails(self):
        path = self.write_image(self.build_diag_image(script_data=b""))
        self.assert_fails_with(path, "is empty")

    @unittest.skipUnless(HAVE_LZ4, "lz4 binary unavailable")
    def test_diag_script_non_executable_fails(self):
        path = self.write_image(self.build_diag_image(script_mode=0o644))
        self.assert_fails_with(path, "not executable")
        result = self.run_verify(path)
        self.assertIn("0644", result.stderr)

    @unittest.skipUnless(HAVE_LZ4, "lz4 binary unavailable")
    def test_missing_marker_fails(self):
        bad_script = DIAG_SCRIPT_DATA.replace(
            b"RMX3834_DIAG_END", b"RMX3834_DIAG_MISSING"
        )
        path = self.write_image(self.build_diag_image(script_data=bad_script))
        self.assert_fails_with(path, "RMX3834_DIAG_END")

    @unittest.skipUnless(HAVE_LZ4, "lz4 binary unavailable")
    def test_missing_diag_script_fails(self):
        path = self.write_image(self.build_diag_image(include_script=False))
        self.assert_fails_with(path, "system/bin/rmx3834-diag.sh")

    @unittest.skipUnless(HAVE_LZ4, "lz4 binary unavailable")
    def test_missing_diag_service_fails(self):
        bad_rc = "\n".join(
            line for line in COMMON_RC_TEXT.splitlines()
            if not line.lstrip().startswith("service ")
        )
        path = self.write_image(self.build_diag_image(common_rc_text=bad_rc))
        self.assert_fails_with(path, "service rmx3834-diag")

    @unittest.skipUnless(HAVE_LZ4, "lz4 binary unavailable")
    def test_commented_diag_service_fails(self):
        commented_rc = "\n".join(
            ("# " + line) if line.lstrip().startswith("service ") else line
            for line in COMMON_RC_TEXT.splitlines()
        )
        path = self.write_image(self.build_diag_image(common_rc_text=commented_rc))
        self.assert_fails_with(path, "service rmx3834-diag")

    @unittest.skipUnless(HAVE_LZ4, "lz4 binary unavailable")
    def test_missing_usb_rc_fails(self):
        path = self.write_image(self.build_diag_image(include_usb_rc=False))
        self.assert_fails_with(path, "init.recovery.usb.rc")

    @unittest.skipUnless(HAVE_LZ4, "lz4 binary unavailable")
    def test_legacy_android_usb_reference_fails(self):
        bad_usb = USB_RC_TEXT + (
            "on property:sys.usb.config=adb\n"
            "    write /sys/class/android_usb/android0/enable 0\n"
        )
        path = self.write_image(self.build_diag_image(usb_rc_text=bad_usb))
        self.assert_fails_with(path, "/sys/class/android_usb")


class PrepareOverlayModeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rmx3834-overlay-mode-")

    def tearDown(self):
        prepare_recovery.cleanup_tree(self.tmp)

    def test_diag_script_copy_preserves_0755(self):
        stock_cpio = os.path.join(self.tmp, "stock.cpio")
        with open(stock_cpio, "wb") as f:
            f.write(build_cpio([]))
        overlay = os.path.join(self.tmp, "overlay")
        script_rel = "system/bin/rmx3834-diag.sh"
        script_path = os.path.join(overlay, script_rel)
        os.makedirs(os.path.dirname(script_path))
        with open(script_path, "wb") as f:
            f.write(DIAG_SCRIPT_DATA)
        os.chmod(script_path, 0o755)
        root = os.path.join(self.tmp, "root")
        staging_base = os.path.join(self.tmp, "staging")
        os.mkdir(staging_base)
        report = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        target = os.path.join(root, script_rel)
        self.assertTrue(os.path.isfile(target))
        self.assertEqual(stat.S_IMODE(os.lstat(target).st_mode), 0o755)
        with open(target, "rb") as f:
            self.assertEqual(f.read(), DIAG_SCRIPT_DATA)
        self.assertEqual(report.overlay_applied, 1)
        self.assertEqual(os.listdir(staging_base), [])

        # Existing target with identical content but a non-executable mode is
        # corrected in place by the matching-content branch.
        os.chmod(target, 0o644)
        report2 = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        self.assertEqual(report2.overlay_applied, 1)
        self.assertEqual(stat.S_IMODE(os.lstat(target).st_mode), 0o755)
        report3 = prepare_recovery.prepare(
            root,
            cpio_path=stock_cpio,
            overlay_path=overlay,
            staging_base=staging_base,
        )
        self.assertEqual(report3.overlay_applied, 0)
        self.assertEqual(report3.overlay_unchanged, 1)
        self.assertEqual(os.listdir(staging_base), [])


if __name__ == "__main__":
    unittest.main()
