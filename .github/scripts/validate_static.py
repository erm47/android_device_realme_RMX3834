#!/usr/bin/env python3
"""Static validation for the RMX3834 OrangeFox device tree.

This script is deliberately stdlib-only and works with Python 3.8+ so it can
run in a lightweight GitHub Actions job without installing packages.  It
checks repository structure, prebuilt integrity, locked BoardConfig values,
stale/unsafe reference leftovers, recovery fstab/flags, XML/JSON parsing and
basic init .rc sanity.

It does NOT build Android or test the recovery on a device.  Where the stock
ramdisk export shows up in an import, that import is treated as known stock
content rather than a missing overlay file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Set, Tuple

# ---------------------------------------------------------------------------
# Expected device tree data

PREBUILTS: Tuple[Tuple[str, int, str], ...] = (
    (
        "prebuilt/kernel",
        49789440,
        "4b5ada58b94859957b53ef27f26954aca4fd3d2d4f27127ee7a9d69778685382",
    ),
    (
        "prebuilt/dtb/ums9230_hulk.dtb",
        134558,
        "44903d3728064d3953a8c41e1ad93202b28ad61896a5270b5fb1bbf6a28268bb",
    ),
    (
        "prebuilt/dtbo.img",
        2397623,
        "890089e188e141477e9e2b077b70c8428ef9ee97b6447d2722f477c5f10ff0cb",
    ),
    (
        "prebuilt/vendor_ramdisk00.lz4",
        36105869,
        "2f87cd4f82742386470f790d9f2b9a4d74c2b7221ad421d5286be9e9af58053c",
    ),
)

REQUIRED_FILES: Tuple[str, ...] = (
    "AndroidProducts.mk",
    "Android.mk",
    "BoardConfig.mk",
    "device.mk",
    "twrp_RMX3834.mk",
    "fox_RMX3834.mk",
    "vendorsetup.sh",
    "system.prop",
    "prebuilt/kernel",
    "prebuilt/dtb/ums9230_hulk.dtb",
    "prebuilt/dtbo.img",
    "prebuilt/vendor_ramdisk00.lz4",
    "tools/lz4_legacy.py",
    "tools/extract_ramdisk.py",
    "tools/prepare_recovery.py",
    "tools/prepare_recovery.sh",
    "recovery/root/system/etc/recovery.fstab",
    "recovery/root/system/etc/twrp.flags",
    ".github/workflows/validate.yml",
    ".github/workflows/build-orangefox.yml",
    ".github/scripts/validate_static.py",
    "README.md",
)

# The tree is expected to carry these too, but a guarded CI workflow tolerates
# their absence.  Report them as warnings instead of hard errors.
EXPECTED_OPTIONAL_FILES: Tuple[str, ...] = (
    "Android.bp",
    "issue_atomic/graphics_drm.cpp",
    "proprietary-files.txt",
)

# Stock logical partitions in the recovery ramdisk's stock AOSP fstab (and
# therefore in the overlay fstab/twrp.flags).  Stock metadata has all seven.
LOGICAL_PARTITIONS: Tuple[str, ...] = (
    "system",
    "system_ext",
    "vendor",
    "odm",
    "product",
    "vendor_dlkm",
    "system_dlkm",
)

# AOSP 12.1 build/make/core/config.mk valid_super_partition_list.  system_dlkm
# is a stock partition, but AOSP 12.1 hard-errors if it is listed in
# BOARD_<GROUP>_PARTITION_LIST; it is intentionally excluded from the fox_12.1
# dynamic-partition group list.  Future AOSP 15/crDroid work can include it.
AOSP121_VALID_SUPER_PARTITION_LIST: Set[str] = {
    "system",
    "vendor",
    "product",
    "system_ext",
    "odm",
    "vendor_dlkm",
    "odm_dlkm",
}

# The six stock logical partitions that fox_12.1's super group must cover.
# odm_dlkm is accepted as an optional AOSP 12.1-valid token; system_dlkm is not.
FOX121_REQUIRED_GROUP_PARTITIONS: Tuple[str, ...] = (
    "system",
    "system_ext",
    "vendor",
    "odm",
    "product",
    "vendor_dlkm",
)

# Imports that exist in the stock RMX3834 recovery ramdisk (or in the stock
# ueventd.rc, whose vendor/odm imports are intentionally not present in the
# ramdisk).  Overlay imports additionally resolve against recovery/root.
KNOWN_STOCK_IMPORTS: Set[str] = {
    "/init.recovery.common.rc",
    "/system/etc/ueventd.rc",
    "/system/etc/init/hw/init.rc",
    "/system/etc/init/android.hardware.boot-service.default_recovery.rc",
    "/system/etc/init/servicemanager.recovery.rc",
    "/system/etc/init/vendor.sprd.hardware.boot-service.default_recovery.rc",
    "/vendor/etc/ueventd.rc",
    "/odm/etc/ueventd.rc",
    # Stock top-level board ueventd files.
    "/ueventd.uis7863_6h10_go.rc",
    "/ueventd.uis7863_6h10.rc",
    "/ueventd.uis7865_6h10_go.rc",
    "/ueventd.uis7865_6h10.rc",
    "/ueventd.ums9230_14c10_go.rc",
    "/ueventd.ums9230_1h10_go.rc",
    "/ueventd.ums9230_1h10.rc",
    "/ueventd.ums9230_4h10_go.rc",
    "/ueventd.ums9230_4h10.rc",
    "/ueventd.ums9230_6h10_go.rc",
    "/ueventd.ums9230_6h10.rc",
    "/ueventd.ums9230_dhaka_go.rc",
    "/ueventd.ums9230_dhaka.rc",
    "/ueventd.ums9230_hulk.rc",
    "/ueventd.ums9230_hulkU.rc",
    "/ueventd.ums9230_latte.rc",
}

# Banned/stale tokens.  These are only searched in build and overlay files
# after comments have been stripped; README/HANDOFF/docs are intentionally not
# scanned so explanations of old reference values remain allowed.
BANNED_PATTERNS: Tuple[Tuple[str, re.Pattern, str], ...] = (
    (
        "9126805504",
        re.compile(r"9126805504"),
        "stale super size 9126805504 (stock RMX3834 super is 8388608000)",
    ),
    (
        "9126611200",
        re.compile(r"9126611200"),
        "stale dynamic-partition group size 9126611200",
    ),
    (
        "BOARD_PAGE_SIZE",
        re.compile(r"\bBOARD_PAGE_SIZE\b"),
        "stale BOARD_PAGE_SIZE (AOSP uses BOARD_KERNEL_PAGESIZE)",
    ),
    (
        "dtbo_idx=15",
        re.compile(r"(?i)\bdtbo_idx\s*=\s*15\b"),
        "stale dtbo_idx=15 (locked bootconfig uses dtbo_idx=0)",
    ),
    (
        "04E8",
        re.compile(r"(?i)04e8"),
        "stale Samsung-style 04E8 USB ID",
    ),
    (
        "OF_DEFAULT_*",
        re.compile(r"\bOF_DEFAULT_[A-Za-z0-9_]*"),
        "unverified OF_DEFAULT_* OrangeFox variable",
    ),
)

MAKE_ASSIGN_RE = re.compile(
    r"^\s*(?:(?:export|override|private)\s+)*"
    r"([A-Za-z0-9_.-]+)\s*(:::=|::=|:=|\+=|\?=|=)\s*(.*)$"
)
SERVICE_RE = re.compile(r"^\s*service\s+(\S+)(?:\s+(.*))?$")
IMPORT_RE = re.compile(r"^\s*import\s+(.*)$")
SERVICE_NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.@-]*$")


class Report:
    def __init__(self) -> None:
        self.passed = 0
        self.failures: List[str] = []
        self.warnings: List[str] = []

    def ok(self, message: str) -> None:
        self.passed += 1
        print("[PASS] %s" % message)

    def fail(self, message: str) -> None:
        self.failures.append(message)
        print("[FAIL] %s" % message)

    def warn(self, message: str) -> None:
        self.warnings.append(message)
        print("[WARN] %s" % message)

    def info(self, message: str) -> None:
        print("[INFO] %s" % message)

    def check(self, condition: bool, ok_message: str, fail_message: str) -> bool:
        if condition:
            self.ok(ok_message)
            return True
        self.fail(fail_message)
        return False


class VarAssignment:
    def __init__(self, name: str, op: str, value: str, rel: str, line: int) -> None:
        self.name = name
        self.op = op
        self.value = value
        self.rel = rel
        self.line = line

    def where(self) -> str:
        return "%s:%d" % (self.rel, self.line)

    def clean_value(self) -> str:
        return clean_value(self.value)


# ---------------------------------------------------------------------------
# Helpers


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def read_text_safe(path: Path) -> Optional[str]:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in data[:8192]:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("utf-8", errors="replace")


def clean_value(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1].strip()
    return value


def parse_int_value(value: str) -> Optional[int]:
    text = clean_value(value).replace("_", "")
    if not text or "$" in text:
        return None
    try:
        return int(text, 0)
    except ValueError:
        try:
            return int(text, 10)
        except ValueError:
            return None


def strip_line_comment(line: str, make_style: bool) -> str:
    """Remove a comment from one line while respecting quotes for shell/rc."""
    if make_style:
        # Make comments start at an unescaped '#' anywhere on the line.
        out: List[str] = []
        i = 0
        while i < len(line):
            ch = line[i]
            if ch == "\\" and i + 1 < len(line) and line[i + 1] == "#":
                out.append("#")
                i += 2
                continue
            if ch == "#":
                break
            out.append(ch)
            i += 1
        return "".join(out)

    out = []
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


def scan_lines(path: Path, make_style: bool) -> Iterator[Tuple[int, str]]:
    text = read_text_safe(path)
    if text is None:
        return
    for number, raw in enumerate(text.splitlines(), 1):
        yield number, strip_line_comment(raw, make_style)


def make_logical_lines(text: str) -> Iterator[Tuple[int, str]]:
    """Yield (starting line number, comment-stripped logical make line)."""
    buffer = ""
    start_line = 0
    for number, raw in enumerate(text.splitlines(), 1):
        stripped = strip_line_comment(raw, True).rstrip()
        if not buffer:
            start_line = number
        if stripped.endswith("\\"):
            buffer += stripped[:-1] + " "
            continue
        buffer += stripped
        if buffer.strip():
            yield start_line, buffer
        buffer = ""
    if buffer.strip():
        yield start_line, buffer


def parse_make_files(root: Path) -> Tuple[Dict[str, List[VarAssignment]], List[str]]:
    assignments: Dict[str, List[VarAssignment]] = {}
    files: List[str] = []
    make_files = sorted(root.glob("*.mk"))
    for path in make_files:
        text = read_text_safe(path)
        if text is None:
            continue
        rel = path.name
        files.append(rel)
        for line_no, line in make_logical_lines(text):
            match = MAKE_ASSIGN_RE.match(line)
            if not match:
                continue
            name, op, value = match.group(1), match.group(2), match.group(3).strip()
            assignments.setdefault(name, []).append(
                VarAssignment(name, op, value, rel, line_no)
            )
    return assignments, files


def values_of(
    assignments: Dict[str, List[VarAssignment]], name: str
) -> List[VarAssignment]:
    return assignments.get(name, [])


def describe_values(entries: Sequence[VarAssignment]) -> str:
    if not entries:
        return "<unset>"
    return ", ".join(
        "%s=%r (%s)" % (entry.name, entry.clean_value(), entry.where())
        for entry in entries
    )


def check_expected_literal(
    report: Report,
    assignments: Dict[str, List[VarAssignment]],
    name: str,
    expected: str,
    description: str,
    *,
    require_all_literals: bool = True,
) -> None:
    entries = values_of(assignments, name)
    if not entries:
        report.fail("%s: %s is not set in root makefiles" % (description, name))
        return
    literals = [e for e in entries if "$" not in e.clean_value()]
    if not literals:
        report.fail(
            "%s: %s has no literal assignment (%s)"
            % (description, name, describe_values(entries))
        )
        return
    matches = [e for e in literals if e.clean_value() == expected]
    mismatches = [e for e in literals if e.clean_value() != expected]
    if mismatches and require_all_literals:
        report.fail(
            "%s: %s expected %r, found %s"
            % (description, name, expected, describe_values(entries))
        )
    elif not matches:
        report.fail(
            "%s: %s expected %r, found %s"
            % (description, name, expected, describe_values(entries))
        )
    else:
        report.ok("%s: %s := %s" % (description, name, expected))


def check_numeric_var(
    report: Report,
    assignments: Dict[str, List[VarAssignment]],
    name: str,
    expected: Optional[int],
    description: str,
    *,
    require: bool = True,
    max_value: Optional[int] = None,
) -> None:
    entries = values_of(assignments, name)
    if not entries:
        if require:
            report.fail("%s: %s is not set in root makefiles" % (description, name))
        return
    parsed: List[Tuple[VarAssignment, Optional[int]]] = [
        (entry, parse_int_value(entry.value)) for entry in entries
    ]
    unresolved = [entry for entry, value in parsed if value is None]
    if unresolved and all(value is None for _, value in parsed):
        report.fail(
            "%s: %s has no numeric literal (%s)"
            % (description, name, describe_values(entries))
        )
        return
    bad: List[str] = []
    good = False
    for entry, value in parsed:
        if value is None:
            continue
        if max_value is not None and value > max_value:
            bad.append("%d > %d" % (value, max_value))
            continue
        if expected is not None and value != expected:
            bad.append(str(value))
            continue
        good = True
    if bad:
        report.fail(
            "%s: %s has unexpected value(s) %s (expected %s)"
            % (
                description,
                name,
                ", ".join(bad),
                "<= %d" % max_value if expected is None and max_value else str(expected),
            )
        )
    elif not good:
        report.fail(
            "%s: %s missing expected numeric value (%s)"
            % (description, name, describe_values(entries))
        )
    else:
        report.ok("%s: %s matches locked value" % (description, name))


# ---------------------------------------------------------------------------
# Checks


def check_required_files(root: Path, report: Report) -> None:
    missing = [rel for rel in REQUIRED_FILES if not (root / rel).is_file()]
    if missing:
        report.fail(
            "required file(s) missing: %s (%d of %d)"
            % (", ".join(missing), len(missing), len(REQUIRED_FILES))
        )
    else:
        report.ok("all %d required files exist" % len(REQUIRED_FILES))

    for rel in EXPECTED_OPTIONAL_FILES:
        if (root / rel).is_file():
            report.ok("expected optional file present: %s" % rel)
        else:
            report.warn("expected optional file absent: %s" % rel)

    tests = sorted((root / "tests").glob("test*.py"))
    if tests:
        report.ok(
            "test suite files found: %s" % ", ".join(p.name for p in tests)
        )
    else:
        report.fail("no tests/test*.py files found")

    if (root / "recovery" / "root").is_dir():
        rc_files = sorted(
            p for p in (root / "recovery" / "root").rglob("*.rc") if p.is_file()
        )
        if rc_files:
            report.ok(
                "%d overlay init .rc file(s) present" % len(rc_files)
            )
        else:
            report.warn("no .rc files under recovery/root (stock merge still supplies stock rc files)")
    else:
        report.fail("recovery/root directory is missing")


def check_prebuilts(root: Path, report: Report) -> None:
    for rel, expected_size, expected_sha in PREBUILTS:
        path = root / rel
        if not path.is_file():
            report.fail("prebuilt missing: %s" % rel)
            continue
        size = path.stat().st_size
        if size != expected_size:
            report.fail(
                "prebuilt %s size %d != expected %d" % (rel, size, expected_size)
            )
            continue
        digest = sha256_file(path)
        if digest != expected_sha:
            report.fail(
                "prebuilt %s SHA256 %s != expected %s"
                % (rel, digest, expected_sha)
            )
            continue
        report.ok(
            "prebuilt %s size=%d sha256=%s" % (rel, size, digest)
        )

    dtb_dir = root / "prebuilt" / "dtb"
    if dtb_dir.is_dir():
        dtbs = sorted(p.name for p in dtb_dir.glob("*.dtb") if p.is_file())
        if dtbs == ["ums9230_hulk.dtb"]:
            report.ok("prebuilt/dtb contains only ums9230_hulk.dtb")
        else:
            report.fail(
                "prebuilt/dtb .dtb set is %r, expected ['ums9230_hulk.dtb']"
                % (dtbs,)
            )


def check_build_config(
    root: Path, assignments: Dict[str, List[VarAssignment]], report: Report
) -> None:
    # Product identity / OrangeFox derivation.
    product_entries = values_of(assignments, "PRODUCT_NAME")
    if not product_entries:
        report.fail("PRODUCT_NAME is not set in root makefiles")
    else:
        bad = [
            e
            for e in product_entries
            if e.clean_value() != "twrp_RMX3834"
        ]
        if bad:
            report.fail(
                "PRODUCT_NAME must be twrp_RMX3834; found %s"
                % describe_values(product_entries)
            )
        else:
            report.ok("PRODUCT_NAME := twrp_RMX3834")

    device_entries = values_of(assignments, "PRODUCT_DEVICE")
    if not device_entries:
        report.fail("PRODUCT_DEVICE is not set in root makefiles")
    else:
        if all(e.clean_value() == "RMX3834" for e in device_entries):
            report.ok("PRODUCT_DEVICE := RMX3834")
        else:
            report.fail(
                "PRODUCT_DEVICE must be RMX3834; found %s"
                % describe_values(device_entries)
            )

    products = read_text_safe(root / "AndroidProducts.mk") or ""
    if "twrp_RMX3834.mk" in products:
        report.ok("AndroidProducts.mk references twrp_RMX3834.mk")
    else:
        report.fail("AndroidProducts.mk does not reference twrp_RMX3834.mk")
    if re.search(r"COMMON_LUNCH_CHOICES\s*[:+?]?=", products):
        if "twrp_RMX3834-eng" in products:
            report.ok("AndroidProducts.mk exposes twrp_RMX3834-eng lunch choice")
        else:
            report.fail(
                "AndroidProducts.mk defines COMMON_LUNCH_CHOICES without twrp_RMX3834-eng"
            )
    else:
        report.warn(
            "COMMON_LUNCH_CHOICES not set in AndroidProducts.mk; verify lunch twrp_RMX3834-eng resolves"
        )

    vendorsetup = read_text_safe(root / "vendorsetup.sh") or ""
    vendor_code_lines = [
        line
        for _, line in scan_lines(root / "vendorsetup.sh", make_style=False)
    ]
    # scan_lines yields nothing when the file is missing; vendorsetup already
    # checked by required files.  Rebuild text from stripped lines for checks.
    vendor_code = "\n".join(vendor_code_lines)
    export_pattern = re.compile(
        r"(?:^|[;\n])\s*export\s+FOX_VENDOR_BOOT_RECOVERY=(?:\"1\"|'1'|1)(?:\s|;|$)"
    )
    assign_export_pattern = re.compile(
        r"FOX_VENDOR_BOOT_RECOVERY=(?:\"1\"|'1'|1)(?:\s*;\s*export\s+FOX_VENDOR_BOOT_RECOVERY)?(?:\s|$)"
    )
    separate_export = bool(
        re.search(
            r"(?m)^\s*export\s+FOX_VENDOR_BOOT_RECOVERY\s*$", vendor_code
        )
    )
    exported_one = bool(export_pattern.search(vendor_code)) or (
        bool(assign_export_pattern.search(vendor_code))
        and (
            re.search(r"export\s+FOX_VENDOR_BOOT_RECOVERY\b", vendor_code)
            is not None
        )
    )
    if exported_one:
        report.ok("vendorsetup.sh exports FOX_VENDOR_BOOT_RECOVERY=1")
    else:
        report.fail(
            "vendorsetup.sh must export FOX_VENDOR_BOOT_RECOVERY=1 (see file: %s)"
            % ("present" if vendorsetup else "missing")
        )
    if re.search(
        r"FOX_VENDOR_BOOT_RECOVERY=(?:\"0\"|'0'|0)(?:\s|;|$)", vendor_code
    ):
        report.fail("vendorsetup.sh sets FOX_VENDOR_BOOT_RECOVERY=0")

    # Recovery build shape.
    check_expected_literal(
        report,
        assignments,
        "TARGET_NO_KERNEL",
        "true",
        "recovery-mode shape",
        require_all_literals=False,
    )
    check_expected_literal(
        report,
        assignments,
        "PRODUCT_BUILD_VENDOR_BOOT_IMAGE",
        "true",
        "recovery-mode shape",
    )
    check_numeric_var(
        report,
        assignments,
        "BOARD_VENDOR_BOOTIMAGE_PARTITION_SIZE",
        104857600,
        "vendor_boot partition",
    )
    rec_entries = values_of(assignments, "BOARD_RECOVERYIMAGE_PARTITION_SIZE")
    if rec_entries and any(e.clean_value() for e in rec_entries):
        report.fail(
            "BOARD_RECOVERYIMAGE_PARTITION_SIZE must be omitted in vendor_boot recovery mode; found %s"
            % describe_values(rec_entries)
        )
    elif rec_entries:
        report.warn(
            "BOARD_RECOVERYIMAGE_PARTITION_SIZE is assigned empty; prefer omitting it"
        )
    else:
        report.ok("BOARD_RECOVERYIMAGE_PARTITION_SIZE is omitted")

    # Locked vendor_boot header v4 packaging.
    check_expected_literal(
        report, assignments, "BOARD_BOOT_HEADER_VERSION", "4", "header v4"
    )
    check_numeric_var(
        report, assignments, "BOARD_KERNEL_PAGESIZE", 4096, "header v4"
    )
    commands_spec = (
        ("BOARD_USES_GENERIC_KERNEL_IMAGE", "header v4"),
        ("BOARD_EXCLUDE_KERNEL_FROM_RECOVERY_IMAGE", "header v4"),
        ("BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT", "header v4"),
        ("BOARD_INCLUDE_RECOVERY_RAMDISK_IN_VENDOR_BOOT", "header v4"),
        ("BOARD_RAMDISK_USE_LZ4", "header v4"),
        ("BOARD_INCLUDE_DTB_IN_BOOTIMG", "header v4"),
    )
    for var, desc in commands_spec:
        check_expected_literal(report, assignments, var, "true", desc)

    numeric_header_vars = (
        ("BOARD_KERNEL_BASE", 0x00000000, "header v4 load addresses"),
        ("BOARD_KERNEL_OFFSET", 0x00008000, "header v4 load addresses"),
        ("BOARD_RAMDISK_OFFSET", 0x05400000, "header v4 load addresses"),
        ("BOARD_TAGS_OFFSET", 0x00000100, "header v4 load addresses"),
        ("BOARD_DTB_OFFSET", 0x01F00000, "header v4 load addresses"),
    )
    for var, expected, desc in numeric_header_vars:
        check_numeric_var(report, assignments, var, expected, desc)

    cmdline_entries = values_of(assignments, "BOARD_KERNEL_CMDLINE")
    if not cmdline_entries:
        report.fail(
            "BOARD_KERNEL_CMDLINE is not set (expected "
            "console=ttyS1,115200n8 ignore_loglevel)"
        )
    else:
        normalized = [
            " ".join(e.clean_value().split()) for e in cmdline_entries
        ]
        expected_tokens = {"console=ttyS1,115200n8", "ignore_loglevel"}
        token_lists = [v.split() for v in normalized]
        if all(
            sorted(tokens) == sorted(expected_tokens)
            and "loglevel=7" not in tokens
            for tokens in token_lists
        ):
            report.ok(
                "BOARD_KERNEL_CMDLINE includes locked console=ttyS1,115200n8 "
                "and ignore_loglevel (no loglevel=7; no manual bootconfig)"
            )
        else:
            report.fail(
                "BOARD_KERNEL_CMDLINE must be exactly "
                "'console=ttyS1,115200n8 ignore_loglevel' (run-8 diagnostic "
                "console/pstore logging via ignore_loglevel; must not rely on "
                "loglevel=7 and must not append bootconfig manually); found %s"
                % describe_values(cmdline_entries)
            )

    bootconfig_entries = values_of(assignments, "BOARD_BOOTCONFIG")
    expected_bootconfig = "androidboot.hardware=ums9230_hulk androidboot.dtbo_idx=0"
    if not bootconfig_entries:
        report.fail("BOARD_BOOTCONFIG is not set (expected %r)" % expected_bootconfig)
    else:
        normalized = [
            " ".join(e.clean_value().split()) for e in bootconfig_entries
        ]
        if all(v == expected_bootconfig for v in normalized):
            report.ok("BOARD_BOOTCONFIG := %s" % expected_bootconfig)
        else:
            report.fail(
                "BOARD_BOOTCONFIG must be %r; found %s"
                % (expected_bootconfig, describe_values(bootconfig_entries))
            )

    dtb_entries = values_of(assignments, "BOARD_PREBUILT_DTBIMAGE_DIR")
    if not dtb_entries:
        report.fail("BOARD_PREBUILT_DTBIMAGE_DIR is not set (expected $(DEVICE_PATH)/prebuilt/dtb)")
    else:
        def dtb_ok(value: str) -> bool:
            value = clean_value(value)
            return value.endswith("/prebuilt/dtb") or value == "prebuilt/dtb"

        if all(dtb_ok(e.value) for e in dtb_entries):
            report.ok(
                "BOARD_PREBUILT_DTBIMAGE_DIR points at prebuilt/dtb (%s)"
                % describe_values(dtb_entries)
            )
        else:
            report.fail(
                "BOARD_PREBUILT_DTBIMAGE_DIR must point to $(DEVICE_PATH)/prebuilt/dtb; found %s"
                % describe_values(dtb_entries)
            )

    # Manual mkbootimg flags that duplicate AOSP-provided args.
    mk_args_entries = values_of(assignments, "BOARD_MKBOOTIMG_ARGS")
    bad_flags: List[str] = []
    for entry in mk_args_entries:
        value = entry.value
        for flag in ("--dtb", "--vendor_cmdline", "--pagesize"):
            if re.search(
                r"(?<![A-Za-z0-9_-])" + re.escape(flag) + r"(?==|\s|$)",
                value,
            ):
                bad_flags.append("%s in %s" % (flag, entry.where()))
    if bad_flags:
        report.fail(
            "BOARD_MKBOOTIMG_ARGS must not pass manual --dtb/--vendor_cmdline/--pagesize: %s"
            % "; ".join(bad_flags)
        )
    else:
        report.ok(
            "BOARD_MKBOOTIMG_ARGS has no manual --dtb/--vendor_cmdline/--pagesize"
        )

    # Extra reference-only knobs: warn (the explicit role checks above already
    # enforce the locked BoardConfig values).
    for unverified in ("BOARD_VENDOR_CMDLINE", "BOARD_RAMDISK_BOOTCONFIG"):
        if values_of(assignments, unverified):
            report.warn(
                "%s is set; verify against the actual synced AOSP tree (not part of locked config)"
                % unverified
            )
    if values_of(assignments, "TARGET_PREBUILT_DTB"):
        report.warn(
            "TARGET_PREBUILT_DTB is set; locked config uses BOARD_PREBUILT_DTBIMAGE_DIR"
        )

    # Super partition / dynamic group metadata.
    check_numeric_var(
        report, assignments, "BOARD_SUPER_PARTITION_SIZE", 8388608000, "dynamic super"
    )
    group_entries = values_of(assignments, "BOARD_SUPER_PARTITION_GROUPS")
    if not group_entries:
        report.fail("BOARD_SUPER_PARTITION_GROUPS is not set")
    else:
        groups: List[str] = []
        for entry in group_entries:
            for token in clean_value(entry.value).split():
                if token and token not in groups:
                    groups.append(token)
        if not groups:
            report.fail("BOARD_SUPER_PARTITION_GROUPS is empty")
        else:
            covered: Set[str] = set()
            group_problem = False
            if values_of(assignments, "BOARD_SUPER_PARTITION_PARTITION_LIST"):
                report.fail(
                    "BOARD_SUPER_PARTITION_PARTITION_LIST must not be defined; "
                    "AOSP 12.1 computes it from BOARD_<GROUP>_PARTITION_LIST"
                )
                group_problem = True
            for group in groups:
                if "$" in group:
                    report.fail(
                        "BOARD_SUPER_PARTITION_GROUPS contains unresolved token %r" % group
                    )
                    group_problem = True
                    continue
                upper = re.sub(r"[^A-Za-z0-9]", "_", group).upper()
                # AOSP 12.1 core/config.mk names (to-upper applied to group):
                #   BOARD_<UPPER>_SIZE
                #   BOARD_<UPPER>_PARTITION_LIST
                list_name = "BOARD_%s_PARTITION_LIST" % upper
                size_name = "BOARD_%s_SIZE" % upper
                legacy_list_name = "BOARD_%s_DYNAMIC_PARTITIONS_PARTITION_LIST" % upper
                legacy_size_name = "BOARD_%s_DYNAMIC_PARTITIONS_SIZE" % upper
                if values_of(assignments, legacy_list_name) or values_of(
                    assignments, legacy_size_name
                ):
                    report.fail(
                        "dynamic group %r uses non-AOSP-12.1 variable name(s); "
                        "use %s / %s instead of %s / %s"
                        % (
                            group,
                            list_name,
                            size_name,
                            legacy_list_name,
                            legacy_size_name,
                        )
                    )
                    group_problem = True
                list_entries = values_of(assignments, list_name)
                if not list_entries:
                    report.fail(
                        "dynamic group %r has no %s" % (group, list_name)
                    )
                    group_problem = True
                else:
                    tokens: Set[str] = set()
                    for entry in list_entries:
                        tokens.update(clean_value(entry.value).split())
                    if not tokens:
                        report.fail("%s is empty" % list_name)
                        group_problem = True
                    invalid = sorted(
                        tokens - AOSP121_VALID_SUPER_PARTITION_LIST
                    )
                    if invalid:
                        if "system_dlkm" in invalid:
                            report.fail(
                                "%s must not list system_dlkm on fox_12.1: "
                                "AOSP 12.1 valid_super_partition_list is %s "
                                "and config.mk hard-errors on system_dlkm "
                                "(documented exclusion; future AOSP 15 may include it)"
                                % (
                                    list_name,
                                    " ".join(sorted(AOSP121_VALID_SUPER_PARTITION_LIST)),
                                )
                            )
                        other_invalid = [
                            token for token in invalid if token != "system_dlkm"
                        ]
                        if other_invalid:
                            report.fail(
                                "%s contains partition(s) invalid on AOSP 12.1: %s "
                                "(valid: %s)"
                                % (
                                    list_name,
                                    ", ".join(other_invalid),
                                    " ".join(sorted(AOSP121_VALID_SUPER_PARTITION_LIST)),
                                )
                            )
                        group_problem = True
                    covered.update(
                        tokens.intersection(FOX121_REQUIRED_GROUP_PARTITIONS)
                    )
                    if "odm_dlkm" in tokens:
                        report.info(
                            "%s includes optional AOSP 12.1 token odm_dlkm "
                            "(not in stock RMX3834 logical partition list)"
                            % list_name
                        )
                size_entries = values_of(assignments, size_name)
                if not size_entries:
                    report.fail(
                        "dynamic group %r has no %s" % (group, size_name)
                    )
                    group_problem = True
                else:
                    parsed_sizes = [
                        (entry, parse_int_value(entry.value))
                        for entry in size_entries
                    ]
                    numeric = [
                        (entry, value)
                        for entry, value in parsed_sizes
                        if value is not None
                    ]
                    if not numeric:
                        report.fail(
                            "%s has no numeric literal (%s)"
                            % (size_name, describe_values(size_entries))
                        )
                        group_problem = True
                    else:
                        for entry, value in numeric:
                            if value <= 0 or value > 8388608000:
                                report.fail(
                                    "%s value %d is out of range 1..8388608000 (%s)"
                                    % (size_name, value, entry.where())
                                )
                                group_problem = True
                        report.info(
                            "dynamic group %r (%s) size=%s"
                            % (
                                group,
                                size_name,
                                ", ".join(
                                    "%s (%s)" % (value, entry.where())
                                    for entry, value in numeric
                                ),
                            )
                        )
            missing_union = [
                p for p in FOX121_REQUIRED_GROUP_PARTITIONS if p not in covered
            ]
            if missing_union:
                report.fail(
                    "dynamic partition group partition lists are missing required "
                    "fox_12.1 partition(s): %s (system_dlkm is excluded on AOSP 12.1)"
                    % ", ".join(missing_union)
                )
                group_problem = True
            if not group_problem:
                report.ok(
                    "dynamic partition group(s) %s use AOSP 12.1 variable names and "
                    "cover the six fox_12.1 super partitions; system_dlkm excluded"
                    % ", ".join(groups)
                )

    for var, expected, desc in (
        ("BOARD_BOOTIMAGE_PARTITION_SIZE", 67108864, "future full-ROM boot size"),
        ("BOARD_INIT_BOOT_IMAGE_PARTITION_SIZE", 8388608, "future full-ROM init_boot size"),
        ("BOARD_DTBOIMG_PARTITION_SIZE", 8388608, "future full-ROM dtbo size"),
    ):
        if values_of(assignments, var):
            check_numeric_var(report, assignments, var, expected, desc)

    # Recovery prepare script / fstab / flags wiring.
    prep_entries = values_of(assignments, "BOARD_RECOVERY_IMAGE_PREPARE")
    if not prep_entries:
        report.fail("BOARD_RECOVERY_IMAGE_PREPARE is not set")
    else:
        bad = [
            e
            for e in prep_entries
            if "tools/prepare_recovery.sh" not in e.clean_value()
            or "TARGET_RECOVERY_ROOT_OUT" not in e.clean_value()
        ]
        if bad:
            report.fail(
                "BOARD_RECOVERY_IMAGE_PREPARE must invoke tools/prepare_recovery.sh with TARGET_RECOVERY_ROOT_OUT; found %s"
                % describe_values(prep_entries)
            )
        else:
            report.ok(
                "BOARD_RECOVERY_IMAGE_PREPARE -> tools/prepare_recovery.sh with TARGET_RECOVERY_ROOT_OUT"
            )

    for var, suffix in (
        ("TARGET_RECOVERY_FSTAB", "recovery/root/system/etc/recovery.fstab"),
        ("TARGET_RECOVERY_FLAGS", "recovery/root/system/etc/twrp.flags"),
    ):
        entries = values_of(assignments, var)
        if not entries:
            report.fail("%s is not set (expected under %s)" % (var, suffix))
        elif not any(suffix in e.clean_value() for e in entries):
            report.fail(
                "%s must point to %s; found %s"
                % (var, suffix, describe_values(entries))
            )
        else:
            report.ok("%s points to %s" % (var, suffix))


def check_banned_tokens(root: Path, report: Report) -> None:
    """Scan build and overlay text files for stale tokens, ignoring comments."""
    files: List[Tuple[Path, bool]] = []
    for path in sorted(root.iterdir()):
        if not path.is_file():
            continue
        if path.suffix == ".mk" or path.name in (
            "vendorsetup.sh",
            "system.prop",
            "bootconfig",
        ):
            files.append((path, path.suffix == ".mk"))
        elif path.name == "Android.bp":
            files.append((path, False))

    overlay = root / "recovery" / "root"
    if overlay.is_dir():
        for path in sorted(overlay.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix in (".xml", ".json"):
                continue
            try:
                if path.stat().st_size > 1_000_000:
                    continue
            except OSError:
                continue
            data = path.read_bytes() if path.exists() else b""
            if b"\x00" in data[:8192]:
                continue
            files.append((path, False))

    hits: List[str] = []
    scanned = 0
    for path, make_style in files:
        rel = path.relative_to(root).as_posix()
        text = read_text_safe(path)
        if text is None:
            continue
        scanned += 1
        for number, raw in enumerate(text.splitlines(), 1):
            code = strip_line_comment(raw, make_style)
            if not code:
                continue
            for label, pattern, explanation in BANNED_PATTERNS:
                if pattern.search(code):
                    hits.append(
                        "%s:%d: %s [%s]"
                        % (rel, number, explanation, label)
                    )
    if hits:
        report.fail(
            "banned/stale token(s) found in build/overlay files: %s"
            % "; ".join(hits)
        )
    else:
        report.ok(
            "no banned/stale tokens in %d scanned build/overlay file(s)" % scanned
        )


def check_fstab_and_flags(root: Path, report: Report) -> None:
    fstab = root / "recovery" / "root" / "system" / "etc" / "recovery.fstab"
    flags = root / "recovery" / "root" / "system" / "etc" / "twrp.flags"

    def code_lines(path: Path) -> List[Tuple[int, str]]:
        text = read_text_safe(path)
        if text is None:
            return []
        result: List[Tuple[int, str]] = []
        for number, raw in enumerate(text.splitlines(), 1):
            code = strip_line_comment(raw, False).strip()
            if code:
                result.append((number, code))
        return result

    if not fstab.is_file():
        report.fail("recovery.fstab is missing")
    else:
        lines = code_lines(fstab)
        if not lines:
            report.fail("recovery.fstab has no non-comment entries")
        else:
            logical_re = re.compile(r"(?:^|[,\s;])logical(?:[,\s;]|$)")

            def find_logical(partition: str) -> Optional[Tuple[int, str]]:
                for number, line in lines:
                    tokens = line.split()
                    if "/" + partition not in tokens:
                        continue
                    has_part = partition in tokens or any(
                        tok.endswith("/" + partition) for tok in tokens
                    )
                    if has_part and logical_re.search(line):
                        return number, line
                return None

            missing: List[str] = []
            for partition in LOGICAL_PARTITIONS:
                if find_logical(partition) is None:
                    missing.append(partition)
            if missing:
                report.fail(
                    "recovery.fstab missing logical entry for: %s"
                    % ", ".join(missing)
                )
            else:
                report.ok(
                    "recovery.fstab has logical entries for all stock logical partitions"
                )

            vb_line = None
            for number, line in lines:
                tokens = line.split()
                has_mount = "/vendor_boot" in tokens
                has_source = "vendor_boot" in tokens or any(
                    tok.endswith("/vendor_boot") for tok in tokens
                )
                if has_mount and has_source:
                    vb_line = (number, line)
                    break
            if vb_line is None:
                report.fail(
                    "recovery.fstab has no /vendor_boot entry (expected /dev/block/by-name/vendor_boot /vendor_boot ...)"
                )
            else:
                if "slotselect" not in vb_line[1]:
                    report.warn(
                        "recovery.fstab vendor_boot entry lacks slotselect: line %d: %s"
                        % vb_line
                    )
                report.ok(
                    "recovery.fstab has vendor_boot entry at line %d" % vb_line[0]
                )

    if not flags.is_file():
        report.fail("twrp.flags is missing")
    else:
        lines = code_lines(flags)
        if not lines:
            report.fail("twrp.flags has no non-comment entries")
        else:
            missing: List[str] = []
            missing_logical_flag: List[str] = []
            for partition in LOGICAL_PARTITIONS:
                mount = "/" + partition
                found: Optional[Tuple[int, str]] = None
                for number, line in lines:
                    tokens = line.split()
                    if mount in tokens:
                        found = (number, line)
                        break
                if found is None:
                    missing.append(partition)
                elif "logical" not in found[1]:
                    missing_logical_flag.append(partition)
            if missing:
                report.fail(
                    "twrp.flags missing entry for logical partition(s): %s"
                    % ", ".join(missing)
                )
            elif missing_logical_flag:
                report.warn(
                    "twrp.flags entries missing 'logical' marker for: %s"
                    % ", ".join(missing_logical_flag)
                )
            else:
                report.ok(
                    "twrp.flags has logical entries for all stock logical partitions"
                )

            for label, token in (
                ("external_sd", "/external_sd"),
                ("usb_otg", "/usb_otg"),
            ):
                present = any(
                    token in line.split() or label in line.split()
                    for _, line in lines
                )
                if present:
                    report.ok("twrp.flags has %s entry" % label)
                else:
                    report.fail(
                        "twrp.flags is missing %s entry (expected mount %s)"
                        % (label, token)
                    )


def check_xml_json(root: Path, report: Report) -> None:
    xml_files = sorted(
        p for p in root.rglob("*.xml") if p.is_file() and ".git" not in p.parts
    )
    xml_errors: List[str] = []
    for path in xml_files:
        try:
            ET.parse(str(path))
        except Exception as exc:  # ElementTree raises ParseError/OSError
            xml_errors.append(
                "%s: %s" % (path.relative_to(root).as_posix(), exc)
            )
    if xml_errors:
        report.fail("XML parse error(s): %s" % "; ".join(xml_errors))
    elif xml_files:
        report.ok("parsed %d XML file(s) with ElementTree" % len(xml_files))
    else:
        report.warn("no XML files found to parse")

    json_files = sorted(
        p for p in root.rglob("*.json") if p.is_file() and ".git" not in p.parts
    )
    json_errors: List[str] = []
    for path in json_files:
        try:
            with path.open("r", encoding="utf-8") as handle:
                json.load(handle)
        except Exception as exc:
            json_errors.append(
                "%s: %s" % (path.relative_to(root).as_posix(), exc)
            )
    if json_errors:
        report.fail("JSON parse error(s): %s" % "; ".join(json_errors))
    elif json_files:
        report.ok("parsed %d JSON file(s)" % len(json_files))
    elif (root / "recovery" / "root" / "system" / "etc" / "cgroups.json").is_file():
        report.ok("JSON parsing check completed")
    else:
        report.info("no JSON files present to parse")


def check_init_rc(root: Path, report: Report) -> None:
    overlay = root / "recovery" / "root"
    rc_files = sorted(p for p in overlay.rglob("*.rc") if p.is_file())
    if not rc_files:
        return

    overlay_root = overlay
    errors: List[str] = []
    service_count = 0
    import_count = 0

    for rc_path in rc_files:
        rel = rc_path.relative_to(root).as_posix()
        rc_rel = rc_path.relative_to(overlay).as_posix()
        text = read_text_safe(rc_path)
        if text is None:
            errors.append("%s: unreadable or binary" % rel)
            continue
        if b"\x00" in rc_path.read_bytes():
            errors.append("%s: contains NUL byte" % rel)
            continue

        for number, raw in enumerate(text.splitlines(), 1):
            stripped = raw.lstrip()
            if not stripped or stripped.startswith("#"):
                continue
            # Quote / comment state machine for one logical line.
            quote: Optional[str] = None
            out: List[str] = []
            i = 0
            while i < len(raw):
                ch = raw[i]
                if quote is not None:
                    out.append(ch)
                    if ch == "\\" and quote == '"' and i + 1 < len(raw):
                        out.append(raw[i + 1])
                        i += 2
                        continue
                    if ch == quote:
                        quote = None
                else:
                    if ch in ("'", '"'):
                        quote = ch
                        out.append(ch)
                    elif ch == "#" and (i == 0 or raw[i - 1].isspace()):
                        break
                    else:
                        out.append(ch)
                i += 1
            if quote is not None:
                errors.append(
                    "%s:%d: unbalanced %s quote" % (rel, number, quote)
                )
                continue
            code = "".join(out).strip()
            if not code:
                continue

            match = SERVICE_RE.match(code)
            if match:
                service_count += 1
                name = match.group(1)
                command = (match.group(2) or "").strip()
                if not SERVICE_NAME_RE.match(name):
                    errors.append(
                        "%s:%d: invalid service name %r"
                        % (rel, number, name)
                    )
                if not command:
                    errors.append(
                        "%s:%d: service %r has no command"
                        % (rel, number, name)
                    )
                continue

            match = IMPORT_RE.match(code)
            if match:
                import_count += 1
                target = match.group(1).strip()
                if not target:
                    errors.append("%s:%d: empty import" % (rel, number))
                    continue
                # Only one argument is valid for import.
                if " " in target or "\t" in target:
                    errors.append(
                        "%s:%d: malformed import %r"
                        % (rel, number, target)
                    )
                    continue
                target = target.strip('"\'')
                if target.startswith("/"):
                    normalized = target
                    rel_target = target.lstrip("/")
                else:
                    import posixpath

                    rel_target = posixpath.normpath(
                        posixpath.join(posixpath.dirname(rc_rel), target)
                    )
                    if rel_target == ".." or rel_target.startswith("../"):
                        errors.append(
                            "%s:%d: import escapes ramdisk root: %s"
                            % (rel, number, target)
                        )
                        continue
                    normalized = "/" + rel_target
                if rel_target.startswith(".."):
                    errors.append(
                        "%s:%d: import escapes ramdisk root: %s"
                        % (rel, number, target)
                    )
                    continue
                in_overlay = (overlay_root / rel_target).is_file()
                if not in_overlay and normalized not in KNOWN_STOCK_IMPORTS:
                    errors.append(
                        "%s:%d: import target does not resolve to overlay or known stock ramdisk: %s"
                        % (rel, number, target)
                    )
                continue

    if errors:
        report.fail("init rc sanity errors: %s" % "; ".join(errors))
    else:
        report.ok(
            "init rc sanity: %d file(s), %d service line(s), %d import(s), quotes balanced"
            % (len(rc_files), service_count, import_count)
        )


def _has_slot_offset(text: str, hex_digits: str, decimal: str) -> bool:
    hex_digits = hex_digits.lstrip("0") or "0"
    patterns = (
        r"(?<![0-9A-Za-z_])0[xX]0*%s(?![0-9A-Za-z_])" % hex_digits,
        r"(?<![0-9A-Za-z_])%s(?![0-9A-Za-z_])" % decimal,
    )
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)


def check_run8_diag_wiring(root: Path, report: Report) -> None:
    """Validate run-8 diagnostic script, init rc wiring and CI invocation."""
    overlay = root / "recovery" / "root"
    diag_script = overlay / "system" / "bin" / "rmx3834-diag.sh"
    if not diag_script.is_file():
        report.fail(
            "run-8 diagnostic script missing: "
            "recovery/root/system/bin/rmx3834-diag.sh"
        )
    else:
        try:
            mode = diag_script.stat().st_mode & 0o777
        except OSError as exc:
            report.fail(
                "could not stat recovery/root/system/bin/rmx3834-diag.sh: %s"
                % exc
            )
        else:
            if mode & 0o111:
                report.ok(
                    "recovery/root/system/bin/rmx3834-diag.sh is executable "
                    "(mode %04o)" % mode
                )
            else:
                report.fail(
                    "recovery/root/system/bin/rmx3834-diag.sh must have "
                    "executable mode bits (found %04o)" % mode
                )

        script_text = read_text_safe(diag_script)
        if script_text is None:
            report.fail(
                "recovery/root/system/bin/rmx3834-diag.sh is unreadable or binary"
            )
        else:
            missing_markers = [
                marker
                for marker in ("RMX3834_DIAG_BEGIN", "RMX3834_DIAG_END")
                if marker not in script_text
            ]
            if missing_markers:
                report.fail(
                    "recovery/root/system/bin/rmx3834-diag.sh missing marker(s): %s"
                    % ", ".join(missing_markers)
                )
            else:
                report.ok(
                    "recovery/root/system/bin/rmx3834-diag.sh contains "
                    "RMX3834_DIAG_BEGIN and RMX3834_DIAG_END"
                )

            code_text = "\n".join(
                strip_line_comment(raw, False)
                for raw in script_text.splitlines()
            )
            slot_checks = (
                ("0x20000", "20000", "131072"),
                ("0x40000", "40000", "262144"),
                ("0x60000", "60000", "393216"),
                ("0x80000", "80000", "524288"),
                ("0xA0000", "a0000", "655360"),
                ("0xC0000", "c0000", "786432"),
                ("0xE0000", "e0000", "917504"),
            )
            missing_slots = [
                label
                for label, hex_digits, decimal in slot_checks
                if not _has_slot_offset(code_text, hex_digits, decimal)
            ]
            if missing_slots:
                report.fail(
                    "recovery/root/system/bin/rmx3834-diag.sh missing run-8 "
                    "misc slot offset constant(s) (hex or decimal): %s"
                    % ", ".join(missing_slots)
                )
            else:
                report.ok(
                    "recovery/root/system/bin/rmx3834-diag.sh defines misc slot "
                    "offsets 0x20000/0x40000/0x60000/0x80000/0xA0000/0xC0000/0xE0000 "
                    "(hex or decimal constants)"
                )

            required_tokens = (
                (
                    "kind klog",
                    r"(?<![A-Za-z0-9_.-])klog(?![A-Za-z0-9_-])",
                ),
                (
                    "kind adbd",
                    r"(?<![A-Za-z0-9_.-])adbd(?![A-Za-z0-9_-])",
                ),
                (
                    "kind adbd-late",
                    r"(?<![A-Za-z0-9_.-])adbd-late(?![A-Za-z0-9_-])",
                ),
                ("logcat", r"\blogcat\b"),
                ("init.svc.adbd", r"init\.svc\.adbd"),
                ("/sys/class/udc", r"/sys/class/udc"),
            )
            missing_tokens = [
                label
                for label, pattern in required_tokens
                if re.search(pattern, code_text) is None
            ]
            if missing_tokens:
                report.fail(
                    "recovery/root/system/bin/rmx3834-diag.sh missing run-8 "
                    "diagnostic token(s): %s" % ", ".join(missing_tokens)
                )
            else:
                report.ok(
                    "recovery/root/system/bin/rmx3834-diag.sh includes kinds "
                    "klog/adbd/adbd-late, logcat, init.svc.adbd and /sys/class/udc"
                )

            if "^[^=]*$" in code_text:
                report.fail(
                    "recovery/root/system/bin/rmx3834-diag.sh still contains "
                    "the stale getprop regex ^[^=]*$"
                )
            else:
                report.ok(
                    "recovery/root/system/bin/rmx3834-diag.sh does not contain "
                    "the stale getprop regex ^[^=]*$"
                )

            if "/config/usb_gadget/g1/state" in code_text:
                report.fail(
                    "recovery/root/system/bin/rmx3834-diag.sh still reads "
                    "nonexistent /config/usb_gadget/g1/state"
                )
            else:
                report.ok(
                    "recovery/root/system/bin/rmx3834-diag.sh does not reference "
                    "/config/usb_gadget/g1/state"
                )

        try:
            result = subprocess.run(
                ["bash", "-n", str(diag_script)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                timeout=15,
            )
        except OSError as exc:
            report.warn("could not run bash -n on rmx3834-diag.sh: %s" % exc)
        except subprocess.SubprocessError as exc:
            report.fail("could not complete bash -n on rmx3834-diag.sh: %s" % exc)
        else:
            if result.returncode == 0:
                report.ok(
                    "recovery/root/system/bin/rmx3834-diag.sh passes bash -n"
                )
            else:
                detail = (result.stderr or result.stdout).strip()
                report.fail(
                    "recovery/root/system/bin/rmx3834-diag.sh fails bash -n: %s"
                    % detail.replace("\n", "; ")
                )

    common = overlay / "init.recovery.common.rc"
    if not common.is_file():
        report.fail("recovery/root/init.recovery.common.rc is missing")
    else:
        text = read_text_safe(common)
        if text is None:
            report.fail("recovery/root/init.recovery.common.rc is unreadable or binary")
        else:
            code_lines = []
            for raw in text.splitlines():
                code = strip_line_comment(raw, False).rstrip()
                if code.strip():
                    code_lines.append(code)

            service_idx = None
            for idx, line in enumerate(code_lines):
                if re.match(r"^\s*service\s+rmx3834-diag(?:\s|$)", line):
                    service_idx = idx
                    break
            if service_idx is None:
                report.fail(
                    "init.recovery.common.rc is missing 'service rmx3834-diag'"
                )
            else:
                block = []
                for line in code_lines[service_idx + 1:]:
                    if line[:1].isspace():
                        block.append(line.strip())
                    else:
                        break
                has_seclabel = any(
                    re.match(r"^seclabel\s+u:r:recovery:s0$", option)
                    for option in block
                )
                if has_seclabel:
                    report.ok(
                        "init.recovery.common.rc defines service rmx3834-diag "
                        "with seclabel u:r:recovery:s0"
                    )
                else:
                    report.fail(
                        "init.recovery.common.rc service rmx3834-diag lacks "
                        "seclabel u:r:recovery:s0"
                    )

            if any(
                re.match(r"^\s*start\s+rmx3834-diag(?:\s|$)", line)
                for line in code_lines
            ):
                report.ok("init.recovery.common.rc starts rmx3834-diag")
            else:
                report.fail(
                    "init.recovery.common.rc is missing 'start rmx3834-diag'"
                )

            code_text = "\n".join(code_lines)
            missing_configfs = []
            if not re.search(r"(?m)^\s*mount\s+configfs(?:\s|$)", code_text):
                missing_configfs.append("mount configfs")
            if not re.search(r"\bsys\.usb\.configfs\s+1\b", code_text):
                missing_configfs.append("sys.usb.configfs 1")
            if not re.search(r"/functions/ffs\.adb\b", code_text):
                missing_configfs.append("functions/ffs.adb")
            if missing_configfs:
                report.fail(
                    "init.recovery.common.rc configfs gadget setup missing: %s"
                    % ", ".join(missing_configfs)
                )
            else:
                report.ok(
                    "init.recovery.common.rc retains configfs gadget setup "
                    "(mount configfs, sys.usb.configfs 1, functions/ffs.adb)"
                )

    usb_rc = overlay / "init.recovery.usb.rc"
    if not usb_rc.is_file():
        report.fail("recovery/root/init.recovery.usb.rc is missing")
    else:
        text = read_text_safe(usb_rc)
        if text is None:
            report.fail("recovery/root/init.recovery.usb.rc is unreadable or binary")
        else:
            active = "\n".join(
                strip_line_comment(raw, False) for raw in text.splitlines()
            )
            if "/sys/class/android_usb" in active:
                report.fail(
                    "init.recovery.usb.rc must not reference legacy "
                    "/sys/class/android_usb in active configuration"
                )
            else:
                report.ok(
                    "init.recovery.usb.rc has no active legacy "
                    "/sys/class/android_usb references"
                )

    workflow = root / ".github" / "workflows" / "build-orangefox.yml"
    text = read_text_safe(workflow)
    if text is None:
        report.fail(".github/workflows/build-orangefox.yml is missing or unreadable")
    else:
        active = "\n".join(
            strip_line_comment(raw, False) for raw in text.splitlines()
        )
        if "tools/verify_diag_image.py" in active:
            report.ok("build-orangefox.yml invokes tools/verify_diag_image.py")
        else:
            report.fail(
                "build-orangefox.yml must invoke tools/verify_diag_image.py "
                "for run-8 diagnostic payload verification"
            )
        if "run-7" in text.lower():
            report.fail("build-orangefox.yml still contains stale run-7 wording")
        else:
            report.ok("build-orangefox.yml has no stale run-7 wording")
        if "Verify run-8 diagnostic payload in vendor_boot.img" in text:
            report.ok("build-orangefox.yml names the run-8 diagnostic verification step")
        else:
            report.fail(
                "build-orangefox.yml step must be named "
                "'Verify run-8 diagnostic payload in vendor_boot.img'"
            )

    verify_tool = root / "tools" / "verify_diag_image.py"
    if not verify_tool.is_file():
        report.fail("run-8 diagnostic verifier missing: tools/verify_diag_image.py")
    else:
        verify_text = read_text_safe(verify_tool)
        if verify_text is None:
            report.fail("tools/verify_diag_image.py is unreadable or binary")
        else:
            try:
                compile(verify_text, str(verify_tool), "exec")
            except SyntaxError as exc:
                report.fail(
                    "tools/verify_diag_image.py has a Python syntax error: %s" % exc
                )
            else:
                report.ok(
                    "tools/verify_diag_image.py is present and parses as Python"
                )
            if (
                "Verify the run-7" in verify_text
                or "RMX3834 run-7 diagnostic" in verify_text
            ):
                report.fail("tools/verify_diag_image.py still contains stale run-7 wording")
            else:
                report.ok("tools/verify_diag_image.py has no stale run-7 wording")
            if "run-8" in verify_text.lower():
                report.ok("tools/verify_diag_image.py uses run-8 diagnostic wording")
            else:
                report.fail("tools/verify_diag_image.py must use run-8 diagnostic wording")


def check_graphics_drm_patch(root: Path, report: Report) -> None:
    """Validate the audited run-8 graphics_drm.cpp patch tool and CI wiring."""
    patch_tool = root / "tools" / "patch_graphics_drm.py"
    if not patch_tool.is_file():
        report.fail("graphics DRM patch tool missing: tools/patch_graphics_drm.py")
    else:
        patch_text = read_text_safe(patch_tool)
        if patch_text is None:
            report.fail("tools/patch_graphics_drm.py is unreadable or binary")
        else:
            try:
                compile(patch_text, str(patch_tool), "exec")
            except SyntaxError as exc:
                report.fail(
                    "tools/patch_graphics_drm.py has a Python syntax error: %s" % exc
                )
            else:
                report.ok(
                    "tools/patch_graphics_drm.py is present and parses as Python"
                )

    workflow = root / ".github" / "workflows" / "build-orangefox.yml"
    text = read_text_safe(workflow)
    if text is None:
        report.fail(".github/workflows/build-orangefox.yml is missing or unreadable")
        return
    active = "\n".join(
        strip_line_comment(raw, False) for raw in text.splitlines()
    )
    if (
        "tools/patch_graphics_drm.py" in active
        and 'python3 "$patch_tool" "$upstream"' in active
    ):
        report.ok(
            "build-orangefox.yml resolves and invokes "
            "tools/patch_graphics_drm.py on graphics_drm.cpp"
        )
    else:
        report.fail(
            "build-orangefox.yml must resolve tools/patch_graphics_drm.py "
            "(workspace or checked-out device tree) and run "
            'python3 "$patch_tool" "$upstream"'
        )

    markers = (
        "plane_prop_takes",
        "DRM_MODE_PROP_IMMUTABLE",
        "has_mode_properties",
        "number_of_lms = 1",
    )
    missing_markers = [marker for marker in markers if marker not in active]
    if missing_markers:
        report.fail(
            "build-orangefox.yml does not verify patched graphics_drm.cpp "
            "marker(s): %s" % ", ".join(missing_markers)
        )
    else:
        report.ok(
            "build-orangefox.yml verifies patched graphics_drm.cpp markers "
            "plane_prop_takes, DRM_MODE_PROP_IMMUTABLE, has_mode_properties "
            "and number_of_lms = 1"
        )

    if (
        "old unconditional zpos add" in active
        and 'if "plane_prop_takes" not in prefix:' in active
        and "sys.exit(0)" in active
        and "sys.exit(1)" in active
    ):
        report.ok("build-orangefox.yml rejects the old unconditional zpos add pattern")
    else:
        report.fail(
            "build-orangefox.yml must reject the old unconditional zpos add pattern"
        )

    if "GRAPHICS_DRM_PATCHED.txt" in active:
        report.ok("build-orangefox.yml writes artifacts/GRAPHICS_DRM_PATCHED.txt")
    else:
        report.fail(
            "build-orangefox.yml must write artifacts/GRAPHICS_DRM_PATCHED.txt "
            "with before/after hashes and marker lines"
        )

    if "Keep upstream OrangeFox graphics_drm.cpp" in text:
        report.fail(
            "build-orangefox.yml still contains stale step "
            "'Keep upstream OrangeFox graphics_drm.cpp'"
        )
    else:
        report.ok(
            "build-orangefox.yml stale 'Keep upstream OrangeFox "
            "graphics_drm.cpp' step is gone"
        )

    if re.search(r"upstream.{0,200}?used\s+as-is", text, re.IGNORECASE | re.DOTALL):
        report.fail(
            "build-orangefox.yml still says upstream graphics_drm.cpp is used as-is"
        )
    else:
        report.ok(
            "build-orangefox.yml stale 'upstream ... used as-is' note is gone"
        )

    legacy_copy_lines = [
        line
        for line in active.splitlines()
        if "issue_atomic" in line
        and re.search(r"\b(?:cp|mv|install|rsync|ln)\b", line)
    ]
    if legacy_copy_lines:
        report.fail(
            "build-orangefox.yml must not invoke a legacy "
            "issue_atomic/graphics_drm.cpp copy: %s"
            % legacy_copy_lines[0].strip()
        )
    else:
        report.ok(
            "build-orangefox.yml does not invoke a legacy "
            "issue_atomic/graphics_drm.cpp copy"
        )

    if re.search(r"::warning::[^\n]*issue_atomic/graphics_drm\.cpp", active):
        report.ok(
            "build-orangefox.yml warns if legacy issue_atomic/graphics_drm.cpp exists"
        )
    else:
        report.fail(
            "build-orangefox.yml must warn if legacy "
            "issue_atomic/graphics_drm.cpp exists without copying it"
        )


# ---------------------------------------------------------------------------
# Entry point


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Static validation for the RMX3834 OrangeFox device tree."
    )
    parser.add_argument(
        "--root",
        default=None,
        help="device tree root (default: two levels above .github/scripts/)",
    )
    args = parser.parse_args(argv)
    root = (
        Path(args.root).resolve()
        if args.root
        else Path(__file__).resolve().parents[2]
    )
    if not root.is_dir():
        print("validate_static: root directory not found: %s" % root)
        return 2

    report = Report()
    print("Validating RMX3834 device tree at %s" % root)

    check_required_files(root, report)
    check_prebuilts(root, report)
    assignments, _make_files = parse_make_files(root)
    check_build_config(root, assignments, report)
    check_banned_tokens(root, report)
    check_fstab_and_flags(root, report)
    check_xml_json(root, report)
    check_init_rc(root, report)
    check_run8_diag_wiring(root, report)
    check_graphics_drm_patch(root, report)

    print(
        "\nSummary: %d passed, %d failed, %d warning(s)"
        % (report.passed, len(report.failures), len(report.warnings))
    )
    if report.failures:
        print("RESULT: FAIL")
        return 1
    print("RESULT: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
