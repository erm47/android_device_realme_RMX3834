#!/usr/bin/env python3
"""Verify the run-8 RMX3834 diagnostic payload in a vendor_boot v4 image.

Checks:
  * VNDRBOOT v4 header geometry, bounds and cmdline token ``ignore_loglevel``;
  * non-empty RECOVERY fragment in the v4 vendor ramdisk table;
  * LZ4 decompression with ``lz4 -dc`` and newc CPIO parsing;
  * run-8 diagnostic script contract (slot offsets, snapshot kinds, required
    references and forbidden regex/state read), init rc wiring, configfs USB
    fix and recovery binary.

Usage:
    python3 tools/verify_diag_image.py <vendor_boot.img> [--summary <path>]
"""

from __future__ import annotations

import argparse
import os
import re
import stat
import struct
import subprocess
import sys
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

import extract_ramdisk as cpio  # noqa: E402

MAGIC = b"VNDRBOOT"
HEADER_VERSION = 4
HEADER_SIZE = 2128
CMDLINE_OFFSET = 28
CMDLINE_SIZE = 2048
TABLE_ENTRY_SIZE = 108
RECOVERY_TYPE = 2
VALID_PAGE_SIZES = (2048, 4096, 8192, 16384)

DIAG_SCRIPT = "system/bin/rmx3834-diag.sh"
COMMON_RC = "init.recovery.common.rc"
USB_RC = "init.recovery.usb.rc"
RECOVERY_BINARY = "system/bin/recovery"
DIAG_BEGIN = b"RMX3834_DIAG_BEGIN"
DIAG_END = b"RMX3834_DIAG_END"
LZ4_TIMEOUT_SECONDS = 120

# Run-8 raw misc slots. Accept either hex or decimal source spellings, bounded
# as whole numeric tokens so partial matches inside larger numbers do not count.
RUN8_SCRIPT_OFFSETS = (
    (0x80000, "0x80000 (524288)"),
    (0xA0000, "0xA0000 (655360)"),
    (0xC0000, "0xC0000 (786432)"),
    (0xE0000, "0xE0000 (917504)"),
)
RUN8_SCRIPT_KINDS = ("klog", "adbd", "adbd-late")
RUN8_SCRIPT_REFERENCES = (
    "logcat",
    "init.svc.adbd",
    "/sys/class/udc",
    "/config/usb_gadget/g1/UDC",
)
RUN8_BUGGY_REGEX = "^[^=]*$"
RUN8_FORBIDDEN_STATE_PATH = "/config/usb_gadget/g1/state"
_NUMERIC_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_])(0[xX][0-9A-Fa-f]+|[0-9]+)(?![A-Za-z0-9_])"
)


class VerifyError(Exception):
    """Raised when the diagnostic vendor_boot image fails verification."""


@dataclass
class Fragment:
    index: int
    size: int
    offset: int
    type: int
    name: str


@dataclass
class Header:
    page_size: int
    vendor_ramdisk_size: int
    cmdline: str
    header_size: int
    dtb_size: int
    table_size: int
    table_entry_num: int
    table_entry_size: int
    bootconfig_size: int
    vendor_ramdisk_offset: int
    dtb_offset: int
    table_offset: int
    bootconfig_offset: int


@dataclass
class VerificationResult:
    cmdline: str
    fragment: Fragment
    cpio_entries: int
    decompressed_size: int
    diag_mode: int
    diag_size: int
    recovery_mode: int
    recovery_size: int
    checks: List[str]


def _align_up(value: int, alignment: int) -> int:
    return (value + alignment - 1) // alignment * alignment


