#!/usr/bin/env python3
"""Patch OrangeFox fox_12.1 gui/action.cpp for RMX3834 torch control.

RMX3834 exposes no LED-class torch node.  Instead the SPRD flash test node
/sys/devices/virtual/misc/sprd_flash/test accepts raw command strings with a
trailing newline: "0x0012\\n" turns the torch on and "0x0013\\n" turns it off.
Upstream OrangeFox flashlightImpl() expects <path>/brightness and
<path>/max_brightness, so a configured marker path otherwise prints
"Flashlight file not found!" and does nothing.

This patch:
  * adds sprd_flashlight_write(), which checks the node exists, writes the
    raw on/off command with an explicit newline, and logs a warning instead of
    crashing if the node is missing or the write fails;
  * handles the exact configured marker path
    /sys/devices/virtual/misc/sprd_flash/test before the upstream
    brightness/max_brightness logic, toggling using the of_flash_on state and
    only updating that state after a successful write;
  * leaves the upstream brightness/max_brightness path and the OF_FL_PATH2
    generic LED path unchanged.

Usage:
    python3 tools/patch_flashlight.py <path/to/gui/action.cpp>
    python3 tools/patch_flashlight.py --check <path/to/gui/action.cpp>
    python3 tools/patch_flashlight.py --dry-run <path/to/gui/action.cpp>

The patch is deterministic, exact-match anchored to the upstream fox_12.1
file, atomic (same-directory temp file + os.replace), and idempotent.
"""

from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import stat
import sys
import tempfile
from typing import List, Sequence, Tuple


class PatchError(Exception):
    """Raised when the source file is missing anchors or fails verification."""


SPRD_FLASH_NODE = "/sys/devices/virtual/misc/sprd_flash/test"
SPRD_FLASH_ON = "0x0012\\n"
SPRD_FLASH_OFF = "0x0013\\n"

# ---------------------------------------------------------------------------
# Exact upstream anchors (OrangeFox fox_12.1 gui/action.cpp)

OLD_FLASHLIGHT_SIGNATURE = (
    "int GUIAction::flashlightImpl(std::string arg __unused)\n"
)

OLD_PATH_ONE_START = (
    "\t\tif (!path_one.empty()) {\n"
    "\t\t\tbright_one = path_one + \"/brightness\";\n"
)

HELPER_DEFINITION = """\
static int sprd_flashlight_write(const std::string& node, const std::string& state)
{
\tif (!TWFunc::Path_Exists(node)) {
\t\tgui_print_color("warning", "Flashlight file not found!\\n");
\t\treturn -1;
\t}
\tconst char* value = NULL;
\tif (state == "0") {
\t\tvalue = "0x0012\\n";
\t} else {
\t\tvalue = "0x0013\\n";
\t}
\tif (!TWFunc::write_to_file(node, value)) {
\t\tgui_print_color("warning", "Unable to toggle SPRD flashlight\\n");
\t\treturn -1;
\t}
\treturn 0;
}

"""

NEW_FLASHLIGHT_SIGNATURE = HELPER_DEFINITION + OLD_FLASHLIGHT_SIGNATURE

NEW_PATH_ONE_START = (
    "\t\tif (!path_one.empty()) {\n"
    "\t\t\tif (path_one == \"/sys/devices/virtual/misc/sprd_flash/test\") {\n"
    "\t\t\t\tif (sprd_flashlight_write(path_one, fl_used) == 0) {\n"
    "\t\t\t\t\tDataManager::SetValue(\"of_flash_on\", "
    "fl_used == \"0\" ? \"1\" : \"0\");\n"
    "\t\t\t\t}\n"
    "\t\t\t\treturn 0;\n"
    "\t\t\t}\n"
    "\t\t\tbright_one = path_one + \"/brightness\";\n"
)

