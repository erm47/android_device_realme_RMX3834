#!/usr/bin/env python3
"""Tests for the RMX3834 fastboot-only health@2.0 HAL start service/trigger.

The fastbootd FastbootDevice constructor calls
android.hardware.health@2.0::IHealth/default getService(name, false) before
opening /dev/usb-ffs/fastboot/ep0 and setting sys.usb.ffs.ready=1.  Generated
IHealth::getService retries forever when the health HAL is unregistered, so
recovery/root/init.recovery.usb.rc must start the shipped health service only
in fastboot mode under a unique service name.

Run:
    python3 -m unittest tests/test_fastboot_health_service.py -v
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RECOVERY_ROOT = REPO_ROOT / "recovery" / "root"
USB_RC = RECOVERY_ROOT / "init.recovery.usb.rc"
COMMON_RC = RECOVERY_ROOT / "init.recovery.common.rc"

SERVICE_NAME = "rmx3834-health-hal-2-0"
SERVICE_BINARY = "/system/bin/android.hardware.health@2.0-service"
SERVICE_HEADER = "service %s %s" % (SERVICE_NAME, SERVICE_BINARY)
TRIGGER = "on property:sys.usb.config=fastboot"
START_LINE = "start %s" % SERVICE_NAME
EXPECTED_OPTIONS = [
    "user root",
    "group root",
    "capabilities WAKE_ALARM",
    "file /dev/kmsg w",
    "seclabel u:r:recovery:s0",
    "disabled",
]


def _strip_comment(line: str) -> str:
    stripped = line.lstrip()
    if stripped.startswith("#"):
        return ""
    return line.split("#", 1)[0]


def _clean_lines(path: Path) -> list:
    return [_strip_comment(raw) for raw in path.read_text(encoding="utf-8").splitlines()]


def _collect_blocks(path: Path, header: str) -> list:
    """Return indented option/action lists for every exact block header."""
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


def _recovery_rc_files() -> list:
    return sorted(RECOVERY_ROOT.rglob("*.rc"))


class FastbootHealthServiceTests(unittest.TestCase):
    def test_health_service_definition_fields_and_unique_name(self) -> None:
        text = USB_RC.read_text(encoding="utf-8")
        active = "\n".join(line.strip() for line in _clean_lines(USB_RC) if line.strip())
        self.assertEqual(active.count(SERVICE_HEADER), 1)
        blocks = _collect_blocks(USB_RC, SERVICE_HEADER)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0], EXPECTED_OPTIONS)
        self.assertIn("disabled", blocks[0])
        self.assertNotIn("oneshot", blocks[0])

        # The unique overlay name must not collide with the platform service
        # name or duplicate the health binary anywhere in recovery rc files.
        service_defs = []
        for rc_path in _recovery_rc_files():
            for line in _clean_lines(rc_path):
                stripped = line.strip()
                if stripped.startswith("service "):
                    service_defs.append((rc_path, stripped))
        health_defs = [
            (path, line)
            for path, line in service_defs
            if line.split()[1:2] == [SERVICE_NAME]
            or line.split()[2:3] == [SERVICE_BINARY]
        ]
        self.assertEqual(len(health_defs), 1, health_defs)
        self.assertEqual(health_defs[0][0], USB_RC)
        self.assertEqual(health_defs[0][1], SERVICE_HEADER)
        all_service_names = [line.split()[1] for _path, line in service_defs]
        self.assertEqual(all_service_names.count(SERVICE_NAME), 1)
        self.assertNotIn("health-hal-2-0", all_service_names)
        self.assertEqual(len(re.findall(r"(?m)^\s*service\s+", text)), len(
            [s for p, s in service_defs if p == USB_RC]
        ))

    def test_health_service_fastboot_only_trigger_scoping(self) -> None:
        active_lines = [
            line.strip() for line in _clean_lines(USB_RC) if line.strip()
        ]
        self.assertEqual(active_lines.count(TRIGGER), 1)
        blocks = _collect_blocks(USB_RC, TRIGGER)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0], [START_LINE])

        # Exactly one start across all recovery rc files, only in usb.rc and
        # only under on property:sys.usb.config=fastboot (not boot/init/adb).
        starts = []
        for rc_path in _recovery_rc_files():
            for line in _clean_lines(rc_path):
                if line.strip() == START_LINE:
                    starts.append(rc_path)
        self.assertEqual(starts, [USB_RC])
        self.assertEqual(
            "\n".join(active_lines).count(START_LINE), 1
        )
        for forbidden_trigger in (
            "on boot",
            "on init",
            "on property:sys.usb.config=adb",
            "on property:sys.usb.config=sideload",
        ):
            for block in _collect_blocks(USB_RC, forbidden_trigger):
                self.assertNotIn(START_LINE, block)
        self.assertFalse(
            any(
                START_LINE in line and TRIGGER not in line
                for line in active_lines
                if line != START_LINE
            )
        )

    def test_fbe_install_keyring_absent(self) -> None:
        self.assertTrue(COMMON_RC.is_file())
        for rc_path in _recovery_rc_files():
            text = rc_path.read_text(encoding="utf-8")
            self.assertNotIn("install_keyring", text, rc_path)
        self.assertNotIn("install_keyring", USB_RC.read_text(encoding="utf-8"))

    def test_existing_fastboot_udc_retry_helper_preserved(self) -> None:
        self.assertIn(
            "service rmx3834-usb-fastboot-bind /system/bin/sh "
            "/system/bin/rmx3834-usb-fastboot-bind.sh",
            USB_RC.read_text(encoding="utf-8"),
        )


if __name__ == "__main__":
    unittest.main()
