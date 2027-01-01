#!/usr/bin/env python3
"""Stage 2 prodNV storage-proxy tests.

Stage 2 adds exactly four files under ``recovery/root/``: the byte-identical
stock ``sprdstorageproxyd`` binary, a recovery-only ``storageproxyd_recovery.rc``
defining disabled helper/proxy services, the fail-closed root helper
``rmx3834-prodnv-setup.sh`` that mounts real prodNV at ``/mnt/vendor``, verifies
``productinfo/sprd_ss`` on that mount and starts only ``vendor.prodproxy``, and
the byte-identical stock VNDK33 ``libbase.so`` in the isolated rootfs
``system/lib64/prodproxy/`` directory (not under ``/vendor``, which dm-2
mounts can hide) used only by ``vendor.prodproxy`` through its service-local
``LD_LIBRARY_PATH``.  These tests also guard removal of the legacy
``vendor/lib64/prodproxy`` path and rootfs ``mkdir`` fallback, the unchanged
``ld.config.txt``/global libraries, the hardware pre-PIN rootfs mapping gate
and the board/common/Stage 1 invariants.

Run:
    python3 -m unittest tests/test_prodnv_stage2.py -v
"""

from __future__ import annotations

import hashlib
import re
import stat
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RECOVERY_ROOT = REPO_ROOT / "recovery" / "root"

SPRD_PROXY = RECOVERY_ROOT / "vendor" / "bin" / "sprdstorageproxyd"
SPRD_PROXY_SIZE = 96776
SPRD_PROXY_MODE = 0o755
SPRD_PROXY_SHA256 = (
    "1dc7403462f9ba422b21440cbe4ad825774a76e67b3727ec1d80a7cc3388b473"
)

LIBBASE = RECOVERY_ROOT / "system" / "lib64" / "prodproxy" / "libbase.so"
LIBBASE_DIR = LIBBASE.parent
LEGACY_LIBBASE = (
    RECOVERY_ROOT / "vendor" / "lib64" / "prodproxy" / "libbase.so"
)
LEGACY_LIBBASE_DIR = LEGACY_LIBBASE.parent
LIBBASE_SIZE = 251152
LIBBASE_MODE = 0o644
LIBBASE_SHA256 = (
    "0504e8d6b8c362e2b3d5ee4f14e8ce719176109e01a3ac2a277af6fabbc82ed9"
)
LIBBASE_TOKENIZE = (
    b"_ZN7android4base8TokenizeERKNSt3__112basic_string"
    b"IcNS1_11char_traitsIcEENS1_9allocatorIcEEEES9_"
)
PROXY_SETENV = (
    "setenv LD_LIBRARY_PATH "
    "/system/lib64/prodproxy:/vendor/lib64:/vendor/lib64/hw:/system/lib64"
)
LD_CONFIG = RECOVERY_ROOT / "system" / "etc" / "ld.config.txt"
LD_CONFIG_SHA256 = (
    "7bfbfea5b72869f089206a467515f38e5fbdc63d118749479d0d42be5ecaba18"
)
STAGE2_LIBBASE_MAPS_COMMAND = (
    "adb -s YOUR_DEVICE_SERIAL shell "
    '"grep -H -e /system/lib64/prodproxy/libbase.so '
    "-e /vendor/lib64/prodproxy/libbase.so /proc/[0-9]*/maps 2>/dev/null; "
    'ps -A | grep -i sprdstorageproxyd"'
)

STAGE2_RC = (
    RECOVERY_ROOT / "vendor" / "etc" / "init" / "storageproxyd_recovery.rc"
)
STAGE2_RC_MODE = 0o644
HELPER = RECOVERY_ROOT / "system" / "bin" / "rmx3834-prodnv-setup.sh"
HELPER_MODE = 0o755

BOARD_RC = RECOVERY_ROOT / "init.recovery.ums9230_hulk.rc"
COMMON_RC = RECOVERY_ROOT / "init.recovery.common.rc"
TSUPPLICANT_RC = (
    RECOVERY_ROOT / "vendor" / "etc" / "init" / "tsupplicant.rc"
)
GATEKEEPER_RC = (
    RECOVERY_ROOT
    / "vendor"
    / "etc"
    / "init"
    / "android.hardware.gatekeeper@1.0-service.trusty.rc"
)
DEFERRED_TRIGGER = (
    "on property:ro.crypto.state=encrypted && property:ro.crypto.type=file"
)
DEFERRED_ACTION = "install_keyring"