def _u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def _parse_header(data: bytes, file_size: int) -> Header:
    if file_size < HEADER_SIZE or len(data) < HEADER_SIZE:
        raise VerifyError(
            "file is too small for a vendor_boot v4 header: %d < %d bytes"
            % (file_size, HEADER_SIZE)
        )
    magic = data[0:8]
    if magic != MAGIC:
        raise VerifyError(
            "bad vendor_boot magic %r (expected %r)" % (magic, MAGIC)
        )
    version = _u32(data, 8)
    if version != HEADER_VERSION:
        raise VerifyError(
            "unsupported vendor_boot header version %d (expected %d)"
            % (version, HEADER_VERSION)
        )
    page_size = _u32(data, 12)
    if page_size not in VALID_PAGE_SIZES:
        raise VerifyError(
            "invalid page_size %d (expected one of %s)"
            % (page_size, ", ".join(str(p) for p in VALID_PAGE_SIZES))
        )
    vendor_ramdisk_size = _u32(data, 24)
    cmdline_raw = data[CMDLINE_OFFSET:CMDLINE_OFFSET + CMDLINE_SIZE]
    cmdline = cmdline_raw.split(b"\x00", 1)[0].decode("utf-8", "replace")
    header_size = _u32(data, 2096)
    if header_size != HEADER_SIZE:
        raise VerifyError(
            "invalid vendor_boot v4 header_size %d (expected %d)"
            % (header_size, HEADER_SIZE)
        )
    dtb_size = _u32(data, 2100)
    table_size = _u32(data, 2112)
    table_entry_num = _u32(data, 2116)
    table_entry_size = _u32(data, 2120)
    bootconfig_size = _u32(data, 2124)

    if table_entry_size != TABLE_ENTRY_SIZE:
        raise VerifyError(
            "invalid vendor ramdisk table entry_size %d (expected %d)"
            % (table_entry_size, TABLE_ENTRY_SIZE)
        )
    if table_size != table_entry_num * table_entry_size:
        raise VerifyError(
            "invalid vendor ramdisk table geometry: table_size=%d, "
            "entry_num=%d * entry_size=%d = %d"
            % (
                table_size,
                table_entry_num,
                table_entry_size,
                table_entry_num * table_entry_size,
            )
        )

    vendor_ramdisk_offset = _align_up(header_size, page_size)
    dtb_offset = _align_up(vendor_ramdisk_offset + vendor_ramdisk_size, page_size)
    table_offset = _align_up(dtb_offset + dtb_size, page_size)
    bootconfig_offset = _align_up(table_offset + table_size, page_size)

    sections = (
        ("vendor ramdisk", vendor_ramdisk_offset, vendor_ramdisk_size),
        ("DTB", dtb_offset, dtb_size),
        ("vendor ramdisk table", table_offset, table_size),
        ("bootconfig", bootconfig_offset, bootconfig_size),
    )
    for name, offset, size in sections:
        if offset > file_size or size > file_size - offset:
            raise VerifyError(
                "vendor_boot %s section out of bounds: offset=%d size=%d file_size=%d"
                % (name, offset, size, file_size)
            )

    return Header(
        page_size=page_size,
        vendor_ramdisk_size=vendor_ramdisk_size,
        cmdline=cmdline,
        header_size=header_size,
        dtb_size=dtb_size,
        table_size=table_size,
        table_entry_num=table_entry_num,
        table_entry_size=table_entry_size,
        bootconfig_size=bootconfig_size,
        vendor_ramdisk_offset=vendor_ramdisk_offset,
        dtb_offset=dtb_offset,
        table_offset=table_offset,
        bootconfig_offset=bootconfig_offset,
    )


def _parse_fragments(
    table: bytes, header: Header
) -> List[Fragment]:
    fragments: List[Fragment] = []
    for idx in range(header.table_entry_num):
        base = idx * header.table_entry_size
        size, offset, ramdisk_type = struct.unpack_from("<III", table, base)
        name_raw = table[base + 12:base + 44]
        name = name_raw.split(b"\x00", 1)[0].decode("utf-8", "replace")
        if offset > header.vendor_ramdisk_size or size > header.vendor_ramdisk_size - offset:
            raise VerifyError(
                "vendor ramdisk table entry %d (%r) out of bounds: "
                "offset=%d size=%d vendor_ramdisk_size=%d"
                % (idx, name, offset, size, header.vendor_ramdisk_size)
            )
        fragments.append(
            Fragment(
                index=idx,
                size=size,
                offset=offset,
                type=ramdisk_type,
                name=name,
            )
        )
    return fragments


def _select_recovery_fragment(fragments: Sequence[Fragment]) -> Fragment:
    def named_recovery(fragment: Fragment) -> bool:
        return fragment.name.strip().lower() == "recovery"

    for predicate in (
        lambda f: f.type == RECOVERY_TYPE and named_recovery(f) and f.size > 0,
        lambda f: f.type == RECOVERY_TYPE and f.size > 0,
        lambda f: named_recovery(f) and f.size > 0,
    ):
        for fragment in fragments:
            if predicate(fragment):
                return fragment
    raise VerifyError(
        "no non-empty RECOVERY fragment (type 2 or name 'recovery') "
        "found in vendor ramdisk table"
    )


