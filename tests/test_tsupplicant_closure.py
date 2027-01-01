#!/usr/bin/env python3
"""Stage 1 closure tests for stock tsupplicant and the Gatekeeper TA.

Stage 1 adds only the stock TAM loader ``tsupplicant``, the whole stock ASTO
``gatekeeper.elf`` container and a minimal recovery ``tsupplicant.rc`` using
the existing ``class core`` ordering before the gatekeeper ``class hal``
service.  These tests guard the exact bytes, modes, rc service/options and
the unchanged gatekeeper/board/keyring configuration.  Stage 2 is limited to
the exact prodNV storage-proxy artifacts; unrelated proxies remain forbidden.

Run:
    python3 -m unittest tests/test_tsupplicant_closure.py -v
"""

from __future__ import annotations

import hashlib
import re
import stat
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RECOVERY_ROOT = REPO_ROOT / "recovery" / "root"

TSUPPLICANT = RECOVERY_ROOT / "vendor" / "bin" / "tsupplicant"
TSUPPLICANT_SIZE = 11232
TSUPPLICANT_MODE = 0o755
TSUPPLICANT_SHA256 = (
    "2b9fd66cf8d3e45ac51690ac0d80042c3d79408c9b07e36fd721b063e1c7e343"
)

GATEKEEPER_TA = RECOVERY_ROOT / "vendor" / "firmware" / "gatekeeper.elf"
GATEKEEPER_TA_SIZE = 90448
GATEKEEPER_TA_MODE = 0o644
GATEKEEPER_TA_SHA256 = (
    "6132b71ff6764901e8e18996ca343202589714f5325164a561263b0e49dd6e0d"
)

TSUPPLICANT_RC = RECOVERY_ROOT / "vendor" / "etc" / "init" / "tsupplicant.rc"
TSUPPLICANT_RC_MODE = 0o644
TSUPPLICANT_SERVICE_LINE = (
    "service vendor.tsupplicant /vendor/bin/tsupplicant "
    "odm/firmware odm/firmware/fingerprint vendor/firmware"
)
TSUPPLICANT_OPTIONS = [
    "class core",
    "user system",
    "group system",
    "seclabel u:r:recovery:s0",
]

GATEKEEPER_RC = (
    RECOVERY_ROOT
    / "vendor"
    / "etc"
    / "init"
    / "android.hardware.gatekeeper@1.0-service.trusty.rc"
)
GATEKEEPER_RC_SHA256 = (
    "01029ab02448dfb0977ccbd178b4a303c6655d156ae031cfd3ee9fb80d11ccb8"
)
BOARD_RC = RECOVERY_ROOT / "init.recovery.ums9230_hulk.rc"
COMMON_RC = RECOVERY_ROOT / "init.recovery.common.rc"
DEFERRED_TRIGGER = (
    "on property:ro.crypto.state=encrypted && property:ro.crypto.type=file"
)
DEFERRED_ACTION = "install_keyring"

STAGE2_RC = (
    RECOVERY_ROOT / "vendor" / "etc" / "init" / "storageproxyd_recovery.rc"
)
STAGE2_BINARY = RECOVERY_ROOT / "vendor" / "bin" / "sprdstorageproxyd"
STAGE2_ALLOWED_PATHS = {
    "vendor/bin/sprdstorageproxyd",
    "system/lib64/prodproxy/libbase.so",
    "vendor/etc/init/storageproxyd_recovery.rc",
}
STAGE2_CODE_MARKERS = (
    "sprdstorageproxyd",
    "storageproxy",
    "vendor.rpmbproxy",
    "vendor.nsproxy",
    "vendor.prodproxy",
    "vendor.teensproxy",
    "vendor.sprdstorage-setup",
)
STAGE2_FORBIDDEN_MARKERS = (
    "vendor.rpmbproxy",
    "vendor.nsproxy",
    "vendor.teensproxy",
    "vendor.emmcproxy",
    "vendor.plaintext",
    "storageproxyd_android.rc",
    "ro.vendor.tee.gpapi.support",
    "vendor.sprd.storageproxyd.enabled",
)


def _strip_comment(line: str) -> str:
    if line.lstrip().startswith("#"):
        return ""
    return line.split("#", 1)[0]


def _parse_sections(text: str) -> list:
    """Return ``(kind, header, indented commands)`` tuples for active rc."""
    sections = []
    current = None
    for raw in text.splitlines():
        code_raw = _strip_comment(raw).rstrip()
        if not code_raw.strip():
            continue
        if not code_raw[:1].isspace():
            header = code_raw.strip()
            current = (header.split(None, 1)[0], header, [])
            sections.append(current)
        elif current is not None:
            current[2].append(" ".join(code_raw.strip().split()))
    return sections