STAGE2_SERVICE = (
    "service vendor.prodproxy /vendor/bin/sprdstorageproxyd "
    "-f prodnv -d /dev/trusty-ipc-dev0 "
    "-p /mnt/vendor/productinfo/sprd_ss"
)
STAGE2_PROXY_OPTIONS = [
    "disabled",
    "oneshot",
    "group system",
    "seclabel u:r:recovery:s0",
    PROXY_SETENV,
]
SETUP_SERVICE = (
    "service vendor.sprdstorage-setup /system/bin/rmx3834-prodnv-setup.sh"
)
SETUP_OPTIONS = [
    "user root",
    "group root system",
    "disabled",
    "oneshot",
    "seclabel u:r:recovery:s0",
]
FORBIDDEN_STOCK_MARKERS = (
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


def _strip_comment(line: str) -> str:
    if line.lstrip().startswith("#"):
        return ""
    return line.split("#", 1)[0]


def _parse_sections(text: str) -> list:
    """Return ``[kind, header, options]`` tuples for active rc text."""
    sections = []
    current = None
    for raw in text.splitlines():
        code_raw = _strip_comment(raw).rstrip()
        if not code_raw.strip():
            continue
        if not code_raw[:1].isspace():
            header = code_raw.strip()
            current = [header.split(None, 1)[0], header, []]
            sections.append(current)
        elif current is not None:
            current[2].append(" ".join(code_raw.strip().split()))
    return sections


def _active_lines(text: str) -> list:
    result = []
    for number, raw in enumerate(text.splitlines(), 1):
        code = _strip_comment(raw).strip()
        if code:
            result.append((number, code))
    return result


def _rc_files() -> list:
    return sorted(p for p in RECOVERY_ROOT.rglob("*.rc") if p.is_file())


class Stage2ProdnvProxyTests(unittest.TestCase):
    def test_stock_sprdstorageproxyd_artifact_exact(self) -> None:
        self.assertTrue(SPRD_PROXY.is_file(), SPRD_PROXY)
        self.assertFalse(SPRD_PROXY.is_symlink())
        st = SPRD_PROXY.lstat()
        self.assertTrue(stat.S_ISREG(st.st_mode))
        self.assertEqual(st.st_mode & 0o777, SPRD_PROXY_MODE)
        self.assertEqual(st.st_size, SPRD_PROXY_SIZE)
        data = SPRD_PROXY.read_bytes()
        self.assertEqual(len(data), SPRD_PROXY_SIZE)
        self.assertEqual(data[:4], b"\x7fELF")
        self.assertEqual(
            hashlib.sha256(data).hexdigest(), SPRD_PROXY_SHA256
        )

    def test_stock_vndk33_libbase_overlay_exact(self) -> None:
        self.assertTrue(LIBBASE.is_file(), LIBBASE)
        self.assertFalse(LIBBASE.is_symlink())
        st = LIBBASE.lstat()
        self.assertTrue(stat.S_ISREG(st.st_mode))
        self.assertEqual(st.st_mode & 0o777, LIBBASE_MODE)
        self.assertEqual(st.st_size, LIBBASE_SIZE)
        data = LIBBASE.read_bytes()
        self.assertEqual(len(data), LIBBASE_SIZE)
        self.assertEqual(data[:4], b"\x7fELF")
        self.assertEqual(hashlib.sha256(data).hexdigest(), LIBBASE_SHA256)
        self.assertIn(LIBBASE_TOKENIZE, data)

    def test_per_service_libbase_isolation_and_unchanged_ld_config(
        self,
    ) -> None:
        self.assertTrue(LIBBASE_DIR.is_dir(), LIBBASE_DIR)
        self.assertFalse(LIBBASE_DIR.is_symlink())
        entries = sorted(
            path.relative_to(LIBBASE_DIR).as_posix()
            for path in LIBBASE_DIR.rglob("*")
        )
        self.assertEqual(entries, ["libbase.so"])
        entry_st = LIBBASE.lstat()
        self.assertTrue(stat.S_ISREG(entry_st.st_mode))
        self.assertFalse(LIBBASE.is_symlink())

        libbases = sorted(
            path.relative_to(RECOVERY_ROOT).as_posix()
            for path in RECOVERY_ROOT.rglob("libbase.so")
        )
        self.assertEqual(libbases, ["system/lib64/prodproxy/libbase.so"])
        self.assertFalse(LEGACY_LIBBASE.exists())
        self.assertFalse(
            LEGACY_LIBBASE.is_symlink(),
            "legacy vendor prodproxy libbase symlink must be absent",
        )
        self.assertFalse(
            LEGACY_LIBBASE_DIR.exists(),
            "legacy vendor prodproxy directory must be removed",
        )
        self.assertFalse(
            (RECOVERY_ROOT / "system" / "lib64" / "libbase.so").exists()
        )

        ld_text = LD_CONFIG.read_text(encoding="utf-8")
        self.assertEqual(
            hashlib.sha256(ld_text.encode("utf-8")).hexdigest(),
            LD_CONFIG_SHA256,
        )
        self.assertNotIn("prodproxy", ld_text)
        self.assertIn("dir.vendor = /vendor/bin", ld_text)
        self.assertIn("namespace.default.isolated = false", ld_text)

        for rc_path in _rc_files():
            for _number, code in _active_lines(
                rc_path.read_text(encoding="utf-8")
            ):
                if rc_path != STAGE2_RC:
                    self.assertNotIn("/system/lib64/prodproxy", code, rc_path)
                    self.assertNotIn("/vendor/lib64/prodproxy", code, rc_path)
        common_lines = [
            code
            for _n, code in _active_lines(
                COMMON_RC.read_text(encoding="utf-8")
            )
        ]
        self.assertIn("restorecon_recursive /vendor/lib64", common_lines)

    def test_storageproxyd_recovery_rc_exact_services_and_options(
        self,
    ) -> None:
        self.assertTrue(STAGE2_RC.is_file(), STAGE2_RC)
        self.assertFalse(STAGE2_RC.is_symlink())
        st = STAGE2_RC.lstat()
        self.assertTrue(stat.S_ISREG(st.st_mode))
        self.assertEqual(st.st_mode & 0o777, STAGE2_RC_MODE)
        raw = STAGE2_RC.read_bytes()
        self.assertNotIn(b"\x00", raw)
        self.assertTrue(raw.endswith(b"\n"))
        text = raw.decode("utf-8")
        self.assertIn("/system/lib64/prodproxy", text)
        self.assertNotIn("/vendor/lib64/prodproxy", text)
        self.assertIn(PROXY_SETENV, text)

        comments = [
            line.strip()
            for line in text.splitlines()
            if line.lstrip().startswith("#")
        ]
        self.assertTrue(comments)
        comment_text = " ".join(comments).lower()
        self.assertIn("recovery", comment_text)
        self.assertIn("prodnv", comment_text)
        self.assertIn("rootfs", comment_text)

        for raw_line in text.splitlines():
            code = _strip_comment(raw_line).strip()
            if not code:
                continue
            tokens = code.split()
            self.assertNotEqual(tokens[0], "on")
            self.assertNotIn("mkdir", code)
            for marker in FORBIDDEN_STOCK_MARKERS:
                self.assertNotIn(marker, code)

        sections = _parse_sections(text)
        self.assertEqual(len(sections), 2)
        by_name = {}
        for kind, header, options in sections:
            self.assertEqual(kind, "service")
            parts = header.split()
            self.assertGreaterEqual(len(parts), 2)
            by_name[parts[1]] = (header, options)
        self.assertEqual(
            set(by_name), {"vendor.sprdstorage-setup", "vendor.prodproxy"}
        )
        setup_header, setup_options = by_name["vendor.sprdstorage-setup"]
        self.assertEqual(setup_header, SETUP_SERVICE)
        self.assertEqual(setup_options, SETUP_OPTIONS)
        proxy_header, proxy_options = by_name["vendor.prodproxy"]
        self.assertEqual(proxy_header, STAGE2_SERVICE)
        self.assertEqual(proxy_options, STAGE2_PROXY_OPTIONS)
        self.assertFalse(
            any(option == "user" or option.startswith("user ") for option in proxy_options)
        )
        self.assertIn("oneshot", proxy_options)
        self.assertIn("group system", proxy_options)
        self.assertIn("seclabel u:r:recovery:s0", proxy_options)
        self.assertIn("disabled", proxy_options)

    def test_helper_fail_closed_mount_and_start_only_proxy(self) -> None:
        self.assertTrue(HELPER.is_file(), HELPER)
        self.assertFalse(HELPER.is_symlink())
        st = HELPER.lstat()
        self.assertTrue(stat.S_ISREG(st.st_mode))
        self.assertEqual(st.st_mode & 0o777, HELPER_MODE)
        raw = HELPER.read_bytes()
        self.assertNotIn(b"\x00", raw)
        self.assertTrue(raw.endswith(b"\n"))
        text = raw.decode("utf-8")
        self.assertTrue(text.startswith("#!/system/bin/sh\n"))

        required_markers = (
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
            "exit 0",
            "exit 1",
        )
        for marker in required_markers:
            self.assertIn(marker, text)

        active = _active_lines(text)
        mkdir_lines = [code for _n, code in active if "mkdir" in code]
        self.assertEqual(
            mkdir_lines,
            ['mkdir -p "$MOUNT_POINT" || fail "cannot create mount point $MOUNT_POINT"'],
        )
        starts = []
        for _number, code in active:
            self.assertNotRegex(code, r"(^|[\s;&|])(?:stop|restart)\s+")
            self.assertNotIn("tsupplicant", code)
            self.assertNotIn("gatekeeper", code)
            self.assertNotIn("rmdir", code)
            self.assertNotRegex(code, r"(^|[\s;&|])(?:touch|ln|cp|mv|rm)\s+")
            match = re.search(r"(?:^|[;&|]\s*)start\s+(\S+)", code)
            if match:
                starts.append(match.group(1))
            if "mkdir" in code:
                self.assertNotIn("productinfo", code)
                self.assertNotIn("sprd_ss", code)
        self.assertEqual(starts, ["vendor.prodproxy"])

        lines = [code for _n, code in active]
        ss_check = next(
            i
            for i, line in enumerate(lines)
            if 'if [ ! -d "$PRODUCTINFO_DIR" ] || [ ! -d "$SS_DIR" ]; then' in line
        )
        start_line = next(
            i for i, line in enumerate(lines) if "start vendor.prodproxy" in line
        )
        self.assertLess(ss_check, start_line)
        self.assertIn("fail \"missing $SS_DIR on mounted prodNV; refusing empty directory fallback\"", text)

    def test_board_common_stage1_and_no_rootfs_fallback(self) -> None:
        board_sections = _parse_sections(BOARD_RC.read_text(encoding="utf-8"))
        boot_commands = [
            command
            for kind, header, commands in board_sections
            if kind == "on" and header == "on boot"
            for command in commands
        ]
        self.assertEqual(
            boot_commands,
            [
                "class_start core",
                "class_start hal",
                "class_start early_hal",
                "start vendor.sprdstorage-setup",
            ],
        )

        for rc_path in _rc_files():
            code_lines = _active_lines(rc_path.read_text(encoding="utf-8"))
            for _number, code in code_lines:
                if "mkdir" in code:
                    self.assertNotIn("productinfo", code)
                    self.assertNotIn("sprd_ss", code)
                    self.assertNotRegex(code, r"mkdir\s+/mnt/vendor\b")
            sections = _parse_sections(rc_path.read_text(encoding="utf-8"))
            for kind, _header, commands in sections:
                if kind != "on":
                    continue
                self.assertNotIn("start vendor.prodproxy", commands)
                self.assertFalse(
                    any(cmd.startswith("start vendor.prodproxy") for cmd in commands),
                    rc_path,
                )
                self.assertFalse(
                    any(
                        cmd.startswith("start vendor.rpmbproxy")
                        or cmd.startswith("start vendor.nsproxy")
                        or cmd.startswith("start vendor.teensproxy")
                        for cmd in commands
                    ),
                    rc_path,
                )

        common_text = COMMON_RC.read_text(encoding="utf-8")
        active_common = [code for _n, code in _active_lines(common_text)]
        self.assertFalse(
            any("/mnt/vendor/productinfo" in line for line in active_common)
        )
        self.assertFalse(any("mkdir /mnt/vendor" in line for line in active_common))
        sections = _parse_sections(common_text)
        self.assertTrue(sections)
        kind, header, commands = sections[-1]
        self.assertEqual(kind, "on")
        self.assertEqual(header, DEFERRED_TRIGGER)
        self.assertEqual(commands, [DEFERRED_ACTION])

        self.assertFalse(
            (RECOVERY_ROOT / "vendor" / "etc" / "init" / "storageproxyd_android.rc").exists()
        )
        self.assertFalse(
            (RECOVERY_ROOT / "vendor" / "bin" / "rpmbproxy").exists()
        )
        for rc_path in _rc_files():
            text = rc_path.read_text(encoding="utf-8")
            for _number, code in _active_lines(text):
                for marker in (
                    "vendor.rpmbproxy",
                    "vendor.nsproxy",
                    "vendor.teensproxy",
                    "vendor.emmcproxy",
                    "vendor.plaintext",
                ):
                    self.assertNotIn(marker, code, rc_path)

        self.assertTrue(TSUPPLICANT_RC.is_file())
        self.assertTrue(GATEKEEPER_RC.is_file())
        self.assertEqual(
            hashlib.sha256(TSUPPLICANT_RC.read_bytes()).hexdigest(),
            "97bd2ba828755142189bd4c97ac554ba5ebbddbeb08193b4d991196adc4dfae4",
        )
        self.assertEqual(
            hashlib.sha256(GATEKEEPER_RC.read_bytes()).hexdigest(),
            "01029ab02448dfb0977ccbd178b4a303c6655d156ae031cfd3ee9fb80d11ccb8",
        )

    def test_hardware_pre_pin_gate_requires_rootfs_libbase_mapping(
        self,
    ) -> None:
        docs = (
            REPO_ROOT / "recovery" / "OVERLAY_AUDIT.md",
            REPO_ROOT / "README.md",
            REPO_ROOT / "AGENTS.md",
        )
        required_gate_markers = (
            "STAGE2_PRE_PIN_COMMAND",
            "STAGE2_LINKER_CHECK_COMMAND",
            "STAGE2_MOUNT_CHECK_COMMAND",
            "STAGE2_LIBBASE_MAPS_COMMAND",
            STAGE2_LIBBASE_MAPS_COMMAND,
            "hwservicemanager",
            "tsupplicant",
            "gatekeeper",
            "vendor.prodproxy",
            "CANNOT LINK",
            "/mnt/vendor/productinfo/sprd_ss",
            "/system/lib64/prodproxy/libbase.so",
            "/vendor/lib64/prodproxy/libbase.so",
            "rootfs",
        )
        for doc in docs:
            text = doc.read_text(encoding="utf-8")
            for marker in required_gate_markers:
                self.assertIn(marker, text, "%s missing %r" % (doc, marker))

        build_text = (
            REPO_ROOT / "ci" / "build_orangefox.sh"
        ).read_text(encoding="utf-8")
        for marker in (
            "LEGACY_LIBBASE_REL",
            "legacy vendor/lib64/prodproxy must be absent",
            "stage2_libbase_maps_gate:",
            "rootfs /system/lib64/prodproxy/libbase.so",
            "stable vendor.prodproxy",
        ):
            self.assertIn(marker, build_text)

        workflow_text = (
            REPO_ROOT / ".github" / "workflows" / "build-orangefox.yml"
        ).read_text(encoding="utf-8")
        for marker in (
            "LEGACY_LIBBASE_REL",
            "legacy vendor/lib64/prodproxy must be absent",
            STAGE2_LIBBASE_MAPS_COMMAND,
            "rootfs /system/lib64/prodproxy/libbase.so",
            "stable vendor.prodproxy",
        ):
            self.assertIn(marker, workflow_text)


if __name__ == "__main__":
    unittest.main()