def _decompress_lz4(data: bytes, fragment_size: int) -> bytes:
    try:
        proc = subprocess.run(
            ["lz4", "-dc"],
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=LZ4_TIMEOUT_SECONDS,
        )
    except FileNotFoundError:
        raise VerifyError(
            "lz4 binary not found in PATH; install lz4 to run 'lz4 -dc' "
            "on the RECOVERY fragment"
        )
    except OSError as exc:
        raise VerifyError(
            "could not run 'lz4 -dc' on the RECOVERY fragment: %s" % exc
        )
    except subprocess.TimeoutExpired:
        raise VerifyError(
            "lz4 -dc timed out after %d seconds on the RECOVERY fragment"
            % LZ4_TIMEOUT_SECONDS
        )
    if proc.returncode != 0:
        stderr = proc.stderr.decode("utf-8", "replace").strip()
        if len(stderr) > 500:
            stderr = stderr[:500] + "..."
        raise VerifyError(
            "lz4 -dc failed on RECOVERY fragment (%d bytes), exit %d: %s"
            % (fragment_size, proc.returncode, stderr or "no stderr output")
        )
    if not proc.stdout:
        raise VerifyError(
            "lz4 -dc produced empty output for RECOVERY fragment (%d bytes)"
            % fragment_size
        )
    return proc.stdout


def _entry_map(entries: Sequence[cpio.CpioEntry]) -> Dict[str, cpio.CpioEntry]:
    return {entry.path: entry for entry in entries}


def _require_regular(
    entries: Dict[str, cpio.CpioEntry], path: str, label: str
) -> cpio.CpioEntry:
    entry = entries.get(path)
    if entry is None:
        raise VerifyError("%s %r is missing from recovery CPIO" % (label, path))
    if entry.kind not in ("file", "hardlink") or not stat.S_ISREG(entry.mode):
        raise VerifyError(
            "%s %r is not a regular file (kind=%s, mode=%04o)"
            % (label, path, entry.kind, stat.S_IMODE(entry.mode))
        )
    return entry


def _decode_rc(entry: cpio.CpioEntry, path: str) -> str:
    try:
        return entry.data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise VerifyError("%s is not valid UTF-8 text: %s" % (path, exc))