def _rc_files() -> list:
    return sorted(p for p in RECOVERY_ROOT.rglob("*.rc") if p.is_file())


class TsupplicantClosureTests(unittest.TestCase):
    def test_stock_tsupplicant_artifact_exact(self) -> None:
        self.assertTrue(TSUPPLICANT.is_file(), TSUPPLICANT)
        self.assertFalse(TSUPPLICANT.is_symlink())
        st = TSUPPLICANT.lstat()
        self.assertTrue(stat.S_ISREG(st.st_mode))
        self.assertEqual(st.st_mode & 0o777, TSUPPLICANT_MODE)
        self.assertEqual(st.st_size, TSUPPLICANT_SIZE)
        data = TSUPPLICANT.read_bytes()
        self.assertEqual(len(data), TSUPPLICANT_SIZE)
        self.assertEqual(data[:4], b"\x7fELF")
        self.assertEqual(hashlib.sha256(data).hexdigest(), TSUPPLICANT_SHA256)

    def test_gatekeeper_ta_whole_asto_container(self) -> None:
        self.assertTrue(GATEKEEPER_TA.is_file(), GATEKEEPER_TA)
        self.assertFalse(GATEKEEPER_TA.is_symlink())
        st = GATEKEEPER_TA.lstat()
        self.assertTrue(stat.S_ISREG(st.st_mode))
        self.assertEqual(st.st_mode & 0o777, GATEKEEPER_TA_MODE)
        self.assertEqual(st.st_size, GATEKEEPER_TA_SIZE)
        data = GATEKEEPER_TA.read_bytes()
        self.assertEqual(len(data), GATEKEEPER_TA_SIZE)
        self.assertEqual(data[:4], b"ASTO")
        self.assertEqual(data[0x30:0x34], b"\x7fELF")
        self.assertEqual(hashlib.sha256(data).hexdigest(), GATEKEEPER_TA_SHA256)

    def test_tsupplicant_rc_exact_service_and_options(self) -> None:
        self.assertTrue(TSUPPLICANT_RC.is_file(), TSUPPLICANT_RC)
        self.assertFalse(TSUPPLICANT_RC.is_symlink())
        st = TSUPPLICANT_RC.lstat()
        self.assertTrue(stat.S_ISREG(st.st_mode))
        self.assertEqual(st.st_mode & 0o777, TSUPPLICANT_RC_MODE)
        raw = TSUPPLICANT_RC.read_bytes()
        self.assertNotIn(b"\x00", raw)
        self.assertTrue(raw.endswith(b"\n"))
        text = raw.decode("utf-8")

        comments = [
            line.strip()
            for line in text.splitlines()
            if line.lstrip().startswith("#")
        ]
        self.assertTrue(comments)
        comment_text = " ".join(comments).lower()
        self.assertIn("recovery", comment_text)
        self.assertIn("core", comment_text)

        active = [
            _strip_comment(line).strip()
            for line in text.splitlines()
            if _strip_comment(line).strip()
        ]
        for code in active:
            tokens = code.split()
            self.assertNotIn(tokens[0], ("on", "disabled", "oneshot"))
            for marker in (
                "factorytest",
                "ro.bootmode=cali",
                "vendor.sprd.tsupplicant.enabled",
                "vendor.tsupplicant-cali",
                "storageproxy",
                "sprdstorageproxyd",
            ):
                self.assertNotIn(marker, code)

        sections = _parse_sections(text)
        self.assertEqual(len(sections), 1)
        kind, header, options = sections[0]
        self.assertEqual(kind, "service")
        self.assertEqual(header, TSUPPLICANT_SERVICE_LINE)
        self.assertEqual(options, TSUPPLICANT_OPTIONS)

    def test_recovery_services_unique_and_stage2_prodnv_only(self) -> None:
        service_locations = {}
        for rc_path in _rc_files():
            text = rc_path.read_text(encoding="utf-8")
            for kind, header, _options in _parse_sections(text):
                if kind != "service":
                    continue
                parts = header.split()
                self.assertGreaterEqual(len(parts), 2, rc_path)
                service_locations.setdefault(parts[1], []).append(rc_path)
            for raw in text.splitlines():
                code = _strip_comment(raw).strip()
                if not code:
                    continue
                for marker in STAGE2_FORBIDDEN_MARKERS:
                    self.assertNotIn(marker, code, "%s: %s" % (rc_path, code))
                if rc_path == BOARD_RC:
                    if code == "start vendor.sprdstorage-setup":
                        continue
                if rc_path != STAGE2_RC:
                    for marker in STAGE2_CODE_MARKERS:
                        self.assertNotIn(
                            marker, code, "%s: %s" % (rc_path, code)
                        )
                else:
                    for marker in (
                        "vendor.rpmbproxy",
                        "vendor.nsproxy",
                        "vendor.teensproxy",
                        "vendor.emmcproxy",
                        "vendor.plaintext",
                    ):
                        self.assertNotIn(marker, code, "%s: %s" % (rc_path, code))

        duplicates = {
            name: paths
            for name, paths in service_locations.items()
            if len(paths) > 1
        }
        self.assertEqual(duplicates, {})
        self.assertEqual(
            service_locations.get("vendor.tsupplicant"), [TSUPPLICANT_RC]
        )
        self.assertEqual(service_locations.get("vendor.prodproxy"), [STAGE2_RC])
        self.assertEqual(
            service_locations.get("vendor.sprdstorage-setup"), [STAGE2_RC]
        )
        self.assertTrue(STAGE2_BINARY.is_file())
        self.assertTrue(STAGE2_RC.is_file())

        for path in sorted(RECOVERY_ROOT.rglob("*")):
            rel = path.relative_to(RECOVERY_ROOT).as_posix()
            lower = rel.lower()
            if "storageproxy" in lower or "sprdstorage" in lower:
                self.assertIn(rel, STAGE2_ALLOWED_PATHS)
            self.assertNotIn("storageproxyd_android.rc", lower)
        libbase_paths = sorted(
            path.relative_to(RECOVERY_ROOT).as_posix()
            for path in RECOVERY_ROOT.rglob("libbase.so")
        )
        self.assertEqual(libbase_paths, ["system/lib64/prodproxy/libbase.so"])
        self.assertFalse(
            (RECOVERY_ROOT / "system" / "lib64" / "libbase.so").exists()
        )
        self.assertFalse(
            (RECOVERY_ROOT / "vendor" / "lib64" / "prodproxy").exists()
            or (
                RECOVERY_ROOT / "vendor" / "lib64" / "prodproxy"
            ).is_symlink()
        )

    def test_gatekeeper_rc_class_hal_and_board_order(self) -> None:
        self.assertTrue(GATEKEEPER_RC.is_file(), GATEKEEPER_RC)
        gk_data = GATEKEEPER_RC.read_bytes()
        self.assertEqual(
            hashlib.sha256(gk_data).hexdigest(), GATEKEEPER_RC_SHA256
        )
        gk_sections = _parse_sections(gk_data.decode("utf-8"))
        self.assertEqual(len(gk_sections), 1)
        kind, header, options = gk_sections[0]
        self.assertEqual(kind, "service")
        self.assertTrue(header.startswith("service vendor.gatekeeper-1-0 "))
        self.assertIn("class hal", options)
        self.assertIn("seclabel u:r:recovery:s0", options)

        board_sections = _parse_sections(BOARD_RC.read_text(encoding="utf-8"))
        boot_commands = [
            command
            for kind, header, commands in board_sections
            if kind == "on" and header == "on boot"
            for command in commands
        ]
        self.assertEqual(boot_commands.count("class_start core"), 1)
        self.assertEqual(boot_commands.count("class_start hal"), 1)
        self.assertLess(
            boot_commands.index("class_start core"),
            boot_commands.index("class_start hal"),
        )

    def test_deferred_install_keyring_block_unchanged(self) -> None:
        sections = _parse_sections(COMMON_RC.read_text(encoding="utf-8"))
        self.assertTrue(sections)
        kind, header, commands = sections[-1]
        self.assertEqual(kind, "on")
        self.assertEqual(header, DEFERRED_TRIGGER)
        self.assertEqual(commands, [DEFERRED_ACTION])
        active = [
            _strip_comment(line).strip()
            for line in COMMON_RC.read_text(encoding="utf-8").splitlines()
            if _strip_comment(line).strip()
        ]
        self.assertEqual(
            [line for line in active if line == DEFERRED_ACTION],
            [DEFERRED_ACTION],
        )
        self.assertEqual(active.count(DEFERRED_TRIGGER), 1)
        self.assertIsNone(
            re.search(r"^\s*setprop\s+ro\.crypto\.(state|type)\b",
                      COMMON_RC.read_text(encoding="utf-8"),
                      re.MULTILINE)
        )


if __name__ == "__main__":
    unittest.main()
