#!/usr/bin/env python3
"""Tests for the RMX3834 deferred FBE keyring init trigger.

The run-17/fbe-only ``on init install_keyring`` made the init wrapper pre-fill
``ro.crypto.state=encrypted`` and ``ro.crypto.type=file`` before
``post-fs-data``.  Init then tried to apply an fscrypt policy to ``/data/misc``
while ``/data`` was unmounted, failed to read ``/data/unencrypted/ref`` and
rebooted into recovery before ``service recovery`` started.

The fix keeps the builtin but defers it to a combined property trigger that
fires only after recovery itself has written both crypto properties.

Run:
    python3 -m unittest tests/test_fbe_keyring_trigger.py -v
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RECOVERY_ROOT = REPO_ROOT / "recovery" / "root"
COMMON_RC = RECOVERY_ROOT / "init.recovery.common.rc"

TRIGGER = (
    "on property:ro.crypto.state=encrypted && property:ro.crypto.type=file"
)
ACTION = "install_keyring"


def _strip_comment(line: str) -> str:
    stripped = line.lstrip()
    if stripped.startswith("#"):
        return ""
    return line.split("#", 1)[0]


def _clean_lines(path: Path) -> list:
    return [_strip_comment(raw) for raw in path.read_text(encoding="utf-8").splitlines()]


def _recovery_rc_files() -> list:
    return sorted(RECOVERY_ROOT.rglob("*.rc"))


def _collect_blocks(path: Path, header: str) -> list:
    """Return indented action lists for every exact block header."""
    clean = _clean_lines(path)
    blocks = []
    index = 0
    while index < len(clean):
        if clean[index].strip() != header:
            index += 1
            continue
        actions = []
        cursor = index + 1
        while cursor < len(clean):
            raw = clean[cursor]
            if not raw.strip():
                cursor += 1
                continue
            if raw[:1] in (" ", "\t"):
                actions.append(raw.strip())
                cursor += 1
                continue
            break
        blocks.append(actions)
        index = cursor if cursor > index else index + 1
    return blocks


def _collect_sections(path: Path) -> list:
    """Return (header, actions) tuples for every active rc section."""
    sections = []
    current = None
    for raw in _clean_lines(path):
        if not raw.strip():
            continue
        if raw[:1] not in (" ", "\t"):
            current = (raw.strip(), [])
            sections.append(current)
        elif current is not None:
            current[1].append(raw.strip())
    return sections


class FbeKeyringTriggerTests(unittest.TestCase):
    def test_single_install_keyring_only_in_common_rc(self) -> None:
        self.assertTrue(COMMON_RC.is_file())
        occurrences = []
        for rc_path in _recovery_rc_files():
            for line in _clean_lines(rc_path):
                if ACTION in line.split():
                    occurrences.append((rc_path, line.strip()))
        self.assertEqual(occurrences, [(COMMON_RC, ACTION)])

    def test_install_keyring_not_in_any_other_action_block(self) -> None:
        for rc_path in _recovery_rc_files():
            for header, actions in _collect_sections(rc_path):
                if ACTION not in actions:
                    continue
                self.assertEqual(rc_path, COMMON_RC)
                self.assertEqual(header, TRIGGER)
                self.assertEqual(actions, [ACTION])
        for rc_path in _recovery_rc_files():
            for block in _collect_blocks(rc_path, "on init"):
                self.assertNotIn(ACTION, block, rc_path)
            for block in _collect_blocks(rc_path, "on late-init"):
                self.assertNotIn(ACTION, block, rc_path)
            for block in _collect_blocks(rc_path, "on boot"):
                self.assertNotIn(ACTION, block, rc_path)

    def test_deferred_trigger_exact_and_sole_action(self) -> None:
        self.assertTrue(COMMON_RC.is_file())
        active_lines = [
            line.strip() for line in _clean_lines(COMMON_RC) if line.strip()
        ]
        self.assertEqual(active_lines.count(TRIGGER), 1)
        self.assertEqual(_collect_blocks(COMMON_RC, TRIGGER), [[ACTION]])

        # The action is the final block, after the product property trigger.
        sections = _collect_sections(COMMON_RC)
        headers = [header for header, _actions in sections]
        self.assertEqual(headers.count(TRIGGER), 1)
        self.assertEqual(headers[-1], TRIGGER)
        self.assertLess(
            headers.index("on property:ro.product.name=*"),
            headers.index(TRIGGER),
        )

        # No earlier or single-property crypto trigger anywhere in the rc tree.
        for rc_path in _recovery_rc_files():
            for line in _clean_lines(rc_path):
                stripped = line.strip()
                if not stripped or stripped.startswith("service "):
                    continue
                if "ro.crypto.state" in stripped or "ro.crypto.type" in stripped:
                    self.assertEqual(stripped, TRIGGER, rc_path)

    def test_no_early_crypto_setprop_in_rc_files(self) -> None:
        pattern = re.compile(r"^\s*setprop\s+ro\.crypto\.(state|type)\b")
        for rc_path in _recovery_rc_files():
            for line in _clean_lines(rc_path):
                self.assertIsNone(pattern.search(line), rc_path)

    def test_common_rc_trailing_newline_and_active_sanity(self) -> None:
        data = COMMON_RC.read_bytes()
        self.assertTrue(data.endswith(b"\n"))
        self.assertNotIn(b"\x00", data)
        text = data.decode("utf-8")
        self.assertEqual(text.count(TRIGGER), 1)
        self.assertEqual(
            [line.strip() for line in text.splitlines() if line.strip() == ACTION],
            [ACTION],
        )


if __name__ == "__main__":
    unittest.main()