PATCH_TRANSFORMS: Sequence[Tuple[str, str, str]] = (
    (
        "flashlightImpl signature (helper insertion point)",
        OLD_FLASHLIGHT_SIGNATURE,
        NEW_FLASHLIGHT_SIGNATURE,
    ),
    (
        "path_one brightness block start",
        OLD_PATH_ONE_START,
        NEW_PATH_ONE_START,
    ),
)

# Invariants checked after patching and by --check.
REQUIRED_PRESENT: Sequence[Tuple[str, str]] = (
    ("sprd_flashlight_write", "static int sprd_flashlight_write("),
    ("sprd_marker_path", 'path_one == "%s"' % SPRD_FLASH_NODE),
    ("sprd_light_on", 'value = "%s"' % SPRD_FLASH_ON),
    ("sprd_light_off", 'value = "%s"' % SPRD_FLASH_OFF),
    ("sprd_path_exists", "if (!TWFunc::Path_Exists(node))"),
    ("sprd_write_checked", "if (!TWFunc::write_to_file(node, value))"),
    ("sprd_state_toggle", 'fl_used == "0" ? "1" : "0"'),
    ("sprd_state_guard", 'if (state == "0")'),
    ("path_one_brightness_retained", 'bright_one = path_one + "/brightness";'),
    ("path_two_brightness_retained", 'bright_two = path_two + "/brightness";'),
    (
        "path_two_write_on_retained",
        "TWFunc::write_to_file(bright_two, max_brt_two);",
    ),
    ("path_two_write_off_retained", 'TWFunc::write_to_file(bright_two, "0");'),
)

REQUIRED_ABSENT: Sequence[Tuple[str, str]] = (
    ("old_path_one_start", OLD_PATH_ONE_START),
)