def _strip_rc_comment(line: str) -> str:
    out: List[str] = []
    quote: Optional[str] = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote is not None:
            out.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < len(line):
                out.append(line[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = None
        else:
            if ch in ("'", '"'):
                quote = ch
                out.append(ch)
            elif ch == "#" and (i == 0 or line[i - 1].isspace()):
                break
            else:
                out.append(ch)
        i += 1
    return "".join(out)


def _active_rc_text(entry: cpio.CpioEntry, path: str) -> str:
    text = _decode_rc(entry, path)
    return "\n".join(_strip_rc_comment(line) for line in text.splitlines())


def _verify_common_rc(entry: cpio.CpioEntry) -> None:
    active = _active_rc_text(entry, COMMON_RC)
    required = (
        ("service rmx3834-diag", re.compile(r"(?m)^[ \t]*service[ \t]+rmx3834-diag(?:[ \t]|$)")),
        ("start rmx3834-diag", re.compile(r"(?m)^[ \t]*start[ \t]+rmx3834-diag(?:[ \t]|$)")),
        ("seclabel u:r:recovery:s0", re.compile(r"(?m)^[ \t]*seclabel[ \t]+u:r:recovery:s0(?:[ \t]|$)")),
        ("mount configfs", re.compile(r"(?m)^[ \t]*mount[ \t]+configfs(?:[ \t]|$)")),
        ("sys.usb.configfs 1", re.compile(r"\bsys\.usb\.configfs[ \t]+1\b")),
        ("functions/ffs.adb", re.compile(r"/functions/ffs\.adb(?=$|[ \t\"'])")),
    )
    missing = [label for label, pattern in required if pattern.search(active) is None]
    if missing:
        raise VerifyError(
            "%s missing required entries: %s" % (COMMON_RC, ", ".join(missing))
        )


def _verify_usb_rc(entry: cpio.CpioEntry) -> None:
    active = _active_rc_text(entry, USB_RC)
    if "/sys/class/android_usb" in active:
        raise VerifyError(
            "%s contains legacy /sys/class/android_usb reference in active configuration"
            % USB_RC
        )


def _contains_bounded_token(text: str, token: str) -> bool:
    boundary = r"A-Za-z0-9_.-"
    pattern = r"(?<![%s])%s(?![%s])" % (boundary, re.escape(token), boundary)
    return re.search(pattern, text) is not None


def _script_numeric_tokens(text: str) -> set:
    values = set()
    for match in _NUMERIC_TOKEN_RE.finditer(text):
        token = match.group(1)
        if token[:2].lower() == "0x":
            values.add(int(token, 16))
        else:
            values.add(int(token, 10))
    return values


def _verify_script_contract(text: str) -> None:
    numeric_values = _script_numeric_tokens(text)
    missing_offsets = [
        label
        for value, label in RUN8_SCRIPT_OFFSETS
        if value not in numeric_values
    ]
    if missing_offsets:
        raise VerifyError(
            "%s missing run-8 slot offset(s): %s"
            % (DIAG_SCRIPT, ", ".join(missing_offsets))
        )

    missing_kinds = [
        kind
        for kind in RUN8_SCRIPT_KINDS
        if not _contains_bounded_token(text, kind)
    ]
    if missing_kinds:
        raise VerifyError(
            "%s missing run-8 snapshot kind(s): %s"
            % (DIAG_SCRIPT, ", ".join("'%s'" % kind for kind in missing_kinds))
        )

    missing_refs = [
        ref
        for ref in RUN8_SCRIPT_REFERENCES
        if not _contains_bounded_token(text, ref)
    ]
    if missing_refs:
        raise VerifyError(
            "%s missing run-8 diagnostic reference(s): %s"
            % (DIAG_SCRIPT, ", ".join(repr(ref) for ref in missing_refs))
        )

    if RUN8_BUGGY_REGEX in text:
        raise VerifyError(
            "%s contains forbidden buggy regex %r"
            % (DIAG_SCRIPT, RUN8_BUGGY_REGEX)
        )
    if RUN8_FORBIDDEN_STATE_PATH in text:
        raise VerifyError(
            "%s must not read %s (run-8 uses the g1 UDC and /sys/class/udc)"
            % (DIAG_SCRIPT, RUN8_FORBIDDEN_STATE_PATH)
        )


def _verify_script(entry: cpio.CpioEntry) -> None:
    if not entry.data:
        raise VerifyError("%s is empty" % DIAG_SCRIPT)
    mode = stat.S_IMODE(entry.mode)
    if (mode & 0o111) != 0o111:
        raise VerifyError(
            "%s is not executable: mode %04o (need all exec bits 0111, expected 0755)"
            % (DIAG_SCRIPT, mode)
        )
    missing = [
        marker.decode("ascii")
        for marker in (DIAG_BEGIN, DIAG_END)
        if marker not in entry.data
    ]
    if missing:
        raise VerifyError(
            "%s missing marker(s): %s" % (DIAG_SCRIPT, ", ".join(missing))
        )
    try:
        text = entry.data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise VerifyError("%s is not valid UTF-8 text: %s" % (DIAG_SCRIPT, exc))
    _verify_script_contract(text)


def verify_image(path: str) -> VerificationResult:
    try:
        file_size = os.path.getsize(path)
        with open(path, "rb") as f:
            header_data = f.read(HEADER_SIZE)
            header = _parse_header(header_data, file_size)
            if "ignore_loglevel" not in header.cmdline.split():
                raise VerifyError(
                    "vendor_boot header cmdline missing exact token ignore_loglevel "
                    "(got: %r)" % header.cmdline
                )
            f.seek(header.table_offset)
            table = f.read(header.table_size)
            if len(table) != header.table_size:
                raise VerifyError(
                    "short read of vendor ramdisk table: %d < %d bytes"
                    % (len(table), header.table_size)
                )
            fragments = _parse_fragments(table, header)
            fragment = _select_recovery_fragment(fragments)
            f.seek(header.vendor_ramdisk_offset + fragment.offset)
            compressed = f.read(fragment.size)
            if len(compressed) != fragment.size:
                raise VerifyError(
                    "short read of RECOVERY fragment: %d < %d bytes"
                    % (len(compressed), fragment.size)
                )
    except VerifyError:
        raise
    except OSError as exc:
        raise VerifyError("cannot read %s: %s" % (path, exc))

    decompressed = _decompress_lz4(compressed, fragment.size)
    try:
        archive = cpio.parse_cpio(decompressed)
    except cpio.CpioError as exc:
        raise VerifyError("RECOVERY fragment CPIO parse failed: %s" % exc)

    entries = _entry_map(archive.entries)
    script = _require_regular(entries, DIAG_SCRIPT, "diag script")
    _verify_script(script)
    common = _require_regular(entries, COMMON_RC, "init rc")
    _verify_common_rc(common)
    usb = _require_regular(entries, USB_RC, "init rc")
    _verify_usb_rc(usb)
    recovery = _require_regular(entries, RECOVERY_BINARY, "recovery binary")
    recovery_mode = stat.S_IMODE(recovery.mode)
    if (recovery_mode & 0o111) == 0:
        raise VerifyError(
            "%s is not executable: mode %04o" % (RECOVERY_BINARY, recovery_mode)
        )

    diag_mode = stat.S_IMODE(script.mode)
    checks = [
        "vendor_boot v4 header geometry and bounds valid "
        "(page_size=%d, header_size=%d, table=%dx%d)"
        % (
            header.page_size,
            header.header_size,
            header.table_entry_num,
            header.table_entry_size,
        ),
        "header cmdline contains exact token ignore_loglevel",
        "RECOVERY fragment selected from table "
        "(index=%d, type=%d, name=%r)" % (fragment.index, fragment.type, fragment.name),
        "LZ4 decompression succeeded (%d compressed -> %d decompressed bytes)"
        % (fragment.size, len(decompressed)),
        "newc CPIO parsed (%d entries, TRAILER!!! present)" % len(archive.entries),
        "%s regular, mode %04o, size %d bytes, markers RMX3834_DIAG_BEGIN/"
        "RMX3834_DIAG_END present" % (DIAG_SCRIPT, diag_mode, len(script.data)),
        "%s run-8 contract valid (offsets 0x80000/0xA0000/0xC0000/0xE0000, "
        "kinds klog/adbd/adbd-late, references logcat, init.svc.adbd, "
        "/sys/class/udc and /config/usb_gadget/g1/UDC, no buggy regex or "
        "g1/state)" % DIAG_SCRIPT,
        "%s retains diag service/start/seclabel and configfs USB setup" % COMMON_RC,
        "%s exists with no active legacy /sys/class/android_usb references" % USB_RC,
        "%s regular executable (mode %04o)" % (RECOVERY_BINARY, recovery_mode),
    ]
    return VerificationResult(
        cmdline=header.cmdline,
        fragment=fragment,
        cpio_entries=len(archive.entries),
        decompressed_size=len(decompressed),
        diag_mode=diag_mode,
        diag_size=len(script.data),
        recovery_mode=recovery_mode,
        recovery_size=len(recovery.data),
        checks=checks,
    )


def format_summary(result: VerificationResult) -> str:
    lines = [
        "PASS: RMX3834 run-8 diagnostic vendor_boot image verified",
        "cmdline: %s" % result.cmdline,
        "recovery fragment: size=%d bytes (offset=%d, type=%d, name=%s, "
        "decompressed=%d bytes)"
        % (
            result.fragment.size,
            result.fragment.offset,
            result.fragment.type,
            result.fragment.name,
            result.decompressed_size,
        ),
        "diag script: mode=%04o size=%d bytes (path=%s)"
        % (result.diag_mode, result.diag_size, DIAG_SCRIPT),
        "checks passed: %d/%d" % (len(result.checks), len(result.checks)),
    ]
    return "\n".join(lines) + "\n"


def _write_summary(path: str, text: str) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    try:
        os.makedirs(parent, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    except OSError as exc:
        raise VerifyError("cannot write summary %s: %s" % (path, exc))


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="verify_diag_image.py",
        description="Verify the run-8 RMX3834 diagnostic payload in a vendor_boot v4 image.",
    )
    parser.add_argument("vendor_boot", help="path to vendor_boot.img")
    parser.add_argument(
        "--summary",
        metavar="PATH",
        help="write the PASS summary text to PATH (parent directories are created)",
    )
    args = parser.parse_args(argv)
    try:
        result = verify_image(args.vendor_boot)
        summary = format_summary(result)
        if args.summary:
            _write_summary(args.summary, summary)
    except VerifyError as exc:
        print("FAIL: %s" % exc, file=sys.stderr)
        return 1
    print(summary, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
