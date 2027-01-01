#!/usr/bin/env python3
"""Static validation for the RMX3834 OrangeFox device tree.

This script is deliberately stdlib-only and works with Python 3.8+ so it can
run in the lightweight GitLab CI validate job without installing packages.
It checks repository structure, prebuilt integrity, locked BoardConfig values,
stale/unsafe reference leftovers, recovery fstab/flags, XML/JSON parsing and
basic init .rc sanity.

It does NOT build Android or test the recovery on a device.  Where the stock
ramdisk export shows up in an import, that import is treated as known stock
content rather than a missing overlay file.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import stat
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
    ".gitlab-ci.yml",
    "ci/validate_static.py",
    "ci/build_orangefox.sh",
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


def check_gitlab_ci_config(root: Path, report: Report) -> None:
    """Validate .gitlab-ci.yml wiring and manual-build safety defaults."""
    ci_path = root / ".gitlab-ci.yml"
    text = read_text_safe(ci_path)
    if text is None:
        report.fail(".gitlab-ci.yml is missing or unreadable")
        return
    active = "\n".join(
        strip_line_comment(raw, False) for raw in text.splitlines()
    )
    if "ci/validate_static.py" in active:
        report.ok(".gitlab-ci.yml runs ci/validate_static.py")
    else:
        report.fail(".gitlab-ci.yml must run ci/validate_static.py")
    if "ci/build_orangefox.sh" in active:
        report.ok(".gitlab-ci.yml invokes ci/build_orangefox.sh for the manual build")
    else:
        report.fail(".gitlab-ci.yml must invoke ci/build_orangefox.sh")
    if re.search(r'(?m)^\s*RUN_NUMBER:\s*["\']?16["\']?\s*$', text):
        report.ok('.gitlab-ci.yml defines RUN_NUMBER default "16"')
    else:
        report.fail('.gitlab-ci.yml must define RUN_NUMBER default "16"')
    if re.search(r"(?m)^\s*when:\s*manual\s*$", active):
        report.ok(".gitlab-ci.yml keeps the OrangeFox build job manual-only")
    else:
        report.fail(
            ".gitlab-ci.yml must keep the OrangeFox build job manual-only "
            "(when: manual)"
        )
    if re.search(r"(?m)^\s*allow_failure:\s*true\s*$", active):
        report.ok(".gitlab-ci.yml marks the manual build job allow_failure: true")
    else:
        report.fail(
            ".gitlab-ci.yml must mark the manual build job allow_failure: true"
        )
    if (
        re.search(r"(?m)^\s*expire_in:\s*14\s+days\s*$", active)
        and re.search(r"(?m)^\s*-\s*artifacts/?\s*$", active)
    ):
        report.ok(".gitlab-ci.yml publishes artifacts/ with 14-day retention")
    else:
        report.fail(".gitlab-ci.yml must publish artifacts/ with expire_in: 14 days")
    if re.search(r"\$\{\{|\bgithub\.|\bactions/", active):
        report.fail(".gitlab-ci.yml contains GitHub Actions-only syntax")
    else:
        report.ok(".gitlab-ci.yml contains no GitHub Actions-only syntax")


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


def check_battery_config(root: Path, report: Report) -> None:
    """Require legacy battery services and reject the sc27xx-fgu percent node."""
    assignments, _make_files = parse_make_files(root)
    check_expected_literal(
        report,
        assignments,
        "TW_USE_LEGACY_BATTERY_SERVICES",
        "true",
        "battery reporting",
    )
    custom_entries = values_of(assignments, "TW_CUSTOM_BATTERY_PATH")
    bad = [
        entry
        for entry in custom_entries
        if "sc27xx-fgu" in entry.clean_value().lower()
    ]
    if bad:
        report.fail(
            "TW_CUSTOM_BATTERY_PATH must not point at sc27xx-fgu (it reports "
            "tenths of a percent, not percent); found %s"
            % describe_values(bad)
        )
    else:
        report.ok(
            "TW_CUSTOM_BATTERY_PATH does not select sc27xx-fgu "
            "(battery/capacity is the percent node)"
        )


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


FBE_KEYRING_TRIGGER = (
    "on property:ro.crypto.state=encrypted && property:ro.crypto.type=file"
)
FBE_KEYRING_ACTION = "install_keyring"
FBE_KEYRING_COMMON_RC_REL = "recovery/root/init.recovery.common.rc"
FBE_KEYRING_TEST_REL = "tests/test_fbe_keyring_trigger.py"


def check_fbe_keyring_trigger(root: Path, report: Report) -> None:
    """Validate the deferred FBE keyring property trigger and its coverage."""
    overlay = root / "recovery" / "root"
    common = overlay / "init.recovery.common.rc"
    rc_files = sorted(p for p in overlay.rglob("*.rc") if p.is_file())
    common_rel = FBE_KEYRING_COMMON_RC_REL
    problems: List[str] = []

    if not common.is_file():
        problems.append("missing %s" % common_rel)
    else:
        try:
            common_bytes = common.read_bytes()
        except OSError as exc:
            problems.append("cannot read %s: %s" % (common_rel, exc))
            common_bytes = b""
        if common_bytes and not common_bytes.endswith(b"\n"):
            problems.append("%s must end with a trailing newline" % common_rel)
        if b"\x00" in common_bytes:
            problems.append("%s contains NUL bytes" % common_rel)

    all_sections: List[Tuple[str, str, List[str]]] = []
    active_action_lines: List[Tuple[str, int, str]] = []
    crypto_setprops: List[str] = []
    wrong_crypto_headers: List[Tuple[str, str]] = []
    for rc_path in rc_files:
        rel = rc_path.relative_to(root).as_posix()
        rc_text = read_text_safe(rc_path)
        if rc_text is None:
            problems.append("%s is unreadable or binary" % rel)
            continue
        for number, raw in enumerate(rc_text.splitlines(), 1):
            code = strip_line_comment(raw, False).strip()
            if not code:
                continue
            tokens = code.split()
            if tokens and tokens[0] == FBE_KEYRING_ACTION:
                active_action_lines.append((rel, number, code))
            if re.match(r"^setprop\s+ro\.crypto\.(state|type)\b", code):
                crypto_setprops.append("%s:%d: %s" % (rel, number, code))
        for section in _parse_rc_sections(rc_text):
            header = " ".join(str(section["header"]).split())
            commands = _section_command_texts(section)
            all_sections.append((rel, header, commands))
            if (
                ("ro.crypto.state" in header or "ro.crypto.type" in header)
                and header != FBE_KEYRING_TRIGGER
            ):
                wrong_crypto_headers.append((rel, header))

    trigger_sections = [
        (rel, header, commands)
        for rel, header, commands in all_sections
        if header == FBE_KEYRING_TRIGGER
    ]
    if not trigger_sections:
        problems.append(
            "missing deferred FBE keyring trigger '%s'" % FBE_KEYRING_TRIGGER
        )
    elif len(trigger_sections) > 1:
        locations = ", ".join(
            "%s (%s)" % (rel, header)
            for rel, header, _commands in trigger_sections
        )
        problems.append(
            "expected exactly one deferred FBE keyring trigger, found %d: %s"
            % (len(trigger_sections), locations)
        )
    else:
        rel, _header, commands = trigger_sections[0]
        if rel != common_rel:
            problems.append(
                "deferred FBE keyring trigger must be in %s, found in %s"
                % (common_rel, rel)
            )
        if commands != [FBE_KEYRING_ACTION]:
            problems.append(
                "deferred FBE keyring trigger must contain only '%s', found %r"
                % (FBE_KEYRING_ACTION, commands)
            )

    if wrong_crypto_headers:
        problems.append(
            "wrong FBE keyring trigger guard: %s (expected '%s')"
            % (
                ", ".join(
                    "%s: %s" % (rel, header)
                    for rel, header in wrong_crypto_headers
                ),
                FBE_KEYRING_TRIGGER,
            )
        )

    if crypto_setprops:
        problems.append(
            "early setprop of ro.crypto.state/type is forbidden in rc files: %s"
            % "; ".join(crypto_setprops)
        )

    if not active_action_lines:
        problems.append(
            "missing active '%s' action in recovery/root rc files"
            % FBE_KEYRING_ACTION
        )
    elif len(active_action_lines) > 1:
        locations = ", ".join(
            "%s:%d: %s" % (rel, number, code)
            for rel, number, code in active_action_lines
        )
        problems.append(
            "expected exactly one active '%s' across recovery/root rc files, "
            "found %d: %s"
            % (FBE_KEYRING_ACTION, len(active_action_lines), locations)
        )
    for rel, number, code in active_action_lines:
        if rel != common_rel:
            problems.append(
                "'%s' action must be only in %s, found in %s:%d"
                % (FBE_KEYRING_ACTION, common_rel, rel, number)
            )
        if code != FBE_KEYRING_ACTION:
            problems.append(
                "'%s' action must have no arguments: %s:%d: %s"
                % (FBE_KEYRING_ACTION, rel, number, code)
            )

    for rel, header, commands in all_sections:
        if not any(
            command.split()[:1] == [FBE_KEYRING_ACTION]
            for command in commands
        ):
            continue
        if rel != common_rel or header != FBE_KEYRING_TRIGGER:
            problems.append(
                "'%s' action must be the sole action of '%s' in %s, "
                "found under '%s' in %s"
                % (
                    FBE_KEYRING_ACTION,
                    FBE_KEYRING_TRIGGER,
                    common_rel,
                    header,
                    rel,
                )
            )

    if common.is_file() and not problems:
        common_text = read_text_safe(common)
        if common_text is not None:
            common_sections = _parse_rc_sections(common_text)
            if (
                not common_sections
                or " ".join(str(common_sections[-1]["header"]).split())
                != FBE_KEYRING_TRIGGER
            ):
                problems.append(
                    "deferred FBE keyring trigger must be the final action "
                    "block in %s" % common_rel
                )

    if problems:
        report.fail(
            "FBE keyring trigger invalid: %s" % "; ".join(problems)
        )
    else:
        report.ok(
            "%s defers the single install_keyring action to '%s' with no "
            "early crypto setprop" % (common_rel, FBE_KEYRING_TRIGGER)
        )

    test_path = root / FBE_KEYRING_TEST_REL
    if not test_path.is_file():
        report.fail(
            "FBE keyring trigger tests missing: %s" % FBE_KEYRING_TEST_REL
        )
    else:
        test_text = read_text_safe(test_path)
        if test_text is None:
            report.fail("%s is unreadable or binary" % FBE_KEYRING_TEST_REL)
        else:
            missing_test = [
                marker
                for marker in (
                    FBE_KEYRING_TRIGGER,
                    "install_keyring",
                    "on init",
                    "test_single_install_keyring_only_in_common_rc",
                    "test_install_keyring_not_in_any_other_action_block",
                    "test_deferred_trigger_exact_and_sole_action",
                    "test_no_early_crypto_setprop_in_rc_files",
                    "test_common_rc_trailing_newline_and_active_sanity",
                )
                if marker not in test_text
            ]
            if missing_test:
                report.fail(
                    "%s lacks FBE keyring trigger coverage marker(s): %s"
                    % (FBE_KEYRING_TEST_REL, ", ".join(missing_test))
                )
            else:
                report.ok(
                    "%s covers the single deferred install_keyring trigger, "
                    "absence from on init/other actions, and no early "
                    "ro.crypto setprop" % FBE_KEYRING_TEST_REL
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

    ciscript = root / "ci" / "build_orangefox.sh"
    ci_yml = root / ".gitlab-ci.yml"
    text = read_text_safe(ciscript)
    ci_text = read_text_safe(ci_yml) or ""
    if text is None:
        report.fail("ci/build_orangefox.sh is missing or unreadable")
    else:
        active = "\n".join(
            strip_line_comment(raw, False) for raw in text.splitlines()
        )
        if "tools/verify_diag_image.py" in active:
            report.ok("ci/build_orangefox.sh invokes tools/verify_diag_image.py")
        else:
            report.fail(
                "ci/build_orangefox.sh must invoke tools/verify_diag_image.py "
                "for run-8 diagnostic payload verification"
            )
        if "run-7" in text.lower() or "run-7" in ci_text.lower():
            report.fail(
                ".gitlab-ci.yml / ci/build_orangefox.sh still contain stale "
                "run-7 wording"
            )
        else:
            report.ok(
                ".gitlab-ci.yml and ci/build_orangefox.sh have no stale "
                "run-7 wording"
            )
        if "Verify run-8 diagnostic payload in vendor_boot.img" in active:
            report.ok(
                "ci/build_orangefox.sh names the run-8 diagnostic verification step"
            )
        else:
            report.fail(
                "ci/build_orangefox.sh step must be named "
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

    ciscript = root / "ci" / "build_orangefox.sh"
    ci_yml = root / ".gitlab-ci.yml"
    text = read_text_safe(ciscript)
    ci_text = read_text_safe(ci_yml) or ""
    if text is None:
        report.fail("ci/build_orangefox.sh is missing or unreadable")
        return
    active = "\n".join(
        strip_line_comment(raw, False) for raw in text.splitlines()
    )
    combined_active = active + "\n" + "\n".join(
        strip_line_comment(raw, False) for raw in ci_text.splitlines()
    )
    combined_text = text + "\n" + ci_text
    if (
        "tools/patch_graphics_drm.py" in combined_active
        and 'python3 "$patch_tool" "$upstream"' in combined_active
    ):
        report.ok(
            "GitLab CI build configuration resolves and invokes "
            "tools/patch_graphics_drm.py on graphics_drm.cpp"
        )
    else:
        report.fail(
            "GitLab CI build configuration must resolve tools/patch_graphics_drm.py "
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
            "GitLab CI build configuration does not verify patched graphics_drm.cpp "
            "marker(s): %s" % ", ".join(missing_markers)
        )
    else:
        report.ok(
            "GitLab CI build configuration verifies patched graphics_drm.cpp markers "
            "plane_prop_takes, DRM_MODE_PROP_IMMUTABLE, has_mode_properties "
            "and number_of_lms = 1"
        )

    if (
        "old unconditional zpos add" in active
        and 'if "plane_prop_takes" not in prefix:' in active
        and "sys.exit(0)" in active
        and "sys.exit(1)" in active
    ):
        report.ok("GitLab CI build configuration rejects the old unconditional zpos add pattern")
    else:
        report.fail(
            "GitLab CI build configuration must reject the old unconditional zpos add pattern"
        )

    if "GRAPHICS_DRM_PATCHED.txt" in active:
        report.ok("GitLab CI build configuration writes artifacts/GRAPHICS_DRM_PATCHED.txt")
    else:
        report.fail(
            "GitLab CI build configuration must write artifacts/GRAPHICS_DRM_PATCHED.txt "
            "with before/after hashes and marker lines"
        )

    if "Keep upstream OrangeFox graphics_drm.cpp" in combined_text:
        report.fail(
            "GitLab CI build configuration still contains stale step "
            "'Keep upstream OrangeFox graphics_drm.cpp'"
        )
    else:
        report.ok(
            "GitLab CI build configuration stale 'Keep upstream OrangeFox "
            "graphics_drm.cpp' step is gone"
        )

    if re.search(
        r"upstream.{0,200}?used\s+as-is", combined_text, re.IGNORECASE | re.DOTALL
    ):
        report.fail(
            "GitLab CI build configuration still says upstream "
            "graphics_drm.cpp is used as-is"
        )
    else:
        report.ok(
            "GitLab CI build configuration stale 'upstream ... used as-is' "
            "note is gone"
        )

    legacy_copy_lines = [
        line
        for line in active.splitlines()
        if "issue_atomic" in line
        and re.search(r"\b(?:cp|mv|install|rsync|ln)\b", line)
    ]
    if legacy_copy_lines:
        report.fail(
            "GitLab CI build configuration must not invoke a legacy "
            "issue_atomic/graphics_drm.cpp copy: %s"
            % legacy_copy_lines[0].strip()
        )
    else:
        report.ok(
            "GitLab CI build configuration does not invoke a legacy "
            "issue_atomic/graphics_drm.cpp copy"
        )

    if re.search(
        r"(?:^|[^A-Za-z0-9_])WARNING:[^\n]*issue_atomic/graphics_drm\.cpp",
        combined_active,
    ):
        report.ok(
            "GitLab CI build configuration warns if legacy "
            "issue_atomic/graphics_drm.cpp exists"
        )
    else:
        report.fail(
            "GitLab CI build configuration must warn if legacy "
            "issue_atomic/graphics_drm.cpp exists without copying it"
        )


# ---------------------------------------------------------------------------
# Run-11 checks


def _active_code_lines(path: Path) -> Optional[List[Tuple[int, str]]]:
    text = read_text_safe(path)
    if text is None:
        return None
    result: List[Tuple[int, str]] = []
    for number, raw in enumerate(text.splitlines(), 1):
        code = strip_line_comment(raw, False).strip()
        if code:
            result.append((number, code))
    return result


def _parse_rc_sections(text: str) -> List[Dict[str, object]]:
    sections: List[Dict[str, object]] = []
    current: Optional[Dict[str, object]] = None
    for number, raw in enumerate(text.splitlines(), 1):
        code_raw = strip_line_comment(raw, False).rstrip()
        if not code_raw.strip():
            continue
        if not code_raw[:1].isspace():
            header = code_raw.strip()
            kind = header.split(None, 1)[0]
            current = {
                "kind": kind,
                "header": header,
                "line": number,
                "commands": [],
            }
            sections.append(current)
        elif current is not None:
            commands = current["commands"]
            assert isinstance(commands, list)
            commands.append((number, code_raw.strip()))
    return sections


def _service_blocks(text: str) -> Dict[str, List[Dict[str, object]]]:
    services: Dict[str, List[Dict[str, object]]] = {}
    for section in _parse_rc_sections(text):
        if section["kind"] != "service":
            continue
        header = str(section["header"])
        parts = header.split(None, 2)
        if len(parts) < 2:
            continue
        services.setdefault(parts[1], []).append(section)
    return services


def _section_command_texts(section: Dict[str, object]) -> List[str]:
    commands = section.get("commands", [])
    assert isinstance(commands, list)
    return [" ".join(str(item[1]).split()) for item in commands]


RUN16_WRAPPER_REL = "system/bin/vendor.sprd.hardware.boot@1.2-service"
RUN16_WRAPPER_SIZE = 26080
RUN16_WRAPPER_SHA256 = (
    "691e74eea0e34065e81650b0ca2bf12862a2310b1ba0d0c6daa126b11ec7e368"
)
RUN16_BOOT_BINARY = "/system/bin/vendor.sprd.hardware.boot@1.2-service"
RUN16_LD_LIBRARY_PATH = (
    "/system/lib64/boot-compat:/vendor/lib64:/vendor/lib:"
    "/system/lib64:/system/lib64/hw:/system/lib:/sbin"
)
RUN16_HWSERVICE_REL = "vendor/etc/selinux/vendor_hwservice_contexts"
RUN16_HWSERVICE_FQNAME = "vendor.sprd.hardware.boot::IBootControl"
RUN16_HWSERVICE_CONTEXT = "u:object_r:hal_bootctl_hwservice:s0"
RUN16_HWSERVICE_LINE = (
    RUN16_HWSERVICE_FQNAME + "   " + RUN16_HWSERVICE_CONTEXT
)


def _vendor_hwservice_contexts_errors(path: Path) -> List[str]:
    """Strictly validate the run-16 one-line vendor hwservice label overlay."""
    errors: List[str] = []
    if path.is_symlink():
        return ["%s must be a regular file, not a symlink" % RUN16_HWSERVICE_REL]
    if not path.is_file():
        return ["missing %s" % RUN16_HWSERVICE_REL]
    try:
        st = path.lstat()
        data = path.read_bytes()
    except OSError as exc:
        return ["cannot read %s: %s" % (RUN16_HWSERVICE_REL, exc)]
    if not stat.S_ISREG(st.st_mode):
        errors.append("%s is not a regular file" % RUN16_HWSERVICE_REL)
    if (st.st_mode & 0o777) != 0o644:
        errors.append(
            "%s mode %04o, expected 0644"
            % (RUN16_HWSERVICE_REL, st.st_mode & 0o777)
        )
    if not data.endswith(b"\n"):
        errors.append("%s must be newline-terminated" % RUN16_HWSERVICE_REL)
    if b"\x00" in data:
        errors.append("%s contains NUL bytes" % RUN16_HWSERVICE_REL)
        return errors
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        errors.append("%s is not valid UTF-8" % RUN16_HWSERVICE_REL)
        return errors
    lines = text.splitlines()
    if len(lines) != 1:
        errors.append(
            "%s must contain exactly one line, found %d"
            % (RUN16_HWSERVICE_REL, len(lines))
        )
    active: List[Tuple[int, str]] = []
    comments = 0
    for number, raw in enumerate(lines, 1):
        stripped = raw.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            comments += 1
            continue
        active.append((number, stripped))
    if comments:
        errors.append("%s must not contain comments" % RUN16_HWSERVICE_REL)
    if len(active) != 1:
        errors.append(
            "%s must contain exactly one active mapping, found %d"
            % (RUN16_HWSERVICE_REL, len(active))
        )
    else:
        _number, line = active[0]
        tokens = line.split()
        if len(tokens) != 2:
            errors.append(
                "%s active mapping is malformed: %r"
                % (RUN16_HWSERVICE_REL, line)
            )
        else:
            if tokens[0] != RUN16_HWSERVICE_FQNAME:
                errors.append(
                    "%s unexpected active mapping fqname %r"
                    % (RUN16_HWSERVICE_REL, tokens[0])
                )
            if tokens[1] != RUN16_HWSERVICE_CONTEXT:
                errors.append(
                    "%s maps %s to %r, expected %s"
                    % (
                        RUN16_HWSERVICE_REL,
                        tokens[0],
                        tokens[1],
                        RUN16_HWSERVICE_CONTEXT,
                    )
                )
    expected_text = RUN16_HWSERVICE_LINE + "\n"
    if data != expected_text.encode("utf-8") and not errors:
        errors.append(
            "%s content %r, expected exactly %r"
            % (RUN16_HWSERVICE_REL, text, expected_text)
        )
    return errors


def _aidl_fqnames(hal: ET.Element) -> Set[str]:
    result: Set[str] = set()
    for fqname in hal.findall("fqname"):
        value = (fqname.text or "").strip()
        if value:
            result.add(value)
    for interface in hal.findall("interface"):
        name_el = interface.find("name")
        instance_el = interface.find("instance")
        name = (name_el.text or "").strip() if name_el is not None else ""
        instance = (
            (instance_el.text or "").strip()
            if instance_el is not None
            else ""
        )
        if name and instance:
            result.add("%s/%s" % (name, instance))
        elif name:
            result.add(name)
    return result


def check_run11_vintf(root: Path, report: Report) -> None:
    """Validate run-11 VINTF manifests and fragment consistency."""
    overlay = root / "recovery" / "root"
    vintf_dir = overlay / "vendor" / "etc" / "vintf"
    main_manifest = vintf_dir / "manifest.xml"
    fragment_dir = vintf_dir / "manifest"
    boot_override = fragment_dir / "android.hardware.boot@1.1.xml"
    framework_manifest = overlay / "system" / "manifest.xml"

    required = (
        main_manifest,
        framework_manifest,
        boot_override,
    )
    missing = [
        p.relative_to(root).as_posix() for p in required if not p.is_file()
    ]
    if missing:
        report.fail(
            "run-11 VINTF required manifest(s) missing: %s"
            % ", ".join(missing)
        )
    else:
        report.ok(
            "run-11 VINTF required manifests exist: vendor/etc/vintf/manifest.xml, "
            "system/manifest.xml, vendor/etc/vintf/manifest/android.hardware.boot@1.1.xml"
        )

    fragment_files = (
        sorted(p for p in fragment_dir.glob("*.xml") if p.is_file())
        if fragment_dir.is_dir()
        else []
    )
    manifest_files: List[Tuple[str, Path, Optional[str]]] = []
    if main_manifest.is_file():
        manifest_files.append(("vendor main manifest", main_manifest, "device"))
    if framework_manifest.is_file():
        manifest_files.append(("framework manifest", framework_manifest, "framework"))
    for fragment in fragment_files:
        manifest_files.append(
            ("fragment %s" % fragment.name, fragment, "device")
        )

    parsed: Dict[Path, ET.Element] = {}
    manifest_errors: List[str] = []
    for label, path, expected_type in manifest_files:
        try:
            element = ET.parse(str(path)).getroot()
        except Exception as exc:
            manifest_errors.append(
                "%s (%s): XML parse error: %s"
                % (label, path.relative_to(root).as_posix(), exc)
            )
            continue
        parsed[path] = element
        if element.tag != "manifest":
            manifest_errors.append(
                "%s: root element is <%s>, expected <manifest>"
                % (label, element.tag)
            )
        version = (element.get("version") or "").strip()
        version_match = re.match(r"^(\d+)\.(\d+)$", version)
        if not version_match:
            manifest_errors.append(
                "%s: missing/invalid manifest version %r" % (label, version)
            )
        else:
            version_tuple = (
                int(version_match.group(1)),
                int(version_match.group(2)),
            )
            if version_tuple > (4, 0):
                manifest_errors.append(
                    "%s: manifest version %s exceeds built libvintf meta-version 4.0"
                    % (label, version)
                )
        manifest_type = (element.get("type") or "").strip()
        if expected_type and manifest_type != expected_type:
            manifest_errors.append(
                "%s: type is %r, expected %r"
                % (label, manifest_type, expected_type)
            )

    if manifest_errors:
        report.fail("run-11 VINTF manifest errors: %s" % "; ".join(manifest_errors))
    elif not manifest_files:
        report.fail("run-11 VINTF: no manifest files parsed")
    else:
        report.ok(
            "run-11 VINTF parsed %d manifest(s): version <= 4.0 and expected types"
            % len(manifest_files)
        )

    framework_root = parsed.get(framework_manifest)
    if framework_root is not None:
        version = (framework_root.get("version") or "").strip()
        if version != "1.0":
            report.fail(
                "run-11 VINTF system/manifest.xml must be legacy version 1.0 "
                "(found %r)" % version
            )
        elif (framework_root.get("type") or "").strip() != "framework":
            report.fail(
                "run-11 VINTF system/manifest.xml must have type=\"framework\""
            )
        else:
            framework_ok = False
            wrong_keystore_format = False
            for hal in framework_root.findall("hal"):
                if (hal.get("format") or "").strip() != "aidl":
                    continue
                name_el = hal.find("name")
                name = (name_el.text or "").strip() if name_el is not None else ""
                if name != "android.system.keystore2":
                    continue
                for interface in hal.findall("interface"):
                    iname_el = interface.find("name")
                    inst_el = interface.find("instance")
                    iname = (
                        (iname_el.text or "").strip()
                        if iname_el is not None
                        else ""
                    )
                    inst = (
                        (inst_el.text or "").strip()
                        if inst_el is not None
                        else ""
                    )
                    if iname == "IKeystoreService" and inst == "default":
                        framework_ok = True
                if not framework_ok:
                    wrong_keystore_format = True
            if framework_ok:
                report.ok(
                    "run-11 VINTF system/manifest.xml declares AIDL "
                    "android.system.keystore2.IKeystoreService/default"
                )
            else:
                detail = (
                    " (android.system.keystore2 present without expected "
                    "<interface> tags)"
                    if wrong_keystore_format
                    else ""
                )
                report.fail(
                    "run-11 VINTF system/manifest.xml missing AIDL "
                    "android.system.keystore2.IKeystoreService/default%s" % detail
                )

    main_root = parsed.get(main_manifest)
    if main_root is not None:
        expected_boot = {
            ("android.hardware.boot", "IBootControl/default"),
            ("vendor.sprd.hardware.boot", "IUniBootControl/default"),
        }
        found_boot: Set[Tuple[str, str]] = set()
        for hal in main_root.findall("hal"):
            if (hal.get("format") or "").strip() != "aidl":
                continue
            name_el = hal.find("name")
            name = (name_el.text or "").strip() if name_el is not None else ""
            for fqname in _aidl_fqnames(hal):
                found_boot.add((name, fqname))
        missing_boot = sorted(
            "%s.%s" % item for item in expected_boot if item not in found_boot
        )
        if missing_boot:
            report.fail(
                "run-11 VINTF vendor/etc/vintf/manifest.xml missing AIDL "
                "declaration(s): %s" % ", ".join(missing_boot)
            )
        else:
            report.ok(
                "run-11 VINTF vendor/etc/vintf/manifest.xml declares AIDL "
                "android.hardware.boot.IBootControl/default and "
                "vendor.sprd.hardware.boot.IUniBootControl/default"
            )

    boot_root = parsed.get(boot_override)
    if boot_root is not None:
        hal_children = boot_root.findall("hal")
        all_children = list(boot_root)
        if hal_children or all_children:
            report.fail(
                "run-11 VINTF android.hardware.boot@1.1.xml must be an empty "
                "device override (found %d child element(s))"
                % len(all_children)
            )
        elif (boot_root.get("version") or "").strip() != "1.0":
            report.fail(
                "run-11 VINTF android.hardware.boot@1.1.xml must have version 1.0"
            )
        else:
            report.ok(
                "run-11 VINTF android.hardware.boot@1.1.xml is an empty version 1.0 "
                "device override"
            )

    conflict_errors: List[str] = []
    if fragment_dir.is_dir():
        seen_names: Dict[str, str] = {}
        for fragment in fragment_files:
            folded = fragment.name.casefold()
            if folded in seen_names:
                conflict_errors.append(
                    "identically-named/case-colliding fragments: %s and %s"
                    % (seen_names[folded], fragment.name)
                )
            else:
                seen_names[folded] = fragment.name
            if (
                folded.startswith("android.hardware.boot")
                and fragment.name != boot_override.name
            ):
                conflict_errors.append(
                    "conflicting/extra boot fragment introduced: %s" % fragment.name
                )

    declarations: Dict[Tuple[str, ...], List[str]] = {}
    for label, path, _expected_type in manifest_files:
        element = parsed.get(path)
        if element is None:
            continue
        for hal in element.findall("hal"):
            fmt = (hal.get("format") or "").strip()
            name_el = hal.find("name")
            name = (name_el.text or "").strip() if name_el is not None else ""
            if fmt == "hidl" and name in (
                "android.hardware.boot",
                "vendor.sprd.hardware.boot",
            ):
                conflict_errors.append(
                    "%s declares conflicting HIDL %s HAL" % (label, name)
                )
            version_el = hal.find("version")
            version = (
                (version_el.text or "").strip()
                if version_el is not None
                else ""
            )
            if fmt == "aidl":
                for fqname in _aidl_fqnames(hal):
                    declarations.setdefault(
                        ("aidl", name, fqname), []
                    ).append(label)
            elif fmt == "hidl":
                interfaces = []
                for interface in hal.findall("interface"):
                    iname_el = interface.find("name")
                    inst_el = interface.find("instance")
                    iname = (
                        (iname_el.text or "").strip()
                        if iname_el is not None
                        else ""
                    )
                    inst = (
                        (inst_el.text or "").strip()
                        if inst_el is not None
                        else ""
                    )
                    interfaces.append("%s/%s" % (iname, inst))
                if not interfaces:
                    interfaces.append("")
                for interface in interfaces:
                    declarations.setdefault(
                        ("hidl", name, version, interface), []
                    ).append(label)

    for key, locations in sorted(declarations.items()):
        if len(locations) > 1:
            conflict_errors.append(
                "duplicate HAL declaration %s in %s"
                % (".".join(key), ", ".join(sorted(set(locations))))
            )

    if conflict_errors:
        report.fail(
            "run-11 VINTF fragment conflict(s): %s"
            % "; ".join(conflict_errors)
        )
    else:
        report.ok(
            "run-11 VINTF has no duplicate/conflicting fragments or HAL "
            "declarations (%d fragment(s) checked)" % len(fragment_files)
        )


def check_run11_selinux_init(root: Path, report: Report) -> None:
    """Validate run-11 SELinux contexts, init labels/restorecon and overrides."""
    overlay = root / "recovery" / "root"

    file_contexts = overlay / "vendor_file_contexts"
    expected_file_contexts = (
        (
            r"/(vendor|system/vendor)/bin/tee_rpc",
            "u:object_r:tee_exec:s0",
        ),
        (
            r"/(vendor|system/vendor)/bin/hw/android\.hardware\.gatekeeper@1\.0-service\.trusty",
            "u:object_r:hal_gatekeeper_default_exec:s0",
        ),
        (
            r"/(vendor|system/vendor)/bin/hw/android\.hardware\.security\.keymint@2\.0-unisoc\.service\.trusty",
            "u:object_r:hal_keymint_default_exec:s0",
        ),
        (
            "/dev/trusty-ipc-dev0",
            "u:object_r:tee_device:s0",
        ),
    )
    if not file_contexts.is_file():
        report.fail("run-11 SELinux file contexts missing: recovery/root/vendor_file_contexts")
    else:
        lines = _active_code_lines(file_contexts)
        if lines is None:
            report.fail("recovery/root/vendor_file_contexts is unreadable or binary")
        else:
            by_path: Dict[str, List[Tuple[int, List[str]]]] = {}
            for number, code in lines:
                tokens = code.split()
                by_path.setdefault(tokens[0], []).append((number, tokens))
            problems: List[str] = []
            for path_regex, expected_context in expected_file_contexts:
                entries = by_path.get(path_regex, [])
                if not entries:
                    problems.append("missing %s" % path_regex)
                    continue
                if len(entries) > 1:
                    problems.append(
                        "%s appears %d times" % (path_regex, len(entries))
                    )
                    continue
                number, tokens = entries[0]
                if len(tokens) != 2 or tokens[1] != expected_context:
                    problems.append(
                        "line %d maps %s to %r, expected %r"
                        % (
                            number,
                            path_regex,
                            " ".join(tokens[1:]),
                            expected_context,
                        )
                    )
            if problems:
                report.fail(
                    "run-11 SELinux vendor_file_contexts labels invalid: %s"
                    % "; ".join(problems)
                )
            else:
                report.ok(
                    "run-11 SELinux vendor_file_contexts has the four exact "
                    "targeted labels (tee_exec, gatekeeper/keymint exec, tee_device)"
                )

    service_contexts = overlay / "vendor_service_contexts"
    expected_service_contexts = (
        "vendor.sprd.hardware.trusty.ITrustyClientProvider/default",
        "android.hardware.boot.IBootControl/default",
        "vendor.sprd.hardware.boot.IUniBootControl/default",
    )
    if not service_contexts.is_file():
        report.fail(
            "run-11 SELinux service contexts missing: recovery/root/vendor_service_contexts"
        )
    else:
        lines = _active_code_lines(service_contexts)
        if lines is None:
            report.fail(
                "recovery/root/vendor_service_contexts is unreadable or binary"
            )
        else:
            by_service: Dict[str, List[Tuple[int, List[str]]]] = {}
            for number, code in lines:
                tokens = code.split()
                by_service.setdefault(tokens[0], []).append((number, tokens))
            problems = []
            for service in expected_service_contexts:
                entries = by_service.get(service, [])
                if not entries:
                    problems.append("missing %s" % service)
                    continue
                if len(entries) > 1:
                    problems.append("%s appears %d times" % (service, len(entries)))
                    continue
                number, tokens = entries[0]
                if (
                    len(tokens) != 2
                    or tokens[1] != "u:object_r:recovery_service:s0"
                ):
                    problems.append(
                        "line %d maps %s to %r, expected recovery_service"
                        % (number, service, " ".join(tokens[1:]))
                    )
            if problems:
                report.fail(
                    "run-11 SELinux vendor_service_contexts mappings invalid: %s"
                    % "; ".join(problems)
                )
            else:
                report.ok(
                    "run-11 SELinux vendor_service_contexts maps trusty and both "
                    "boot AIDL services to recovery_service"
                )

    common = overlay / "init.recovery.common.rc"
    common_sections: List[Dict[str, object]] = []
    common_text: Optional[str] = None
    if not common.is_file():
        report.fail("run-11 init missing: recovery/root/init.recovery.common.rc")
    else:
        common_text = read_text_safe(common)
        if common_text is None:
            report.fail("recovery/root/init.recovery.common.rc is unreadable or binary")
        else:
            common_sections = _parse_rc_sections(common_text)
            services = _service_blocks(common_text)
            service_problems: List[str] = []
            for service_name in (
                "create_splloader_dual_slot_byname_path",
                "rmx3834-diag",
            ):
                blocks = services.get(service_name, [])
                if not blocks:
                    service_problems.append("missing service %s" % service_name)
                    continue
                if len(blocks) != 1:
                    service_problems.append(
                        "service %s defined %d times"
                        % (service_name, len(blocks))
                    )
                    continue
                options = _section_command_texts(blocks[0])
                seclabels = [
                    option for option in options if option.startswith("seclabel ")
                ]
                if seclabels != ["seclabel u:r:recovery:s0"]:
                    service_problems.append(
                        "%s seclabel options are %r, expected only "
                        "'seclabel u:r:recovery:s0'"
                        % (service_name, seclabels)
                    )
            active_common = "\n".join(
                strip_line_comment(raw, False)
                for raw in common_text.splitlines()
            )
            if "u:r:create_spl_link_recovery:s0" in active_common:
                service_problems.append(
                    "stale invalid seclabel u:r:create_spl_link_recovery:s0 remains"
                )
            if service_problems:
                report.fail(
                    "run-11 init common service seclabel error(s): %s"
                    % "; ".join(service_problems)
                )
            else:
                report.ok(
                    "run-11 init.recovery.common.rc sets seclabel "
                    "u:r:recovery:s0 on create_splloader_dual_slot_byname_path "
                    "and rmx3834-diag"
                )

            post_sections = [
                section
                for section in common_sections
                if section["kind"] == "on"
                and " ".join(str(section["header"]).split()) == "on post-fs-data"
            ]
            expected_restorecon = (
                "restorecon /system/bin/linker64",
                "restorecon_recursive /system/lib64",
                "restorecon_recursive /vendor/lib64",
                "restorecon_recursive /linkerconfig",
                "restorecon /vendor/bin/tee_rpc",
                "restorecon /vendor/bin/hw/android.hardware.gatekeeper@1.0-service.trusty",
                "restorecon /vendor/bin/hw/android.hardware.security.keymint@2.0-unisoc.service.trusty",
                "restorecon /dev/trusty-ipc-dev0",
            )
            if not post_sections:
                report.fail(
                    "run-11 init.recovery.common.rc lacks 'on post-fs-data' section"
                )
            else:
                commands = []
                for section in post_sections:
                    commands.extend(_section_command_texts(section))
                command_set = set(commands)
                missing_restorecon = [
                    command
                    for command in expected_restorecon
                    if command not in command_set
                ]
                if missing_restorecon:
                    report.fail(
                        "run-11 init.recovery.common.rc on post-fs-data missing "
                        "targeted restorecon command(s): %s"
                        % "; ".join(missing_restorecon)
                    )
                else:
                    report.ok(
                        "run-11 init.recovery.common.rc on post-fs-data has all "
                        "8 targeted restorecon commands"
                    )

    forbidden_recursive: List[str] = []
    forbidden_bases = ("/system/bin", "/system/bin/hw", "/vendor/bin/hw")
    for rc_path in sorted(overlay.rglob("*.rc")):
        lines = _active_code_lines(rc_path)
        if lines is None:
            continue
        rel = rc_path.relative_to(root).as_posix()
        for number, code in lines:
            tokens = code.split()
            if not tokens or tokens[0] != "restorecon_recursive":
                continue
            for arg in tokens[1:]:
                path_arg = arg.strip("\"'")
                for base in forbidden_bases:
                    if (
                        path_arg == base
                        or path_arg.startswith(base + "/")
                        or path_arg.startswith(base + "*")
                    ):
                        forbidden_recursive.append(
                            "%s:%d: %s" % (rel, number, code)
                        )
                        break
    if forbidden_recursive:
        report.fail(
            "run-11 init forbids restorecon_recursive over /system/bin, "
            "/system/bin/hw or /vendor/bin/hw: %s"
            % "; ".join(forbidden_recursive)
        )
    else:
        report.ok(
            "run-11 init has no restorecon_recursive over /system/bin, "
            "/system/bin/hw or /vendor/bin/hw"
        )

    hulk_rc = overlay / "init.recovery.ums9230_hulk.rc"
    ordering_errors: List[str] = []
    if not hulk_rc.is_file():
        ordering_errors.append("missing recovery/root/init.recovery.ums9230_hulk.rc")
    else:
        hulk_text = read_text_safe(hulk_rc)
        if hulk_text is None:
            ordering_errors.append(
                "recovery/root/init.recovery.ums9230_hulk.rc unreadable/binary"
            )
        else:
            hulk_sections = _parse_rc_sections(hulk_text)
            import_line: Optional[int] = None
            for section in hulk_sections:
                if section["kind"] != "import":
                    continue
                header = " ".join(str(section["header"]).split())
                parts = header.split(None, 1)
                if len(parts) == 2 and parts[1].strip("\"'") == "/init.recovery.common.rc":
                    import_line = int(section["line"])
                    break
            boot_sections = [
                section
                for section in hulk_sections
                if section["kind"] == "on"
                and " ".join(str(section["header"]).split()) == "on boot"
            ]
            boot_with_starts = []
            for section in boot_sections:
                commands = _section_command_texts(section)
                if (
                    "class_start hal" in commands
                    or "class_start early_hal" in commands
                ):
                    boot_with_starts.append((section, commands))
            if import_line is None:
                ordering_errors.append(
                    "init.recovery.ums9230_hulk.rc does not import "
                    "/init.recovery.common.rc"
                )
            elif not boot_with_starts:
                ordering_errors.append(
                    "init.recovery.ums9230_hulk.rc has no on boot "
                    "class_start hal/early_hal section"
                )
            else:
                for section, commands in boot_with_starts:
                    boot_line = int(section["line"])
                    if import_line >= boot_line:
                        ordering_errors.append(
                            "import /init.recovery.common.rc (line %d) must "
                            "precede on boot class_start hal/early_hal (line %d)"
                            % (import_line, boot_line)
                        )
                    for needed in ("class_start hal", "class_start early_hal"):
                        if needed not in commands:
                            ordering_errors.append(
                                "on boot section at line %d lacks %s"
                                % (boot_line, needed)
                            )
            for rc_path in sorted(overlay.rglob("*.rc")):
                lines = _active_code_lines(rc_path)
                if lines is None:
                    continue
                for number, code in lines:
                    if re.match(
                        r"^class_start\s+(?:hal|early_hal)(?:\s|$)", code
                    ):
                        # This concise check catches class_start outside an on
                        # boot block; boot ordering itself is checked above.
                        sections = _parse_rc_sections(
                            read_text_safe(rc_path) or ""
                        )
                        in_boot = any(
                            section["kind"] == "on"
                            and " ".join(str(section["header"]).split()) == "on boot"
                            and any(
                                cmd_line == number and cmd == code
                                for cmd_line, cmd in section["commands"]  # type: ignore[misc]
                            )
                            for section in sections
                        )
                        if not in_boot:
                            ordering_errors.append(
                                "%s:%d: %s is outside an on boot section"
                                % (
                                    rc_path.relative_to(root).as_posix(),
                                    number,
                                    code,
                                )
                            )
    if ordering_errors:
        report.fail(
            "run-11 init restorecon/class_start ordering error(s): %s"
            % "; ".join(ordering_errors)
        )
    else:
        report.ok(
            "run-11 init restorecon ordering: common import precedes on boot "
            "class_start hal/early_hal and post-fs-data restorecon is registered"
        )

    rc_expectations = (
        (
            "vendor/etc/init/trusty-default.rc",
            "vendor.sprd.hardware.trusty-service",
            None,
        ),
        (
            "system/etc/init/android.hardware.boot-service.default_recovery.rc",
            "vendor.boot-default",
            "interface aidl android.hardware.boot.IBootControl/default",
        ),
        (
            "system/etc/init/vendor.sprd.hardware.boot-service.default_recovery.rc",
            "vendor.sprd.boot-aidl-V1-recovery",
            "interface aidl vendor.sprd.hardware.boot.IUniBootControl/default",
        ),
    )
    for rel, service_name, interface_line in rc_expectations:
        rc_path = overlay / rel
        if not rc_path.is_file():
            report.fail("run-11 rc override missing: recovery/root/%s" % rel)
            continue
        rc_text = read_text_safe(rc_path)
        if rc_text is None:
            report.fail("recovery/root/%s is unreadable or binary" % rel)
            continue
        services = _service_blocks(rc_text)
        blocks = services.get(service_name, [])
        problems: List[str] = []
        if len(blocks) != 1:
            problems.append(
                "expected exactly one service %s, found %d"
                % (service_name, len(blocks))
            )
        else:
            options = _section_command_texts(blocks[0])
            seclabels = [
                option for option in options if option.startswith("seclabel ")
            ]
            if seclabels != ["seclabel u:r:recovery:s0"]:
                problems.append(
                    "seclabel options %r, expected only "
                    "'seclabel u:r:recovery:s0'" % (seclabels,)
                )
            if interface_line is not None and interface_line not in options:
                problems.append("missing '%s'" % interface_line)
        if problems:
            report.fail(
                "run-11 rc override recovery/root/%s invalid: %s"
                % (rel, "; ".join(problems))
            )
        else:
            if interface_line is None:
                report.ok(
                    "run-11 rc override recovery/root/%s uses seclabel "
                    "u:r:recovery:s0" % rel
                )
            else:
                report.ok(
                    "run-11 rc override recovery/root/%s uses seclabel "
                    "u:r:recovery:s0 and '%s'" % (rel, interface_line)
                )

    policy_errors: List[str] = []
    allowed_selinux_files = {
        "vendor_file_contexts",
        "vendor_service_contexts",
        RUN16_HWSERVICE_REL,
    }
    forbidden_names = {
        "file_contexts",
        "plat_file_contexts",
        "plat_service_contexts",
        "plat_property_contexts",
        "property_contexts",
        "service_contexts",
        "seapp_contexts",
        "selinux_version",
        "mac_permissions.xml",
        "sepolicy",
    }
    if overlay.is_dir():
        for path in sorted(overlay.rglob("*")):
            rel = path.relative_to(overlay).as_posix()
            parts = rel.split("/")
            lower_name = path.name.lower()
            if "selinux" in [part.lower() for part in parts[:-1]]:
                if rel not in allowed_selinux_files:
                    policy_errors.append(
                        "forbidden SELinux config overlay path: %s" % rel
                    )
                    continue
            if rel == RUN16_HWSERVICE_REL:
                policy_errors.extend(_vendor_hwservice_contexts_errors(path))
            if rel in allowed_selinux_files:
                continue
            if (
                lower_name in forbidden_names
                or lower_name.endswith(".cil")
                or lower_name.startswith("sepolicy")
                or lower_name.endswith("_sepolicy")
            ):
                policy_errors.append(
                    "forbidden stock sepolicy replacement/merge artifact: %s"
                    % rel
                )
    build_script = root / "ci" / "build_orangefox.sh"
    if build_script.is_file():
        script_lines = _active_code_lines(build_script)
        if script_lines is not None:
            for number, code in script_lines:
                policy_config_ref = re.search(
                    r"(?i)(?:\bsepolicy\b|/etc/selinux\b|plat_file_contexts|"
                    r"file_contexts|service_contexts|property_contexts|"
                    r"seapp_contexts|\b[A-Za-z0-9_.-]+\.cil\b)",
                    code,
                )
                manipulation = re.search(
                    r"(?:\b(?:cp|mv|install|rsync|ln|sed|tee|cat|tar|unzip|dd)\b|"
                    r">|python3?\b)",
                    code,
                )
                selinux_file_op = (
                    re.search(r"(?i)\bselinux\b", code) and manipulation
                )
                if (policy_config_ref and manipulation) or selinux_file_op:
                    # The build script must not copy, write or merge stock
                    # SELinux policy/config; the overlay rules are static.
                    policy_errors.append(
                        "ci/build_orangefox.sh:%d manipulates SELinux config: %s"
                        % (number, code)
                    )
    if policy_errors:
        report.fail(
            "run-11 SELinux stock sepolicy replacement/merge guard failed: %s"
            % "; ".join(policy_errors)
        )
    else:
        report.ok(
            "run-11 SELinux has no stock sepolicy replacement/merge config in "
            "overlay or build script"
        )


def check_run11_ueventd(root: Path, report: Report) -> None:
    """Validate run-11 ueventd.rc Operator_Bin and modem sysfs syntax fixes."""
    ueventd = root / "recovery" / "root" / "vendor" / "etc" / "ueventd.rc"
    if not ueventd.is_file():
        report.fail(
            "run-11 ueventd missing: recovery/root/vendor/etc/ueventd.rc"
        )
        return
    lines = _active_code_lines(ueventd)
    if lines is None:
        report.fail(
            "recovery/root/vendor/etc/ueventd.rc is unreadable or binary"
        )
        return

    active_operator: List[str] = []
    malformed_sys: List[str] = []
    malformed_dev: List[str] = []
    malformed_modem: List[str] = []
    active_modem: Dict[str, int] = {}
    sys_count = 0
    for number, code in lines:
        if "Operator_Bin" in code:
            active_operator.append("line %d: %s" % (number, code))
        tokens = code.split()
        if tokens[0].startswith("/sys/"):
            sys_count += 1
            if len(tokens) not in (5, 6):
                malformed_sys.append(
                    "line %d (%d tokens): %s" % (number, len(tokens), code)
                )
            if tokens[0].startswith("/sys/class/modem/"):
                active_modem[" ".join(tokens)] = number
                if len(tokens) != 5:
                    malformed_modem.append(
                        "line %d (%d tokens): %s"
                        % (number, len(tokens), code)
                    )
        elif tokens[0].startswith("/dev/") and len(tokens) != 4:
            malformed_dev.append(
                "line %d (%d tokens): %s" % (number, len(tokens), code)
            )

    if active_operator:
        report.fail(
            "run-11 ueventd.rc still has active Operator_Bin line(s): %s"
            % "; ".join(active_operator)
        )
    else:
        report.ok(
            "run-11 ueventd.rc has no active Operator_Bin entries "
            "(removed/commented)"
        )

    expected_modem = (
        "/sys/class/modem/debug-log channel 0664 system system",
        "/sys/class/modem/serdes0 channel 0664 system system",
        "/sys/class/modem/serdes1 channel 0664 system system",
        "/sys/class/modem/serdes0 freq 0664 system system",
        "/sys/class/modem/serdes1 freq 0664 system system",
    )
    missing_modem = [
        line for line in expected_modem if line not in active_modem
    ]
    if malformed_sys or malformed_dev or malformed_modem:
        details: List[str] = []
        if malformed_sys:
            details.append("malformed /sys entries: " + "; ".join(malformed_sys))
        if malformed_dev:
            details.append("malformed /dev entries: " + "; ".join(malformed_dev))
        if malformed_modem:
            details.append(
                "malformed /sys/class/modem entries: " + "; ".join(malformed_modem)
            )
        report.fail("run-11 ueventd.rc syntax errors: %s" % "; ".join(details))
    elif missing_modem:
        report.fail(
            "run-11 ueventd.rc missing expected 5-token modem entries: %s"
            % "; ".join(missing_modem)
        )
    else:
        report.ok(
            "run-11 ueventd.rc has all 5 /sys/class/modem entries in valid "
            "5-token form and %d active /sys entries valid (5/6 tokens)"
            % sys_count
        )


def check_run11_drm_guard(root: Path, report: Report) -> None:
    """Validate the run-11 DRM audit and blank-state guard coverage."""
    audit = root / "recovery" / "DRM_UI_AUDIT.md"
    if not audit.is_file():
        report.fail("run-11 DRM audit missing: recovery/DRM_UI_AUDIT.md")
    else:
        audit_text = read_text_safe(audit)
        if audit_text is None or not audit_text.strip():
            report.fail("recovery/DRM_UI_AUDIT.md is empty or unreadable")
        else:
            report.ok(
                "run-11 DRM audit recovery/DRM_UI_AUDIT.md exists and is "
                "non-empty (%d bytes)" % audit.stat().st_size
            )

    patch_tool = root / "tools" / "patch_graphics_drm.py"
    if not patch_tool.is_file():
        report.fail("run-11 DRM patch tool missing: tools/patch_graphics_drm.py")
    else:
        patch_text = read_text_safe(patch_tool)
        if patch_text is None:
            report.fail("tools/patch_graphics_drm.py is unreadable or binary")
        else:
            try:
                tree = ast.parse(patch_text, filename=str(patch_tool))
            except SyntaxError as exc:
                report.fail(
                    "tools/patch_graphics_drm.py has a Python syntax error: %s"
                    % exc
                )
            else:
                run8_markers = (
                    "plane_prop_takes",
                    "DRM_MODE_PROP_IMMUTABLE",
                    "has_mode_properties",
                    "number_of_lms = 1",
                )
                missing_run8 = [
                    marker for marker in run8_markers if marker not in patch_text
                ]
                string_constants = [
                    node.value
                    for node in ast.walk(tree)
                    if isinstance(node, ast.Constant)
                    and isinstance(node.value, str)
                ]
                guard_constant = any(
                    "update_plane_fb" in value
                    and re.search(
                        r"if\s*\(\s*current_blank_state\s*\)\s*"
                        r"(?:\{\s*)?\n?\s*return\s*;",
                        value,
                    )
                    is not None
                    for value in string_constants
                )
                if missing_run8 or not guard_constant:
                    details = []
                    if missing_run8:
                        details.append(
                            "missing run-8 marker(s): %s"
                            % ", ".join(missing_run8)
                        )
                    if not guard_constant:
                        details.append(
                            "missing update_plane_fb() blank-state guard "
                            "'if (current_blank_state) return;'"
                        )
                    report.fail(
                        "tools/patch_graphics_drm.py run-11 DRM markers invalid: %s"
                        % "; ".join(details)
                    )
                else:
                    report.ok(
                        "tools/patch_graphics_drm.py retains run-8 markers and "
                        "has the update_plane_fb() current_blank_state guard"
                    )

    test_file = root / "tests" / "test_patch_graphics_drm.py"
    if not test_file.is_file():
        report.fail(
            "run-11 DRM guard tests missing: tests/test_patch_graphics_drm.py"
        )
    else:
        test_text = read_text_safe(test_file)
        if test_text is None:
            report.fail("tests/test_patch_graphics_drm.py is unreadable or binary")
        else:
            missing_coverage: List[str] = []
            if "current_blank_state" not in test_text:
                missing_coverage.append("current_blank_state")
            if "update_plane_fb" not in test_text:
                missing_coverage.append("update_plane_fb")
            if not re.search(
                r"def\s+test_[A-Za-z0-9_]*blank[A-Za-z0-9_]*guard[A-Za-z0-9_]*\s*\(",
                test_text,
            ):
                missing_coverage.append("blank-state guard test method")
            if missing_coverage:
                report.fail(
                    "tests/test_patch_graphics_drm.py lacks run-11 guard "
                    "coverage marker(s): %s" % ", ".join(missing_coverage)
                )
            else:
                report.ok(
                    "tests/test_patch_graphics_drm.py includes run-11 "
                    "update_plane_fb() blank-state guard coverage"
                )

    build_script = root / "ci" / "build_orangefox.sh"
    if not build_script.is_file():
        report.fail(
            "run-11 DRM guard CI wiring missing: ci/build_orangefox.sh"
        )
    else:
        build_text = read_text_safe(build_script)
        if build_text is None:
            report.fail("ci/build_orangefox.sh is unreadable or binary")
        else:
            build_active = "\n".join(
                strip_line_comment(raw, False)
                for raw in build_text.splitlines()
            )
            missing_wiring: List[str] = []
            if "if (current_blank_state)" not in build_active:
                missing_wiring.append(
                    "patched graphics_drm.cpp marker 'if (current_blank_state)'"
                )
            for marker in (
                "drm_blank_state_guard",
                "run11_vintf_selinux_ueventd_overlay",
                "GRAPHICS_DRM_PATCHED.txt",
            ):
                if marker not in build_active:
                    missing_wiring.append("summary/artifact marker %s" % marker)
            if missing_wiring:
                report.fail(
                    "ci/build_orangefox.sh lacks run-11 DRM/overlay wiring: %s"
                    % ", ".join(missing_wiring)
                )
            else:
                report.ok(
                    "ci/build_orangefox.sh requires the run-11 blank-state guard "
                    "marker and records DRM/overlay summary markers"
                )


def check_run12_overlay(root: Path, report: Report) -> None:
    """Validate run-12 linker config, service env/SELinux and boot AIDL fixes."""
    overlay = root / "recovery" / "root"

    expected_ld_config = "export LD_CONFIG_FILE /linkerconfig/ld.config.txt"
    ldconfig_rc = overlay / "init.recovery.ldconfig.rc"
    ldconfig_errors: List[str] = []
    if not ldconfig_rc.is_file():
        ldconfig_errors.append(
            "missing recovery/root/init.recovery.ldconfig.rc"
        )
    else:
        lines = _active_code_lines(ldconfig_rc)
        if lines is None:
            ldconfig_errors.append(
                "recovery/root/init.recovery.ldconfig.rc is unreadable or binary"
            )
        else:
            exports: List[str] = []
            for _number, code in lines:
                tokens = code.split()
                if (
                    len(tokens) >= 2
                    and tokens[0] == "export"
                    and tokens[1] == "LD_CONFIG_FILE"
                ):
                    exports.append(" ".join(tokens))
            if exports != [expected_ld_config]:
                ldconfig_errors.append(
                    "recovery/root/init.recovery.ldconfig.rc LD_CONFIG_FILE "
                    "exports %r, expected only %r"
                    % (exports, expected_ld_config)
                )
            if not any(code == "on fs" for _number, code in lines):
                ldconfig_errors.append(
                    "recovery/root/init.recovery.ldconfig.rc lacks 'on fs'"
                )
    if overlay.is_dir():
        for rc_path in sorted(overlay.rglob("*.rc")):
            if rc_path == ldconfig_rc:
                continue
            lines = _active_code_lines(rc_path)
            if lines is None:
                continue
            for number, code in lines:
                tokens = code.split()
                if (
                    len(tokens) >= 2
                    and tokens[0] == "export"
                    and tokens[1] == "LD_CONFIG_FILE"
                ):
                    ldconfig_errors.append(
                        "%s:%d also exports LD_CONFIG_FILE: %s"
                        % (rc_path.relative_to(root).as_posix(), number, code)
                    )
    if ldconfig_errors:
        report.fail(
            "run-12 linker config guard failed: %s"
            % "; ".join(ldconfig_errors)
        )
    else:
        report.ok(
            "run-12 init.recovery.ldconfig.rc exports LD_CONFIG_FILE="
            "/linkerconfig/ld.config.txt in on fs"
        )

    expected_services = (
        (
            "vendor/etc/init/"
            "android.hardware.security.keymint@2.0-unisoc.service.trusty.rc",
            "vendor.keymint-unisoc-2.0",
        ),
        (
            "vendor/etc/init/android.hardware.gatekeeper@1.0-service.trusty.rc",
            "vendor.gatekeeper-1-0",
        ),
    )
    expected_setenv = (
        "setenv LD_LIBRARY_PATH /vendor/lib64:/vendor/lib64/hw:/system/lib64"
    )
    env_errors: List[str] = []
    for rel, service_name in expected_services:
        rc_path = overlay / rel
        if not rc_path.is_file():
            env_errors.append("missing recovery/root/%s" % rel)
            continue
        rc_text = read_text_safe(rc_path)
        if rc_text is None:
            env_errors.append(
                "recovery/root/%s is unreadable or binary" % rel
            )
            continue
        services = _service_blocks(rc_text)
        blocks = services.get(service_name, [])
        if len(blocks) != 1:
            env_errors.append(
                "recovery/root/%s: expected exactly one service %s, found %d"
                % (rel, service_name, len(blocks))
            )
            continue
        options = _section_command_texts(blocks[0])
        seclabels = [option for option in options if option.startswith("seclabel ")]
        if seclabels != ["seclabel u:r:recovery:s0"]:
            env_errors.append(
                "recovery/root/%s: seclabel options %r, expected only "
                "'seclabel u:r:recovery:s0'" % (rel, seclabels)
            )
        ld_env = [option for option in options if "LD_LIBRARY_PATH" in option]
        if ld_env != [expected_setenv]:
            env_errors.append(
                "recovery/root/%s: LD_LIBRARY_PATH options %r, expected only %r"
                % (rel, ld_env, expected_setenv)
            )
    if env_errors:
        report.fail(
            "run-12 keymint/gatekeeper service env/SELinux guard failed: %s"
            % "; ".join(env_errors)
        )
    else:
        report.ok(
            "run-12 keymint and gatekeeper services set recovery seclabel and "
            "vendor-first setenv LD_LIBRARY_PATH"
        )

    boot_services = (
        (
            "system/etc/init/"
            "android.hardware.boot-service.default_recovery.rc",
            "vendor.boot-default",
        ),
        (
            "system/etc/init/"
            "vendor.sprd.hardware.boot-service.default_recovery.rc",
            "vendor.sprd.boot-aidl-V1-recovery",
        ),
    )
    boot_errors: List[str] = []
    for rel, service_name in boot_services:
        rc_path = overlay / rel
        if not rc_path.is_file():
            boot_errors.append("missing recovery/root/%s" % rel)
            continue
        rc_text = read_text_safe(rc_path)
        if rc_text is None:
            boot_errors.append(
                "recovery/root/%s is unreadable or binary" % rel
            )
            continue
        services = _service_blocks(rc_text)
        blocks = services.get(service_name, [])
        if len(blocks) != 1:
            boot_errors.append(
                "recovery/root/%s: expected exactly one service %s, found %d"
                % (rel, service_name, len(blocks))
            )
            continue
        options = _section_command_texts(blocks[0])
        if "disabled" not in options:
            boot_errors.append(
                "recovery/root/%s: service %s is not disabled"
                % (rel, service_name)
            )
    if boot_errors:
        report.fail(
            "run-12 boot AIDL disabled guard failed: %s" % "; ".join(boot_errors)
        )
    else:
        report.ok(
            "run-12 both boot AIDL services are disabled "
            "(vendor.boot-default, vendor.sprd.boot-aidl-V1-recovery)"
        )

    audit = root / "recovery" / "OVERLAY_AUDIT.md"
    if not audit.is_file():
        report.fail("run-12 audit missing: recovery/OVERLAY_AUDIT.md")
    else:
        audit_text = read_text_safe(audit)
        if audit_text is None:
            report.fail("recovery/OVERLAY_AUDIT.md is unreadable or binary")
        else:
            match = re.search(r"(?m)^##\s+15\.\s+.*$", audit_text)
            if match is None:
                report.fail(
                    "run-12 audit section 15 missing from recovery/OVERLAY_AUDIT.md"
                )
            else:
                rest = audit_text[match.end():]
                next_heading = re.search(r"(?m)^##\s+", rest)
                section_text = (
                    rest[:next_heading.start()] if next_heading else rest
                )
                required_terms = (
                    "LD_CONFIG_FILE",
                    "LD_LIBRARY_PATH",
                    "err=110",
                    "disabled",
                    "libc++",
                )
                missing_terms = [
                    term for term in required_terms if term not in section_text
                ]
                if not section_text.strip() or missing_terms:
                    report.fail(
                        "run-12 audit section 15 is incomplete; missing: %s"
                        % (
                            ", ".join(missing_terms)
                            if missing_terms
                            else "content"
                        )
                    )
                else:
                    report.ok(
                        "run-12 audit section 15 documents linker config, "
                        "service env/SELinux, disabled boot AIDL and gatekeeper "
                        "err=110 limitation"
                    )

    replacement_errors: List[str] = []
    allowed_selinux_files = {
        "vendor_file_contexts",
        "vendor_service_contexts",
        RUN16_HWSERVICE_REL,
    }
    forbidden_policy_names = {
        "file_contexts",
        "plat_file_contexts",
        "plat_service_contexts",
        "plat_property_contexts",
        "property_contexts",
        "service_contexts",
        "seapp_contexts",
        "selinux_version",
        "mac_permissions.xml",
        "sepolicy",
    }
    if overlay.is_dir():
        for path in sorted(overlay.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(overlay).as_posix()
            parts = rel.split("/")
            lower_name = path.name.lower()
            if "selinux" in [part.lower() for part in parts[:-1]]:
                if rel not in allowed_selinux_files:
                    replacement_errors.append(
                        "forbidden SELinux config overlay path: %s" % rel
                    )
                    continue
            if rel == RUN16_HWSERVICE_REL:
                replacement_errors.extend(
                    _vendor_hwservice_contexts_errors(path)
                )
            if rel in allowed_selinux_files:
                continue
            if (
                lower_name in forbidden_policy_names
                or lower_name.endswith(".cil")
                or lower_name.startswith("sepolicy")
                or lower_name.endswith("_sepolicy")
            ):
                replacement_errors.append(
                    "forbidden stock sepolicy replacement/merge artifact: %s"
                    % rel
                )
            if lower_name.startswith("libc++") or lower_name.startswith("libcxx"):
                replacement_errors.append(
                    "forbidden libc++ replacement artifact: %s" % rel
                )
    build_script = root / "ci" / "build_orangefox.sh"
    if build_script.is_file():
        script_lines = _active_code_lines(build_script)
        if script_lines is not None:
            for number, code in script_lines:
                policy_config_ref = re.search(
                    r"(?i)(?:\bsepolicy\b|/etc/selinux\b|plat_file_contexts|"
                    r"file_contexts|service_contexts|property_contexts|"
                    r"seapp_contexts|\b[A-Za-z0-9_.-]+\.cil\b)",
                    code,
                )
                libcxx_ref = re.search(r"(?i)libc\+\+|libcxx", code)
                manipulation = re.search(
                    r"(?:\b(?:cp|mv|install|rsync|ln|sed|tee|cat|tar|unzip|dd)\b|"
                    r">|python3?\b)",
                    code,
                )
                selinux_file_op = (
                    re.search(r"(?i)\bselinux\b", code) and manipulation
                )
                if (
                    ((policy_config_ref or libcxx_ref) and manipulation)
                    or selinux_file_op
                ):
                    replacement_errors.append(
                        "ci/build_orangefox.sh:%d manipulates SELinux/libc++ "
                        "replacement: %s" % (number, code)
                    )
    if replacement_errors:
        report.fail(
            "run-12 sepolicy/libc++ replacement guard failed: %s"
            % "; ".join(replacement_errors)
        )
    else:
        report.ok(
            "run-12 rejects sepolicy and libc++ replacement artifacts in "
            "overlay and build script"
        )


def check_run14_prop_override(root: Path, report: Report) -> None:
    """Validate the run-14 KeyMint patchlevel override contract and wiring."""
    expected_overrides = {
        "ro.build.version.security_patch": "2026-11-01",
        "ro.vendor.build.security_patch": "2026-07-01",
    }

    prepare_tool = root / "tools" / "prepare_recovery.py"
    prepare_errors: List[str] = []
    if not prepare_tool.is_file():
        prepare_errors.append("missing tools/prepare_recovery.py")
    else:
        prepare_text = read_text_safe(prepare_tool)
        if prepare_text is None:
            prepare_errors.append("tools/prepare_recovery.py is unreadable or binary")
        else:
            try:
                tree = ast.parse(prepare_text, filename=str(prepare_tool))
            except SyntaxError as exc:
                prepare_errors.append(
                    "tools/prepare_recovery.py has a Python syntax error: %s" % exc
                )
            else:
                symbol_found = False
                overrides: Optional[Dict[str, str]] = None
                for node in tree.body:
                    if isinstance(node, ast.Assign):
                        targets = node.targets
                        value = node.value
                    elif isinstance(node, ast.AnnAssign):
                        targets = [node.target]
                        value = node.value
                    else:
                        continue
                    if not any(
                        isinstance(target, ast.Name)
                        and target.id == "KEYMINT_PATCHLEVEL_OVERRIDES"
                        for target in targets
                    ):
                        continue
                    symbol_found = True
                    if isinstance(value, ast.Dict):
                        parsed: Dict[str, str] = {}
                        valid = bool(value.keys) and len(value.keys) == len(value.values)
                        if valid:
                            for key_node, value_node in zip(value.keys, value.values):
                                if not (
                                    isinstance(key_node, ast.Constant)
                                    and isinstance(key_node.value, bytes)
                                    and isinstance(value_node, ast.Constant)
                                    and isinstance(value_node.value, bytes)
                                ):
                                    valid = False
                                    break
                                try:
                                    key_text = key_node.value.decode("utf-8")
                                    value_text = value_node.value.decode("utf-8")
                                except UnicodeDecodeError:
                                    valid = False
                                    break
                                parsed[key_text] = value_text
                        if valid:
                            overrides = parsed
                    break
                if not symbol_found or overrides is None:
                    prepare_errors.append(
                        "lacks KEYMINT_PATCHLEVEL_OVERRIDES byte-string dict mapping "
                        "the two patchlevel properties"
                    )
                elif overrides != expected_overrides:
                    prepare_errors.append(
                        "KEYMINT_PATCHLEVEL_OVERRIDES mapping %r, expected exactly %r"
                        % (overrides, expected_overrides)
                    )
                else:
                    used_in_logic = any(
                        isinstance(node, ast.Name)
                        and node.id == "KEYMINT_PATCHLEVEL_OVERRIDES"
                        and isinstance(node.ctx, ast.Load)
                        for node in ast.walk(tree)
                    )
                    if not used_in_logic:
                        prepare_errors.append(
                            "KEYMINT_PATCHLEVEL_OVERRIDES mapping is not used by merge logic"
                        )
                merge_func = None
                for node in ast.walk(tree):
                    if (
                        isinstance(node, ast.FunctionDef)
                        and node.name == "_merge_prop_data"
                    ):
                        merge_func = node
                        break
                if merge_func is None:
                    prepare_errors.append(
                        "lacks unchanged _merge_prop_data(existing, stock_data) signature"
                    )
                else:
                    args = [arg.arg for arg in merge_func.args.args]
                    unchanged = (
                        args == ["existing", "stock_data"]
                        and not merge_func.args.defaults
                        and not merge_func.args.kwonlyargs
                        and merge_func.args.vararg is None
                        and merge_func.args.kwarg is None
                    )
                    if not unchanged:
                        prepare_errors.append(
                            "_merge_prop_data signature %r changed; expected "
                            "(existing, stock_data)" % (args,)
                        )
    if prepare_errors:
        report.fail(
            "run-14 property override contract failed: %s"
            % "; ".join(prepare_errors)
        )
    else:
        report.ok(
            "run-14 KEYMINT_PATCHLEVEL_OVERRIDES maps the two patchlevel "
            "properties to 2026-11-01/2026-07-01, gates merge logic and keeps "
            "_merge_prop_data(existing, stock_data)"
        )

    test_file = root / "tests" / "test_ramdisk_tools.py"
    test_errors: List[str] = []
    if not test_file.is_file():
        test_errors.append("missing tests/test_ramdisk_tools.py")
    else:
        test_text = read_text_safe(test_file)
        if test_text is None:
            test_errors.append("tests/test_ramdisk_tools.py is unreadable or binary")
        else:
            for key in sorted(expected_overrides):
                if key not in test_text:
                    test_errors.append("missing coverage of %s" % key)
            for expected_value in sorted(set(expected_overrides.values())):
                if expected_value not in test_text:
                    test_errors.append(
                        "missing coverage of override value %s" % expected_value
                    )
            try:
                test_tree = ast.parse(test_text, filename=str(test_file))
            except SyntaxError as exc:
                test_errors.append(
                    "tests/test_ramdisk_tools.py has a Python syntax error: %s"
                    % exc
                )
            else:
                covers_override = False
                for node in ast.walk(test_tree):
                    if not isinstance(node, ast.FunctionDef):
                        continue
                    if not node.name.startswith("test_"):
                        continue
                    segment = ast.get_source_segment(test_text, node) or ""
                    if (
                        all(key in segment for key in expected_overrides)
                        and all(
                            value in segment
                            for value in expected_overrides.values()
                        )
                        and "assert" in segment
                    ):
                        covers_override = True
                        break
                if not covers_override:
                    test_errors.append(
                        "no test function exercises both patchlevel properties "
                        "with 2026-11-01/2026-07-01 overrides"
                    )
    if test_errors:
        report.fail(
            "run-14 patchlevel tests incomplete: %s" % "; ".join(test_errors)
        )
    else:
        report.ok(
            "tests/test_ramdisk_tools.py covers both KeyMint patchlevel "
            "properties with 2026-11-01/2026-07-01 override values"
        )

    audit = root / "recovery" / "OVERLAY_AUDIT.md"
    audit_heading = (
        "## 17. Run-14 KeyMint patchlevel alignment with installed "
        "Android 17 keyblob"
    )
    if not audit.is_file():
        report.fail("run-14 audit missing: recovery/OVERLAY_AUDIT.md")
    else:
        audit_text = read_text_safe(audit)
        if audit_text is None:
            report.fail("recovery/OVERLAY_AUDIT.md is unreadable or binary")
        else:
            match = re.search(
                r"(?m)^%s[ \t]*$" % re.escape(audit_heading), audit_text
            )
            if match is None:
                report.fail(
                    "run-14 audit section 17 missing or mistitled from "
                    "recovery/OVERLAY_AUDIT.md"
                )
            else:
                rest = audit_text[match.end():]
                next_heading = re.search(r"(?m)^##\s+", rest)
                section_text = (
                    rest[:next_heading.start()] if next_heading else rest
                )
                required_terms = (
                    "keyblob",
                    "202611",
                    "20260701",
                    "vbmeta_b",
                    "active slot",
                    "_b",
                    "KEYMINT_PATCHLEVEL_OVERRIDES",
                    "2026-11-01",
                    "2026-07-01",
                    "gatekeeper",
                    "/odm",
                    "TAM loader",
                    "vendor.tsupplicant",
                    "com.android.trusty.tamanager",
                    "19.032",
                )
                missing_terms = [
                    term for term in required_terms if term not in section_text
                ]
                if not section_text.strip() or missing_terms:
                    report.fail(
                        "run-14 audit section 17 is incomplete; missing: %s"
                        % (
                            ", ".join(missing_terms)
                            if missing_terms
                            else "content"
                        )
                    )
                else:
                    report.ok(
                        "run-14 audit section 17 documents the Android 17 "
                        "keyblob tags, vbmeta_b boot patchlevel, active slot "
                        "_b, KEYMINT_PATCHLEVEL_OVERRIDES and the /odm "
                        "19.032 mount with missing userspace TAM loader "
                        "(vendor.tsupplicant/com.android.trusty.tamanager) "
                        "gatekeeper limitation"
                    )

    build_script = root / "ci" / "build_orangefox.sh"
    if not build_script.is_file():
        report.fail("run-14 build wiring missing: ci/build_orangefox.sh")
    else:
        build_text = read_text_safe(build_script)
        if build_text is None:
            report.fail("ci/build_orangefox.sh is unreadable or binary")
        else:
            build_active = "\n".join(
                strip_line_comment(raw, False)
                for raw in build_text.splitlines()
            )
            missing_wiring: List[str] = []
            if 'RUN_NUMBER="${RUN_NUMBER:-16}"' not in build_active:
                missing_wiring.append("RUN_NUMBER default 16")
            for marker in (
                "verify_run14_stage",
                "RUN14_STATUS",
                "RUN14_RESULT",
                "run14_patchlevel_prop_override:",
                "run14_patchlevel_prop_override_verify:",
                "KEYMINT_PATCHLEVEL_OVERRIDES",
                "2026-11-01",
                "2026-07-01",
                "prop.default",
            ):
                if marker not in build_active:
                    missing_wiring.append(marker)
            if missing_wiring:
                report.fail(
                    "ci/build_orangefox.sh lacks run-14 wiring/default: %s"
                    % ", ".join(missing_wiring)
                )
            else:
                report.ok(
                    "ci/build_orangefox.sh defaults RUN_NUMBER to 16, verifies "
                    "prepared prop.default overrides 2026-11-01/2026-07-01 and "
                    "records run-14 summary fields"
                )




def check_run15_boot_hal(root: Path, report: Report) -> None:
    """Validate run-15 per-service boot HAL compatibility libraries."""
    expected_rel = "system/lib64/boot-compat"
    expected_libs = ("libc++.so", "libbase.so")
    expected_rc = (
        "recovery/root/system/etc/init/"
        "android.hardware.boot@1.2-service.rc"
    )
    expected_service = "boot-hal-1-2"
    expected_binary = RUN16_BOOT_BINARY
    expected_interfaces = [
        "interface android.hardware.boot@1.0::IBootControl default",
        "interface android.hardware.boot@1.1::IBootControl default",
        "interface android.hardware.boot@1.2::IBootControl default",
    ]
    expected_ld_path = RUN16_LD_LIBRARY_PATH
    expected_setenv = "setenv LD_LIBRARY_PATH " + expected_ld_path
    libcxx_sha = (
        "794eb8fafd7be35da3725e9ec0b15189c6f4f2544f5b78afd8a647dde5b69195"
    )
    libbase_sha = (
        "404b929eb577c19d8b072be4fa1073ad99d7fd2fbf43ea6ef977e694b8c0c584"
    )

    prepare_tool = root / "tools" / "prepare_recovery.py"
    prepare_errors: List[str] = []
    if not prepare_tool.is_file():
        prepare_errors.append("missing tools/prepare_recovery.py")
    else:
        prepare_text = read_text_safe(prepare_tool)
        if prepare_text is None:
            prepare_errors.append(
                "tools/prepare_recovery.py is unreadable or binary"
            )
        else:
            try:
                tree = ast.parse(prepare_text, filename=str(prepare_tool))
            except SyntaxError as exc:
                prepare_errors.append(
                    "tools/prepare_recovery.py has a Python syntax error: %s"
                    % exc
                )
            else:
                def literal_assignment(name: str):
                    found = False
                    value_out = None
                    for node in tree.body:
                        if isinstance(node, ast.Assign):
                            targets = node.targets
                            value = node.value
                        elif isinstance(node, ast.AnnAssign):
                            targets = [node.target]
                            value = node.value
                        else:
                            continue
                        if not any(
                            isinstance(target, ast.Name)
                            and target.id == name
                            for target in targets
                        ):
                            continue
                        found = True
                        if value is not None:
                            try:
                                value_out = ast.literal_eval(value)
                            except (ValueError, SyntaxError):
                                value_out = None
                        break
                    return found, value_out

                rel_found, rel_value = literal_assignment("BOOT_COMPAT_REL")
                if not rel_found or rel_value != expected_rel:
                    prepare_errors.append(
                        "BOOT_COMPAT_REL %r, expected %r"
                        % (rel_value, expected_rel)
                    )
                libs_found, libs_value = literal_assignment(
                    "BOOT_COMPAT_LIBS"
                )
                if (
                    not libs_found
                    or not isinstance(libs_value, (tuple, list))
                    or tuple(libs_value) != expected_libs
                ):
                    prepare_errors.append(
                        "BOOT_COMPAT_LIBS %r, expected %r"
                        % (libs_value, expected_libs)
                    )
                functions = {
                    node.name: node
                    for node in tree.body
                    if isinstance(node, ast.FunctionDef)
                }
                compat_func = functions.get("_prepare_boot_compat")
                if compat_func is None:
                    prepare_errors.append(
                        "lacks _prepare_boot_compat(root_fd, stock_dir, report)"
                    )
                else:
                    args = [arg.arg for arg in compat_func.args.args]
                    if (
                        args != ["root_fd", "stock_dir", "report"]
                        or compat_func.args.defaults
                        or compat_func.args.kwonlyargs
                        or compat_func.args.vararg is not None
                        or compat_func.args.kwarg is not None
                    ):
                        prepare_errors.append(
                            "_prepare_boot_compat signature %r, expected "
                            "(root_fd, stock_dir, report)" % (args,)
                        )
                    segment = (
                        ast.get_source_segment(prepare_text, compat_func) or ""
                    )
                    if "BOOT_COMPAT_LIBS" not in segment:
                        prepare_errors.append(
                            "_prepare_boot_compat does not iterate BOOT_COMPAT_LIBS"
                        )
                    if "BOOT_COMPAT_REL" not in segment:
                        prepare_errors.append(
                            "_prepare_boot_compat does not use BOOT_COMPAT_REL"
                        )
                    if "os.O_NOFOLLOW" not in segment:
                        prepare_errors.append(
                            "_prepare_boot_compat lacks O_NOFOLLOW safe opens"
                        )
                    if "PrepareError" not in segment:
                        prepare_errors.append(
                            "_prepare_boot_compat does not raise PrepareError"
                        )
                    for needle, label in (
                        (
                            "stock boot-compat library missing from extracted "
                            "ramdisk",
                            "missing-library fail-closed message",
                        ),
                        (
                            "stock boot-compat library is not a regular file",
                            "non-regular fail-closed message",
                        ),
                        (
                            "stock boot-compat library is empty",
                            "empty-library fail-closed message",
                        ),
                    ):
                        if needle not in segment:
                            prepare_errors.append("lacks %s" % label)
                path_func = functions.get("_is_boot_compat_path")
                if path_func is None:
                    prepare_errors.append("lacks _is_boot_compat_path helper")
                else:
                    path_segment = (
                        ast.get_source_segment(prepare_text, path_func) or ""
                    )
                    if (
                        "BOOT_COMPAT_REL" not in path_segment
                        or "startswith" not in path_segment
                    ):
                        prepare_errors.append(
                            "_is_boot_compat_path does not protect the "
                            "BOOT_COMPAT_REL subtree"
                        )
                for protect_name in (
                    "stock_is_protected",
                    "overlay_is_protected",
                ):
                    protect_func = functions.get(protect_name)
                    if protect_func is None:
                        prepare_errors.append("lacks %s" % protect_name)
                        continue
                    calls_compat = any(
                        isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Name)
                        and node.func.id == "_is_boot_compat_path"
                        for node in ast.walk(protect_func)
                    )
                    if not calls_compat:
                        prepare_errors.append(
                            "%s does not call _is_boot_compat_path"
                            % protect_name
                        )
                prepare_func = functions.get("prepare")
                if prepare_func is None:
                    prepare_errors.append("lacks prepare()")
                else:
                    calls: Dict[str, List[ast.Call]] = {}
                    for node in ast.walk(prepare_func):
                        if (
                            isinstance(node, ast.Call)
                            and isinstance(node.func, ast.Name)
                        ):
                            calls.setdefault(node.func.id, []).append(node)
                    order_nodes: Dict[str, ast.Call] = {}
                    for call_name in (
                        "_merge_overlay",
                        "_prepare_boot_compat",
                        "_apply_deferred_dirs",
                    ):
                        found_calls = calls.get(call_name, [])
                        if len(found_calls) != 1:
                            prepare_errors.append(
                                "prepare() must call %s exactly once (found %d)"
                                % (call_name, len(found_calls))
                            )
                        else:
                            order_nodes[call_name] = found_calls[0]
                    if (
                        "_merge_overlay" in order_nodes
                        and "_prepare_boot_compat" in order_nodes
                        and "_apply_deferred_dirs" in order_nodes
                    ):
                        order = [
                            order_nodes["_merge_overlay"].lineno,
                            order_nodes["_prepare_boot_compat"].lineno,
                            order_nodes["_apply_deferred_dirs"].lineno,
                        ]
                        if not (order[0] < order[1] < order[2]):
                            prepare_errors.append(
                                "prepare() call order must be _merge_overlay "
                                "then _prepare_boot_compat then "
                                "_apply_deferred_dirs"
                            )
                        compat_call = order_nodes["_prepare_boot_compat"]
                        call_args = [
                            arg.id
                            for arg in compat_call.args
                            if isinstance(arg, ast.Name)
                        ]
                        if call_args != ["root_fd", "stock_dir", "report"]:
                            prepare_errors.append(
                                "_prepare_boot_compat call args %r, expected "
                                "root_fd, stock_dir, report" % (call_args,)
                            )
                report_class = None
                for node in tree.body:
                    if (
                        isinstance(node, ast.ClassDef)
                        and node.name == "PrepareReport"
                    ):
                        report_class = node
                        break
                if report_class is None:
                    prepare_errors.append("lacks PrepareReport class")
                else:
                    report_fields = {
                        node.target.id
                        for node in report_class.body
                        if isinstance(node, ast.AnnAssign)
                        and isinstance(node.target, ast.Name)
                    }
                    for field_name in (
                        "boot_compat_files_written",
                        "boot_compat_files_unchanged",
                    ):
                        if field_name not in report_fields:
                            prepare_errors.append(
                                "PrepareReport lacks %s" % field_name
                            )
                print_line = (
                    '"  boot-compat (%s): written=%d unchanged=%d"'
                )
                if (
                    print_line not in prepare_text
                    or "boot-compat" not in prepare_text
                ):
                    prepare_errors.append(
                        "print_report lacks boot-compat written/unchanged line"
                    )
                if (
                    "report.boot_compat_files_written" not in prepare_text
                    or "report.boot_compat_files_unchanged" not in prepare_text
                ):
                    prepare_errors.append(
                        "print_report does not emit boot_compat report fields"
                    )
    if prepare_errors:
        report.fail(
            "run-15 prepare boot-compat contract failed: %s"
            % "; ".join(prepare_errors)
        )
    else:
        report.ok(
            "run-15 prepare_recovery.py populates stock libc++.so/libbase.so "
            "into protected system/lib64/boot-compat fail-closed after "
            "_merge_overlay with report fields and print line"
        )

    test_file = root / "tests" / "test_ramdisk_tools.py"
    test_errors: List[str] = []
    if not test_file.is_file():
        test_errors.append("missing tests/test_ramdisk_tools.py")
    else:
        test_text = read_text_safe(test_file)
        if test_text is None:
            test_errors.append(
                "tests/test_ramdisk_tools.py is unreadable or binary"
            )
        else:
            for marker in (
                "system/lib64/boot-compat",
                "boot_compat_files_written",
                "boot_compat_files_unchanged",
                "libc++.so",
                "libbase.so",
                "PrepareError",
                "overlay_is_protected",
                "boot-compat (system/lib64/boot-compat): "
                "written=2 unchanged=0",
            ):
                if marker not in test_text:
                    test_errors.append("missing coverage of %s" % marker)
            try:
                test_tree = ast.parse(test_text, filename=str(test_file))
            except SyntaxError as exc:
                test_errors.append(
                    "tests/test_ramdisk_tools.py has a Python syntax error: %s"
                    % exc
                )
            else:
                test_functions = [
                    node
                    for node in ast.walk(test_tree)
                    if isinstance(node, ast.FunctionDef)
                    and node.name.startswith("test_")
                ]
                coverage_requirements = (
                    (
                        "exact copy/report/idempotency",
                        ("boot_compat_files_written", "assert"),
                    ),
                    (
                        "fail-closed PrepareError",
                        ("PrepareError", "assert"),
                    ),
                    (
                        "overlay protection",
                        ("overlay_is_protected", "assert"),
                    ),
                )
                for label, needles in coverage_requirements:
                    covered = False
                    for node in test_functions:
                        segment = (
                            ast.get_source_segment(test_text, node) or ""
                        )
                        if all(needle in segment for needle in needles):
                            covered = True
                            break
                    if not covered:
                        test_errors.append(
                            "no test function covers boot-compat %s" % label
                        )
    if test_errors:
        report.fail(
            "run-15 boot-compat tests incomplete: %s"
            % "; ".join(test_errors)
        )
    else:
        report.ok(
            "tests/test_ramdisk_tools.py covers boot-compat exact copies, "
            "fail-closed PrepareError, overlay protection and idempotency"
        )

    rc_path = root / expected_rc
    rc_errors: List[str] = []
    boot_compat_overlay = root / "recovery/root/system/lib64/boot-compat"
    if boot_compat_overlay.exists() or boot_compat_overlay.is_symlink():
        rc_errors.append(
            "must not commit binary boot-compat libs under "
            "recovery/root/system/lib64/boot-compat"
        )
    if (
        root / "recovery/root/system/lib64/libbase.so"
    ).exists() or (
        root / "recovery/root/system/lib64/libbase.so"
    ).is_symlink():
        rc_errors.append(
            "must not add global recovery/root/system/lib64/libbase.so"
        )
    if not rc_path.is_file():
        rc_errors.append("missing " + expected_rc)
    else:
        rc_text = read_text_safe(rc_path)
        if rc_text is None:
            rc_errors.append("%s is unreadable or binary" % expected_rc)
        else:
            sections = _parse_rc_sections(rc_text)
            service_sections = [
                section
                for section in sections
                if section["kind"] == "service"
            ]
            if len(service_sections) != 1:
                rc_errors.append(
                    "%s: expected exactly one service block, found %d"
                    % (expected_rc, len(service_sections))
                )
            else:
                block = service_sections[0]
                header = str(block["header"])
                parts = header.split(None, 2)
                if len(parts) < 2 or parts[1] != expected_service:
                    rc_errors.append(
                        "%s: service name %r, expected %s"
                        % (
                            expected_rc,
                            parts[1] if len(parts) >= 2 else "",
                            expected_service,
                        )
                    )
                binary = parts[2] if len(parts) == 3 else ""
                if binary != expected_binary:
                    rc_errors.append(
                        "%s: service %s binary %r, expected %r"
                        % (
                            expected_rc,
                            expected_service,
                            binary,
                            expected_binary,
                        )
                    )
                options = _section_command_texts(block)
                interfaces = [
                    option
                    for option in options
                    if option == "interface"
                    or option.startswith("interface ")
                ]
                if interfaces != expected_interfaces:
                    rc_errors.append(
                        "%s: interfaces %r, expected only %r"
                        % (expected_rc, interfaces, expected_interfaces)
                    )
                for keyword, expected_option in (
                    ("user", "user root"),
                    ("group", "group root"),
                    ("seclabel", "seclabel u:r:recovery:s0"),
                ):
                    found_options = [
                        option
                        for option in options
                        if option.split()[:1] == [keyword]
                    ]
                    if found_options != [expected_option]:
                        rc_errors.append(
                            "%s: %s options %r, expected only %r"
                            % (
                                expected_rc,
                                keyword,
                                found_options,
                                expected_option,
                            )
                        )
                disabled_options = [
                    option
                    for option in options
                    if option == "disabled" or option.startswith("disabled ")
                ]
                if disabled_options != ["disabled"]:
                    rc_errors.append(
                        "%s: service %s must be disabled (found %r)"
                        % (expected_rc, expected_service, disabled_options)
                    )
                service_setenv = []
                for option in options:
                    tokens = option.split()
                    if (
                        len(tokens) >= 2
                        and tokens[0] == "setenv"
                        and tokens[1] == "LD_LIBRARY_PATH"
                    ):
                        service_setenv.append(option)
                outside_setenv = []
                for section in sections:
                    if section is block:
                        continue
                    for option in _section_command_texts(section):
                        tokens = option.split()
                        if (
                            len(tokens) >= 2
                            and tokens[0] == "setenv"
                            and tokens[1] == "LD_LIBRARY_PATH"
                        ):
                            outside_setenv.append(option)
                if outside_setenv:
                    rc_errors.append(
                        "%s: setenv LD_LIBRARY_PATH outside service %s"
                        % (expected_rc, expected_service)
                    )
                if service_setenv != [expected_setenv]:
                    rc_errors.append(
                        "%s: LD_LIBRARY_PATH options %r, expected only %r"
                        % (expected_rc, service_setenv, expected_setenv)
                    )

    aidl_services = (
        (
            "recovery/root/system/etc/init/"
            "android.hardware.boot-service.default_recovery.rc",
            "vendor.boot-default",
        ),
        (
            "recovery/root/system/etc/init/"
            "vendor.sprd.hardware.boot-service.default_recovery.rc",
            "vendor.sprd.boot-aidl-V1-recovery",
        ),
    )
    for rel, service_name in aidl_services:
        aidl_path = root / rel
        if not aidl_path.is_file():
            rc_errors.append("missing " + rel)
            continue
        aidl_text = read_text_safe(aidl_path)
        if aidl_text is None:
            rc_errors.append("%s is unreadable or binary" % rel)
            continue
        blocks = _service_blocks(aidl_text).get(service_name, [])
        if len(blocks) != 1:
            rc_errors.append(
                "%s: expected exactly one service %s, found %d"
                % (rel, service_name, len(blocks))
            )
            continue
        if "disabled" not in _section_command_texts(blocks[0]):
            rc_errors.append(
                "%s: AIDL boot service %s is not disabled"
                % (rel, service_name)
            )
    if rc_errors:
        report.fail(
            "run-15 boot HAL rc validation failed: %s"
            % "; ".join(rc_errors)
        )
    else:
        report.ok(
            "run-15 boot-hal-1-2 rc defines all three IBootControl interfaces, "
            "disabled recovery seclabel, boot-compat-first LD_LIBRARY_PATH "
            "and keeps both AIDL boot services disabled"
        )

    audit = root / "recovery" / "OVERLAY_AUDIT.md"
    audit_heading = "## 18. Run-15 boot HAL compatibility libraries"
    if not audit.is_file():
        report.fail("run-15 audit missing: recovery/OVERLAY_AUDIT.md")
    else:
        audit_text = read_text_safe(audit)
        if audit_text is None:
            report.fail("recovery/OVERLAY_AUDIT.md is unreadable or binary")
        else:
            match = re.search(
                r"(?m)^%s[ \t]*$" % re.escape(audit_heading), audit_text
            )
            if match is None:
                report.fail(
                    "run-15 audit section 18 missing or mistitled from "
                    "recovery/OVERLAY_AUDIT.md"
                )
            else:
                rest = audit_text[match.end():]
                next_heading = re.search(r"(?m)^##\s+", rest)
                section_text = (
                    rest[:next_heading.start()] if next_heading else rest
                )
                required_terms = (
                    "boot-compat",
                    "LD_LIBRARY_PATH",
                    "libc++.so",
                    "libbase.so",
                    "__libcpp_verbose_abort",
                    "IBootControl",
                    "cp_needsCheckpoint",
                    libcxx_sha,
                    libbase_sha,
                )
                missing_terms = [
                    term for term in required_terms if term not in section_text
                ]
                if not section_text.strip() or missing_terms:
                    report.fail(
                        "run-15 audit section 18 is incomplete; missing: %s"
                        % (
                            ", ".join(missing_terms)
                            if missing_terms
                            else "content"
                        )
                    )
                else:
                    report.ok(
                        "run-15 audit section 18 documents boot-compat libs, "
                        "stock SHA-256 hashes, __libcpp_verbose_abort, "
                        "IBootControl/cp_needsCheckpoint and LD_LIBRARY_PATH"
                    )

    build_script = root / "ci" / "build_orangefox.sh"
    if not build_script.is_file():
        report.fail("run-15 build wiring missing: ci/build_orangefox.sh")
    else:
        build_text = read_text_safe(build_script)
        if build_text is None:
            report.fail("ci/build_orangefox.sh is unreadable or binary")
        else:
            build_active = "\n".join(
                strip_line_comment(raw, False)
                for raw in build_text.splitlines()
            )
            missing_wiring: List[str] = []
            if 'RUN_NUMBER="${RUN_NUMBER:-16}"' not in build_active:
                missing_wiring.append("RUN_NUMBER default 16")
            for marker in (
                "verify_run15_stage",
                "RUN15_STATUS",
                "RUN15_RESULT",
                "run15_boot_hal_overlay:",
                "run15_boot_hal_compat_verify:",
                "recovery/root/system/lib64/boot-compat",
                "android.hardware.boot@1.2-service.rc",
                expected_setenv,
                libcxx_sha,
                libbase_sha,
                "\\x7fELF",
            ):
                if marker not in build_active:
                    missing_wiring.append(marker)
            if build_active.count("verify_run15_stage") < 2:
                missing_wiring.append("verify_run15_stage definition and call")
            if missing_wiring:
                report.fail(
                    "ci/build_orangefox.sh lacks run-15 wiring/default: %s"
                    % ", ".join(missing_wiring)
                )
            else:
                report.ok(
                    "ci/build_orangefox.sh defaults RUN_NUMBER to 16, verifies "
                    "prepared boot-compat libs (ELF + stock SHA-256) and "
                    "boot-hal-1-2 rc, and records run-15 summary fields"
                )


def check_run16_boot_hal_provider(root: Path, report: Report) -> None:
    """Validate the run-16 stock SPRD HIDL boot wrapper/hwservice provider."""
    overlay = root / "recovery" / "root"
    expected_rc = (
        "recovery/root/system/etc/init/"
        "android.hardware.boot@1.2-service.rc"
    )
    expected_service = "boot-hal-1-2"
    expected_interfaces = [
        "interface android.hardware.boot@1.0::IBootControl default",
        "interface android.hardware.boot@1.1::IBootControl default",
        "interface android.hardware.boot@1.2::IBootControl default",
    ]
    expected_setenv = "setenv LD_LIBRARY_PATH " + RUN16_LD_LIBRARY_PATH

    wrapper_path = overlay / RUN16_WRAPPER_REL
    wrapper_errors: List[str] = []
    try:
        st = wrapper_path.lstat()
    except OSError as exc:
        wrapper_errors.append(
            "missing wrapper recovery/root/%s: %s"
            % (RUN16_WRAPPER_REL, exc)
        )
    else:
        if wrapper_path.is_symlink() or not stat.S_ISREG(st.st_mode):
            wrapper_errors.append(
                "recovery/root/%s must be a regular non-symlink file"
                % RUN16_WRAPPER_REL
            )
        else:
            mode = st.st_mode & 0o777
            if mode != 0o755:
                wrapper_errors.append(
                    "recovery/root/%s mode %04o, expected 0755"
                    % (RUN16_WRAPPER_REL, mode)
                )
            if st.st_size != RUN16_WRAPPER_SIZE:
                wrapper_errors.append(
                    "recovery/root/%s size %d, expected %d"
                    % (RUN16_WRAPPER_REL, st.st_size, RUN16_WRAPPER_SIZE)
                )
            try:
                data = wrapper_path.read_bytes()
            except OSError as exc:
                wrapper_errors.append(
                    "cannot read recovery/root/%s: %s"
                    % (RUN16_WRAPPER_REL, exc)
                )
            else:
                if data[:4] != b"\x7fELF":
                    wrapper_errors.append(
                        "recovery/root/%s is not ELF (magic %r)"
                        % (RUN16_WRAPPER_REL, data[:4])
                    )
                digest = hashlib.sha256(data).hexdigest()
                if digest != RUN16_WRAPPER_SHA256:
                    wrapper_errors.append(
                        "recovery/root/%s SHA-256 %s, expected %s"
                        % (RUN16_WRAPPER_REL, digest, RUN16_WRAPPER_SHA256)
                    )
    if wrapper_errors:
        report.fail(
            "run-16 boot wrapper validation failed: %s"
            % "; ".join(wrapper_errors)
        )
    else:
        report.ok(
            "run-16 stock SPRD HIDL wrapper recovery/root/%s is a regular "
            "0755 ELF, size %d, SHA-256 %s"
            % (RUN16_WRAPPER_REL, RUN16_WRAPPER_SIZE, RUN16_WRAPPER_SHA256)
        )

    rc_path = root / expected_rc
    rc_errors: List[str] = []
    if not rc_path.is_file():
        rc_errors.append("missing " + expected_rc)
    else:
        rc_text = read_text_safe(rc_path)
        if rc_text is None:
            rc_errors.append("%s is unreadable or binary" % expected_rc)
        else:
            sections = _parse_rc_sections(rc_text)
            service_sections = [
                section
                for section in sections
                if section["kind"] == "service"
            ]
            if len(service_sections) != 1:
                rc_errors.append(
                    "%s: expected exactly one service block, found %d"
                    % (expected_rc, len(service_sections))
                )
            elif len(sections) != 1:
                rc_errors.append(
                    "%s: expected only service %s, found %d sections"
                    % (expected_rc, expected_service, len(sections))
                )
            else:
                block = service_sections[0]
                header = str(block["header"])
                parts = header.split(None, 2)
                if len(parts) < 2 or parts[1] != expected_service:
                    rc_errors.append(
                        "%s: service name %r, expected %s"
                        % (
                            expected_rc,
                            parts[1] if len(parts) >= 2 else "",
                            expected_service,
                        )
                    )
                binary = parts[2] if len(parts) == 3 else ""
                if binary != RUN16_BOOT_BINARY:
                    rc_errors.append(
                        "%s: service %s binary %r, expected %r"
                        % (
                            expected_rc,
                            expected_service,
                            binary,
                            RUN16_BOOT_BINARY,
                        )
                    )
                options = _section_command_texts(block)
                interfaces = [
                    option
                    for option in options
                    if option == "interface"
                    or option.startswith("interface ")
                ]
                if interfaces != expected_interfaces:
                    rc_errors.append(
                        "%s: interfaces %r, expected only %r"
                        % (expected_rc, interfaces, expected_interfaces)
                    )
                for keyword, expected_option in (
                    ("user", "user root"),
                    ("group", "group root"),
                    ("seclabel", "seclabel u:r:recovery:s0"),
                ):
                    found_options = [
                        option
                        for option in options
                        if option.split()[:1] == [keyword]
                    ]
                    if found_options != [expected_option]:
                        rc_errors.append(
                            "%s: %s options %r, expected only %r"
                            % (
                                expected_rc,
                                keyword,
                                found_options,
                                expected_option,
                            )
                        )
                disabled_options = [
                    option
                    for option in options
                    if option == "disabled"
                    or option.startswith("disabled ")
                ]
                if disabled_options != ["disabled"]:
                    rc_errors.append(
                        "%s: service %s must be disabled (found %r)"
                        % (
                            expected_rc,
                            expected_service,
                            disabled_options,
                        )
                    )
                setenv_options = [
                    option
                    for option in options
                    if option == "setenv" or option.startswith("setenv ")
                ]
                if setenv_options != [expected_setenv]:
                    rc_errors.append(
                        "%s: setenv options %r, expected only %r"
                        % (expected_rc, setenv_options, expected_setenv)
                    )

    aidl_services = (
        (
            "recovery/root/system/etc/init/"
            "android.hardware.boot-service.default_recovery.rc",
            "vendor.boot-default",
        ),
        (
            "recovery/root/system/etc/init/"
            "vendor.sprd.hardware.boot-service.default_recovery.rc",
            "vendor.sprd.boot-aidl-V1-recovery",
        ),
    )
    for rel, service_name in aidl_services:
        aidl_path = root / rel
        if not aidl_path.is_file():
            rc_errors.append("missing " + rel)
            continue
        aidl_text = read_text_safe(aidl_path)
        if aidl_text is None:
            rc_errors.append("%s is unreadable or binary" % rel)
            continue
        blocks = _service_blocks(aidl_text).get(service_name, [])
        if len(blocks) != 1:
            rc_errors.append(
                "%s: expected exactly one service %s, found %d"
                % (rel, service_name, len(blocks))
            )
            continue
        if "disabled" not in _section_command_texts(blocks[0]):
            rc_errors.append(
                "%s: AIDL boot service %s is not disabled"
                % (rel, service_name)
            )
    if rc_errors:
        report.fail(
            "run-16 boot-hal-1-2 rc/AIDL validation failed: %s"
            % "; ".join(rc_errors)
        )
    else:
        report.ok(
            "run-16 boot-hal-1-2 rc uses the stock SPRD wrapper, all three "
            "interfaces, user/group root, disabled, recovery seclabel and the "
            "exact boot-compat+hw LD_LIBRARY_PATH; both AIDL boot services "
            "remain disabled"
        )

    hwsvc_path = overlay / RUN16_HWSERVICE_REL
    hwsvc_errors = _vendor_hwservice_contexts_errors(hwsvc_path)
    if hwsvc_errors:
        report.fail(
            "run-16 vendor_hwservice_contexts validation failed: %s"
            % "; ".join(hwsvc_errors)
        )
    else:
        report.ok(
            "run-16 recovery/root/%s contains exactly the single active "
            "mapping %s -> %s"
            % (
                RUN16_HWSERVICE_REL,
                RUN16_HWSERVICE_FQNAME,
                RUN16_HWSERVICE_CONTEXT,
            )
        )

    audit = root / "recovery" / "OVERLAY_AUDIT.md"
    audit_heading = "## 19. Run-16 stock SPRD HIDL boot wrapper"
    if not audit.is_file():
        report.fail("run-16 audit missing: recovery/OVERLAY_AUDIT.md")
    else:
        audit_text = read_text_safe(audit)
        if audit_text is None:
            report.fail("recovery/OVERLAY_AUDIT.md is unreadable or binary")
        else:
            match = re.search(
                r"(?m)^%s[ \t]*$" % re.escape(audit_heading), audit_text
            )
            if match is None:
                report.fail(
                    "run-16 audit section 19 missing or mistitled from "
                    "recovery/OVERLAY_AUDIT.md"
                )
            else:
                rest = audit_text[match.end():]
                next_heading = re.search(r"(?m)^##\s+", rest)
                section_text = (
                    rest[:next_heading.start()] if next_heading else rest
                )
                required_terms = (
                    "vendor.sprd.hardware.boot@1.2-service",
                    RUN16_WRAPPER_SHA256,
                    "vendor_hwservice_contexts",
                    "hal_bootctl_hwservice",
                    "AccessControl",
                    "LD_LIBRARY_PATH",
                    "boot-compat",
                    "/system/lib64/hw",
                    "descriptor",
                    "android.hardware.boot@1.2.xml",
                    "0 unresolved",
                )
                missing_terms = [
                    term for term in required_terms if term not in section_text
                ]
                if not section_text.strip() or missing_terms:
                    report.fail(
                        "run-16 audit section 19 is incomplete; missing: %s"
                        % (
                            ", ".join(missing_terms)
                            if missing_terms
                            else "content"
                        )
                    )
                else:
                    report.ok(
                        "run-16 audit section 19 documents the wrapper, "
                        "closure audit, rc LD path, minimal hwservice label "
                        "and unchanged manifest"
                    )

    build_script = root / "ci" / "build_orangefox.sh"
    build_errors: List[str] = []
    if not build_script.is_file():
        build_errors.append("missing ci/build_orangefox.sh")
    else:
        build_text = read_text_safe(build_script)
        if build_text is None:
            build_errors.append("ci/build_orangefox.sh is unreadable or binary")
        else:
            build_active = "\n".join(
                strip_line_comment(raw, False)
                for raw in build_text.splitlines()
            )
            if 'RUN_NUMBER="${RUN_NUMBER:-16}"' not in build_active:
                build_errors.append("RUN_NUMBER default 16")
            for marker in (
                "verify_run16_stage",
                "RUN16_STATUS",
                "RUN16_RESULT",
                "run16_boot_hal_provider:",
                "run16_boot_hal_verify:",
                RUN16_WRAPPER_REL,
                RUN16_WRAPPER_SHA256,
                expected_setenv,
                RUN16_HWSERVICE_REL,
                "hal_bootctl_hwservice",
            ):
                if marker not in build_active:
                    build_errors.append("missing marker %s" % marker)
            if build_active.count("verify_run16_stage") < 2:
                build_errors.append("verify_run16_stage definition and call")
    if build_errors:
        report.fail(
            "run-16 build wiring invalid: %s" % "; ".join(build_errors)
        )
    else:
        report.ok(
            "run-16 ci/build_orangefox.sh defaults RUN_NUMBER to 16, defines/"
            "calls verify_run16_stage and records run-16 summary fields"
        )

    github_ci = root / ".github" / "workflows" / "build-orangefox.yml"
    github_errors: List[str] = []
    if not github_ci.is_file():
        github_errors.append(
            "missing .github/workflows/build-orangefox.yml"
        )
    else:
        github_text = read_text_safe(github_ci)
        if github_text is None:
            github_errors.append(
                ".github/workflows/build-orangefox.yml is unreadable or binary"
            )
        else:
            github_active = "\n".join(
                strip_line_comment(raw, False)
                for raw in github_text.splitlines()
            )
            if not re.search(
                r'(?m)^\s*RUN_NUMBER:\s*["\']?16["\']?\s*$', github_active
            ):
                github_errors.append(
                    '.github/workflows/build-orangefox.yml must define '
                    'RUN_NUMBER: "16"'
                )
            for marker in (
                RUN16_WRAPPER_REL,
                RUN16_WRAPPER_SHA256,
                "vendor_hwservice_contexts",
                "hal_bootctl_hwservice",
                "android.hardware.boot@1.0-impl-1.2.so",
                expected_setenv,
            ):
                if marker not in github_active:
                    github_errors.append(
                        "workflow payload verification missing %s" % marker
                    )
    if github_errors:
        report.fail(
            "run-16 GitHub Actions workflow invalid: %s"
            % "; ".join(github_errors)
        )
    else:
        report.ok(
            "run-16 .github/workflows/build-orangefox.yml defines "
            'RUN_NUMBER "16" and verifies the prepared wrapper/rc/hwservice '
            "label/impl payload"
        )


STAGE1_TSUPPLICANT_REL = "vendor/bin/tsupplicant"
STAGE1_TSUPPLICANT_SIZE = 11232
STAGE1_TSUPPLICANT_SHA256 = (
    "2b9fd66cf8d3e45ac51690ac0d80042c3d79408c9b07e36fd721b063e1c7e343"
)
STAGE1_TSUPPLICANT_MODE = 0o755
STAGE1_GATEKEEPER_TA_REL = "vendor/firmware/gatekeeper.elf"
STAGE1_GATEKEEPER_TA_SIZE = 90448
STAGE1_GATEKEEPER_TA_SHA256 = (
    "6132b71ff6764901e8e18996ca343202589714f5325164a561263b0e49dd6e0d"
)
STAGE1_GATEKEEPER_TA_MODE = 0o644
STAGE1_RC_REL = "vendor/etc/init/tsupplicant.rc"
STAGE1_RC_SERVICE_LINE = (
    "service vendor.tsupplicant /vendor/bin/tsupplicant "
    "odm/firmware odm/firmware/fingerprint vendor/firmware"
)
STAGE1_RC_OPTIONS = (
    "class core",
    "user system",
    "group system",
    "seclabel u:r:recovery:s0",
)
STAGE1_GATEKEEPER_RC_REL = (
    "vendor/etc/init/android.hardware.gatekeeper@1.0-service.trusty.rc"
)
STAGE1_GATEKEEPER_RC_SHA256 = (
    "01029ab02448dfb0977ccbd178b4a303c6655d156ae031cfd3ee9fb80d11ccb8"
)
STAGE1_BOARD_RC_REL = "init.recovery.ums9230_hulk.rc"
STAGE1_TEST_REL = "tests/test_tsupplicant_closure.py"
STAGE1_AUDIT_HEADING = (
    "## 20. Stage 1: stock tsupplicant TAM loader closure"
)
STAGE1_PRE_PIN_COMMAND = (
    "adb -s YOUR_DEVICE_SERIAL shell "
    '"ps -A | grep -iE \'tsupp|storageproxy|gatekeeper|hwservicemanager\'"'
)


def check_stage1_tsupplicant_closure(root: Path, report: Report) -> None:
    """Validate the Stage 1 stock tsupplicant / Gatekeeper TAM closure."""
    overlay = root / "recovery" / "root"

    def read_artifact(
        rel: str, label: str
    ) -> Tuple[Optional[bytes], Optional[os.stat_result], List[str]]:
        path = overlay / rel
        try:
            st = path.lstat()
        except OSError as exc:
            return None, None, [
                "missing %s recovery/root/%s: %s" % (label, rel, exc)
            ]
        if path.is_symlink() or not stat.S_ISREG(st.st_mode):
            return None, None, [
                "recovery/root/%s must be a regular non-symlink file" % rel
            ]
        try:
            data = path.read_bytes()
        except OSError as exc:
            return None, st, [
                "cannot read recovery/root/%s: %s" % (rel, exc)
            ]
        return data, st, []

    artifact_errors: List[str] = []
    ts_data, ts_st, ts_errors = read_artifact(
        STAGE1_TSUPPLICANT_REL, "stock tsupplicant"
    )
    artifact_errors.extend(ts_errors)
    if ts_data is not None and ts_st is not None:
        mode = ts_st.st_mode & 0o777
        if mode != STAGE1_TSUPPLICANT_MODE:
            artifact_errors.append(
                "recovery/root/%s mode %04o, expected 0755"
                % (STAGE1_TSUPPLICANT_REL, mode)
            )
        if len(ts_data) != STAGE1_TSUPPLICANT_SIZE:
            artifact_errors.append(
                "recovery/root/%s size %d, expected %d"
                % (
                    STAGE1_TSUPPLICANT_REL,
                    len(ts_data),
                    STAGE1_TSUPPLICANT_SIZE,
                )
            )
        if ts_data[:4] != b"\x7fELF":
            artifact_errors.append(
                "recovery/root/%s is not ELF (magic %r)"
                % (STAGE1_TSUPPLICANT_REL, ts_data[:4])
            )
        digest = hashlib.sha256(ts_data).hexdigest()
        if digest != STAGE1_TSUPPLICANT_SHA256:
            artifact_errors.append(
                "recovery/root/%s SHA-256 %s, expected %s"
                % (
                    STAGE1_TSUPPLICANT_REL,
                    digest,
                    STAGE1_TSUPPLICANT_SHA256,
                )
            )

    ta_data, ta_st, ta_errors = read_artifact(
        STAGE1_GATEKEEPER_TA_REL, "whole ASTO gatekeeper.elf"
    )
    artifact_errors.extend(ta_errors)
    if ta_data is not None and ta_st is not None:
        mode = ta_st.st_mode & 0o777
        if mode != STAGE1_GATEKEEPER_TA_MODE:
            artifact_errors.append(
                "recovery/root/%s mode %04o, expected 0644"
                % (STAGE1_GATEKEEPER_TA_REL, mode)
            )
        if len(ta_data) != STAGE1_GATEKEEPER_TA_SIZE:
            artifact_errors.append(
                "recovery/root/%s size %d, expected %d (whole ASTO, not bare ELF)"
                % (
                    STAGE1_GATEKEEPER_TA_REL,
                    len(ta_data),
                    STAGE1_GATEKEEPER_TA_SIZE,
                )
            )
        if ta_data[:4] != b"ASTO":
            artifact_errors.append(
                "recovery/root/%s is not an ASTO container (magic %r)"
                % (STAGE1_GATEKEEPER_TA_REL, ta_data[:4])
            )
        if ta_data[0x30:0x34] != b"\x7fELF":
            artifact_errors.append(
                "recovery/root/%s lacks the embedded ELF magic at offset 0x30"
                % STAGE1_GATEKEEPER_TA_REL
            )
        digest = hashlib.sha256(ta_data).hexdigest()
        if digest != STAGE1_GATEKEEPER_TA_SHA256:
            artifact_errors.append(
                "recovery/root/%s SHA-256 %s, expected %s"
                % (STAGE1_GATEKEEPER_TA_REL, digest, STAGE1_GATEKEEPER_TA_SHA256)
            )

    if artifact_errors:
        report.fail(
            "Stage 1 tsupplicant/Gatekeeper TA artifact validation failed: %s"
            % "; ".join(artifact_errors)
        )
    else:
        report.ok(
            "Stage 1 stock tsupplicant is a regular 0755 ELF, size %d, "
            "SHA-256 %s; whole ASTO gatekeeper.elf is a regular 0644 file, "
            "size %d, embedded ELF at 0x30, SHA-256 %s"
            % (
                STAGE1_TSUPPLICANT_SIZE,
                STAGE1_TSUPPLICANT_SHA256,
                STAGE1_GATEKEEPER_TA_SIZE,
                STAGE1_GATEKEEPER_TA_SHA256,
            )
        )

    rc_errors: List[str] = []
    rc_path = overlay / STAGE1_RC_REL
    rc_text: Optional[str] = None
    try:
        rc_st = rc_path.lstat()
    except OSError as exc:
        rc_errors.append(
            "missing recovery/root/%s: %s" % (STAGE1_RC_REL, exc)
        )
    else:
        if rc_path.is_symlink() or not stat.S_ISREG(rc_st.st_mode):
            rc_errors.append(
                "recovery/root/%s must be a regular non-symlink file"
                % STAGE1_RC_REL
            )
        else:
            mode = rc_st.st_mode & 0o777
            if mode != 0o644:
                rc_errors.append(
                    "recovery/root/%s mode %04o, expected 0644"
                    % (STAGE1_RC_REL, mode)
                )
            try:
                rc_bytes = rc_path.read_bytes()
            except OSError as exc:
                rc_errors.append(
                    "cannot read recovery/root/%s: %s" % (STAGE1_RC_REL, exc)
                )
            else:
                if not rc_bytes:
                    rc_errors.append(
                        "recovery/root/%s is empty" % STAGE1_RC_REL
                    )
                if b"\x00" in rc_bytes:
                    rc_errors.append(
                        "recovery/root/%s contains NUL bytes"
                        % STAGE1_RC_REL
                    )
                if rc_bytes and not rc_bytes.endswith(b"\n"):
                    rc_errors.append(
                        "recovery/root/%s must end with a trailing newline"
                        % STAGE1_RC_REL
                    )
                try:
                    rc_text = rc_bytes.decode("utf-8")
                except UnicodeDecodeError:
                    rc_errors.append(
                        "recovery/root/%s is not valid UTF-8"
                        % STAGE1_RC_REL
                    )

    if rc_text is not None:
        comment_lines = [
            raw.strip()
            for raw in rc_text.splitlines()
            if raw.lstrip().startswith("#")
        ]
        if not comment_lines:
            rc_errors.append(
                "recovery/root/%s must include a concise comment explaining "
                "the class-core recovery start" % STAGE1_RC_REL
            )
        else:
            comment_text = " ".join(comment_lines).lower()
            if "recovery" not in comment_text or "core" not in comment_text:
                rc_errors.append(
                    "recovery/root/%s comment must explain the class-core "
                    "recovery start" % STAGE1_RC_REL
                )

        for raw in rc_text.splitlines():
            code = strip_line_comment(raw, False).strip()
            if not code:
                continue
            tokens = code.split()
            if tokens and tokens[0] == "on":
                rc_errors.append(
                    "recovery/root/%s must not define action triggers: %s"
                    % (STAGE1_RC_REL, code)
                )
            if tokens and tokens[0] in ("disabled", "oneshot"):
                rc_errors.append(
                    "recovery/root/%s must not contain %s: %s"
                    % (STAGE1_RC_REL, tokens[0], code)
                )
            if any(
                marker in code
                for marker in (
                    "factorytest",
                    "ro.bootmode=cali",
                    "vendor.sprd.tsupplicant.enabled",
                    "vendor.tsupplicant-cali",
                )
            ):
                rc_errors.append(
                    "recovery/root/%s must not contain stock factorytest/"
                    "cali/property triggers or services: %s"
                    % (STAGE1_RC_REL, code)
                )
            if "sprdstorageproxyd" in code or "storageproxy" in code:
                rc_errors.append(
                    "recovery/root/%s must not reference storage proxies/"
                    "sprdstorageproxyd: %s" % (STAGE1_RC_REL, code)
                )

        sections = _parse_rc_sections(rc_text)
        if len(sections) != 1:
            rc_errors.append(
                "recovery/root/%s: expected exactly one service section and "
                "no triggers, found %d sections"
                % (STAGE1_RC_REL, len(sections))
            )
        else:
            section = sections[0]
            header = " ".join(str(section["header"]).split())
            if section["kind"] != "service":
                rc_errors.append(
                    "recovery/root/%s: expected a single service section, "
                    "found %s" % (STAGE1_RC_REL, section["kind"])
                )
            if header != STAGE1_RC_SERVICE_LINE:
                rc_errors.append(
                    "recovery/root/%s: service header %r, expected %r"
                    % (STAGE1_RC_REL, header, STAGE1_RC_SERVICE_LINE)
                )
            options = _section_command_texts(section)
            if options != list(STAGE1_RC_OPTIONS):
                rc_errors.append(
                    "recovery/root/%s: options %r, expected exactly %r"
                    % (STAGE1_RC_REL, options, list(STAGE1_RC_OPTIONS))
                )

    if rc_errors:
        report.fail(
            "Stage 1 tsupplicant.rc validation failed: %s"
            % "; ".join(rc_errors)
        )
    else:
        report.ok(
            "Stage 1 recovery/root/%s has the exact stock args, class core, "
            "user/group system, recovery seclabel, explanatory comment and "
            "no disabled/oneshot/triggers/storage proxies"
            % STAGE1_RC_REL
        )

    service_locations: Dict[str, List[str]] = {}
    for rc_file in sorted(overlay.rglob("*.rc")):
        if not rc_file.is_file():
            continue
        rel = rc_file.relative_to(root).as_posix()
        text = read_text_safe(rc_file)
        if text is None:
            continue
        for section in _parse_rc_sections(text):
            if section["kind"] != "service":
                continue
            parts = str(section["header"]).split()
            if len(parts) >= 2:
                service_locations.setdefault(parts[1], []).append(rel)
    duplicate_names = sorted(
        name
        for name, locations in service_locations.items()
        if len(locations) > 1
    )
    service_errors: List[str] = []
    if duplicate_names:
        service_errors.append(
            "duplicate service name(s): %s"
            % ", ".join(
                "%s at %s"
                % (name, ", ".join(service_locations[name]))
                for name in duplicate_names
            )
        )
    ts_locations = service_locations.get("vendor.tsupplicant", [])
    if len(ts_locations) != 1:
        service_errors.append(
            "expected exactly one vendor.tsupplicant service, found %d (%s)"
            % (len(ts_locations), ", ".join(ts_locations) or "none")
        )
    if service_errors:
        report.fail(
            "Stage 1 recovery service inventory invalid: %s"
            % "; ".join(service_errors)
        )
    else:
        report.ok(
            "Stage 1 recovery rc service names are unique across overlay "
            "(%d services, one vendor.tsupplicant)"
            % len(service_locations)
        )

    stage2_errors: List[str] = []
    allowed_stage2_paths = {
        "vendor/bin/sprdstorageproxyd",
        "vendor/etc/init/storageproxyd_recovery.rc",
    }
    allowed_stage2_rc_rel = "recovery/root/vendor/etc/init/storageproxyd_recovery.rc"
    forbidden_anywhere_markers = (
        "vendor.rpmbproxy",
        "vendor.nsproxy",
        "vendor.teensproxy",
        "vendor.emmcproxy",
        "vendor.plaintext",
    )
    allowed_stage2_markers = (
        "sprdstorageproxyd",
        "storageproxy",
        "vendor.prodproxy",
        "vendor.sprdstorage-setup",
    )
    if overlay.is_dir():
        for path in sorted(overlay.rglob("*")):
            rel = path.relative_to(overlay).as_posix()
            lower = rel.lower()
            if "storageproxy" in lower or "sprdstorage" in lower:
                if rel not in allowed_stage2_paths:
                    stage2_errors.append(
                        "forbidden Stage 2 storage proxy path: recovery/root/%s"
                        % rel
                    )
        for rc_file in sorted(overlay.rglob("*.rc")):
            rel = rc_file.relative_to(root).as_posix()
            lines = _active_code_lines(rc_file)
            if lines is None:
                continue
            for number, code in lines:
                if any(marker in code for marker in forbidden_anywhere_markers):
                    stage2_errors.append(
                        "%s:%d: forbidden Stage 2 storage proxy rc: %s"
                        % (rel, number, code)
                    )
                    continue
                if rel == allowed_stage2_rc_rel:
                    continue
                if (
                    rel == "recovery/root/init.recovery.ums9230_hulk.rc"
                    and code == "start vendor.sprdstorage-setup"
                ):
                    continue
                if any(marker in code for marker in allowed_stage2_markers):
                    stage2_errors.append(
                        "%s:%d: forbidden Stage 2 storage proxy rc: %s"
                        % (rel, number, code)
                    )
    if stage2_errors:
        report.fail(
            "Stage 1 found unsupported Stage 2 storage proxies: %s"
            % "; ".join(stage2_errors)
        )
    else:
        report.ok(
            "Stage 1 adds no storage proxies; only the exact Stage 2 prodNV "
            "storage-proxy artifacts are permitted and unrelated storage "
            "proxies/triggers are absent"
        )

    gatekeeper_errors: List[str] = []
    gatekeeper_rc = overlay / STAGE1_GATEKEEPER_RC_REL
    try:
        gk_st = gatekeeper_rc.lstat()
    except OSError as exc:
        gatekeeper_errors.append(
            "missing recovery/root/%s: %s"
            % (STAGE1_GATEKEEPER_RC_REL, exc)
        )
    else:
        if gatekeeper_rc.is_symlink() or not stat.S_ISREG(gk_st.st_mode):
            gatekeeper_errors.append(
                "recovery/root/%s must be a regular non-symlink file"
                % STAGE1_GATEKEEPER_RC_REL
            )
        else:
            gk_bytes = gatekeeper_rc.read_bytes()
            gk_digest = hashlib.sha256(gk_bytes).hexdigest()
            if gk_digest != STAGE1_GATEKEEPER_RC_SHA256:
                gatekeeper_errors.append(
                    "gatekeeper rc SHA-256 %s, expected unchanged %s"
                    % (gk_digest, STAGE1_GATEKEEPER_RC_SHA256)
                )
            gk_text = gk_bytes.decode("utf-8", "replace")
            blocks = _service_blocks(gk_text).get("vendor.gatekeeper-1-0", [])
            if len(blocks) != 1:
                gatekeeper_errors.append(
                    "gatekeeper rc must define exactly one "
                    "vendor.gatekeeper-1-0 service, found %d" % len(blocks)
                )
            elif "class hal" not in _section_command_texts(blocks[0]):
                gatekeeper_errors.append(
                    "gatekeeper rc must keep class hal"
                )
    if gatekeeper_errors:
        report.fail(
            "Stage 1 gatekeeper rc validation failed: %s"
            % "; ".join(gatekeeper_errors)
        )
    else:
        report.ok(
            "Stage 1 gatekeeper rc is unchanged (SHA-256 %s) and keeps "
            "class hal" % STAGE1_GATEKEEPER_RC_SHA256
        )

    board_errors: List[str] = []
    board_rc = overlay / STAGE1_BOARD_RC_REL
    if not board_rc.is_file():
        board_errors.append(
            "missing recovery/root/%s" % STAGE1_BOARD_RC_REL
        )
    else:
        board_text = read_text_safe(board_rc)
        if board_text is None:
            board_errors.append(
                "recovery/root/%s is unreadable or binary"
                % STAGE1_BOARD_RC_REL
            )
        else:
            boot_commands: List[str] = []
            for section in _parse_rc_sections(board_text):
                header = " ".join(str(section["header"]).split())
                if section["kind"] == "on" and header == "on boot":
                    boot_commands.extend(_section_command_texts(section))
            core_count = boot_commands.count("class_start core")
            hal_count = boot_commands.count("class_start hal")
            if core_count != 1:
                board_errors.append(
                    "board rc on boot must contain exactly one class_start "
                    "core, found %d" % core_count
                )
            if hal_count != 1:
                board_errors.append(
                    "board rc on boot must contain exactly one class_start "
                    "hal, found %d" % hal_count
                )
            if (
                core_count == 1
                and hal_count == 1
                and boot_commands.index("class_start core")
                > boot_commands.index("class_start hal")
            ):
                board_errors.append(
                    "board rc must run class_start core before class_start hal"
                )
    if board_errors:
        report.fail(
            "Stage 1 board rc ordering invalid: %s" % "; ".join(board_errors)
        )
    else:
        report.ok(
            "Stage 1 board rc runs class_start core before class_start hal "
            "with no board ordering change"
        )

    keyring_errors: List[str] = []
    common = overlay / "init.recovery.common.rc"
    if not common.is_file():
        keyring_errors.append("missing recovery/root/init.recovery.common.rc")
    else:
        common_text = read_text_safe(common)
        if common_text is None:
            keyring_errors.append(
                "recovery/root/init.recovery.common.rc is unreadable or binary"
            )
        else:
            common_sections = _parse_rc_sections(common_text)
            if not common_sections:
                keyring_errors.append(
                    "recovery/root/init.recovery.common.rc has no action block"
                )
            else:
                last = common_sections[-1]
                last_header = " ".join(str(last["header"]).split())
                last_commands = _section_command_texts(last)
                if (
                    last_header != FBE_KEYRING_TRIGGER
                    or last_commands != [FBE_KEYRING_ACTION]
                ):
                    keyring_errors.append(
                        "deferred install_keyring block changed: final action "
                        "is %r with commands %r, expected %r with [%r]"
                        % (
                            last_header,
                            last_commands,
                            FBE_KEYRING_TRIGGER,
                            FBE_KEYRING_ACTION,
                        )
                    )
    if keyring_errors:
        report.fail(
            "Stage 1 deferred FBE keyring check failed: %s"
            % "; ".join(keyring_errors)
        )
    else:
        report.ok(
            "Stage 1 leaves the deferred install_keyring block unchanged as "
            "the final action in recovery/root/init.recovery.common.rc"
        )

    test_path = root / STAGE1_TEST_REL
    if not test_path.is_file():
        report.fail(
            "Stage 1 closure tests missing: %s" % STAGE1_TEST_REL
        )
    else:
        test_text = read_text_safe(test_path)
        if test_text is None:
            report.fail("%s is unreadable or binary" % STAGE1_TEST_REL)
        else:
            missing_test = [
                marker
                for marker in (
                    "test_stock_tsupplicant_artifact_exact",
                    "test_gatekeeper_ta_whole_asto_container",
                    "test_tsupplicant_rc_exact_service_and_options",
                    "test_recovery_services_unique_and_stage2_prodnv_only",
                    "test_gatekeeper_rc_class_hal_and_board_order",
                    "test_deferred_install_keyring_block_unchanged",
                )
                if marker not in test_text
            ]
            if missing_test:
                report.fail(
                    "Stage 1 closure tests lack coverage marker(s): %s"
                    % ", ".join(missing_test)
                )
            else:
                report.ok(
                    "%s covers the exact stock artifacts, whole ASTO TA, "
                    "exact rc, duplicate/Stage 2 absence, gatekeeper/board "
                    "ordering and unchanged deferred install_keyring"
                    % STAGE1_TEST_REL
                )

    audit = root / "recovery" / "OVERLAY_AUDIT.md"
    if not audit.is_file():
        report.fail("Stage 1 audit missing: recovery/OVERLAY_AUDIT.md")
    else:
        audit_text = read_text_safe(audit)
        if audit_text is None:
            report.fail("recovery/OVERLAY_AUDIT.md is unreadable or binary")
        else:
            match = re.search(
                r"(?m)^%s[ \t]*$" % re.escape(STAGE1_AUDIT_HEADING),
                audit_text,
            )
            if match is None:
                report.fail(
                    "Stage 1 audit section 20 missing or mistitled from "
                    "recovery/OVERLAY_AUDIT.md"
                )
            else:
                rest = audit_text[match.end():]
                next_heading = re.search(r"(?m)^##\s+", rest)
                section_text = (
                    rest[:next_heading.start()] if next_heading else rest
                )
                required_terms = (
                    "11,232",
                    "90,448",
                    STAGE1_TSUPPLICANT_SHA256,
                    STAGE1_GATEKEEPER_TA_SHA256,
                    "ASTO",
                    "0x30",
                    "fopen (/vendor/firmware/gatekeeper.elf) success!",
                    "fize_sizse is 90448",
                    "err=110",
                    "hwservicemanager",
                    STAGE1_PRE_PIN_COMMAND,
                    "Stage 1 adds no storage proxies",
                    "Stage 2",
                )
                missing_terms = [
                    term for term in required_terms if term not in section_text
                ]
                if not section_text.strip() or missing_terms:
                    report.fail(
                        "Stage 1 audit section 20 is incomplete; missing: %s"
                        % (
                            ", ".join(missing_terms)
                            if missing_terms
                            else "content"
                        )
                    )
                else:
                    report.ok(
                        "Stage 1 audit section 20 documents the stock "
                        "artifacts, ASTO container, tsupplicant logs, "
                        "pre-PIN gate and Stage 2 exclusion"
                    )

    docs_errors: List[str] = []
    for rel in ("README.md", "AGENTS.md"):
        doc_path = root / rel
        if not doc_path.is_file():
            docs_errors.append("missing %s" % rel)
            continue
        doc_text = read_text_safe(doc_path)
        if doc_text is None:
            docs_errors.append("%s is unreadable or binary" % rel)
            continue
        missing_terms = [
            term
            for term in (
                "Stage 1",
                STAGE1_TSUPPLICANT_SHA256,
                STAGE1_GATEKEEPER_TA_SHA256,
                "fopen (/vendor/firmware/gatekeeper.elf) success!",
                "fize_sizse is 90448",
                STAGE1_PRE_PIN_COMMAND,
                "Stage 1 adds no storage proxies",
            )
            if term not in doc_text
        ]
        if missing_terms:
            docs_errors.append(
                "%s missing Stage 1 marker(s): %s"
                % (rel, ", ".join(missing_terms))
            )
    if docs_errors:
        report.fail(
            "Stage 1 documentation incomplete: %s" % "; ".join(docs_errors)
        )
    else:
        report.ok(
            "README.md and AGENTS.md document Stage 1 artifacts/hashes, "
            "expected tsupplicant logs, the pre-PIN gate, and that Stage 1 "
            "adds no storage proxies"
        )

    build_script = root / "ci" / "build_orangefox.sh"
    build_errors: List[str] = []
    if not build_script.is_file():
        build_errors.append("missing ci/build_orangefox.sh")
    else:
        build_text = read_text_safe(build_script)
        if build_text is None:
            build_errors.append("ci/build_orangefox.sh is unreadable or binary")
        else:
            build_active = "\n".join(
                strip_line_comment(raw, False)
                for raw in build_text.splitlines()
            )
            for marker in (
                "verify_stage1_tsupplicant_closure",
                "STAGE1_STATUS",
                "STAGE1_RESULT",
                "stage1_gatekeeper_tam_closure:",
                "stage1_gatekeeper_tam_verify:",
                STAGE1_TSUPPLICANT_REL,
                STAGE1_GATEKEEPER_TA_REL,
                STAGE1_RC_REL,
                STAGE1_TSUPPLICANT_SHA256,
                STAGE1_GATEKEEPER_TA_SHA256,
                STAGE1_RC_SERVICE_LINE,
            ):
                if marker not in build_active:
                    build_errors.append("missing marker %s" % marker)
            if (
                build_active.count("verify_stage1_tsupplicant_closure")
                < 2
            ):
                build_errors.append(
                    "verify_stage1_tsupplicant_closure definition and call"
                )
    if build_errors:
        report.fail(
            "Stage 1 build wiring invalid: %s" % "; ".join(build_errors)
        )
    else:
        report.ok(
            "Stage 1 ci/build_orangefox.sh defines/calls "
            "verify_stage1_tsupplicant_closure and records Stage 1 summary "
            "fields"
        )

    github_ci = root / ".github" / "workflows" / "build-orangefox.yml"
    github_errors: List[str] = []
    if not github_ci.is_file():
        github_errors.append(
            "missing .github/workflows/build-orangefox.yml"
        )
    else:
        github_text = read_text_safe(github_ci)
        if github_text is None:
            github_errors.append(
                ".github/workflows/build-orangefox.yml is unreadable or binary"
            )
        else:
            github_active = "\n".join(
                strip_line_comment(raw, False)
                for raw in github_text.splitlines()
            )
            for marker in (
                "Verify Stage 1 tsupplicant and ASTO Gatekeeper TA payload",
                "STAGE1_GATEKEEPER_TAM_PAYLOAD_VERIFIED.txt",
                STAGE1_TSUPPLICANT_REL,
                STAGE1_GATEKEEPER_TA_REL,
                STAGE1_RC_REL,
                STAGE1_TSUPPLICANT_SHA256,
                STAGE1_GATEKEEPER_TA_SHA256,
                "ASTO",
                "0x30",
                STAGE1_RC_SERVICE_LINE,
                "fopen (/vendor/firmware/gatekeeper.elf) success!",
                "fize_sizse is 90448",
                STAGE1_PRE_PIN_COMMAND,
            ):
                if marker not in github_active:
                    github_errors.append(
                        "workflow payload verification missing %s" % marker
                    )
    if github_errors:
        report.fail(
            "Stage 1 GitHub Actions workflow invalid: %s"
            % "; ".join(github_errors)
        )
    else:
        report.ok(
            "Stage 1 .github/workflows/build-orangefox.yml verifies the "
            "prepared stock tsupplicant, whole ASTO gatekeeper.elf and exact "
            "tsupplicant rc payload"
        )


STAGE2_PROXY_REL = "vendor/bin/sprdstorageproxyd"
STAGE2_PROXY_SIZE = 96776
STAGE2_PROXY_SHA256 = (
    "1dc7403462f9ba422b21440cbe4ad825774a76e67b3727ec1d80a7cc3388b473"
)
STAGE2_PROXY_MODE = 0o755
STAGE2_LIBBASE_REL = "system/lib64/prodproxy/libbase.so"
STAGE2_LIBBASE_DIR_REL = "system/lib64/prodproxy"
STAGE2_LEGACY_LIBBASE_DIR_REL = "vendor/lib64/prodproxy"
STAGE2_LIBBASE_SIZE = 251152
STAGE2_LIBBASE_SHA256 = (
    "0504e8d6b8c362e2b3d5ee4f14e8ce719176109e01a3ac2a277af6fabbc82ed9"
)
STAGE2_LIBBASE_MODE = 0o644
STAGE2_LIBBASE_TOKENIZE = (
    b"_ZN7android4base8TokenizeERKNSt3__112basic_string"
    b"IcNS1_11char_traitsIcEENS1_9allocatorIcEEEES9_"
)
STAGE2_LD_LIBRARY_PATH = (
    "/system/lib64/prodproxy:/vendor/lib64:/vendor/lib64/hw:/system/lib64"
)
STAGE2_PROXY_SETENV = "setenv LD_LIBRARY_PATH " + STAGE2_LD_LIBRARY_PATH
STAGE2_LD_CONFIG_REL = "system/etc/ld.config.txt"
STAGE2_LD_CONFIG_SHA256 = (
    "7bfbfea5b72869f089206a467515f38e5fbdc63d118749479d0d42be5ecaba18"
)
STAGE2_RC_REL = "vendor/etc/init/storageproxyd_recovery.rc"
STAGE2_HELPER_REL = "system/bin/rmx3834-prodnv-setup.sh"
STAGE2_PROXY_SERVICE_LINE = (
    "service vendor.prodproxy /vendor/bin/sprdstorageproxyd "
    "-f prodnv -d /dev/trusty-ipc-dev0 "
    "-p /mnt/vendor/productinfo/sprd_ss"
)
STAGE2_PROXY_OPTIONS = (
    "disabled",
    "oneshot",
    "group system",
    "seclabel u:r:recovery:s0",
    STAGE2_PROXY_SETENV,
)
STAGE2_SETUP_SERVICE_LINE = (
    "service vendor.sprdstorage-setup "
    "/system/bin/rmx3834-prodnv-setup.sh"
)
STAGE2_SETUP_OPTIONS = (
    "user root",
    "group root system",
    "disabled",
    "oneshot",
    "seclabel u:r:recovery:s0",
)
STAGE2_BOARD_RC_REL = "init.recovery.ums9230_hulk.rc"
STAGE2_COMMON_RC_REL = "init.recovery.common.rc"
STAGE2_TEST_REL = "tests/test_prodnv_stage2.py"
STAGE2_AUDIT_HEADING = (
    "## 21. Stage 2: prodNV storage proxy and fail-closed mount gate"
)
STAGE2_PRE_PIN_COMMAND = STAGE1_PRE_PIN_COMMAND
STAGE2_MOUNT_CHECK_COMMAND = (
    "adb -s YOUR_DEVICE_SERIAL shell "
    '"grep /mnt/vendor /proc/mounts; '
    'ls -ld /mnt/vendor/productinfo/sprd_ss"'
)
STAGE2_LINKER_CHECK_COMMAND = (
    "adb -s YOUR_DEVICE_SERIAL shell "
    '"logcat -d -v brief | grep -E \'CANNOT LINK|sprdstorageproxyd\'; '
    'ps -A | grep -i sprdstorageproxyd"'
)
STAGE2_LIBBASE_MAPS_COMMAND = (
    "adb -s YOUR_DEVICE_SERIAL shell "
    '"grep -H -e /system/lib64/prodproxy/libbase.so '
    "-e /vendor/lib64/prodproxy/libbase.so /proc/[0-9]*/maps 2>/dev/null; "
    'ps -A | grep -i sprdstorageproxyd"'
)
STAGE2_HELPER_MARKERS = (
    "#!/system/bin/sh",
    "MOUNT_POINT=/mnt/vendor",
    "BLOCK_DEV=/dev/block/by-name/prodnv",
    "EXPECTED_REAL=/dev/block/mmcblk0p1",
    "MOUNT_OPTS=noatime,nosuid,nodev,nomblk_io_submit,noauto_da_alloc",
    "/proc/mounts",
    "realpath",
    "mountpoint -q",
    'mount -t ext4 -o "$MOUNT_OPTS" "$BLOCK_DEV" "$MOUNT_POINT"',
    "PRODUCTINFO_DIR=/mnt/vendor/productinfo",
    "SS_DIR=/mnt/vendor/productinfo/sprd_ss",
    '[ ! -d "$PRODUCTINFO_DIR" ]',
    '[ ! -d "$SS_DIR" ]',
    "refusing empty directory fallback",
    "TRUSTY_DEV=/dev/trusty-ipc-dev0",
    "start vendor.prodproxy",
    "exit 1",
    "exit 0",
)


def check_stage2_prodnv_proxy(root: Path, report: Report) -> None:
    """Validate the Stage 2 prodNV storage proxy and fail-closed mount gate."""
    overlay = root / "recovery" / "root"

    def read_artifact(
        rel: str, label: str
    ) -> Tuple[Optional[bytes], Optional[os.stat_result], List[str]]:
        path = overlay / rel
        try:
            st = path.lstat()
        except OSError as exc:
            return None, None, [
                "missing %s recovery/root/%s: %s" % (label, rel, exc)
            ]
        if path.is_symlink() or not stat.S_ISREG(st.st_mode):
            return None, None, [
                "recovery/root/%s must be a regular non-symlink file" % rel
            ]
        try:
            data = path.read_bytes()
        except OSError as exc:
            return None, st, [
                "cannot read recovery/root/%s: %s" % (rel, exc)
            ]
        return data, st, []

    artifact_errors: List[str] = []
    proxy_data, proxy_st, proxy_read_errors = read_artifact(
        STAGE2_PROXY_REL, "stock sprdstorageproxyd"
    )
    artifact_errors.extend(proxy_read_errors)
    if proxy_data is not None and proxy_st is not None:
        mode = proxy_st.st_mode & 0o777
        if mode != STAGE2_PROXY_MODE:
            artifact_errors.append(
                "recovery/root/%s mode %04o, expected 0755"
                % (STAGE2_PROXY_REL, mode)
            )
        if len(proxy_data) != STAGE2_PROXY_SIZE:
            artifact_errors.append(
                "recovery/root/%s size %d, expected %d"
                % (STAGE2_PROXY_REL, len(proxy_data), STAGE2_PROXY_SIZE)
            )
        if proxy_data[:4] != b"\x7fELF":
            artifact_errors.append(
                "recovery/root/%s is not ELF (magic %r)"
                % (STAGE2_PROXY_REL, proxy_data[:4])
            )
        digest = hashlib.sha256(proxy_data).hexdigest()
        if digest != STAGE2_PROXY_SHA256:
            artifact_errors.append(
                "recovery/root/%s SHA-256 %s, expected %s"
                % (STAGE2_PROXY_REL, digest, STAGE2_PROXY_SHA256)
            )
    if artifact_errors:
        report.fail(
            "Stage 2 prodNV storage proxy artifact validation failed: %s"
            % "; ".join(artifact_errors)
        )
    else:
        report.ok(
            "Stage 2 stock sprdstorageproxyd is a regular 0755 ELF, size "
            "%d, SHA-256 %s"
            % (STAGE2_PROXY_SIZE, STAGE2_PROXY_SHA256)
        )

    libbase_errors: List[str] = []
    libbase_data, libbase_st, libbase_read_errors = read_artifact(
        STAGE2_LIBBASE_REL, "stock VNDK33 libbase.so"
    )
    libbase_errors.extend(libbase_read_errors)
    if libbase_data is not None and libbase_st is not None:
        mode = libbase_st.st_mode & 0o777
        if mode != STAGE2_LIBBASE_MODE:
            libbase_errors.append(
                "recovery/root/%s mode %04o, expected 0644"
                % (STAGE2_LIBBASE_REL, mode)
            )
        if len(libbase_data) != STAGE2_LIBBASE_SIZE:
            libbase_errors.append(
                "recovery/root/%s size %d, expected %d"
                % (STAGE2_LIBBASE_REL, len(libbase_data), STAGE2_LIBBASE_SIZE)
            )
        if libbase_data[:4] != b"\x7fELF":
            libbase_errors.append(
                "recovery/root/%s is not ELF (magic %r)"
                % (STAGE2_LIBBASE_REL, libbase_data[:4])
            )
        digest = hashlib.sha256(libbase_data).hexdigest()
        if digest != STAGE2_LIBBASE_SHA256:
            libbase_errors.append(
                "recovery/root/%s SHA-256 %s, expected %s"
                % (STAGE2_LIBBASE_REL, digest, STAGE2_LIBBASE_SHA256)
            )
        if STAGE2_LIBBASE_TOKENIZE not in libbase_data:
            libbase_errors.append(
                "recovery/root/%s does not export the required android::base::"
                "Tokenize symbol" % STAGE2_LIBBASE_REL
            )
    if libbase_errors:
        report.fail(
            "Stage 2 per-service VNDK33 libbase closure validation failed: %s"
            % "; ".join(libbase_errors)
        )
    else:
        report.ok(
            "Stage 2 per-service VNDK33 libbase.so is a regular 0644 ELF, "
            "size %d, SHA-256 %s exporting android::base::Tokenize"
            % (STAGE2_LIBBASE_SIZE, STAGE2_LIBBASE_SHA256)
        )

    rc_errors: List[str] = []
    rc_text: Optional[str] = None
    rc_path = overlay / STAGE2_RC_REL
    try:
        rc_st = rc_path.lstat()
    except OSError as exc:
        rc_errors.append(
            "missing recovery/root/%s: %s" % (STAGE2_RC_REL, exc)
        )
    else:
        if rc_path.is_symlink() or not stat.S_ISREG(rc_st.st_mode):
            rc_errors.append(
                "recovery/root/%s must be a regular non-symlink file"
                % STAGE2_RC_REL
            )
        else:
            mode = rc_st.st_mode & 0o777
            if mode != 0o644:
                rc_errors.append(
                    "recovery/root/%s mode %04o, expected 0644"
                    % (STAGE2_RC_REL, mode)
                )
            try:
                rc_bytes = rc_path.read_bytes()
            except OSError as exc:
                rc_errors.append(
                    "cannot read recovery/root/%s: %s" % (STAGE2_RC_REL, exc)
                )
            else:
                if not rc_bytes:
                    rc_errors.append(
                        "recovery/root/%s is empty" % STAGE2_RC_REL
                    )
                if b"\x00" in rc_bytes:
                    rc_errors.append(
                        "recovery/root/%s contains NUL bytes" % STAGE2_RC_REL
                    )
                if rc_bytes and not rc_bytes.endswith(b"\n"):
                    rc_errors.append(
                        "recovery/root/%s must end with a trailing newline"
                        % STAGE2_RC_REL
                    )
                try:
                    rc_text = rc_bytes.decode("utf-8")
                except UnicodeDecodeError:
                    rc_errors.append(
                        "recovery/root/%s is not valid UTF-8" % STAGE2_RC_REL
                    )

    if rc_text is not None:
        comments = [
            raw.strip()
            for raw in rc_text.splitlines()
            if raw.lstrip().startswith("#")
        ]
        if not comments:
            rc_errors.append(
                "recovery/root/%s must include a concise comment explaining "
                "the recovery-only prodNV gate" % STAGE2_RC_REL
            )
        else:
            comment_text = " ".join(comments).lower()
            if "recovery" not in comment_text or "prodnv" not in comment_text:
                rc_errors.append(
                    "recovery/root/%s comment must explain the recovery-only "
                    "prodNV gate" % STAGE2_RC_REL
                )
        for raw in rc_text.splitlines():
            code = strip_line_comment(raw, False).strip()
            if not code:
                continue
            tokens = code.split()
            if tokens and tokens[0] == "on":
                rc_errors.append(
                    "recovery/root/%s must not define action triggers: %s"
                    % (STAGE2_RC_REL, code)
                )
            if "mkdir" in code:
                rc_errors.append(
                    "recovery/root/%s must not create directories: %s"
                    % (STAGE2_RC_REL, code)
                )
            if any(
                marker in code
                for marker in (
                    "factorytest",
                    "ro.bootmode=cali",
                    "vendor.sprd.storageproxyd.enabled",
                    "ro.vendor.tee.gpapi.support",
                    "post-fs-data",
                    "class late_start",
                    "storageproxyd_android.rc",
                    "vendor.rpmbproxy",
                    "vendor.nsproxy",
                    "vendor.teensproxy",
                    "vendor.emmcproxy",
                    "vendor.plaintext",
                )
            ):
                rc_errors.append(
                    "recovery/root/%s must not contain stock triggers or "
                    "unrelated storage proxies: %s" % (STAGE2_RC_REL, code)
                )
        sections = _parse_rc_sections(rc_text)
        if len(sections) != 2:
            rc_errors.append(
                "recovery/root/%s: expected exactly two service sections "
                "and no triggers, found %d"
                % (STAGE2_RC_REL, len(sections))
            )
        else:
            by_name: Dict[str, Dict[str, object]] = {}
            for section in sections:
                header = " ".join(str(section["header"]).split())
                if section["kind"] != "service":
                    rc_errors.append(
                        "recovery/root/%s: expected a service section, found %s"
                        % (STAGE2_RC_REL, section["kind"])
                    )
                    continue
                parts = header.split()
                if len(parts) < 2:
                    rc_errors.append(
                        "recovery/root/%s: malformed service header %r"
                        % (STAGE2_RC_REL, header)
                    )
                    continue
                by_name[parts[1]] = section
            if set(by_name) != {
                "vendor.sprdstorage-setup",
                "vendor.prodproxy",
            }:
                rc_errors.append(
                    "recovery/root/%s: expected services vendor.sprdstorage-"
                    "setup and vendor.prodproxy, found %s"
                    % (STAGE2_RC_REL, ", ".join(sorted(by_name)) or "none")
                )
            for name, expected_header, expected_options in (
                (
                    "vendor.sprdstorage-setup",
                    STAGE2_SETUP_SERVICE_LINE,
                    list(STAGE2_SETUP_OPTIONS),
                ),
                (
                    "vendor.prodproxy",
                    STAGE2_PROXY_SERVICE_LINE,
                    list(STAGE2_PROXY_OPTIONS),
                ),
            ):
                section = by_name.get(name)
                if section is None:
                    continue
                header = " ".join(str(section["header"]).split())
                if header != expected_header:
                    rc_errors.append(
                        "recovery/root/%s: %s service header %r, expected %r"
                        % (STAGE2_RC_REL, name, header, expected_header)
                    )
                options = _section_command_texts(section)
                if name == "vendor.prodproxy" and any(
                    option == "user" or option.startswith("user ")
                    for option in options
                ):
                    rc_errors.append(
                        "recovery/root/%s: %s must omit user (binary drops "
                        "to uid/gid 1000 itself)"
                        % (STAGE2_RC_REL, name)
                    )
                if options != expected_options:
                    rc_errors.append(
                        "recovery/root/%s: %s options %r, expected exactly %r"
                        % (STAGE2_RC_REL, name, options, expected_options)
                    )
    if rc_errors:
        report.fail(
            "Stage 2 storageproxyd_recovery.rc validation failed: %s"
            % "; ".join(rc_errors)
        )
    else:
        report.ok(
            "Stage 2 recovery/root/%s defines disabled helper and "
            "vendor.prodproxy services with exact prodnv args/options, no "
            "user on the proxy, no stock triggers and no unrelated proxies"
            % STAGE2_RC_REL
        )

    helper_errors: List[str] = []
    helper_text: Optional[str] = None
    helper_path = overlay / STAGE2_HELPER_REL
    try:
        helper_st = helper_path.lstat()
    except OSError as exc:
        helper_errors.append(
            "missing recovery/root/%s: %s" % (STAGE2_HELPER_REL, exc)
        )
    else:
        if helper_path.is_symlink() or not stat.S_ISREG(helper_st.st_mode):
            helper_errors.append(
                "recovery/root/%s must be a regular non-symlink file"
                % STAGE2_HELPER_REL
            )
        else:
            mode = helper_st.st_mode & 0o777
            if mode != 0o755:
                helper_errors.append(
                    "recovery/root/%s mode %04o, expected 0755"
                    % (STAGE2_HELPER_REL, mode)
                )
            try:
                helper_bytes = helper_path.read_bytes()
            except OSError as exc:
                helper_errors.append(
                    "cannot read recovery/root/%s: %s"
                    % (STAGE2_HELPER_REL, exc)
                )
            else:
                if not helper_bytes:
                    helper_errors.append(
                        "recovery/root/%s is empty" % STAGE2_HELPER_REL
                    )
                if b"\x00" in helper_bytes:
                    helper_errors.append(
                        "recovery/root/%s contains NUL bytes"
                        % STAGE2_HELPER_REL
                    )
                if helper_bytes and not helper_bytes.endswith(b"\n"):
                    helper_errors.append(
                        "recovery/root/%s must end with a trailing newline"
                        % STAGE2_HELPER_REL
                    )
                try:
                    helper_text = helper_bytes.decode("utf-8")
                except UnicodeDecodeError:
                    helper_errors.append(
                        "recovery/root/%s is not valid UTF-8"
                        % STAGE2_HELPER_REL
                    )
    if helper_text is not None:
        missing_helper = [
            marker
            for marker in STAGE2_HELPER_MARKERS
            if marker not in helper_text
        ]
        if missing_helper:
            helper_errors.append(
                "recovery/root/%s missing marker(s): %s"
                % (STAGE2_HELPER_REL, ", ".join(missing_helper))
            )
        mkdir_lines: List[str] = []
        starts: List[str] = []
        for number, raw in enumerate(helper_text.splitlines(), 1):
            code = strip_line_comment(raw, False).strip()
            if not code:
                continue
            if "mkdir" in code:
                mkdir_lines.append(code)
                if (
                    "productinfo" in code
                    or "sprd_ss" in code
                    or "PRODUCTINFO_DIR" in code
                    or "SS_DIR" in code
                ):
                    helper_errors.append(
                        "recovery/root/%s:%d must never create productinfo/"
                        "sprd_ss: %s" % (STAGE2_HELPER_REL, number, code)
                    )
            if re.search(r"(?:^|[;&|]\s*)(?:stop|restart)\s+", code):
                helper_errors.append(
                    "recovery/root/%s:%d must not stop/restart services: %s"
                    % (STAGE2_HELPER_REL, number, code)
                )
            if any(
                marker in code
                for marker in (
                    "tsupplicant",
                    "gatekeeper",
                    "setprop",
                    "rmdir",
                )
            ):
                helper_errors.append(
                    "recovery/root/%s:%d references forbidden action: %s"
                    % (STAGE2_HELPER_REL, number, code)
                )
            match = re.search(r"(?:^|[;&|]\s*)start\s+(\S+)", code)
            if match:
                starts.append(match.group(1))
        expected_mkdir = (
            'mkdir -p "$MOUNT_POINT" || fail "cannot create mount point '
            '$MOUNT_POINT"'
        )
        if mkdir_lines != [expected_mkdir]:
            helper_errors.append(
                "recovery/root/%s must only mkdir the /mnt/vendor mount "
                "point, found %r" % (STAGE2_HELPER_REL, mkdir_lines)
            )
        if starts != ["vendor.prodproxy"]:
            helper_errors.append(
                "recovery/root/%s must start only vendor.prodproxy, found %r"
                % (STAGE2_HELPER_REL, starts)
            )
        if 'fail "missing $SS_DIR on mounted prodNV; refusing empty ' \
            'directory fallback"' not in helper_text:
            helper_errors.append(
                "recovery/root/%s must fail closed when prodNV lacks "
                "productinfo/sprd_ss" % STAGE2_HELPER_REL
            )
    if helper_errors:
        report.fail(
            "Stage 2 prodNV setup helper validation failed: %s"
            % "; ".join(helper_errors)
        )
    else:
        report.ok(
            "Stage 2 recovery/root/%s is a 0755 fail-closed helper that "
            "mounts real prodNV ext4 at /mnt/vendor via mmcblk0p1, verifies "
            "existing productinfo/sprd_ss without creating it, waits for "
            "trusty-ipc-dev0 and starts only vendor.prodproxy"
            % STAGE2_HELPER_REL
        )

    rc_scope_errors: List[str] = []
    if overlay.is_dir():
        allowed_storage_paths = {STAGE2_PROXY_REL, STAGE2_RC_REL}
        for path in sorted(overlay.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(overlay).as_posix()
            lower = rel.lower()
            if "storageproxyd_android.rc" in lower:
                rc_scope_errors.append(
                    "forbidden stock storageproxyd_android.rc path: "
                    "recovery/root/%s" % rel
                )
            if (
                "storageproxy" in lower or "sprdstorage" in lower
            ) and rel not in allowed_storage_paths:
                rc_scope_errors.append(
                    "forbidden extra Stage 2 storage-proxy path: "
                    "recovery/root/%s" % rel
                )
        for libbase_path in sorted(overlay.rglob("libbase.so")):
            rel = libbase_path.relative_to(overlay).as_posix()
            if rel != STAGE2_LIBBASE_REL:
                rc_scope_errors.append(
                    "forbidden global/extra libbase.so path: recovery/root/%s "
                    "(only per-service %s is allowed)"
                    % (rel, STAGE2_LIBBASE_REL)
                )
        prodproxy_dir = overlay / STAGE2_LIBBASE_DIR_REL
        if prodproxy_dir.is_symlink() or (
            prodproxy_dir.exists() and not prodproxy_dir.is_dir()
        ):
            rc_scope_errors.append(
                "recovery/root/%s must be a real directory"
                % STAGE2_LIBBASE_DIR_REL
            )
        elif prodproxy_dir.is_dir():
            for extra in sorted(prodproxy_dir.rglob("*")):
                rel = extra.relative_to(overlay).as_posix()
                if extra.is_dir() and not extra.is_symlink():
                    rc_scope_errors.append(
                        "unexpected directory under per-service prodproxy "
                        "library directory: recovery/root/%s" % rel
                    )
                elif rel != STAGE2_LIBBASE_REL:
                    rc_scope_errors.append(
                        "unexpected file under per-service prodproxy library "
                        "directory: recovery/root/%s" % rel
                    )
        legacy_prodproxy = overlay / STAGE2_LEGACY_LIBBASE_DIR_REL
        if legacy_prodproxy.exists() or legacy_prodproxy.is_symlink():
            rc_scope_errors.append(
                "forbidden legacy vendor prodproxy path: recovery/root/%s "
                "(relocated to recovery/root/%s)"
                % (
                    STAGE2_LEGACY_LIBBASE_DIR_REL,
                    STAGE2_LIBBASE_DIR_REL,
                )
            )
        for rc_file in sorted(overlay.rglob("*.rc")):
            rel = rc_file.relative_to(root).as_posix()
            lines = _active_code_lines(rc_file)
            if lines is None:
                continue
            for number, code in lines:
                if any(
                    marker in code
                    for marker in (
                        "vendor.rpmbproxy",
                        "vendor.nsproxy",
                        "vendor.teensproxy",
                        "vendor.emmcproxy",
                        "vendor.plaintext",
                        "storageproxyd_android.rc",
                    )
                ):
                    rc_scope_errors.append(
                        "%s:%d: forbidden stock/unrelated storage proxy: %s"
                        % (rel, number, code)
                    )
                if "/vendor/lib64/prodproxy" in code:
                    rc_scope_errors.append(
                        "%s:%d: forbidden legacy vendor prodproxy path in rc "
                        "(dm-2 /vendor can hide it): %s"
                        % (rel, number, code)
                    )
                if (
                    "/system/lib64/prodproxy" in code
                    and rel != "recovery/root/" + STAGE2_RC_REL
                ):
                    rc_scope_errors.append(
                        "%s:%d: forbidden per-service prodproxy LD path outside "
                        "%s: %s"
                        % (rel, number, STAGE2_RC_REL, code)
                    )
                if "mkdir" in code and (
                    "productinfo" in code
                    or "sprd_ss" in code
                    or "/mnt/vendor" in code
                ):
                    rc_scope_errors.append(
                        "%s:%d: forbidden rootfs productinfo/mnt/vendor "
                        "mkdir fallback: %s" % (rel, number, code)
                    )
        ld_config_path = overlay / STAGE2_LD_CONFIG_REL
        if ld_config_path.is_symlink() or not ld_config_path.is_file():
            rc_scope_errors.append(
                "recovery/root/%s must remain a regular linker config file"
                % STAGE2_LD_CONFIG_REL
            )
        else:
            try:
                ld_config_data = ld_config_path.read_bytes()
            except OSError as exc:
                rc_scope_errors.append(
                    "cannot read recovery/root/%s: %s"
                    % (STAGE2_LD_CONFIG_REL, exc)
                )
            else:
                ld_digest = hashlib.sha256(ld_config_data).hexdigest()
                if ld_digest != STAGE2_LD_CONFIG_SHA256:
                    rc_scope_errors.append(
                        "recovery/root/%s SHA-256 %s, expected unchanged %s"
                        % (
                            STAGE2_LD_CONFIG_REL,
                            ld_digest,
                            STAGE2_LD_CONFIG_SHA256,
                        )
                    )
                if b"prodproxy" in ld_config_data:
                    rc_scope_errors.append(
                        "recovery/root/%s must not add a prodproxy linker "
                        "path/namespace" % STAGE2_LD_CONFIG_REL
                    )
    common = overlay / STAGE2_COMMON_RC_REL
    common_text: Optional[str] = None
    if not common.is_file():
        rc_scope_errors.append(
            "missing recovery/root/%s" % STAGE2_COMMON_RC_REL
        )
    else:
        common_text = read_text_safe(common)
        if common_text is None:
            rc_scope_errors.append(
                "recovery/root/%s is unreadable or binary"
                % STAGE2_COMMON_RC_REL
            )
        else:
            active_common = [
                (number, code)
                for number, code in _active_code_lines(common) or []
            ]
            if "restorecon_recursive /vendor/lib64" not in [
                code for _number, code in active_common
            ]:
                rc_scope_errors.append(
                    "recovery/root/%s must keep restorecon_recursive "
                    "/vendor/lib64 unchanged"
                    % STAGE2_COMMON_RC_REL
                )
            for number, code in active_common:
                if "/mnt/vendor/productinfo" in code or (
                    "mkdir" in code and "/mnt/vendor" in code
                ):
                    rc_scope_errors.append(
                        "recovery/root/%s:%d retains rootfs /mnt/vendor "
                        "productinfo fallback: %s"
                        % (STAGE2_COMMON_RC_REL, number, code)
                    )
            sections = _parse_rc_sections(common_text)
            if not sections:
                rc_scope_errors.append(
                    "recovery/root/%s has no action block"
                    % STAGE2_COMMON_RC_REL
                )
            else:
                last = sections[-1]
                last_header = " ".join(str(last["header"]).split())
                last_commands = _section_command_texts(last)
                if (
                    last_header != FBE_KEYRING_TRIGGER
                    or last_commands != [FBE_KEYRING_ACTION]
                ):
                    rc_scope_errors.append(
                        "deferred install_keyring block changed: final action "
                        "is %r with commands %r"
                        % (last_header, last_commands)
                    )
    if rc_scope_errors:
        report.fail(
            "Stage 2 storage-proxy scope/rootfs fallback validation failed: %s"
            % "; ".join(rc_scope_errors)
        )
    else:
        report.ok(
            "Stage 2 contains only the prodNV storage-proxy artifacts, "
            "removes the rootfs /mnt/vendor/productinfo mkdir fallback and "
            "keeps the deferred install_keyring block unchanged"
        )

    board_errors: List[str] = []
    board_rc = overlay / STAGE2_BOARD_RC_REL
    if not board_rc.is_file():
        board_errors.append(
            "missing recovery/root/%s" % STAGE2_BOARD_RC_REL
        )
    else:
        board_text = read_text_safe(board_rc)
        if board_text is None:
            board_errors.append(
                "recovery/root/%s is unreadable or binary"
                % STAGE2_BOARD_RC_REL
            )
        else:
            boot_commands: List[str] = []
            for section in _parse_rc_sections(board_text):
                header = " ".join(str(section["header"]).split())
                if section["kind"] == "on" and header == "on boot":
                    boot_commands.extend(_section_command_texts(section))
            expected_boot = [
                "class_start core",
                "class_start hal",
                "class_start early_hal",
                "start vendor.sprdstorage-setup",
            ]
            if boot_commands != expected_boot:
                board_errors.append(
                    "board rc on boot commands %r, expected exactly %r"
                    % (boot_commands, expected_boot)
                )
            for rc_file in sorted(overlay.rglob("*.rc")):
                rel = rc_file.relative_to(root).as_posix()
                text = read_text_safe(rc_file)
                if text is None:
                    continue
                for section in _parse_rc_sections(text):
                    if section["kind"] != "on":
                        continue
                    for command in _section_command_texts(section):
                        if command.startswith("start vendor.prodproxy") or (
                            any(
                                marker in command
                                for marker in (
                                    "vendor.rpmbproxy",
                                    "vendor.nsproxy",
                                    "vendor.teensproxy",
                                )
                            )
                        ):
                            board_errors.append(
                                "%s: rc action must not start vendor.prodproxy "
                                "or unrelated proxies directly: %s"
                                % (rel, command)
                            )
    if board_errors:
        report.fail(
            "Stage 2 board rc ordering validation failed: %s"
            % "; ".join(board_errors)
        )
    else:
        report.ok(
            "Stage 2 board on boot starts core/hal/early_hal classes before "
            "the vendor.sprdstorage-setup helper and never starts "
            "vendor.prodproxy directly from an rc action"
        )

    test_path = root / STAGE2_TEST_REL
    if not test_path.is_file():
        report.fail(
            "Stage 2 tests missing: %s" % STAGE2_TEST_REL
        )
    else:
        test_text = read_text_safe(test_path)
        if test_text is None:
            report.fail("%s is unreadable or binary" % STAGE2_TEST_REL)
        else:
            missing_test = [
                marker
                for marker in (
                    "test_stock_sprdstorageproxyd_artifact_exact",
                    "test_stock_vndk33_libbase_overlay_exact",
                    "test_per_service_libbase_isolation_and_unchanged_ld_config",
                    "test_storageproxyd_recovery_rc_exact_services_and_options",
                    "test_helper_fail_closed_mount_and_start_only_proxy",
                    "test_board_common_stage1_and_no_rootfs_fallback",
                    "test_hardware_pre_pin_gate_requires_rootfs_libbase_mapping",
                )
                if marker not in test_text
            ]
            if missing_test:
                report.fail(
                    "Stage 2 tests lack coverage marker(s): %s"
                    % ", ".join(missing_test)
                )
            else:
                report.ok(
                    "%s covers the exact stock binary, rc services/options, "
                    "fail-closed helper, board/common invariants and "
                    "no-rootfs-fallback behavior" % STAGE2_TEST_REL
                )

    audit = root / "recovery" / "OVERLAY_AUDIT.md"
    if not audit.is_file():
        report.fail("Stage 2 audit missing: recovery/OVERLAY_AUDIT.md")
    else:
        audit_text = read_text_safe(audit)
        if audit_text is None:
            report.fail("recovery/OVERLAY_AUDIT.md is unreadable or binary")
        else:
            match = re.search(
                r"(?m)^%s[ \t]*$" % re.escape(STAGE2_AUDIT_HEADING),
                audit_text,
            )
            if match is None:
                report.fail(
                    "Stage 2 audit section 21 missing or mistitled from "
                    "recovery/OVERLAY_AUDIT.md"
                )
            else:
                rest = audit_text[match.end():]
                next_heading = re.search(r"(?m)^##\s+", rest)
                section_text = (
                    rest[:next_heading.start()] if next_heading else rest
                )
                required_terms = (
                    "96,776",
                    STAGE2_PROXY_SHA256,
                    "0755",
                    "sprdstorageproxyd",
                    "storageproxyd_recovery.rc",
                    "vendor.prodproxy",
                    "-f prodnv",
                    "/dev/trusty-ipc-dev0",
                    "/mnt/vendor/productinfo/sprd_ss",
                    "rmx3834-prodnv-setup.sh",
                    "/dev/block/by-name/prodnv",
                    "/dev/block/mmcblk0p1",
                    "ext4",
                    "noatime,nosuid,nodev,nomblk_io_submit,noauto_da_alloc",
                    "/proc/mounts",
                    "mountpoint",
                    "never create",
                    STAGE2_LIBBASE_REL,
                    STAGE2_LIBBASE_SHA256,
                    "251,152",
                    "VNDK33",
                    "Tokenize",
                    STAGE2_PROXY_SETENV,
                    "ld.config.txt",
                    "zero strong unresolved",
                    "CANNOT LINK",
                    "STAGE2_LINKER_CHECK_COMMAND",
                    "client.tn",
                    "line 330",
                    "-13",
                    "unchanged PIDs",
                    "hwservicemanager",
                    "tsupplicant",
                    "gatekeeper",
                    "one PIN",
                    "STAGE2_PRE_PIN_COMMAND",
                    "STAGE2_MOUNT_CHECK_COMMAND",
                    "STAGE2_LIBBASE_MAPS_COMMAND",
                    STAGE2_LIBBASE_MAPS_COMMAND,
                    STAGE2_LEGACY_LIBBASE_DIR_REL,
                    "rootfs",
                    "rpmb",
                    "teens",
                )
                missing_terms = [
                    term for term in required_terms if term not in section_text
                ]
                if not section_text.strip() or missing_terms:
                    report.fail(
                        "Stage 2 audit section 21 is incomplete; missing: %s"
                        % (
                            ", ".join(missing_terms)
                            if missing_terms
                            else "content"
                        )
                    )
                else:
                    report.ok(
                        "Stage 2 audit section 21 documents stock binary "
                        "provenance, prodNV mount gate, helper/rc details, "
                        "hardware pre-PIN gate and deferred proxies"
                    )

    docs_errors: List[str] = []
    for rel in ("README.md", "AGENTS.md"):
        doc_path = root / rel
        if not doc_path.is_file():
            docs_errors.append("missing %s" % rel)
            continue
        doc_text = read_text_safe(doc_path)
        if doc_text is None:
            docs_errors.append("%s is unreadable or binary" % rel)
            continue
        missing_terms = [
            term
            for term in (
                "Stage 2",
                "96,776",
                STAGE2_PROXY_SHA256,
                "sprdstorageproxyd",
                "storageproxyd_recovery.rc",
                "rmx3834-prodnv-setup.sh",
                "/dev/block/by-name/prodnv",
                "/dev/block/mmcblk0p1",
                "/mnt/vendor/productinfo/sprd_ss",
                STAGE2_LIBBASE_REL,
                STAGE2_LIBBASE_SHA256,
                "251,152",
                "VNDK33",
                "Tokenize",
                STAGE2_PROXY_SETENV,
                "ld.config.txt",
                "zero strong unresolved",
                "CANNOT LINK",
                "STAGE2_LINKER_CHECK_COMMAND",
                "client.tn",
                "line 330",
                "-13",
                "never create",
                "one PIN",
                "STAGE2_PRE_PIN_COMMAND",
                "STAGE2_MOUNT_CHECK_COMMAND",
                "STAGE2_LIBBASE_MAPS_COMMAND",
                STAGE2_LIBBASE_MAPS_COMMAND,
                STAGE2_LEGACY_LIBBASE_DIR_REL,
                "rootfs",
                "rpmb",
                "teens",
            )
            if term not in doc_text
        ]
        if missing_terms:
            docs_errors.append(
                "%s missing Stage 2 marker(s): %s"
                % (rel, ", ".join(missing_terms))
            )
    if docs_errors:
        report.fail(
            "Stage 2 documentation incomplete: %s" % "; ".join(docs_errors)
        )
    else:
        report.ok(
            "README.md and AGENTS.md document Stage 2 artifacts/hashes, "
            "fail-closed prodNV mount gate, hardware pre-PIN gate and "
            "deferred proxies"
        )

    prepare_tool = root / "tools" / "prepare_recovery.py"
    prepare_errors: List[str] = []
    if not prepare_tool.is_file():
        prepare_errors.append("missing tools/prepare_recovery.py")
    else:
        prepare_text = read_text_safe(prepare_tool)
        if prepare_text is None:
            prepare_errors.append(
                "tools/prepare_recovery.py is unreadable or binary"
            )
        else:
            for marker in (
                'PRODPROXY_REL = "system/lib64/prodproxy"',
                'LEGACY_PRODPROXY_REL = "vendor/lib64/prodproxy"',
                "def _is_prodproxy_path(rel: str) -> bool:",
                "def _is_legacy_prodproxy_path(rel: str) -> bool:",
                "if _is_prodproxy_path(rel):",
                "if _is_legacy_prodproxy_path(rel):",
            ):
                if marker not in prepare_text:
                    prepare_errors.append("missing marker %s" % marker)
            if prepare_text.count("if _is_legacy_prodproxy_path(rel):") < 2:
                prepare_errors.append(
                    "legacy vendor prodproxy path must be protected from "
                    "stock merge and overlay"
                )
    if prepare_errors:
        report.fail(
            "Stage 2 prepare_recovery.py prodproxy rootfs contract failed: %s"
            % "; ".join(prepare_errors)
        )
    else:
        report.ok(
            "Stage 2 tools/prepare_recovery.py reserves rootfs "
            "system/lib64/prodproxy for the overlay and blocks legacy "
            "vendor/lib64/prodproxy from stock merge and overlay"
        )

    build_script = root / "ci" / "build_orangefox.sh"
    build_errors: List[str] = []
    if not build_script.is_file():
        build_errors.append("missing ci/build_orangefox.sh")
    else:
        build_text = read_text_safe(build_script)
        if build_text is None:
            build_errors.append("ci/build_orangefox.sh is unreadable or binary")
        else:
            build_active = "\n".join(
                strip_line_comment(raw, False)
                for raw in build_text.splitlines()
            )
            for marker in (
                "verify_stage2_prodnv_proxy",
                "STAGE2_STATUS",
                "STAGE2_RESULT",
                "stage2_prodnv_storage_proxy:",
                "stage2_prodnv_storage_proxy_verify:",
                STAGE2_PROXY_REL,
                STAGE2_LIBBASE_REL,
                STAGE2_RC_REL,
                STAGE2_HELPER_REL,
                STAGE2_PROXY_SHA256,
                STAGE2_LIBBASE_SHA256,
                STAGE2_PROXY_SETENV,
                STAGE2_PROXY_SERVICE_LINE,
                STAGE2_SETUP_SERVICE_LINE,
                "/mnt/vendor/productinfo/sprd_ss",
                "start vendor.sprdstorage-setup",
                "LEGACY_LIBBASE_REL",
                "legacy vendor/lib64/prodproxy must be absent",
                "stage2_libbase_maps_gate:",
                "rootfs /system/lib64/prodproxy/libbase.so",
                "stable vendor.prodproxy",
                "CANNOT LINK",
            ):
                if marker not in build_active:
                    build_errors.append("missing marker %s" % marker)
            if build_active.count("verify_stage2_prodnv_proxy") < 2:
                build_errors.append(
                    "verify_stage2_prodnv_proxy definition and call"
                )
    if build_errors:
        report.fail(
            "Stage 2 build wiring invalid: %s" % "; ".join(build_errors)
        )
    else:
        report.ok(
            "Stage 2 ci/build_orangefox.sh defines/calls "
            "verify_stage2_prodnv_proxy and records Stage 2 summary fields"
        )

    github_ci = root / ".github" / "workflows" / "build-orangefox.yml"
    github_errors: List[str] = []
    if not github_ci.is_file():
        github_errors.append(
            "missing .github/workflows/build-orangefox.yml"
        )
    else:
        github_text = read_text_safe(github_ci)
        if github_text is None:
            github_errors.append(
                ".github/workflows/build-orangefox.yml is unreadable or binary"
            )
        else:
            github_active = "\n".join(
                strip_line_comment(raw, False)
                for raw in github_text.splitlines()
            )
            for marker in (
                "Verify Stage 2 prodNV storage proxy payload",
                "STAGE2_PRODNV_PROXY_PAYLOAD_VERIFIED.txt",
                STAGE2_PROXY_REL,
                STAGE2_LIBBASE_REL,
                STAGE2_RC_REL,
                STAGE2_HELPER_REL,
                STAGE2_PROXY_SHA256,
                STAGE2_LIBBASE_SHA256,
                STAGE2_PROXY_SETENV,
                STAGE2_PROXY_SERVICE_LINE,
                STAGE2_SETUP_SERVICE_LINE,
                "LEGACY_LIBBASE_REL",
                "legacy vendor/lib64/prodproxy must be absent",
                STAGE2_LIBBASE_MAPS_COMMAND,
                "rootfs /system/lib64/prodproxy/libbase.so",
                "stable vendor.prodproxy",
                "client.tn",
                "line 330",
                "/mnt/vendor/productinfo/sprd_ss",
                "CANNOT LINK",
            ):
                if marker not in github_active:
                    github_errors.append(
                        "workflow payload verification missing %s" % marker
                    )
    if github_errors:
        report.fail(
            "Stage 2 GitHub Actions workflow invalid: %s"
            % "; ".join(github_errors)
        )
    else:
        report.ok(
            "Stage 2 .github/workflows/build-orangefox.yml verifies the "
            "prepared prodNV proxy payload, helper/rc gate and hardware "
            "pre-PIN markers"
        )


def check_torch_flashlight_patch(root: Path, report: Report) -> None:
    """Validate the RMX3834 SPRD raw torch patch tool, config and CI wiring."""
    patch_tool = root / "tools" / "patch_flashlight.py"
    if not patch_tool.is_file():
        report.fail("torch patch tool missing: tools/patch_flashlight.py")
    else:
        patch_text = read_text_safe(patch_tool)
        if patch_text is None:
            report.fail("tools/patch_flashlight.py is unreadable or binary")
        else:
            try:
                compile(patch_text, str(patch_tool), "exec")
            except SyntaxError as exc:
                report.fail(
                    "tools/patch_flashlight.py has a Python syntax error: %s"
                    % exc
                )
            else:
                required_tool_markers = (
                    "/sys/devices/virtual/misc/sprd_flash/test",
                    "sprd_flashlight_write",
                    r"0x0012\\n",
                    r"0x0013\\n",
                    "of_flash_on",
                    "TWFunc::Path_Exists",
                    "TWFunc::write_to_file",
                )
                missing_tool = [
                    marker
                    for marker in required_tool_markers
                    if marker not in patch_text
                ]
                if missing_tool:
                    report.fail(
                        "tools/patch_flashlight.py missing torch protocol "
                        "marker(s): %s" % ", ".join(missing_tool)
                    )
                else:
                    report.ok(
                        "tools/patch_flashlight.py is present, parses as "
                        "Python and carries the SPRD raw torch protocol"
                    )

    test_file = root / "tests" / "test_patch_flashlight.py"
    if not test_file.is_file():
        report.fail(
            "torch patch tests missing: tests/test_patch_flashlight.py"
        )
    else:
        test_text = read_text_safe(test_file)
        if test_text is None:
            report.fail("tests/test_patch_flashlight.py is unreadable or binary")
        else:
            missing_coverage: List[str] = []
            for marker in (
                "0x0012",
                "0x0013",
                "sprd_flashlight_write",
                "of_flash_on",
                "path_two",
                "--check",
                "--dry-run",
                "atomic",
                "origin/fox_12.1:gui/action.cpp",
            ):
                if marker not in test_text:
                    missing_coverage.append(marker)
            if missing_coverage:
                report.fail(
                    "tests/test_patch_flashlight.py lacks coverage marker(s): "
                    "%s" % ", ".join(missing_coverage)
                )
            else:
                report.ok(
                    "tests/test_patch_flashlight.py covers apply/idempotent/"
                    "--check/--dry-run/atomic/upstream anchors and on/off/"
                    "node-missing/generic-LED behavior"
                )

    assignments, _make_files = parse_make_files(root)
    fox_entries = [
        entry
        for entry in values_of(assignments, "OF_FLASHLIGHT_ENABLE")
        if entry.rel == "fox_RMX3834.mk"
    ]
    if [e.clean_value() for e in fox_entries] == ["1"]:
        report.ok(
            "fox_RMX3834.mk configures OF_FLASHLIGHT_ENABLE := 1"
        )
    else:
        report.fail(
            "fox_RMX3834.mk must configure OF_FLASHLIGHT_ENABLE := 1 "
            "(found %s)" % describe_values(values_of(assignments, "OF_FLASHLIGHT_ENABLE"))
        )
    path_entries = [
        entry
        for entry in values_of(assignments, "OF_FL_PATH1")
        if entry.rel == "fox_RMX3834.mk"
    ]
    expected_node = "/sys/devices/virtual/misc/sprd_flash/test"
    if [e.clean_value() for e in path_entries] == [expected_node]:
        report.ok(
            "fox_RMX3834.mk sets OF_FL_PATH1 := %s" % expected_node
        )
    else:
        report.fail(
            "fox_RMX3834.mk must set OF_FL_PATH1 := %s (found %s)"
            % (expected_node, describe_values(values_of(assignments, "OF_FL_PATH1")))
        )

    build_script = root / "ci" / "build_orangefox.sh"
    if not build_script.is_file():
        report.fail(
            "torch patch build wiring missing: ci/build_orangefox.sh"
        )
    else:
        build_text = read_text_safe(build_script)
        if build_text is None:
            report.fail("ci/build_orangefox.sh is unreadable or binary")
        else:
            build_active = "\n".join(
                strip_line_comment(raw, False)
                for raw in build_text.splitlines()
            )
            missing_wiring: List[str] = []
            for marker in (
                "tools/patch_flashlight.py",
                'python3 "$patch_tool" "$upstream"',
                'python3 "$patch_tool" --check "$upstream"',
                "FLASHLIGHT_PATCHED.txt",
                "static int sprd_flashlight_write(",
                'path_one == "%s"' % expected_node,
                r'value = "0x0012\n"',
                r'value = "0x0013\n"',
                'fl_used == "0" ? "1" : "0"',
                "of_flash_on",
                "torch_flashlight_patch",
            ):
                if marker not in build_active:
                    missing_wiring.append(marker)
            if build_active.count("patch_flashlight") < 2:
                missing_wiring.append("patch_flashlight definition and call")
            if (
                "patch_graphics_drm\n  patch_fox_theme\n"
                "  patch_flashlight\n  prepare_workspace_stubs"
                not in build_active
            ):
                missing_wiring.append(
                    "patch_flashlight called after sync and before build "
                    "(after patch_graphics_drm/patch_fox_theme)"
                )
            if missing_wiring:
                report.fail(
                    "ci/build_orangefox.sh lacks torch flashlight wiring: %s"
                    % ", ".join(missing_wiring)
                )
            else:
                report.ok(
                    "ci/build_orangefox.sh applies and --check verifies "
                    "tools/patch_flashlight.py after sync before build, "
                    "verifies markers and records FLASHLIGHT_PATCHED.txt/"
                    "torch_flashlight_patch"
                )

    github_ci = root / ".github" / "workflows" / "build-orangefox.yml"
    if not github_ci.is_file():
        report.fail(
            "torch patch GitHub workflow missing: "
            ".github/workflows/build-orangefox.yml"
        )
    else:
        github_text = read_text_safe(github_ci)
        if github_text is None:
            report.fail(
                ".github/workflows/build-orangefox.yml is unreadable or binary"
            )
        else:
            github_active = "\n".join(
                strip_line_comment(raw, False)
                for raw in github_text.splitlines()
            )
            missing_github: List[str] = []
            for marker in (
                "Apply audited RMX3834 flashlight gui/action.cpp patch",
                "tools/patch_flashlight.py",
                'python3 "$patch_tool" "$upstream"',
                'python3 "$patch_tool" --check "$upstream"',
                "FLASHLIGHT_PATCHED.txt",
                "static int sprd_flashlight_write(",
                'path_one == "%s"' % expected_node,
                r'value = "0x0012\n"',
                r'value = "0x0013\n"',
                'fl_used == "0" ? "1" : "0"',
                "of_flash_on",
                "workspace/bootable/recovery/gui/action.cpp",
            ):
                if marker not in github_active:
                    missing_github.append(marker)
            if missing_github:
                report.fail(
                    ".github/workflows/build-orangefox.yml lacks torch "
                    "flashlight patch wiring: %s" % ", ".join(missing_github)
                )
            else:
                report.ok(
                    ".github/workflows/build-orangefox.yml applies and "
                    "--check verifies the flashlight patch before the build, "
                    "verifies markers and writes FLASHLIGHT_PATCHED.txt"
                )




def check_fastboot_udc_retry(root: Path, report: Report) -> None:
    """Validate the run-17 fastboot configfs UDC bind retry helper and trigger."""
    helper_rel = "recovery/root/system/bin/rmx3834-usb-fastboot-bind.sh"
    helper = root / helper_rel
    if not helper.is_file():
        report.fail("fastboot UDC retry helper missing: %s" % helper_rel)
    else:
        try:
            st = helper.lstat()
        except OSError as exc:
            report.fail("cannot stat %s: %s" % (helper_rel, exc))
        else:
            if helper.is_symlink() or not stat.S_ISREG(st.st_mode):
                report.fail("%s must be a regular non-symlink file" % helper_rel)
            elif not (st.st_mode & 0o111):
                report.fail(
                    "%s is not executable (mode %04o)"
                    % (helper_rel, st.st_mode & 0o777)
                )
            else:
                helper_text = read_text_safe(helper)
                if helper_text is None:
                    report.fail("%s is unreadable or binary" % helper_rel)
                else:
                    missing_helper: List[str] = []
                    for marker in (
                        "MAX_ATTEMPTS=50",
                        "INTERVAL=0.2",
                        "sys.usb.controller",
                        "sys.usb.state",
                        "sys.usb.config",
                        "sys.usb.configfs",
                        "sys.usb.ffs.ready",
                        'log -t "$TAG"',
                        'while [ "$attempt" -le "$MAX_ATTEMPTS" ]',
                        "RMX3834_USB_UDC_PATH",
                    ):
                        if marker not in helper_text:
                            missing_helper.append(marker)
                    if "musb-hdrc" in helper_text.lower():
                        missing_helper.append("hardcoded musb-hdrc controller")
                    if "android_usb" in helper_text:
                        missing_helper.append("legacy android_usb path")
                    if missing_helper:
                        report.fail(
                            "%s missing/forbidden marker(s): %s"
                            % (helper_rel, ", ".join(missing_helper))
                        )
                    else:
                        report.ok(
                            "fastboot UDC retry helper %s is a regular "
                            "executable carrying the bounded UDC retry contract"
                            % helper_rel
                        )

    rc_rel = "recovery/root/init.recovery.usb.rc"
    rc_path = root / rc_rel
    if not rc_path.is_file():
        report.fail("fastboot UDC retry trigger rc missing: %s" % rc_rel)
    else:
        rc_text = read_text_safe(rc_path)
        if rc_text is None:
            report.fail("%s is unreadable or binary" % rc_rel)
        else:
            active_lines = [
                strip_line_comment(raw, False).strip()
                for raw in rc_text.splitlines()
            ]
            active_lines = [line for line in active_lines if line]
            service_header = (
                "service rmx3834-usb-fastboot-bind /system/bin/sh "
                "/system/bin/rmx3834-usb-fastboot-bind.sh"
            )
            trigger = (
                "on property:sys.usb.state=fastboot && "
                "property:sys.usb.config=fastboot && "
                "property:sys.usb.ffs.ready=1 && "
                "property:sys.usb.configfs=1"
            )
            rc_problems: List[str] = []
            if active_lines.count(service_header) != 1:
                rc_problems.append(
                    "expected exactly one '%s'" % service_header
                )
            if active_lines.count(trigger) != 1:
                rc_problems.append("expected exactly one '%s'" % trigger)
            for option in (
                "user root",
                "group root system",
                "disabled",
                "oneshot",
                "seclabel u:r:recovery:s0",
            ):
                if active_lines.count(option) < 1:
                    rc_problems.append("missing service option '%s'" % option)
            if active_lines.count("start rmx3834-usb-fastboot-bind") != 1:
                rc_problems.append(
                    "expected exactly one 'start rmx3834-usb-fastboot-bind'"
                )
            if rc_problems:
                report.fail(
                    "%s fastboot helper service/trigger invalid: %s"
                    % (rc_rel, "; ".join(rc_problems))
                )
            else:
                report.ok(
                    "%s defines the disabled oneshot "
                    "rmx3834-usb-fastboot-bind service and its fastboot "
                    "sys.usb.state/config/ffs.ready/configfs trigger"
                    % rc_rel
                )

    test_rel = "tests/test_fastboot_bind_helper.py"
    test_path = root / test_rel
    if not test_path.is_file():
        report.fail("fastboot helper tests missing: %s" % test_rel)
    else:
        test_text = read_text_safe(test_path)
        if test_text is None:
            report.fail("%s is unreadable or binary" % test_rel)
        else:
            missing_test = [
                marker
                for marker in (
                    "rmx3834-usb-fastboot-bind.sh",
                    "init.recovery.usb.rc",
                    "sys.usb.ffs.ready",
                    "test_helper_script_contract",
                    "test_usb_rc_service_trigger_and_no_duplicate_bind",
                    "MAX_ATTEMPTS",
                )
                if marker not in test_text
            ]
            if missing_test:
                report.fail(
                    "%s lacks fastboot helper coverage marker(s): %s"
                    % (test_rel, ", ".join(missing_test))
                )
            else:
                report.ok(
                    "%s covers the fastboot helper contract and init usb rc "
                    "service/trigger" % test_rel
                )


def check_fastboot_health_service(root: Path, report: Report) -> None:
    """Validate the run-17 fastboot-only health@2.0 HAL start service/trigger."""
    rc_rel = "recovery/root/init.recovery.usb.rc"
    rc_path = root / rc_rel
    if not rc_path.is_file():
        report.fail("fastboot health service rc missing: %s" % rc_rel)
    else:
        rc_text = read_text_safe(rc_path)
        if rc_text is None:
            report.fail("%s is unreadable or binary" % rc_rel)
        else:
            clean_lines = [
                strip_line_comment(raw, False) for raw in rc_text.splitlines()
            ]
            active_lines = [line.strip() for line in clean_lines if line.strip()]
            service_header = (
                "service rmx3834-health-hal-2-0 "
                "/system/bin/android.hardware.health@2.0-service"
            )
            trigger = "on property:sys.usb.config=fastboot"
            start_line = "start rmx3834-health-hal-2-0"
            expected_options = (
                "user root",
                "group root",
                "capabilities WAKE_ALARM",
                "file /dev/kmsg w",
                "seclabel u:r:recovery:s0",
                "disabled",
            )

            def collect_block(header: str) -> List[List[str]]:
                blocks: List[List[str]] = []
                index = 0
                while index < len(clean_lines):
                    if clean_lines[index].strip() != header:
                        index += 1
                        continue
                    options: List[str] = []
                    cursor = index + 1
                    while cursor < len(clean_lines):
                        raw_line = clean_lines[cursor]
                        if not raw_line.strip():
                            cursor += 1
                            continue
                        if raw_line[:1] in (" ", "\t"):
                            options.append(raw_line.strip())
                            cursor += 1
                            continue
                        break
                    blocks.append(options)
                    index = cursor if cursor > index else index + 1
                return blocks

            rc_problems: List[str] = []
            if active_lines.count(service_header) != 1:
                rc_problems.append("expected exactly one '%s'" % service_header)
            service_blocks = collect_block(service_header)
            if len(service_blocks) != 1:
                rc_problems.append(
                    "expected exactly one service block for "
                    "rmx3834-health-hal-2-0"
                )
            else:
                options = service_blocks[0]
                for option in expected_options:
                    if options.count(option) != 1:
                        rc_problems.append(
                            "missing/duplicate health service option '%s'" % option
                        )
                for option in options:
                    if option not in expected_options:
                        rc_problems.append(
                            "unexpected health service option '%s'" % option
                        )
            service_defs = [
                line for line in active_lines if line.startswith("service ")
            ]
            health_defs = [
                line
                for line in service_defs
                if line.split()[1:2] == ["rmx3834-health-hal-2-0"]
                or line.split()[2:3]
                == ["/system/bin/android.hardware.health@2.0-service"]
            ]
            if len(health_defs) != 1:
                rc_problems.append(
                    "expected exactly one unique health@2.0 service definition, "
                    "found %d" % len(health_defs)
                )
            if active_lines.count(trigger) != 1:
                rc_problems.append("expected exactly one '%s'" % trigger)
            trigger_blocks = collect_block(trigger)
            if len(trigger_blocks) != 1 or trigger_blocks[0] != [start_line]:
                rc_problems.append(
                    "expected '%s' block to contain only '%s'"
                    % (trigger, start_line)
                )
            if active_lines.count(start_line) != 1:
                rc_problems.append("expected exactly one '%s'" % start_line)
            if rc_problems:
                report.fail(
                    "%s fastboot health service/trigger invalid: %s"
                    % (rc_rel, "; ".join(rc_problems))
                )
            else:
                report.ok(
                    "%s defines the unique disabled rmx3834-health-hal-2-0 "
                    "service and fastboot-only sys.usb.config=fastboot start "
                    "trigger" % rc_rel
                )

    test_rel = "tests/test_fastboot_health_service.py"
    test_path = root / test_rel
    if not test_path.is_file():
        report.fail("fastboot health service tests missing: %s" % test_rel)
    else:
        test_text = read_text_safe(test_path)
        if test_text is None:
            report.fail("%s is unreadable or binary" % test_rel)
        else:
            missing_test = [
                marker
                for marker in (
                    "rmx3834-health-hal-2-0",
                    "android.hardware.health@2.0-service",
                    "capabilities WAKE_ALARM",
                    "file /dev/kmsg w",
                    "on property:sys.usb.config=fastboot",
                    "test_health_service_definition_fields_and_unique_name",
                    "test_health_service_fastboot_only_trigger_scoping",
                )
                if marker not in test_text
            ]
            if missing_test:
                report.fail(
                    "%s lacks fastboot health service coverage marker(s): %s"
                    % (test_rel, ", ".join(missing_test))
                )
            else:
                report.ok(
                    "%s covers the fastboot health service fields, unique "
                    "name and fastboot-only trigger scoping" % test_rel
                )


def check_fox_theme_patch(root: Path, report: Report) -> None:
    """Validate the run-17 720x1600 theme patch tool and CI workflow wiring."""
    patch_tool = root / "tools" / "patch_fox_theme.py"
    if not patch_tool.is_file():
        report.fail("theme patch tool missing: tools/patch_fox_theme.py")
    else:
        patch_text = read_text_safe(patch_tool)
        if patch_text is None:
            report.fail("tools/patch_fox_theme.py is unreadable or binary")
        else:
            try:
                compile(patch_text, str(patch_tool), "exec")
            except SyntaxError as exc:
                report.fail(
                    "tools/patch_fox_theme.py has a Python syntax error: %s"
                    % exc
                )
            else:
                required_tool_markers = (
                    "gui/theme/portrait_hdpi/resources/vars.xml",
                    "gui/theme/portrait_hdpi/pages/settings.xml",
                    "gui/theme/portrait_hdpi/pages/customization.xml",
                    "gui/theme/portrait_hdpi/pages/install.xml",
                    "gui/theme/portrait_hdpi/splash.xml",
                    "gui/pages.cpp",
                    "ws_cards_y5",
                    "card4_btn_y",
                    "height_res_attr",
                    "--check",
                    "--dry-run",
                    "os.replace",
                    "check_file_invariants",
                )
                missing_tool = [
                    marker
                    for marker in required_tool_markers
                    if marker not in patch_text
                ]
                if missing_tool:
                    report.fail(
                        "tools/patch_fox_theme.py missing theme patch "
                        "marker(s): %s" % ", ".join(missing_tool)
                    )
                else:
                    report.ok(
                        "tools/patch_fox_theme.py is present, parses as "
                        "Python and carries the 720x1600 theme patch contract"
                    )

    test_file = root / "tests" / "test_patch_fox_theme.py"
    if not test_file.is_file():
        report.fail(
            "theme patch tests missing: tests/test_patch_fox_theme.py"
        )
    else:
        test_text = read_text_safe(test_file)
        if test_text is None:
            report.fail(
                "tests/test_patch_fox_theme.py is unreadable or binary"
            )
        else:
            missing_coverage = [
                marker
                for marker in (
                    "origin/fox_12.1",
                    "--check",
                    "--dry-run",
                    "test_successful_patch_atomic_report_and_xml",
                    "height_res_attr",
                    "card4_btn_y",
                    "splash_resolution_height",
                )
                if marker not in test_text
            ]
            if missing_coverage:
                report.fail(
                    "tests/test_patch_fox_theme.py lacks coverage marker(s): "
                    "%s" % ", ".join(missing_coverage)
                )
            else:
                report.ok(
                    "tests/test_patch_fox_theme.py covers apply/idempotent/"
                    "--check/--dry-run/atomic refusal/upstream anchors and "
                    "720x1600 layout invariants"
                )

    expected_vars_marker = (
        '<variable name="ws_cards_y5" value="%cutout_w%+1380"/>'
    )
    expected_button_marker = (
        '<variable name="card4_btn_y" value="1432+%cutout_w%"/>'
    )
    build_script = root / "ci" / "build_orangefox.sh"
    if not build_script.is_file():
        report.fail("theme patch build wiring missing: ci/build_orangefox.sh")
    else:
        build_text = read_text_safe(build_script)
        if build_text is None:
            report.fail("ci/build_orangefox.sh is unreadable or binary")
        else:
            build_active = "\n".join(
                strip_line_comment(raw, False)
                for raw in build_text.splitlines()
            )
            missing_wiring: List[str] = []
            for marker in (
                "tools/patch_fox_theme.py",
                'python3 "$patch_tool" "$theme_root"',
                'python3 "$patch_tool" --check "$theme_root"',
                "FOX_THEME_PATCHED.txt",
                expected_vars_marker,
                expected_button_marker,
                "if (height_res_attr) {",
                "fox_theme_patch",
            ):
                if marker not in build_active:
                    missing_wiring.append(marker)
            if build_active.count("patch_fox_theme") < 2:
                missing_wiring.append("patch_fox_theme definition and call")
            if (
                "patch_graphics_drm\n  patch_fox_theme\n"
                "  patch_flashlight\n  prepare_workspace_stubs"
                not in build_active
            ):
                missing_wiring.append(
                    "patch_fox_theme called after graphics patch and before "
                    "flashlight patch/build"
                )
            if missing_wiring:
                report.fail(
                    "ci/build_orangefox.sh lacks fox theme wiring: %s"
                    % ", ".join(missing_wiring)
                )
            else:
                report.ok(
                    "ci/build_orangefox.sh applies and --check verifies "
                    "tools/patch_fox_theme.py before the build, verifies "
                    "markers and records FOX_THEME_PATCHED.txt/fox_theme_patch"
                )

    github_ci = root / ".github" / "workflows" / "build-orangefox.yml"
    if not github_ci.is_file():
        report.fail(
            "theme patch GitHub workflow missing: "
            ".github/workflows/build-orangefox.yml"
        )
    else:
        github_text = read_text_safe(github_ci)
        if github_text is None:
            report.fail(
                ".github/workflows/build-orangefox.yml is unreadable or binary"
            )
        else:
            github_active = "\n".join(
                strip_line_comment(raw, False)
                for raw in github_text.splitlines()
            )
            missing_github: List[str] = []
            for marker in (
                "Apply RMX3834 run-17 fox_12.1 720x1600 theme patch",
                "tools/patch_fox_theme.py",
                'python3 "$patch_tool" "$theme_root"',
                'python3 "$patch_tool" --check "$theme_root"',
                "FOX_THEME_PATCHED.txt",
                expected_vars_marker,
                expected_button_marker,
                "if (height_res_attr) {",
                "workspace/bootable/recovery",
            ):
                if marker not in github_active:
                    missing_github.append(marker)
            for marker in (
                "test -s bootable/recovery/minuitwrp/graphics_drm.cpp",
                "test -s bootable/recovery/gui/action.cpp",
                "test -s bootable/recovery/gui/pages.cpp",
                "test -s bootable/recovery/gui/theme/portrait_hdpi/resources/vars.xml",
                "test -s bootable/recovery/gui/theme/portrait_hdpi/pages/settings.xml",
                "test -s bootable/recovery/gui/theme/portrait_hdpi/pages/customization.xml",
                "test -s bootable/recovery/gui/theme/portrait_hdpi/pages/install.xml",
                "test -s bootable/recovery/gui/theme/portrait_hdpi/splash.xml",
            ):
                if marker not in github_active:
                    missing_github.append(marker)
            markers_order = [
                "Apply audited RMX3834 run-8 graphics_drm.cpp patch",
                "Apply RMX3834 run-17 fox_12.1 720x1600 theme patch",
                "Apply audited RMX3834 flashlight gui/action.cpp patch",
                "Prepare build tree stubs and locate tools",
            ]
            positions = [github_active.find(m) for m in markers_order]
            if any(p < 0 for p in positions) or positions != sorted(positions):
                missing_github.append(
                    "patch order graphics_drm -> fox_theme -> flashlight -> "
                    "prepare stubs"
                )
            if (
                "OrangeFox-RMX3834-fox_12.1-run-${{ env.RUN_NUMBER }}-"
                "${{ env.RUN_ATTEMPT }}-next-fbe"
                not in github_active
            ):
                missing_github.append("upload-artifact -next-fbe suffix")
            if missing_github:
                report.fail(
                    ".github/workflows/build-orangefox.yml lacks next-fbe "
                    "theme/patch wiring: %s" % ", ".join(missing_github)
                )
            else:
                report.ok(
                    ".github/workflows/build-orangefox.yml applies "
                    "graphics_drm, theme and flashlight patches in order "
                    "before build checks all required files and uploads the "
                    "-next-fbe artifact"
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
        help="device tree root (default: parent of ci/)",
    )
    args = parser.parse_args(argv)
    root = (
        Path(args.root).resolve()
        if args.root
        else Path(__file__).resolve().parents[1]
    )
    if not root.is_dir():
        print("validate_static: root directory not found: %s" % root)
        return 2

    report = Report()
    print("Validating RMX3834 device tree at %s" % root)

    check_required_files(root, report)
    check_gitlab_ci_config(root, report)
    check_prebuilts(root, report)
    assignments, _make_files = parse_make_files(root)
    check_build_config(root, assignments, report)
    check_battery_config(root, report)
    check_banned_tokens(root, report)
    check_fstab_and_flags(root, report)
    check_xml_json(root, report)
    check_init_rc(root, report)
    check_fbe_keyring_trigger(root, report)
    check_run8_diag_wiring(root, report)
    check_graphics_drm_patch(root, report)
    check_run11_vintf(root, report)
    check_run11_selinux_init(root, report)
    check_run11_ueventd(root, report)
    check_run11_drm_guard(root, report)
    check_run12_overlay(root, report)
    check_run14_prop_override(root, report)
    check_run15_boot_hal(root, report)
    check_run16_boot_hal_provider(root, report)
    check_stage1_tsupplicant_closure(root, report)
    check_stage2_prodnv_proxy(root, report)
    check_torch_flashlight_patch(root, report)
    check_fastboot_udc_retry(root, report)
    check_fastboot_health_service(root, report)
    check_fox_theme_patch(root, report)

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