# Markers used to detect a partially patched/drifted file before attempting
# exact-anchor replacements.  None of these appear in pristine upstream.
PARTIAL_PATCH_MARKERS: Sequence[Tuple[str, str]] = (
    ("sprd_flashlight_write", "sprd_flashlight_write"),
    ("0x0012", "0x0012"),
    ("0x0013", "0x0013"),
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def line_count(text: str) -> int:
    """Count physical lines, including a final unterminated line."""
    if not text:
        return 0
    return text.count("\n") + (0 if text.endswith("\n") else 1)


def check_invariants(text: str) -> Tuple[bool, List[str]]:
    """Return (ok, failures) for the patched invariants."""
    failures: List[str] = []
    for name, needle in REQUIRED_PRESENT:
        if needle not in text:
            failures.append("missing required marker %s" % name)
    helper_defs = text.count("static int sprd_flashlight_write(")
    if helper_defs != 1:
        failures.append(
            "expected exactly 1 sprd_flashlight_write definition, found %d"
            % helper_defs
        )
    marker_guards = text.count('path_one == "%s"' % SPRD_FLASH_NODE)
    if marker_guards != 1:
        failures.append(
            "expected exactly 1 SPRD marker path guard, found %d"
            % marker_guards
        )
    for name, needle in REQUIRED_ABSENT:
        if needle in text:
            failures.append("unexpected old code still present: %s" % name)
    return (not failures, failures)


def marker_lines(text: str) -> List[str]:
    lines: List[str] = []
    for name, needle in REQUIRED_PRESENT:
        state = "present" if needle in text else "missing"
        lines.append("marker %s=%s" % (name, state))
    for name, needle in REQUIRED_ABSENT:
        state = "absent" if needle not in text else "present"
        lines.append("marker %s=%s" % (name, state))
    return lines


def preflight_anchors(text: str) -> None:
    problems: List[str] = []
    for label, old, _new in PATCH_TRANSFORMS:
        count = text.count(old)
        if count == 0:
            problems.append("missing expected source anchor: %s" % label)
        elif count > 1:
            problems.append(
                "ambiguous source anchor (%d matches): %s" % (count, label)
            )
    if problems:
        raise PatchError("; ".join(problems))


def patch_text(text: str) -> str:
    """Apply all exact-anchor transformations to text (in memory)."""
    ok, failures = check_invariants(text)
    if ok:
        return text

    partial = [name for name, needle in PARTIAL_PATCH_MARKERS if needle in text]
    if partial:
        raise PatchError(
            "file has partial/unknown patch state (markers present: %s); "
            "refusing to double-patch" % ", ".join(partial)
        )

    preflight_anchors(text)
    patched = text
    for _label, old, new in PATCH_TRANSFORMS:
        patched = patched.replace(old, new, 1)

    ok, failures = check_invariants(patched)
    if not ok:
        raise PatchError(
            "post-patch verification failed: %s" % "; ".join(failures)
        )
    return patched


def read_source(path: Path) -> Tuple[bytes, str]:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raise PatchError("file not found: %s" % path) from None
    except OSError as exc:
        raise PatchError("cannot read %s: %s" % (path, exc)) from None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PatchError(
            "file is not valid UTF-8 (%s): %s" % (path, exc)
        ) from None
    return raw, text


def atomic_write(path: Path, data: bytes) -> None:
    """Write data atomically via a same-directory temp file and os.replace."""
    try:
        mode = stat.S_IMODE(path.stat().st_mode)
    except OSError as exc:
        raise PatchError("cannot stat %s: %s" % (path, exc)) from None

    tmp_name = None
    try:
        fd, tmp_name = tempfile.mkstemp(
            prefix=".%s." % path.name,
            suffix=".tmp",
            dir=str(path.parent),
        )
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
        tmp_name = None
    except OSError as exc:
        raise PatchError("failed to write %s: %s" % (path, exc)) from None
    finally:
        if tmp_name is not None:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def print_report(
    path: Path,
    before_raw: bytes,
    after_raw: bytes,
    before_text: str,
    after_text: str,
    text: str,
) -> None:
    before_sha = sha256_bytes(before_raw)
    after_sha = sha256_bytes(after_raw)
    before_lines = line_count(before_text)
    after_lines = line_count(after_text)
    delta = after_lines - before_lines
    print("path=%s" % path)
    print("sha256_before=%s" % before_sha)
    print("sha256_after=%s" % after_sha)
    print("line_count_before=%d" % before_lines)
    print("line_count_after=%d" % after_lines)
    print("line_count_delta=%+d" % delta)
    for line in marker_lines(text):
        print(line)


def run(args: argparse.Namespace) -> int:
    path = Path(args.path)
    raw, text = read_source(path)

    if args.check:
        ok, failures = check_invariants(text)
        print_report(path, raw, raw, text, text, text)
        if not ok:
            print(
                "CHECK FAIL: %s is not patched or drifted: %s"
                % (path, "; ".join(failures)),
                file=sys.stderr,
            )
            return 1
        print("CHECK PASS: %s matches all patched invariants" % path)
        return 0

    ok, _failures = check_invariants(text)
    if ok:
        print_report(path, raw, raw, text, text, text)
        print(
            "ALREADY PATCHED: %s verified (no write needed)" % path
        )
        return 0

    try:
        patched = patch_text(text)
    except PatchError as exc:
        raise PatchError("%s: %s" % (path, exc)) from None

    patched_raw = patched.encode("utf-8")
    print_report(path, raw, patched_raw, text, patched, patched)
    if args.dry_run:
        print("DRY RUN: %s would be patched (no write)" % path)
        return 0

    atomic_write(path, patched_raw)
    print("PATCHED: %s" % path)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Patch OrangeFox fox_12.1 gui/action.cpp for RMX3834 raw "
            "SPRD flash test node torch control."
        )
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify patched invariants without writing",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="compute and verify patch without writing",
    )
    parser.add_argument("path", help="path to gui/action.cpp")
    return parser


def main(argv: Sequence[str] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return run(args)
    except PatchError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
