#!/usr/bin/env python3
"""Tests for ci/validate_static.py (stdlib unittest only).

Covers the run-11, run-12, run-14, run-15 and run-16 fail-closed checks:
VINTF manifests and conflicts, SELinux/init labels/restorecon/ordering/rc
overrides/policy overlays, ueventd syntax, DRM audit/guard coverage/build
wiring, run-12 linker config/service env/SELinux/boot AIDL/audit/replacement
guards, run-14 KEYMINT_PATCHLEVEL_OVERRIDES contract/test/audit/build
guards, run-15 boot-HAL boot-compat prepare/rc/test/audit/build guards,
run-16 stock SPRD wrapper/rc/hwservice label/audit/build/CI guards, the
battery legacy sysfs/sc27xx-fgu guards, the raw SPRD flashlight patch
tool/makefile/build/CI guards, the fastboot configfs UDC retry helper/rc/test
guards, the 720x1600 fox_12.1 theme patch tool/build/CI guards, and the CLI
root error path.  Every test copies the relevant repository files into a
temporary fixture and mutates only that copy.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Callable, Sequence

TESTS_DIR = Path(__file__).resolve().parent
DEVICE_DIR = TESTS_DIR.parent
VALIDATOR_PATH = DEVICE_DIR / "ci" / "validate_static.py"


def _load_validator():
    spec = importlib.util.spec_from_file_location(
        "rmx3834_validate_static", VALIDATOR_PATH
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load %s" % VALIDATOR_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


validator = _load_validator()


def copy_fixture(root: Path, rels: Sequence[str]) -> None:
    for rel in rels:
        src = DEVICE_DIR / rel
        if not src.is_file():
            raise AssertionError("fixture source missing: %s" % src)
        dst = root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def replace_text(path: Path, old: str, new: str, count: int = -1) -> None:
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise AssertionError("mutation anchor not found in %s: %r" % (path, old))
    path.write_text(text.replace(old, new, count), encoding="utf-8")


def remove_lines(path: Path, needle: str) -> None:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    kept = [line for line in lines if needle not in line]
    if len(kept) == len(lines):
        raise AssertionError("line not found in %s: %r" % (path, needle))
    path.write_text("\n".join(kept) + "\n", encoding="utf-8")


def replace_line_containing(path: Path, needle: str, replacement: str) -> None:
    lines = path.read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines):
        if needle in line:
            lines[index] = replacement
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return
    raise AssertionError("line not found in %s: %r" % (path, needle))


def append_text(path: Path, text: str) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(text)


def write_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


class Run11ValidatorTestCase(unittest.TestCase):
    FIXTURE_FILES: Sequence[str] = ()
    CHECK = ""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="rmx3834-validate-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        copy_fixture(self.root, self.FIXTURE_FILES)

    def run_check(self, root: Path):
        report = validator.Report()
        check = getattr(validator, self.CHECK)
        with contextlib.redirect_stdout(io.StringIO()):
            check(root, report)
        return report

    def mutated_root(self, mutate: Callable[[Path], None]) -> Path:
        tmp = tempfile.TemporaryDirectory(prefix="rmx3834-validate-mut-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        shutil.copytree(self.root, root, dirs_exist_ok=True)
        mutate(root)
        return root

    def assertCheckPasses(self, root: Path) -> None:
        report = self.run_check(root)
        self.assertEqual(report.failures, [])
        self.assertGreater(report.passed, 0)

    def assertCheckFails(self, root: Path, expected: str) -> None:
        report = self.run_check(root)
        self.assertTrue(
            report.failures,
            "expected %s to fail for %s" % (self.CHECK, root),
        )
        self.assertIn(expected, "\n".join(report.failures))

    def assertMutationFails(
        self, cases: Sequence[tuple], expected_fragment: str
    ) -> None:
        for name, mutate, expected in cases:
            with self.subTest(case=name):
                self.assertCheckFails(
                    self.mutated_root(mutate), expected or expected_fragment
                )


class ValidateStaticRun11VintfTests(Run11ValidatorTestCase):
    FIXTURE_FILES = (
        "recovery/root/vendor/etc/vintf/manifest.xml",
        "recovery/root/vendor/etc/vintf/manifest/"
        "android.hardware.boot@1.1.xml",
        "recovery/root/system/manifest.xml",
    )
    CHECK = "check_run11_vintf"

    def test_vintf_valid_fixture_passes(self) -> None:
        self.assertCheckPasses(self.root)

    def test_vintf_rejects_unsupported_versions_and_wrong_types(self) -> None:
        main = "recovery/root/vendor/etc/vintf/manifest.xml"
        fragment = (
            "recovery/root/vendor/etc/vintf/manifest/"
            "android.hardware.boot@1.1.xml"
        )
        framework = "recovery/root/system/manifest.xml"
        cases = (
            (
                "main-8.0",
                lambda root: replace_text(
                    root / main, 'version="1.0"', 'version="8.0"'
                ),
                "exceeds built libvintf meta-version 4.0",
            ),
            (
                "fragment-8.0",
                lambda root: replace_text(
                    root / fragment, 'version="1.0"', 'version="8.0"'
                ),
                "exceeds built libvintf meta-version 4.0",
            ),
            (
                "framework-8.0",
                lambda root: replace_text(
                    root / framework, 'version="1.0"', 'version="8.0"'
                ),
                "exceeds built libvintf meta-version 4.0",
            ),
            (
                "framework-type-device",
                lambda root: replace_text(
                    root / framework, 'type="framework"', 'type="device"'
                ),
                "expected 'framework'",
            ),
            (
                "fragment-type-framework",
                lambda root: replace_text(
                    root / fragment, 'type="device"', 'type="framework"'
                ),
                "expected 'device'",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_vintf_rejects_framework_and_boot_declaration_errors(self) -> None:
        framework = "recovery/root/system/manifest.xml"
        main = "recovery/root/vendor/etc/vintf/manifest.xml"
        boot_override = (
            "recovery/root/vendor/etc/vintf/manifest/"
            "android.hardware.boot@1.1.xml"
        )

        def keystore_fqname(root: Path) -> None:
            replace_text(
                root / framework,
                "        <interface>\n"
                "            <name>IKeystoreService</name>\n"
                "            <instance>default</instance>\n"
                "        </interface>",
                "        <fqname>IKeystoreService/default</fqname>",
            )

        def non_empty_override(root: Path) -> None:
            replace_text(
                root / boot_override,
                "</manifest>",
                '    <hal format="aidl">\n'
                "        <name>demo.passthrough</name>\n"
                "        <fqname>IDemo/default</fqname>\n"
                "    </hal>\n"
                "</manifest>",
            )

        cases = (
            (
                "framework-fqname",
                keystore_fqname,
                "android.system.keystore2 present without expected "
                "<interface> tags",
            ),
            (
                "missing-ibootcontrol",
                lambda root: replace_text(
                    root / main,
                    "IBootControl/default",
                    "IBootControl/other",
                ),
                "missing AIDL declaration(s): "
                "android.hardware.boot.IBootControl/default",
            ),
            (
                "missing-iunibootcontrol",
                lambda root: replace_text(
                    root / main,
                    "IUniBootControl/default",
                    "IUniBootControl/other",
                ),
                "missing AIDL declaration(s): "
                "vendor.sprd.hardware.boot.IUniBootControl/default",
            ),
            (
                "non-empty-boot-override",
                non_empty_override,
                "must be an empty device override",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_vintf_rejects_fragment_conflicts_and_duplicates(self) -> None:
        fragment_dir = "recovery/root/vendor/etc/vintf/manifest"
        empty_device = '<manifest version="1.0" type="device">\n</manifest>\n'

        def extra_boot_fragment(root: Path) -> None:
            write_file(
                root / fragment_dir / "android.hardware.boot@1.2.xml",
                empty_device,
            )

        def case_colliding_fragment(root: Path) -> None:
            original = root / fragment_dir / "android.hardware.boot@1.1.xml"
            alt = root / fragment_dir / "Android.hardware.boot@1.1.xml"
            alt.write_text(
                original.read_text(encoding="utf-8"), encoding="utf-8"
            )
            if alt.samefile(original):
                self.skipTest("case-insensitive filesystem")

        def duplicate_aidl_hal(root: Path) -> None:
            write_file(
                root / fragment_dir / "duplicate-boot.xml",
                '<manifest version="1.0" type="device">\n'
                '    <hal format="aidl">\n'
                "        <name>android.hardware.boot</name>\n"
                "        <fqname>IBootControl/default</fqname>\n"
                "    </hal>\n"
                "</manifest>\n",
            )

        def hidl_boot_conflict(root: Path) -> None:
            write_file(
                root / fragment_dir / "hidl-boot.xml",
                '<manifest version="1.0" type="device">\n'
                '    <hal format="hidl">\n'
                "        <name>android.hardware.boot</name>\n"
                "        <version>1.2</version>\n"
                "        <interface>\n"
                "            <name>IBootControl</name>\n"
                "            <instance>default</instance>\n"
                "        </interface>\n"
                "    </hal>\n"
                "</manifest>\n",
            )

        cases = (
            (
                "extra-boot-fragment",
                extra_boot_fragment,
                "conflicting/extra boot fragment introduced: "
                "android.hardware.boot@1.2.xml",
            ),
            (
                "case-colliding-fragment",
                case_colliding_fragment,
                "identically-named/case-colliding fragments",
            ),
            (
                "duplicate-aidl-hal",
                duplicate_aidl_hal,
                "duplicate HAL declaration",
            ),
            (
                "hidl-boot-conflict",
                hidl_boot_conflict,
                "declares conflicting HIDL android.hardware.boot HAL",
            ),
        )
        self.assertMutationFails(cases, "")


class ValidateStaticRun11SelinuxInitTests(Run11ValidatorTestCase):
    FIXTURE_FILES = (
        "recovery/root/vendor_file_contexts",
        "recovery/root/vendor_service_contexts",
        "recovery/root/vendor/etc/selinux/vendor_hwservice_contexts",
        "recovery/root/init.recovery.common.rc",
        "recovery/root/init.recovery.ums9230_hulk.rc",
        "recovery/root/vendor/etc/init/trusty-default.rc",
        "recovery/root/system/etc/init/"
        "android.hardware.boot-service.default_recovery.rc",
        "recovery/root/system/etc/init/"
        "vendor.sprd.hardware.boot-service.default_recovery.rc",
    )
    CHECK = "check_run11_selinux_init"

    def test_selinux_init_valid_fixture_passes(self) -> None:
        self.assertCheckPasses(self.root)

    def test_selinux_rejects_invalid_contexts(self) -> None:
        file_contexts = "recovery/root/vendor_file_contexts"
        service_contexts = "recovery/root/vendor_service_contexts"
        cases = (
            (
                "wrong-file-label",
                lambda root: replace_text(
                    root / file_contexts,
                    "u:object_r:tee_exec:s0",
                    "u:object_r:system_file:s0",
                ),
                "vendor_file_contexts labels invalid",
            ),
            (
                "missing-file-context",
                lambda root: remove_lines(root / file_contexts, "/bin/tee_rpc"),
                "missing /(vendor|system/vendor)/bin/tee_rpc",
            ),
            (
                "duplicate-file-context",
                lambda root: append_text(
                    root / file_contexts,
                    "/(vendor|system/vendor)/bin/tee_rpc "
                    "u:object_r:tee_exec:s0\n",
                ),
                "appears 2 times",
            ),
            (
                "wrong-service-mapping",
                lambda root: replace_line_containing(
                    root / service_contexts,
                    "android.hardware.boot.IBootControl/default",
                    "android.hardware.boot.IBootControl/default "
                    "u:object_r:hal_bootctl_service:s0",
                ),
                "expected recovery_service",
            ),
            (
                "missing-service-mapping",
                lambda root: remove_lines(
                    root / service_contexts,
                    "vendor.sprd.hardware.boot.IUniBootControl/default",
                ),
                "missing vendor.sprd.hardware.boot.IUniBootControl/default",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_selinux_rejects_common_rc_label_and_restorecon_errors(self) -> None:
        common = "recovery/root/init.recovery.common.rc"
        cases = (
            (
                "wrong-service-seclabel",
                lambda root: replace_text(
                    root / common,
                    "seclabel u:r:recovery:s0",
                    "seclabel u:r:shell:s0",
                ),
                "seclabel options",
            ),
            (
                "stale-invalid-seclabel",
                lambda root: replace_text(
                    root / common,
                    "seclabel u:r:recovery:s0",
                    "seclabel u:r:create_spl_link_recovery:s0",
                    count=1,
                ),
                "stale invalid seclabel "
                "u:r:create_spl_link_recovery:s0 remains",
            ),
            (
                "missing-targeted-restorecon",
                lambda root: remove_lines(
                    root / common, "restorecon /vendor/bin/tee_rpc"
                ),
                "missing targeted restorecon command(s): "
                "restorecon /vendor/bin/tee_rpc",
            ),
            (
                "missing-post-fs-data",
                lambda root: replace_text(
                    root / common,
                    "on post-fs-data",
                    "on property:run11.no.post.fs.data=1",
                ),
                "lacks 'on post-fs-data' section",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_selinux_rejects_forbidden_restorecon_recursive(self) -> None:
        bad_rc = "recovery/root/system/etc/init/run11-bad.rc"
        for forbidden in (
            "/system/bin",
            "/system/bin/hw",
            "/vendor/bin/hw",
            "/vendor/bin/hw/*",
        ):
            with self.subTest(path=forbidden):
                def mutate(root: Path, path: str = forbidden) -> None:
                    write_file(
                        root / bad_rc,
                        "on post-fs-data\n"
                        "    restorecon_recursive %s\n" % path,
                    )

                self.assertCheckFails(
                    self.mutated_root(mutate),
                    "forbids restorecon_recursive",
                )
        with self.subTest(path="commented"):
            def mutate_commented(root: Path) -> None:
                write_file(
                    root / bad_rc,
                    "on post-fs-data\n"
                    "    # restorecon_recursive /system/bin\n",
                )

            self.assertCheckPasses(self.mutated_root(mutate_commented))

    def test_selinux_rejects_rc_override_errors(self) -> None:
        trusty = "recovery/root/vendor/etc/init/trusty-default.rc"
        boot = (
            "recovery/root/system/etc/init/"
            "android.hardware.boot-service.default_recovery.rc"
        )
        sprd_boot = (
            "recovery/root/system/etc/init/"
            "vendor.sprd.hardware.boot-service.default_recovery.rc"
        )
        cases = (
            (
                "trusty-wrong-seclabel",
                lambda root: replace_text(
                    root / trusty,
                    "seclabel u:r:recovery:s0",
                    "seclabel u:r:hal_trusty_default:s0",
                ),
                "invalid: seclabel options",
            ),
            (
                "boot-missing-interface",
                lambda root: remove_lines(
                    root / boot,
                    "interface aidl android.hardware.boot.IBootControl/default",
                ),
                "missing 'interface aidl "
                "android.hardware.boot.IBootControl/default'",
            ),
            (
                "sprd-boot-wrong-interface",
                lambda root: replace_text(
                    root / sprd_boot,
                    "vendor.sprd.hardware.boot.IUniBootControl/default",
                    "vendor.sprd.hardware.boot.IWrong/default",
                ),
                "missing 'interface aidl "
                "vendor.sprd.hardware.boot.IUniBootControl/default'",
            ),
            (
                "duplicate-service",
                lambda root: append_text(
                    root / trusty,
                    "\nservice vendor.sprd.hardware.trusty-service "
                    "/vendor/bin/hw/vendor.sprd.hardware.trusty-service\n"
                    "    seclabel u:r:recovery:s0\n",
                ),
                "expected exactly one service "
                "vendor.sprd.hardware.trusty-service, found 2",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_selinux_rejects_boot_ordering_regressions(self) -> None:
        hulk = "recovery/root/init.recovery.ums9230_hulk.rc"

        def import_after_boot(root: Path) -> None:
            path = root / hulk
            text = path.read_text(encoding="utf-8")
            anchor = "import /init.recovery.common.rc\n"
            if anchor not in text:
                raise AssertionError("import anchor missing")
            path.write_text(
                text.replace(anchor, "", 1).rstrip()
                + "\n\nimport /init.recovery.common.rc\n",
                encoding="utf-8",
            )

        def class_start_outside_boot(root: Path) -> None:
            append_text(root / hulk, "\nclass_start hal\n")

        cases = (
            (
                "import-after-boot",
                import_after_boot,
                "must precede on boot class_start hal/early_hal",
            ),
            (
                "missing-import",
                lambda root: remove_lines(
                    root / hulk, "import /init.recovery.common.rc"
                ),
                "does not import /init.recovery.common.rc",
            ),
            (
                "missing-early-hal",
                lambda root: remove_lines(
                    root / hulk, "class_start early_hal"
                ),
                "lacks class_start early_hal",
            ),
            (
                "class-start-outside-boot",
                class_start_outside_boot,
                "is outside an on boot section",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_selinux_rejects_stock_policy_overlay_and_build_sed(self) -> None:
        cases = (
            (
                "overlay-sepolicy",
                lambda root: write_file(
                    root / "recovery/root/sepolicy", "binary\n"
                ),
                "forbidden stock sepolicy replacement/merge artifact: sepolicy",
            ),
            (
                "overlay-selinux-dir",
                lambda root: write_file(
                    root / "recovery/root/etc/selinux/plat_file_contexts",
                    "x\n",
                ),
                "forbidden SELinux config overlay path: "
                "etc/selinux/plat_file_contexts",
            ),
            (
                "overlay-cil",
                lambda root: write_file(
                    root / "recovery/root/vendor_sepolicy.cil", "x\n"
                ),
                "forbidden stock sepolicy replacement/merge artifact: "
                "vendor_sepolicy.cil",
            ),
            (
                "build-script-copy",
                lambda root: write_file(
                    root / "ci/build_orangefox.sh",
                    "#!/usr/bin/env bash\n"
                    "cp stock_sepolicy recovery/root/sepolicy\n",
                ),
                "manipulates SELinux config",
            ),
        )
        self.assertMutationFails(cases, "")


class ValidateStaticRun11UeventdTests(Run11ValidatorTestCase):
    FIXTURE_FILES = ("recovery/root/vendor/etc/ueventd.rc",)
    CHECK = "check_run11_ueventd"

    def test_ueventd_valid_fixture_passes(self) -> None:
        self.assertCheckPasses(self.root)

    def test_ueventd_rejects_operator_bin_and_malformed_entries(self) -> None:
        ueventd = "recovery/root/vendor/etc/ueventd.rc"
        cases = (
            (
                "active-operator-bin",
                lambda root: append_text(
                    root / ueventd,
                    "/vendor/odm/etc/ncfg_def/Operator_Bin/test "
                    "0660 system system\n",
                ),
                "still has active Operator_Bin line(s)",
            ),
            (
                "modem-four-tokens",
                lambda root: append_text(
                    root / ueventd,
                    "/sys/class/modem/serdes2 channel 0664 system\n",
                ),
                "malformed /sys/class/modem entries",
            ),
            (
                "modem-six-tokens",
                lambda root: append_text(
                    root / ueventd,
                    "/sys/class/modem/serdes2 channel 0664 "
                    "system system extra\n",
                ),
                "malformed /sys/class/modem entries",
            ),
            (
                "missing-expected-modem",
                lambda root: remove_lines(
                    root / ueventd, "/sys/class/modem/debug-log"
                ),
                "missing expected 5-token modem entries: "
                "/sys/class/modem/debug-log",
            ),
            (
                "malformed-sys",
                lambda root: append_text(
                    root / ueventd, "/sys/class/leds/foo 0660 system\n"
                ),
                "malformed /sys entries",
            ),
            (
                "malformed-dev",
                lambda root: append_text(
                    root / ueventd, "/dev/foo 0660 system\n"
                ),
                "malformed /dev entries",
            ),
        )
        self.assertMutationFails(cases, "")


class ValidateStaticRun11DrmGuardTests(Run11ValidatorTestCase):
    FIXTURE_FILES = (
        "recovery/DRM_UI_AUDIT.md",
        "tools/patch_graphics_drm.py",
        "tests/test_patch_graphics_drm.py",
        "ci/build_orangefox.sh",
    )
    CHECK = "check_run11_drm_guard"

    def test_drm_guard_valid_fixture_passes(self) -> None:
        self.assertCheckPasses(self.root)

    def test_drm_guard_rejects_missing_audit_and_patch_markers(self) -> None:
        audit = "recovery/DRM_UI_AUDIT.md"
        patch = "tools/patch_graphics_drm.py"
        cases = (
            (
                "missing-audit",
                lambda root: (root / audit).unlink(),
                "run-11 DRM audit missing",
            ),
            (
                "empty-audit",
                lambda root: write_file(root / audit, "   \n"),
                "is empty or unreadable",
            ),
            (
                "missing-run8-marker",
                lambda root: replace_text(
                    root / patch,
                    "plane_prop_takes",
                    "removed_plane_helper",
                ),
                "missing run-8 marker(s): plane_prop_takes",
            ),
            (
                "missing-guard-marker",
                lambda root: replace_text(
                    root / patch,
                    "if (current_blank_state)",
                    "if (false)",
                ),
                "missing update_plane_fb() blank-state guard",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_drm_guard_rejects_missing_tests_and_build_wiring(self) -> None:
        tests_file = "tests/test_patch_graphics_drm.py"
        build = "ci/build_orangefox.sh"
        cases = (
            (
                "missing-test-file",
                lambda root: (root / tests_file).unlink(),
                "run-11 DRM guard tests missing",
            ),
            (
                "test-missing-current-blank-state",
                lambda root: replace_text(
                    root / tests_file,
                    "current_blank_state",
                    "blank_flag",
                ),
                "lacks run-11 guard coverage marker(s): current_blank_state",
            ),
            (
                "test-missing-guard-method",
                lambda root: (
                    replace_text(
                        root / tests_file,
                        "def test_update_plane_fb_blank_guard_compiles_and_"
                        "skips_commit(",
                        "def test_update_plane_fb_compiles_and_skips_commit(",
                    ),
                    replace_text(
                        root / tests_file,
                        "def test_removed_blank_guard_is_partial_drift(",
                        "def test_removed_blank_state_is_partial_drift(",
                    ),
                ),
                "blank-state guard test method",
            ),
            (
                "test-missing-update-plane-fb",
                lambda root: replace_text(
                    root / tests_file,
                    "update_plane_fb",
                    "plane_update",
                ),
                "lacks run-11 guard coverage marker(s): update_plane_fb",
            ),
            (
                "build-missing-marker",
                lambda root: replace_text(
                    root / build,
                    "drm_blank_state_guard",
                    "removed_guard_marker",
                ),
                "summary/artifact marker drm_blank_state_guard",
            ),
            (
                "build-missing-guard",
                lambda root: replace_text(
                    root / build,
                    "if (current_blank_state)",
                    "if (false)",
                ),
                "patched graphics_drm.cpp marker 'if (current_blank_state)'",
            ),
            (
                "build-script-missing",
                lambda root: (root / build).unlink(),
                "run-11 DRM guard CI wiring missing",
            ),
        )
        self.assertMutationFails(cases, "")


class ValidateStaticRun12OverlayTests(Run11ValidatorTestCase):
    FIXTURE_FILES = (
        "recovery/root/init.recovery.ldconfig.rc",
        "recovery/root/vendor/etc/selinux/vendor_hwservice_contexts",
        "recovery/root/vendor/etc/init/"
        "android.hardware.security.keymint@2.0-unisoc.service.trusty.rc",
        "recovery/root/vendor/etc/init/"
        "android.hardware.gatekeeper@1.0-service.trusty.rc",
        "recovery/root/system/etc/init/"
        "android.hardware.boot-service.default_recovery.rc",
        "recovery/root/system/etc/init/"
        "vendor.sprd.hardware.boot-service.default_recovery.rc",
        "recovery/OVERLAY_AUDIT.md",
        "ci/build_orangefox.sh",
    )
    CHECK = "check_run12_overlay"

    def test_run12_overlay_valid_fixture_passes(self) -> None:
        self.assertCheckPasses(self.root)

    def test_run12_rejects_linker_config_errors(self) -> None:
        linker_rc = "recovery/root/init.recovery.ldconfig.rc"
        cases = (
            (
                "missing-linker-rc",
                lambda root: (root / linker_rc).unlink(),
                "missing recovery/root/init.recovery.ldconfig.rc",
            ),
            (
                "rootfs-linker-path",
                lambda root: replace_text(
                    root / linker_rc,
                    "/linkerconfig/ld.config.txt",
                    "/system/etc/ld.config.txt",
                ),
                "expected only",
            ),
            (
                "wrong-export-variable",
                lambda root: replace_text(
                    root / linker_rc, "LD_CONFIG_FILE", "LD_CONFIG_FILE_OLD"
                ),
                "expected only",
            ),
            (
                "conflicting-export-in-other-rc",
                lambda root: write_file(
                    root / "recovery/root/vendor/etc/init/extra.rc",
                    "on fs\n"
                    "    export LD_CONFIG_FILE /system/etc/ld.config.txt\n",
                ),
                "also exports LD_CONFIG_FILE",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_run12_rejects_keymint_gatekeeper_env_and_seclabel_errors(self) -> None:
        keymint = (
            "recovery/root/vendor/etc/init/"
            "android.hardware.security.keymint@2.0-unisoc.service.trusty.rc"
        )
        gatekeeper = (
            "recovery/root/vendor/etc/init/"
            "android.hardware.gatekeeper@1.0-service.trusty.rc"
        )
        vendor_first = "/vendor/lib64:/vendor/lib64/hw:/system/lib64"
        cases = (
            (
                "missing-keymint-rc",
                lambda root: (root / keymint).unlink(),
                "missing " + keymint,
            ),
            (
                "keymint-system-first-env",
                lambda root: replace_text(
                    root / keymint, vendor_first, "/system/lib64:/vendor/lib64/hw"
                ),
                "LD_LIBRARY_PATH options",
            ),
            (
                "gatekeeper-missing-seclabel",
                lambda root: remove_lines(root / gatekeeper, "seclabel"),
                "seclabel options",
            ),
            (
                "gatekeeper-wrong-seclabel",
                lambda root: replace_text(
                    root / gatekeeper,
                    "seclabel u:r:recovery:s0",
                    "seclabel u:r:hal_gatekeeper_default:s0",
                ),
                "seclabel options",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_run12_rejects_enabled_boot_aidl_services(self) -> None:
        boot = (
            "recovery/root/system/etc/init/"
            "android.hardware.boot-service.default_recovery.rc"
        )
        sprd_boot = (
            "recovery/root/system/etc/init/"
            "vendor.sprd.hardware.boot-service.default_recovery.rc"
        )
        cases = (
            (
                "boot-service-enabled",
                lambda root: replace_text(
                    root / boot, "    disabled\n", "    # disabled\n"
                ),
                "service vendor.boot-default is not disabled",
            ),
            (
                "sprd-boot-service-enabled",
                lambda root: replace_text(
                    root / sprd_boot, "    disabled\n", "    # disabled\n"
                ),
                "service vendor.sprd.boot-aidl-V1-recovery is not disabled",
            ),
            (
                "boot-service-missing-rc",
                lambda root: (root / boot).unlink(),
                "missing " + boot,
            ),
        )
        self.assertMutationFails(cases, "")

    def test_run12_rejects_missing_or_incomplete_audit_section_15(self) -> None:
        audit = "recovery/OVERLAY_AUDIT.md"
        cases = (
            (
                "missing-audit",
                lambda root: (root / audit).unlink(),
                "run-12 audit missing",
            ),
            (
                "missing-section-15",
                lambda root: replace_text(
                    root / audit, "## 15. Run-12", "## 16. Run-12"
                ),
                "run-12 audit section 15 missing",
            ),
            (
                "section-15-without-err110",
                lambda root: replace_text(
                    root / audit, "err=110", "err=999"
                ),
                "run-12 audit section 15 is incomplete",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_run12_rejects_sepolicy_and_libcxx_replacement(self) -> None:
        cases = (
            (
                "overlay-libcxx",
                lambda root: write_file(
                    root / "recovery/root/system/lib64/libc++.so", "fake\n"
                ),
                "forbidden libc++ replacement artifact",
            ),
            (
                "overlay-sepolicy",
                lambda root: write_file(
                    root / "recovery/root/sepolicy", "fake\n"
                ),
                "forbidden stock sepolicy replacement/merge artifact: sepolicy",
            ),
            (
                "build-script-libcxx-copy",
                lambda root: write_file(
                    root / "ci/build_orangefox.sh",
                    "#!/usr/bin/env bash\n"
                    "cp /system/lib64/libc++.so recovery/root/system/lib64/libc++.so\n",
                ),
                "manipulates SELinux/libc++ replacement",
            ),
            (
                "overlay-other-hwservice-contexts",
                lambda root: write_file(
                    root / "recovery/root/vendor/etc/selinux/"
                    "plat_hwservice_contexts",
                    "vendor.example.foo::IFoo u:object_r:foo_hwservice:s0\n",
                ),
                "forbidden SELinux config overlay path: "
                "vendor/etc/selinux/plat_hwservice_contexts",
            ),
            (
                "overlay-extra-hwservice-mapping",
                lambda root: append_text(
                    root
                    / "recovery/root/vendor/etc/selinux/"
                    "vendor_hwservice_contexts",
                    "vendor.example.foo::IFoo u:object_r:foo_hwservice:s0\n",
                ),
                "run-12 sepolicy/libc++ replacement guard failed:",
            ),
        )
        self.assertMutationFails(cases, "")


class ValidateStaticRun14PropOverrideTests(Run11ValidatorTestCase):
    FIXTURE_FILES = (
        "tools/prepare_recovery.py",
        "tests/test_ramdisk_tools.py",
        "recovery/OVERLAY_AUDIT.md",
        "ci/build_orangefox.sh",
    )
    CHECK = "check_run14_prop_override"

    def test_run14_prop_override_valid_fixture_passes(self) -> None:
        self.assertCheckPasses(self.root)

    def test_run14_rejects_mapping_and_contract_errors(self) -> None:
        prepare = "tools/prepare_recovery.py"

        def drop_mapping_usage(root: Path) -> None:
            path = root / prepare
            lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
            mutated = []
            for line in lines:
                if "KEYMINT_PATCHLEVEL_OVERRIDES = {" in line:
                    mutated.append(line)
                else:
                    mutated.append(
                        line.replace(
                            "KEYMINT_PATCHLEVEL_OVERRIDES",
                            "OTHER_PATCHLEVEL_MAP",
                        )
                    )
            path.write_text("".join(mutated), encoding="utf-8")

        cases = (
            (
                "missing-mapping-assignment",
                lambda root: replace_text(
                    root / prepare,
                    "KEYMINT_PATCHLEVEL_OVERRIDES = {",
                    "KEYMINT_ALLOWLIST_REMOVED = {",
                ),
                "lacks KEYMINT_PATCHLEVEL_OVERRIDES",
            ),
            (
                "wrong-mapping-key",
                lambda root: replace_text(
                    root / prepare,
                    '    b"ro.vendor.build.security_patch": b"2026-07-01",',
                    '    b"ro.build.fingerprint": b"2026-07-01",',
                ),
                "KEYMINT_PATCHLEVEL_OVERRIDES mapping",
            ),
            (
                "wrong-mapping-value",
                lambda root: replace_text(
                    root / prepare,
                    '    b"ro.build.version.security_patch": b"2026-11-01",',
                    '    b"ro.build.version.security_patch": b"2026-05-01",',
                ),
                "KEYMINT_PATCHLEVEL_OVERRIDES mapping",
            ),
            (
                "expanded-mapping",
                lambda root: replace_text(
                    root / prepare,
                    '    b"ro.vendor.build.security_patch": b"2026-07-01",\n}',
                    '    b"ro.vendor.build.security_patch": b"2026-07-01",\n'
                    '    b"ro.build.fingerprint": b"fingerprint",\n}',
                ),
                "KEYMINT_PATCHLEVEL_OVERRIDES mapping",
            ),
            (
                "mapping-not-used",
                drop_mapping_usage,
                "is not used by merge logic",
            ),
            (
                "changed-merge-signature",
                lambda root: replace_text(
                    root / prepare,
                    "def _merge_prop_data(\n"
                    "    existing: bytes, stock_data: bytes\n"
                    ") ->",
                    "def _merge_prop_data(\n"
                    "    existing: bytes, stock_data: bytes, extra: bytes = b\"\"\n"
                    ") ->",
                ),
                "_merge_prop_data signature",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_run14_rejects_incomplete_patchlevel_tests(self) -> None:
        tests_file = "tests/test_ramdisk_tools.py"
        cases = (
            (
                "missing-test-file",
                lambda root: (root / tests_file).unlink(),
                "run-14 patchlevel tests incomplete: missing "
                "tests/test_ramdisk_tools.py",
            ),
            (
                "missing-vendor-key-coverage",
                lambda root: replace_text(
                    root / tests_file,
                    "ro.vendor.build.security_patch",
                    "ro.vendor.build.other",
                ),
                "missing coverage of ro.vendor.build.security_patch",
            ),
            (
                "missing-os-override-value-coverage",
                lambda root: replace_text(
                    root / tests_file,
                    "2026-11-01",
                    "2026-05-01",
                ),
                "missing coverage of override value 2026-11-01",
            ),
            (
                "missing-vendor-override-value-coverage",
                lambda root: replace_text(
                    root / tests_file,
                    "2026-07-01",
                    "2026-05-01",
                ),
                "missing coverage of override value 2026-07-01",
            ),
            (
                "no-covering-test-function",
                lambda root: replace_text(
                    root / tests_file,
                    "self.assert",
                    "self.check_",
                ),
                "no test function exercises both patchlevel properties",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_run14_rejects_missing_or_incomplete_audit_section_17(self) -> None:
        audit = "recovery/OVERLAY_AUDIT.md"
        heading = (
            "## 17. Run-14 KeyMint patchlevel alignment with installed "
            "Android 17 keyblob"
        )
        cases = (
            (
                "missing-audit",
                lambda root: (root / audit).unlink(),
                "run-14 audit missing",
            ),
            (
                "missing-section-17",
                lambda root: replace_text(
                    root / audit,
                    heading,
                    "## 18. Run-14 KeyMint patchlevel alignment with installed "
                    "Android 17 keyblob",
                ),
                "run-14 audit section 17 missing or mistitled",
            ),
            (
                "section-17-without-override-symbol",
                lambda root: replace_text(
                    root / audit,
                    "KEYMINT_PATCHLEVEL_OVERRIDES",
                    "OTHER_PATCHLEVEL_MAP",
                ),
                "run-14 audit section 17 is incomplete",
            ),
            (
                "section-17-without-os-keyblob-tag",
                lambda root: replace_text(
                    root / audit,
                    "202611",
                    "202600",
                ),
                "run-14 audit section 17 is incomplete",
            ),
            (
                "section-17-without-vbmeta-b",
                lambda root: replace_text(
                    root / audit,
                    "vbmeta_b",
                    "vbmeta_x",
                ),
                "run-14 audit section 17 is incomplete",
            ),
            (
                "section-17-without-tam-loader-limit",
                lambda root: replace_text(
                    root / audit,
                    "missing userspace TAM loader",
                    "missing userspace loader",
                ),
                "run-14 audit section 17 is incomplete",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_run14_rejects_missing_build_wiring_or_default(self) -> None:
        build = "ci/build_orangefox.sh"
        cases = (
            (
                "missing-build-script",
                lambda root: (root / build).unlink(),
                "run-14 build wiring missing",
            ),
            (
                "missing-summary-marker",
                lambda root: replace_text(
                    root / build,
                    "run14_patchlevel_prop_override",
                    "run14_marker_removed",
                ),
                "run14_patchlevel_prop_override:",
            ),
            (
                "missing-prepared-root-check",
                lambda root: replace_text(
                    root / build,
                    "verify_run14_stage",
                    "verify_other_stage",
                ),
                "verify_run14_stage",
            ),
            (
                "missing-os-override-value",
                lambda root: replace_text(
                    root / build,
                    "2026-11-01",
                    "2026-05-01",
                ),
                "2026-11-01",
            ),
            (
                "run-number-default-14",
                lambda root: replace_text(
                    root / build,
                    'RUN_NUMBER="${RUN_NUMBER:-16}"',
                    'RUN_NUMBER="${RUN_NUMBER:-14}"',
                ),
                "RUN_NUMBER default 16",
            ),
        )
        self.assertMutationFails(cases, "")


class ValidateStaticRun15GitlabCiTests(Run11ValidatorTestCase):
    FIXTURE_FILES = (".gitlab-ci.yml",)
    CHECK = "check_gitlab_ci_config"

    def test_gitlab_ci_run_number_16_passes(self) -> None:
        self.assertCheckPasses(self.root)

    def test_gitlab_ci_rejects_run_number_15(self) -> None:
        self.assertCheckFails(
            self.mutated_root(
                lambda root: replace_text(
                    root / ".gitlab-ci.yml",
                    'RUN_NUMBER: "16"',
                    'RUN_NUMBER: "15"',
                )
            ),
            'must define RUN_NUMBER default "16"',
        )


class ValidateStaticRun15BootHalTests(Run11ValidatorTestCase):
    FIXTURE_FILES = (
        "tools/prepare_recovery.py",
        "tests/test_ramdisk_tools.py",
        "recovery/root/system/etc/init/"
        "android.hardware.boot@1.2-service.rc",
        "recovery/root/system/etc/init/"
        "android.hardware.boot-service.default_recovery.rc",
        "recovery/root/system/etc/init/"
        "vendor.sprd.hardware.boot-service.default_recovery.rc",
        "recovery/OVERLAY_AUDIT.md",
        "ci/build_orangefox.sh",
    )
    CHECK = "check_run15_boot_hal"

    def test_run15_boot_hal_valid_fixture_passes(self) -> None:
        self.assertCheckPasses(self.root)

    def test_run15_rejects_prepare_contract_errors(self) -> None:
        prepare = "tools/prepare_recovery.py"

        def swap_prepare_call_order(root: Path) -> None:
            replace_text(
                root / prepare,
                "        _merge_overlay("
                "root_fd, overlay_path, deferred_dirs, report)\n"
                "        _prepare_boot_compat(root_fd, stock_dir, report)\n",
                "        _prepare_boot_compat(root_fd, stock_dir, report)\n"
                "        _merge_overlay("
                "root_fd, overlay_path, deferred_dirs, report)\n",
            )

        cases = (
            (
                "missing-prepare-tool",
                lambda root: (root / prepare).unlink(),
                "run-15 prepare boot-compat contract failed: missing "
                "tools/prepare_recovery.py",
            ),
            (
                "wrong-compat-rel",
                lambda root: replace_text(
                    root / prepare,
                    'BOOT_COMPAT_REL = "system/lib64/boot-compat"',
                    'BOOT_COMPAT_REL = "system/lib64/other"',
                ),
                "BOOT_COMPAT_REL",
            ),
            (
                "wrong-compat-libs",
                lambda root: replace_text(
                    root / prepare,
                    'BOOT_COMPAT_LIBS = ("libc++.so", "libbase.so")',
                    'BOOT_COMPAT_LIBS = ("libbase.so", "libc++.so")',
                ),
                "BOOT_COMPAT_LIBS",
            ),
            (
                "swapped-call-order",
                swap_prepare_call_order,
                "prepare() call order",
            ),
            (
                "missing-error-message",
                lambda root: replace_text(
                    root / prepare,
                    "stock boot-compat library missing from extracted "
                    "ramdisk: %s",
                    "stock boot-compat library absent: %s",
                ),
                "missing-library fail-closed message",
            ),
            (
                "missing-regular-message",
                lambda root: replace_text(
                    root / prepare,
                    "stock boot-compat library is not a regular file: %s",
                    "stock boot-compat library has wrong type: %s",
                ),
                "non-regular fail-closed message",
            ),
            (
                "missing-empty-message",
                lambda root: replace_text(
                    root / prepare,
                    "stock boot-compat library is empty: %s",
                    "stock boot-compat library has zero bytes: %s",
                ),
                "empty-library fail-closed message",
            ),
            (
                "missing-nofollow",
                lambda root: replace_text(
                    root / prepare,
                    "src_fd = os.open(src_path, os.O_RDONLY | os.O_NOFOLLOW)",
                    "src_fd = os.open(src_path, os.O_RDONLY)",
                ),
                "O_NOFOLLOW",
            ),
            (
                "missing-protection",
                lambda root: replace_text(
                    root / prepare,
                    "    if _is_boot_compat_path(rel):\n        return True",
                    "    if False:\n        return True",
                ),
                "does not call _is_boot_compat_path",
            ),
            (
                "missing-report-field",
                lambda root: replace_text(
                    root / prepare,
                    "    boot_compat_files_written: int = 0",
                    "    boot_compat_written_removed: int = 0",
                ),
                "PrepareReport lacks boot_compat_files_written",
            ),
            (
                "missing-print-line",
                lambda root: replace_text(
                    root / prepare,
                    '"  boot-compat (%s): written=%d unchanged=%d"',
                    '"  boot-compat summary %s %d %d"',
                ),
                "print_report lacks boot-compat written/unchanged line",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_run15_rejects_incomplete_boot_compat_tests(self) -> None:
        tests_file = "tests/test_ramdisk_tools.py"
        cases = (
            (
                "missing-test-file",
                lambda root: (root / tests_file).unlink(),
                "run-15 boot-compat tests incomplete: missing "
                "tests/test_ramdisk_tools.py",
            ),
            (
                "missing-print-line-coverage",
                lambda root: replace_text(
                    root / tests_file,
                    "boot-compat (system/lib64/boot-compat): "
                    "written=2 unchanged=0",
                    "boot-compat changed output",
                ),
                "missing coverage of boot-compat "
                "(system/lib64/boot-compat): written=2 unchanged=0",
            ),
            (
                "missing-prepare-error-coverage",
                lambda root: replace_text(
                    root / tests_file, "PrepareError", "OtherError"
                ),
                "missing coverage of PrepareError",
            ),
            (
                "no-covering-test-function",
                lambda root: replace_text(
                    root / tests_file, "self.assert", "self.check_"
                ),
                "no test function covers boot-compat",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_run15_rejects_boot_rc_errors(self) -> None:
        rc = (
            "recovery/root/system/etc/init/"
            "android.hardware.boot@1.2-service.rc"
        )
        aidl_rc = (
            "recovery/root/system/etc/init/"
            "android.hardware.boot-service.default_recovery.rc"
        )
        expected_setenv = (
            "    setenv LD_LIBRARY_PATH /system/lib64/boot-compat:"
            "/vendor/lib64:/vendor/lib:/system/lib64:/system/lib64/hw:"
            "/system/lib:/sbin\n"
        )

        def move_setenv_to_on(root: Path) -> None:
            path = root / rc
            text = path.read_text(encoding="utf-8")
            if expected_setenv not in text:
                raise AssertionError("setenv line not found")
            path.write_text(
                "on fs\n" + expected_setenv + text.replace(expected_setenv, ""),
                encoding="utf-8",
            )

        def duplicate_setenv(root: Path) -> None:
            path = root / rc
            text = path.read_text(encoding="utf-8")
            if expected_setenv not in text:
                raise AssertionError("setenv line not found")
            path.write_text(
                text.replace(
                    expected_setenv,
                    expected_setenv
                    + "    setenv LD_LIBRARY_PATH /system/lib64\n",
                ),
                encoding="utf-8",
            )

        cases = (
            (
                "missing-rc",
                lambda root: (root / rc).unlink(),
                "missing " + rc,
            ),
            (
                "wrong-service-name",
                lambda root: replace_text(
                    root / rc, "service boot-hal-1-2 ", "service boot-hal-1-1 "
                ),
                "service name",
            ),
            (
                "wrong-service-binary",
                lambda root: replace_text(
                    root / rc,
                    "/system/bin/vendor.sprd.hardware.boot@1.2-service",
                    "/system/bin/vendor.sprd.hardware.boot@1.1-service",
                ),
                "binary",
            ),
            (
                "missing-interface",
                lambda root: remove_lines(root / rc, "@1.1::IBootControl"),
                "interfaces",
            ),
            (
                "wrong-interface",
                lambda root: replace_text(
                    root / rc,
                    "android.hardware.boot@1.0::IBootControl",
                    "android.hardware.boot@1.0::IOtherControl",
                ),
                "interfaces",
            ),
            (
                "extra-interface",
                lambda root: replace_text(
                    root / rc,
                    "    interface android.hardware.boot@1.2::"
                    "IBootControl default\n",
                    "    interface android.hardware.boot@1.2::"
                    "IBootControl default\n"
                    "    interface android.hardware.boot@1.3::"
                    "IBootControl default\n",
                ),
                "interfaces",
            ),
            (
                "service-enabled",
                lambda root: replace_text(
                    root / rc, "    disabled\n", "    # disabled\n"
                ),
                "must be disabled",
            ),
            (
                "missing-seclabel",
                lambda root: remove_lines(root / rc, "seclabel"),
                "seclabel options",
            ),
            (
                "wrong-seclabel",
                lambda root: replace_text(
                    root / rc,
                    "seclabel u:r:recovery:s0",
                    "seclabel u:r:hal_boot_default:s0",
                ),
                "seclabel options",
            ),
            (
                "missing-user",
                lambda root: remove_lines(root / rc, "user root"),
                "user options",
            ),
            (
                "wrong-group",
                lambda root: replace_text(
                    root / rc, "group root", "group system"
                ),
                "group options",
            ),
            (
                "missing-setenv",
                lambda root: remove_lines(root / rc, "setenv"),
                "LD_LIBRARY_PATH options",
            ),
            (
                "wrong-ld-order",
                lambda root: replace_text(
                    root / rc,
                    "/system/lib64/boot-compat:/vendor/lib64:",
                    "/system/lib64:/vendor/lib64:"
                    "/system/lib64/boot-compat:",
                ),
                "LD_LIBRARY_PATH options",
            ),
            (
                "wrong-ld-options",
                lambda root: replace_text(
                    root / rc, ":/system/lib:/sbin", ":/system/lib"
                ),
                "LD_LIBRARY_PATH options",
            ),
            (
                "setenv-outside-service",
                move_setenv_to_on,
                "outside service",
            ),
            (
                "duplicate-setenv",
                duplicate_setenv,
                "LD_LIBRARY_PATH options",
            ),
            (
                "aidl-boot-enabled",
                lambda root: replace_text(
                    root / aidl_rc, "    disabled\n", "    # disabled\n"
                ),
                "AIDL boot service vendor.boot-default is not disabled",
            ),
            (
                "committed-compat-lib",
                lambda root: write_file(
                    root / "recovery/root/system/lib64/boot-compat/libc++.so",
                    "fake\n",
                ),
                "must not commit binary boot-compat libs",
            ),
            (
                "committed-global-libbase",
                lambda root: write_file(
                    root / "recovery/root/system/lib64/libbase.so",
                    "fake\n",
                ),
                "must not add global",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_run15_rejects_missing_or_incomplete_audit_section_18(self) -> None:
        audit = "recovery/OVERLAY_AUDIT.md"
        heading = "## 18. Run-15 boot HAL compatibility libraries"
        cases = (
            (
                "missing-audit",
                lambda root: (root / audit).unlink(),
                "run-15 audit missing",
            ),
            (
                "missing-section-18",
                lambda root: replace_text(
                    root / audit, heading, "## 18. Run-15 other"
                ),
                "run-15 audit section 18 missing or mistitled",
            ),
            (
                "missing-verbose-abort",
                lambda root: replace_text(
                    root / audit,
                    "__libcpp_verbose_abort",
                    "__libcpp_removed",
                ),
                "run-15 audit section 18 is incomplete",
            ),
            (
                "missing-stock-hash",
                lambda root: replace_text(
                    root / audit,
                    "794eb8fafd7be35da3725e9ec0b15189c6f4f2544f5b78"
                    "afd8a647dde5b69195",
                    "0" * 64,
                ),
                "run-15 audit section 18 is incomplete",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_run15_rejects_missing_build_wiring_or_default(self) -> None:
        build = "ci/build_orangefox.sh"
        cases = (
            (
                "missing-build-script",
                lambda root: (root / build).unlink(),
                "run-15 build wiring missing",
            ),
            (
                "missing-overlay-summary",
                lambda root: replace_text(
                    root / build,
                    "run15_boot_hal_overlay",
                    "run15_marker_removed",
                ),
                "run15_boot_hal_overlay:",
            ),
            (
                "missing-compat-verify-summary",
                lambda root: replace_text(
                    root / build,
                    "run15_boot_hal_compat_verify",
                    "run15_verify_removed",
                ),
                "run15_boot_hal_compat_verify:",
            ),
            (
                "missing-verify-stage",
                lambda root: replace_text(
                    root / build,
                    "verify_run15_stage",
                    "verify_other_stage",
                ),
                "verify_run15_stage",
            ),
            (
                "missing-stock-hash",
                lambda root: replace_text(
                    root / build,
                    "794eb8fafd7be35da3725e9ec0b15189c6f4f2544f5b78"
                    "afd8a647dde5b69195",
                    "0" * 64,
                ),
                "794eb8fafd7be35da3725e9ec0b15189c6f4f2544f5b78"
                "afd8a647dde5b69195",
            ),
            (
                "missing-elf-marker",
                lambda root: replace_text(
                    root / build, "\\x7fELF", "ELF"
                ),
                "\\x7fELF",
            ),
            (
                "run-number-default-14",
                lambda root: replace_text(
                    root / build,
                    'RUN_NUMBER="${RUN_NUMBER:-16}"',
                    'RUN_NUMBER="${RUN_NUMBER:-14}"',
                ),
                "RUN_NUMBER default 16",
            ),
        )
        self.assertMutationFails(cases, "")


class ValidateStaticRun16BootHalTests(Run11ValidatorTestCase):
    FIXTURE_FILES = (
        "recovery/root/system/bin/vendor.sprd.hardware.boot@1.2-service",
        "recovery/root/system/etc/init/"
        "android.hardware.boot@1.2-service.rc",
        "recovery/root/system/etc/init/"
        "android.hardware.boot-service.default_recovery.rc",
        "recovery/root/system/etc/init/"
        "vendor.sprd.hardware.boot-service.default_recovery.rc",
        "recovery/root/vendor/etc/selinux/vendor_hwservice_contexts",
        "recovery/OVERLAY_AUDIT.md",
        "ci/build_orangefox.sh",
        ".github/workflows/build-orangefox.yml",
    )
    CHECK = "check_run16_boot_hal_provider"
    WRAPPER = (
        "recovery/root/system/bin/"
        "vendor.sprd.hardware.boot@1.2-service"
    )
    RC = (
        "recovery/root/system/etc/init/"
        "android.hardware.boot@1.2-service.rc"
    )
    HWSVC = (
        "recovery/root/vendor/etc/selinux/"
        "vendor_hwservice_contexts"
    )

    def test_run16_boot_hal_provider_valid_fixture_passes(self) -> None:
        self.assertCheckPasses(self.root)

    def test_run16_rejects_wrapper_errors(self) -> None:
        wrapper = self.WRAPPER

        def make_symlink(root: Path) -> None:
            path = root / wrapper
            path.unlink()
            path.symlink_to("missing-target")

        cases = (
            (
                "missing-wrapper",
                lambda root: (root / wrapper).unlink(),
                "run-16 boot wrapper validation failed: missing wrapper",
            ),
            (
                "wrong-wrapper-mode",
                lambda root: (root / wrapper).chmod(0o644),
                "mode 0644, expected 0755",
            ),
            (
                "non-elf-wrapper",
                lambda root: (root / wrapper).write_bytes(b"not elf\n"),
                "is not ELF",
            ),
            (
                "wrong-wrapper-sha",
                lambda root: (root / wrapper).write_bytes(
                    (root / wrapper).read_bytes() + b"x"
                ),
                "SHA-256",
            ),
            (
                "symlink-wrapper",
                make_symlink,
                "must be a regular non-symlink file",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_run16_rejects_rc_errors(self) -> None:
        rc = self.RC
        aidl_rc = (
            "recovery/root/system/etc/init/"
            "android.hardware.boot-service.default_recovery.rc"
        )
        cases = (
            (
                "old-aosp-binary",
                lambda root: replace_text(
                    root / rc,
                    "/system/bin/vendor.sprd.hardware.boot@1.2-service",
                    "/system/bin/android.hardware.boot@1.2-service",
                ),
                "binary",
            ),
            (
                "ld-missing-hw-dir",
                lambda root: replace_text(
                    root / rc,
                    "/system/lib64:/system/lib64/hw:/system/lib:",
                    "/system/lib64:/system/lib:",
                ),
                "setenv options",
            ),
            (
                "service-enabled",
                lambda root: replace_text(
                    root / rc, "    disabled\n", "    # disabled\n"
                ),
                "must be disabled",
            ),
            (
                "aidl-boot-enabled",
                lambda root: replace_text(
                    root / aidl_rc, "    disabled\n", "    # disabled\n"
                ),
                "AIDL boot service vendor.boot-default is not disabled",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_run16_rejects_hwservice_contexts_errors(self) -> None:
        hwsvc = self.HWSVC
        cases = (
            (
                "missing-hwsvc",
                lambda root: (root / hwsvc).unlink(),
                "run-16 vendor_hwservice_contexts validation failed: missing",
            ),
            (
                "wrong-hwsvc-fqname",
                lambda root: replace_text(
                    root / hwsvc,
                    "vendor.sprd.hardware.boot::IBootControl",
                    "vendor.example.boot::IBootControl",
                ),
                "unexpected active mapping fqname",
            ),
            (
                "wrong-hwsvc-context",
                lambda root: replace_text(
                    root / hwsvc,
                    "u:object_r:hal_bootctl_hwservice:s0",
                    "u:object_r:hal_bootctl_service:s0",
                ),
                "expected u:object_r:hal_bootctl_hwservice:s0",
            ),
            (
                "extra-hwsvc-mapping",
                lambda root: append_text(
                    root / hwsvc,
                    "vendor.example.foo::IFoo u:object_r:foo_hwservice:s0\n",
                ),
                "exactly one active mapping",
            ),
            (
                "hwsvc-comment",
                lambda root: append_text(root / hwsvc, "# run-16 label\n"),
                "must not contain comments",
            ),
            (
                "wrong-hwsvc-mode",
                lambda root: (root / hwsvc).chmod(0o600),
                "mode 0600, expected 0644",
            ),
            (
                "hwsvc-no-newline",
                lambda root: (root / hwsvc).write_text(
                    (root / hwsvc).read_text().rstrip("\n"),
                    encoding="utf-8",
                ),
                "newline-terminated",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_run16_rejects_missing_or_incomplete_audit_section_19(self) -> None:
        audit = "recovery/OVERLAY_AUDIT.md"
        heading = "## 19. Run-16 stock SPRD HIDL boot wrapper"
        cases = (
            (
                "missing-audit",
                lambda root: (root / audit).unlink(),
                "run-16 audit missing",
            ),
            (
                "missing-section-19",
                lambda root: replace_text(
                    root / audit, heading, "## 19. Run-16 other"
                ),
                "run-16 audit section 19 missing or mistitled",
            ),
            (
                "missing-unresolved-term",
                lambda root: replace_text(
                    root / audit, "0 unresolved", "zero unresolved"
                ),
                "run-16 audit section 19 is incomplete",
            ),
            (
                "missing-wrapper-hash",
                lambda root: replace_text(
                    root / audit,
                    "691e74eea0e34065e81650b0ca2bf12862a2310b1ba0d0c6daa126b11ec7e368",
                    "0" * 64,
                ),
                "run-16 audit section 19 is incomplete",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_run16_rejects_build_wiring_errors(self) -> None:
        build = "ci/build_orangefox.sh"
        cases = (
            (
                "missing-build-script",
                lambda root: (root / build).unlink(),
                "run-16 build wiring invalid: missing ci/build_orangefox.sh",
            ),
            (
                "wrong-default-15",
                lambda root: replace_text(
                    root / build,
                    'RUN_NUMBER="${RUN_NUMBER:-16}"',
                    'RUN_NUMBER="${RUN_NUMBER:-15}"',
                ),
                "RUN_NUMBER default 16",
            ),
            (
                "missing-verify-run16-stage",
                lambda root: replace_text(
                    root / build,
                    "verify_run16_stage",
                    "verify_run16_removed",
                ),
                "verify_run16_stage",
            ),
            (
                "missing-run16-status",
                lambda root: replace_text(
                    root / build, "RUN16_STATUS", "RUN16_OTHER"
                ),
                "RUN16_STATUS",
            ),
            (
                "missing-run16-result",
                lambda root: replace_text(
                    root / build, "RUN16_RESULT", "RUN16_OTHER"
                ),
                "RUN16_RESULT",
            ),
            (
                "missing-run16-provider-summary",
                lambda root: replace_text(
                    root / build,
                    "run16_boot_hal_provider:",
                    "run16_provider_removed:",
                ),
                "run16_boot_hal_provider:",
            ),
            (
                "missing-wrapper-sha",
                lambda root: replace_text(
                    root / build,
                    "691e74eea0e34065e81650b0ca2bf12862a2310b1ba0d0c6daa126b11ec7e368",
                    "0" * 64,
                ),
                "691e74eea0e34065e81650b0ca2bf12862a2310b1ba0d0c6daa126b11ec7e368",
            ),
            (
                "missing-hwservice-marker",
                lambda root: replace_text(
                    root / build,
                    "vendor_hwservice_contexts",
                    "vendor_hwservice_file",
                ),
                "vendor_hwservice_contexts",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_run16_rejects_github_workflow_errors(self) -> None:
        workflow = ".github/workflows/build-orangefox.yml"
        cases = (
            (
                "wrong-workflow-run-number",
                lambda root: replace_text(
                    root / workflow,
                    'RUN_NUMBER: "16"',
                    'RUN_NUMBER: "15"',
                ),
                'must define RUN_NUMBER: "16"',
            ),
            (
                "missing-wrapper-sha",
                lambda root: replace_text(
                    root / workflow,
                    "691e74eea0e34065e81650b0ca2bf12862a2310b1ba0d0c6daa126b11ec7e368",
                    "0" * 64,
                ),
                "workflow payload verification missing "
                "691e74eea0e34065e81650b0ca2bf12862a2310b1ba0d0c6daa126b11ec7e368",
            ),
            (
                "missing-hwservice-label",
                lambda root: replace_text(
                    root / workflow,
                    "hal_bootctl_hwservice",
                    "hal_bootctl_other",
                ),
                "workflow payload verification missing hal_bootctl_hwservice",
            ),
            (
                "missing-boot-impl",
                lambda root: replace_text(
                    root / workflow,
                    "android.hardware.boot@1.0-impl-1.2.so",
                    "android.hardware.boot@1.0-impl-other.so",
                ),
                "workflow payload verification missing "
                "android.hardware.boot@1.0-impl-1.2.so",
            ),
        )
        self.assertMutationFails(cases, "")


class ValidateStaticBatteryConfigTests(Run11ValidatorTestCase):
    FIXTURE_FILES = ("BoardConfig.mk", "fox_RMX3834.mk")
    CHECK = "check_battery_config"

    def test_battery_config_valid_fixture_passes(self) -> None:
        self.assertCheckPasses(self.root)

    def test_battery_config_rejects_missing_or_wrong_legacy_flag(self) -> None:
        board = "BoardConfig.mk"
        cases = (
            (
                "missing-flag",
                lambda root: remove_lines(
                    root / board, "TW_USE_LEGACY_BATTERY_SERVICES"
                ),
                "TW_USE_LEGACY_BATTERY_SERVICES is not set",
            ),
            (
                "wrong-flag",
                lambda root: replace_text(
                    root / board,
                    "TW_USE_LEGACY_BATTERY_SERVICES := true",
                    "TW_USE_LEGACY_BATTERY_SERVICES := false",
                ),
                "TW_USE_LEGACY_BATTERY_SERVICES expected 'true'",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_battery_config_rejects_sc27xx_fgu_custom_path(self) -> None:
        cases = (
            (
                "custom-sc27xx-fgu",
                lambda root: append_text(
                    root / "BoardConfig.mk",
                    '\nTW_CUSTOM_BATTERY_PATH := '
                    '"/sys/class/power_supply/sc27xx-fgu"\n',
                ),
                "must not point at sc27xx-fgu",
            ),
        )
        self.assertMutationFails(cases, "")


class ValidateStaticTorchFlashlightTests(Run11ValidatorTestCase):
    FIXTURE_FILES = (
        "tools/patch_flashlight.py",
        "tests/test_patch_flashlight.py",
        "fox_RMX3834.mk",
        "ci/build_orangefox.sh",
        ".github/workflows/build-orangefox.yml",
    )
    CHECK = "check_torch_flashlight_patch"

    def test_torch_flashlight_valid_fixture_passes(self) -> None:
        self.assertCheckPasses(self.root)

    def test_torch_flashlight_rejects_tool_and_test_errors(self) -> None:
        tool = "tools/patch_flashlight.py"
        tests = "tests/test_patch_flashlight.py"
        cases = (
            (
                "missing-tool",
                lambda root: (root / tool).unlink(),
                "torch patch tool missing: tools/patch_flashlight.py",
            ),
            (
                "missing-tool-marker",
                lambda root: replace_text(
                    root / tool,
                    "0x0012",
                    "0x0099",
                ),
                "missing torch protocol marker(s)",
            ),
            (
                "syntax-error-tool",
                lambda root: append_text(root / tool, "\nif True print('x')\n"),
                "has a Python syntax error",
            ),
            (
                "missing-tests",
                lambda root: (root / tests).unlink(),
                "torch patch tests missing: tests/test_patch_flashlight.py",
            ),
            (
                "missing-test-coverage",
                lambda root: replace_text(
                    root / tests,
                    "origin/fox_12.1:gui/action.cpp",
                    "upstream action.cpp",
                ),
                "lacks coverage marker(s): origin/fox_12.1:gui/action.cpp",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_torch_flashlight_rejects_makefile_config_errors(self) -> None:
        fox = "fox_RMX3834.mk"
        cases = (
            (
                "flashlight-disabled",
                lambda root: replace_text(
                    root / fox,
                    "OF_FLASHLIGHT_ENABLE := 1",
                    "OF_FLASHLIGHT_ENABLE := 0",
                ),
                "must configure OF_FLASHLIGHT_ENABLE := 1",
            ),
            (
                "wrong-marker-path",
                lambda root: replace_text(
                    root / fox,
                    "OF_FL_PATH1 := /sys/devices/virtual/misc/sprd_flash/test",
                    "OF_FL_PATH1 := /sys/class/leds/flashlight",
                ),
                "must set OF_FL_PATH1 := "
                "/sys/devices/virtual/misc/sprd_flash/test",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_torch_flashlight_rejects_build_wiring_errors(self) -> None:
        build = "ci/build_orangefox.sh"
        cases = (
            (
                "missing-build-script",
                lambda root: (root / build).unlink(),
                "torch patch build wiring missing: ci/build_orangefox.sh",
            ),
            (
                "missing-patch-call-order",
                lambda root: replace_text(
                    root / build,
                    "  patch_graphics_drm\n"
                    "  patch_fox_theme\n"
                    "  patch_flashlight\n"
                    "  prepare_workspace_stubs",
                    "  patch_graphics_drm\n"
                    "  patch_fox_theme\n"
                    "  prepare_workspace_stubs",
                ),
                "patch_flashlight called after sync and before build",
            ),
            (
                "missing-marker-check",
                lambda root: replace_text(
                    root / build,
                    "static int sprd_flashlight_write(",
                    "static int sprd_flashlight_missing(",
                ),
                "static int sprd_flashlight_write(",
            ),
            (
                "missing-artifact",
                lambda root: replace_text(
                    root / build,
                    "FLASHLIGHT_PATCHED.txt",
                    "FLASHLIGHT_OTHER.txt",
                ),
                "FLASHLIGHT_PATCHED.txt",
            ),
            (
                "missing-summary",
                lambda root: replace_text(
                    root / build,
                    "torch_flashlight_patch:",
                    "torch_other:",
                ),
                "torch_flashlight_patch",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_torch_flashlight_rejects_github_workflow_errors(self) -> None:
        workflow = ".github/workflows/build-orangefox.yml"
        cases = (
            (
                "missing-workflow",
                lambda root: (root / workflow).unlink(),
                "torch patch GitHub workflow missing: "
                ".github/workflows/build-orangefox.yml",
            ),
            (
                "missing-apply-step",
                lambda root: replace_text(
                    root / workflow,
                    "Apply audited RMX3834 flashlight gui/action.cpp patch",
                    "Apply other patch",
                ),
                "Apply audited RMX3834 flashlight gui/action.cpp patch",
            ),
            (
                "missing-workflow-artifact",
                lambda root: replace_text(
                    root / workflow,
                    "FLASHLIGHT_PATCHED.txt",
                    "FLASHLIGHT_OTHER.txt",
                ),
                "FLASHLIGHT_PATCHED.txt",
            ),
            (
                "missing-workflow-marker",
                lambda root: replace_text(
                    root / workflow,
                    'value = "0x0012\\n"',
                    'value = "0x0012"',
                ),
                "0x0012",
            ),
        )
        self.assertMutationFails(cases, "")


class ValidateStaticFastbootUdcRetryTests(Run11ValidatorTestCase):
    FIXTURE_FILES = (
        "recovery/root/system/bin/rmx3834-usb-fastboot-bind.sh",
        "recovery/root/init.recovery.usb.rc",
        "tests/test_fastboot_bind_helper.py",
    )
    CHECK = "check_fastboot_udc_retry"

    def test_fastboot_udc_retry_valid_fixture_passes(self) -> None:
        self.assertCheckPasses(self.root)

    def test_fastboot_udc_retry_rejects_helper_errors(self) -> None:
        helper = "recovery/root/system/bin/rmx3834-usb-fastboot-bind.sh"
        cases = (
            (
                "missing-helper",
                lambda root: (root / helper).unlink(),
                "fastboot UDC retry helper missing: %s" % helper,
            ),
            (
                "non-executable-helper",
                lambda root: os.chmod(root / helper, 0o644),
                "%s is not executable" % helper,
            ),
            (
                "missing-bounded-retry-marker",
                lambda root: replace_text(
                    root / helper,
                    "MAX_ATTEMPTS=50",
                    "MAX_ATTEMPTS=99",
                ),
                "missing/forbidden marker(s): MAX_ATTEMPTS=50",
            ),
            (
                "hardcoded-controller",
                lambda root: append_text(
                    root / helper, "\n# musb-hdrc.1.auto\n"
                ),
                "hardcoded musb-hdrc controller",
            ),
            (
                "legacy-android-usb",
                lambda root: append_text(
                    root / helper, "\n# /sys/class/android_usb/android0\n"
                ),
                "legacy android_usb path",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_fastboot_udc_retry_rejects_rc_trigger_errors(self) -> None:
        rc = "recovery/root/init.recovery.usb.rc"
        cases = (
            (
                "missing-rc",
                lambda root: (root / rc).unlink(),
                "fastboot UDC retry trigger rc missing: %s" % rc,
            ),
            (
                "missing-ffs-ready-trigger",
                lambda root: replace_text(
                    root / rc,
                    "property:sys.usb.state=fastboot && "
                    "property:sys.usb.config=fastboot && "
                    "property:sys.usb.ffs.ready=1 && "
                    "property:sys.usb.configfs=1",
                    "property:sys.usb.state=fastboot && "
                    "property:sys.usb.config=fastboot && "
                    "property:sys.usb.configfs=1",
                ),
                "service/trigger invalid",
            ),
            (
                "missing-disabled-option",
                lambda root: replace_text(
                    root / rc, "\n    disabled\n", "\n"
                ),
                "missing service option 'disabled'",
            ),
            (
                "missing-start",
                lambda root: replace_text(
                    root / rc,
                    "    start rmx3834-usb-fastboot-bind",
                    "    # start removed",
                ),
                "expected exactly one 'start rmx3834-usb-fastboot-bind'",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_fastboot_udc_retry_rejects_test_coverage_errors(self) -> None:
        tests = "tests/test_fastboot_bind_helper.py"
        cases = (
            (
                "missing-tests",
                lambda root: (root / tests).unlink(),
                "fastboot helper tests missing: %s" % tests,
            ),
            (
                "missing-coverage-marker",
                lambda root: replace_text(
                    root / tests,
                    "test_helper_script_contract",
                    "test_helper_other",
                ),
                "lacks fastboot helper coverage marker(s): "
                "test_helper_script_contract",
            ),
        )
        self.assertMutationFails(cases, "")


class ValidateStaticFastbootHealthServiceTests(Run11ValidatorTestCase):
    FIXTURE_FILES = (
        "recovery/root/init.recovery.usb.rc",
        "tests/test_fastboot_health_service.py",
    )
    CHECK = "check_fastboot_health_service"

    def test_fastboot_health_service_valid_fixture_passes(self) -> None:
        self.assertCheckPasses(self.root)

    def test_fastboot_health_service_rejects_rc_errors(self) -> None:
        rc = "recovery/root/init.recovery.usb.rc"
        service_header = (
            "service rmx3834-health-hal-2-0 "
            "/system/bin/android.hardware.health@2.0-service"
        )
        cases = (
            (
                "missing-rc",
                lambda root: (root / rc).unlink(),
                "fastboot health service rc missing: %s" % rc,
            ),
            (
                "missing-service-header",
                lambda root: replace_text(
                    root / rc, service_header, "# service removed"
                ),
                "expected exactly one '%s'" % service_header,
            ),
            (
                "missing-disabled-option",
                lambda root: replace_text(
                    root / rc,
                    "    file /dev/kmsg w\n"
                    "    seclabel u:r:recovery:s0\n"
                    "    disabled\n",
                    "    file /dev/kmsg w\n"
                    "    seclabel u:r:recovery:s0\n",
                ),
                "missing/duplicate health service option 'disabled'",
            ),
            (
                "duplicate-service-definition",
                lambda root: append_text(
                    root / rc,
                    "\nservice health-hal-2-0 "
                    "/system/bin/android.hardware.health@2.0-service\n"
                    "    disabled\n",
                ),
                "expected exactly one unique health@2.0 service definition",
            ),
            (
                "missing-trigger",
                lambda root: remove_lines(
                    root / rc, "on property:sys.usb.config=fastboot"
                ),
                "expected exactly one 'on property:sys.usb.config=fastboot'",
            ),
            (
                "missing-start",
                lambda root: remove_lines(
                    root / rc, "    start rmx3834-health-hal-2-0"
                ),
                "block to contain only 'start rmx3834-health-hal-2-0'",
            ),
            (
                "extra-boot-start",
                lambda root: append_text(
                    root / rc,
                    "\non boot\n    start rmx3834-health-hal-2-0\n",
                ),
                "expected exactly one 'start rmx3834-health-hal-2-0'",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_fastboot_health_service_rejects_test_coverage_errors(self) -> None:
        tests = "tests/test_fastboot_health_service.py"
        cases = (
            (
                "missing-tests",
                lambda root: (root / tests).unlink(),
                "fastboot health service tests missing: %s" % tests,
            ),
            (
                "missing-coverage-marker",
                lambda root: replace_text(
                    root / tests,
                    "test_health_service_fastboot_only_trigger_scoping",
                    "test_health_other",
                ),
                "lacks fastboot health service coverage marker(s): "
                "test_health_service_fastboot_only_trigger_scoping",
            ),
        )
        self.assertMutationFails(cases, "")


class ValidateStaticFbeKeyringTriggerTests(Run11ValidatorTestCase):
    FIXTURE_FILES = (
        "recovery/root/init.recovery.common.rc",
        "tests/test_fbe_keyring_trigger.py",
    )
    CHECK = "check_fbe_keyring_trigger"

    def test_fbe_keyring_valid_fixture_passes(self) -> None:
        self.assertCheckPasses(self.root)

    def test_fbe_keyring_rejects_trigger_errors(self) -> None:
        rc = "recovery/root/init.recovery.common.rc"
        trigger = (
            "on property:ro.crypto.state=encrypted && "
            "property:ro.crypto.type=file"
        )
        block = (
            "\n# FBE keyring: fire only after recovery has written ro.crypto.state "
            "and\n"
            "# ro.crypto.type=file. The install_keyring wrapper then creates the "
            "shared\n"
            '# "fscrypt" session keyring without filling either crypto property '
            "itself.\n"
            "%s\n"
            "    install_keyring\n" % trigger
        )

        def remove_deferred_trigger(root: Path) -> None:
            path = root / rc
            text = path.read_text(encoding="utf-8")
            if block not in text:
                raise AssertionError("deferred trigger block not found")
            path.write_text(text.replace(block, "", 1), encoding="utf-8")

        def remove_trailing_newline(root: Path) -> None:
            path = root / rc
            text = path.read_text(encoding="utf-8")
            path.write_text(text.rstrip("\n"), encoding="utf-8")

        cases = (
            (
                "missing-defer-trigger",
                remove_deferred_trigger,
                "missing deferred FBE keyring trigger",
            ),
            (
                "early-on-init-install-keyring",
                lambda root: append_text(
                    root / rc, "\non init\n    install_keyring\n"
                ),
                "found under 'on init'",
            ),
            (
                "duplicate-install-keyring",
                lambda root: replace_text(
                    root / rc,
                    "%s\n    install_keyring\n" % trigger,
                    "%s\n    install_keyring\n    install_keyring\n" % trigger,
                ),
                "expected exactly one active 'install_keyring'",
            ),
            (
                "wrong-trigger-guard",
                lambda root: replace_text(
                    root / rc,
                    trigger,
                    "on property:ro.crypto.type=file",
                ),
                "wrong FBE keyring trigger guard",
            ),
            (
                "early-setprop-ro-crypto-state",
                lambda root: append_text(
                    root / rc, "\non init\n    setprop ro.crypto.state encrypted\n"
                ),
                "early setprop of ro.crypto.state/type is forbidden",
            ),
            (
                "early-setprop-ro-crypto-type",
                lambda root: append_text(
                    root / rc, "\non init\n    setprop ro.crypto.type file\n"
                ),
                "early setprop of ro.crypto.state/type is forbidden",
            ),
            (
                "missing-trailing-newline",
                remove_trailing_newline,
                "must end with a trailing newline",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_fbe_keyring_rejects_test_coverage_errors(self) -> None:
        tests = "tests/test_fbe_keyring_trigger.py"
        cases = (
            (
                "missing-tests",
                lambda root: (root / tests).unlink(),
                "FBE keyring trigger tests missing: %s" % tests,
            ),
            (
                "missing-coverage-marker",
                lambda root: replace_text(
                    root / tests,
                    "test_deferred_trigger_exact_and_sole_action",
                    "test_other",
                ),
                "lacks FBE keyring trigger coverage marker(s): "
                "test_deferred_trigger_exact_and_sole_action",
            ),
        )
        self.assertMutationFails(cases, "")


class ValidateStaticStage1TsupplicantAdditionalTests(Run11ValidatorTestCase):
    FIXTURE_FILES = (
        "recovery/root/vendor/bin/tsupplicant",
        "recovery/root/vendor/firmware/gatekeeper.elf",
        "recovery/root/vendor/etc/init/tsupplicant.rc",
        "recovery/root/vendor/etc/init/"
        "android.hardware.gatekeeper@1.0-service.trusty.rc",
        "recovery/root/vendor/bin/sprdstorageproxyd",
        "recovery/root/vendor/etc/init/storageproxyd_recovery.rc",
        "recovery/root/system/bin/rmx3834-prodnv-setup.sh",
        "recovery/root/init.recovery.ums9230_hulk.rc",
        "recovery/root/init.recovery.common.rc",
        "tests/test_tsupplicant_closure.py",
        "recovery/OVERLAY_AUDIT.md",
        "README.md",
        "AGENTS.md",
        "ci/build_orangefox.sh",
        ".github/workflows/build-orangefox.yml",
    )
    CHECK = "check_stage1_tsupplicant_closure"
    TS = "recovery/root/vendor/bin/tsupplicant"
    TA = "recovery/root/vendor/firmware/gatekeeper.elf"
    RC = "recovery/root/vendor/etc/init/tsupplicant.rc"
    GK_RC = (
        "recovery/root/vendor/etc/init/"
        "android.hardware.gatekeeper@1.0-service.trusty.rc"
    )
    BOARD = "recovery/root/init.recovery.ums9230_hulk.rc"
    COMMON = "recovery/root/init.recovery.common.rc"

    def test_stage1_valid_fixture_passes(self) -> None:
        self.assertCheckPasses(self.root)

    def test_stage1_rejects_artifact_errors(self) -> None:
        ts = self.TS
        ta = self.TA

        def rewrite(rel: str, transform) -> Callable[[Path], None]:
            def mutate(root: Path) -> None:
                path = root / rel
                path.write_bytes(transform(path.read_bytes()))
            return mutate

        cases = (
            (
                "missing-tsupplicant",
                lambda root: (root / ts).unlink(),
                "missing stock tsupplicant",
            ),
            (
                "tsupplicant-wrong-mode",
                lambda root: os.chmod(root / ts, 0o644),
                "mode 0644, expected 0755",
            ),
            (
                "tsupplicant-extra-byte",
                rewrite(ts, lambda data: data + b"X"),
                "size 11233, expected 11232",
            ),
            (
                "tsupplicant-not-elf",
                rewrite(ts, lambda data: b"NOPE" + data[4:]),
                "is not ELF",
            ),
            (
                "gatekeeper-ta-missing",
                lambda root: (root / ta).unlink(),
                "missing whole ASTO gatekeeper.elf",
            ),
            (
                "gatekeeper-ta-bare-elf",
                rewrite(ta, lambda data: data[0x30:]),
                "size 90400, expected 90448 (whole ASTO, not bare ELF)",
            ),
            (
                "gatekeeper-ta-wrong-mode",
                lambda root: os.chmod(root / ta, 0o755),
                "mode 0755, expected 0644",
            ),
            (
                "gatekeeper-ta-bad-magic",
                rewrite(ta, lambda data: b"NOPE" + data[4:]),
                "is not an ASTO container",
            ),
            (
                "gatekeeper-ta-no-embedded-elf",
                rewrite(ta, lambda data: data[:0x30] + b"NOPE" + data[0x34:]),
                "lacks the embedded ELF magic at offset 0x30",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_stage1_rejects_tsupplicant_rc_errors(self) -> None:
        rc = self.RC
        cases = (
            (
                "missing-rc",
                lambda root: (root / rc).unlink(),
                "missing recovery/root/vendor/etc/init/tsupplicant.rc",
            ),
            (
                "missing-comment",
                lambda root: write_file(
                    root / rc,
                    "service vendor.tsupplicant /vendor/bin/tsupplicant "
                    "odm/firmware odm/firmware/fingerprint vendor/firmware\n"
                    "    class core\n"
                    "    user system\n"
                    "    group system\n"
                    "    seclabel u:r:recovery:s0\n",
                ),
                "must include a concise comment explaining the class-core "
                "recovery start",
            ),
            (
                "wrong-service-args",
                lambda root: replace_text(
                    root / rc,
                    "odm/firmware/fingerprint",
                    "odm/firmware/other",
                ),
                "service header",
            ),
            (
                "disabled-option",
                lambda root: append_text(root / rc, "    disabled\n"),
                "must not contain disabled",
            ),
            (
                "oneshot-option",
                lambda root: append_text(root / rc, "    oneshot\n"),
                "must not contain oneshot",
            ),
            (
                "property-trigger",
                lambda root: append_text(
                    root / rc, "\non property:foo=bar\n    start foo\n"
                ),
                "must not define action triggers",
            ),
            (
                "factorytest-marker",
                lambda root: append_text(
                    root / rc, "    factorytest\n"
                ),
                "factorytest",
            ),
            (
                "storage-proxy-marker",
                lambda root: append_text(
                    root / rc, "    storageproxy\n"
                ),
                "must not reference storage proxies",
            ),
            (
                "wrong-seclabel",
                lambda root: replace_text(
                    root / rc,
                    "seclabel u:r:recovery:s0",
                    "seclabel u:r:tee:s0",
                ),
                "options",
            ),
            (
                "extra-service-option",
                lambda root: append_text(root / rc, "    critical\n"),
                "options",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_stage1_rejects_duplicate_services_and_stage2(self) -> None:
        cases = (
            (
                "duplicate-tsupplicant-service",
                lambda root: write_file(
                    root
                    / "recovery/root/vendor/etc/init/duplicate_tsupplicant.rc",
                    "service vendor.tsupplicant /vendor/bin/tsupplicant "
                    "odm/firmware odm/firmware/fingerprint vendor/firmware\n"
                    "    class core\n"
                    "    user system\n"
                    "    group system\n"
                    "    seclabel u:r:recovery:s0\n",
                ),
                "duplicate service name(s): vendor.tsupplicant",
            ),
            (
                "stage2-extra-storage-proxy-file",
                lambda root: write_file(
                    root
                    / "recovery/root/vendor/etc/init/"
                    "storageproxyd_android.rc",
                    "service vendor.nsproxy /vendor/bin/sprdstorageproxyd "
                    "-f ns\n",
                ),
                "forbidden Stage 2 storage proxy path: "
                "recovery/root/vendor/etc/init/storageproxyd_android.rc",
            ),
            (
                "stage2-storage-proxy-rc-unrelated",
                lambda root: write_file(
                    root
                    / "recovery/root/vendor/etc/init/"
                    "storageproxyd_recovery.rc",
                    "service vendor.nsproxy /vendor/bin/sprdstorageproxyd "
                    "-f ns -d /dev/trusty-ipc-dev0\n"
                    "    class core\n"
                    "    disabled\n",
                ),
                "forbidden Stage 2 storage proxy rc",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_stage1_rejects_gatekeeper_board_and_keyring_changes(self) -> None:
        cases = (
            (
                "gatekeeper-class-hal-changed",
                lambda root: replace_text(
                    root / self.GK_RC, "class hal", "class core"
                ),
                "gatekeeper rc must keep class hal",
            ),
            (
                "board-core-after-hal",
                lambda root: replace_text(
                    root / self.BOARD,
                    "    class_start core\n    class_start hal",
                    "    class_start hal\n    class_start core",
                ),
                "board rc must run class_start core before class_start hal",
            ),
            (
                "deferred-keyring-trigger-changed",
                lambda root: replace_text(
                    root / self.COMMON,
                    "on property:ro.crypto.state=encrypted && "
                    "property:ro.crypto.type=file",
                    "on property:ro.crypto.state=encrypted",
                ),
                "deferred install_keyring block changed",
            ),
            (
                "deferred-keyring-action-changed",
                lambda root: replace_text(
                    root / self.COMMON,
                    "    install_keyring\n",
                    "    install_keyring_other\n",
                ),
                "deferred install_keyring block changed",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_stage1_rejects_test_coverage_and_audit_errors(self) -> None:
        tests = "tests/test_tsupplicant_closure.py"
        audit = "recovery/OVERLAY_AUDIT.md"
        heading = "## 20. Stage 1: stock tsupplicant TAM loader closure"
        cases = (
            (
                "missing-tests",
                lambda root: (root / tests).unlink(),
                "Stage 1 closure tests missing: %s" % tests,
            ),
            (
                "missing-test-marker",
                lambda root: replace_text(
                    root / tests,
                    "test_gatekeeper_ta_whole_asto_container",
                    "test_other",
                ),
                "Stage 1 closure tests lack coverage marker(s): "
                "test_gatekeeper_ta_whole_asto_container",
            ),
            (
                "missing-audit-section",
                lambda root: replace_text(root / audit, heading, "## 20. Other"),
                "Stage 1 audit section 20 missing or mistitled",
            ),
            (
                "incomplete-audit-section",
                lambda root: replace_text(
                    root / audit, "fize_sizse is 90448", "size logged"
                ),
                "Stage 1 audit section 20 is incomplete",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_stage1_rejects_docs_build_and_workflow_errors(self) -> None:
        docs = ("README.md", "AGENTS.md")
        build = "ci/build_orangefox.sh"
        workflow = ".github/workflows/build-orangefox.yml"
        cases = (
            (
                "missing-readme-stage1-hash",
                lambda root: replace_text(
                    root / "README.md",
                    "2b9fd66cf8d3e45ac51690ac0d80042c3d79408c9b07e36fd721b063e1c7e343",
                    "0" * 64,
                ),
                "README.md missing Stage 1 marker(s)",
            ),
            (
                "missing-agents-pre-pin-gate",
                lambda root: replace_text(
                    root / "AGENTS.md",
                    "adb -s YOUR_DEVICE_SERIAL shell "
                    "\"ps -A | grep -iE "
                    "'tsupp|storageproxy|gatekeeper|hwservicemanager'\"",
                    "adb shell ps",
                ),
                "AGENTS.md missing Stage 1 marker(s)",
            ),
            (
                "missing-build-script",
                lambda root: (root / build).unlink(),
                "Stage 1 build wiring invalid: missing ci/build_orangefox.sh",
            ),
            (
                "missing-build-summary-marker",
                lambda root: replace_text(
                    root / build, "STAGE1_RESULT", "STAGE1_OTHER"
                ),
                "Stage 1 build wiring invalid: missing marker STAGE1_RESULT",
            ),
            (
                "missing-workflow",
                lambda root: (root / workflow).unlink(),
                "Stage 1 GitHub Actions workflow invalid: missing "
                ".github/workflows/build-orangefox.yml",
            ),
            (
                "missing-workflow-verified-marker",
                lambda root: replace_text(
                    root / workflow,
                    "STAGE1_GATEKEEPER_TAM_PAYLOAD_VERIFIED.txt",
                    "OTHER_PAYLOAD_VERIFIED.txt",
                ),
                "Stage 1 GitHub Actions workflow invalid: workflow payload "
                "verification missing STAGE1_GATEKEEPER_TAM_PAYLOAD_VERIFIED.txt",
            ),
        )
        self.assertMutationFails(cases, "")


class ValidateStaticStage1TsupplicantTests(Run11ValidatorTestCase):
    FIXTURE_FILES = (
        "recovery/root/vendor/bin/tsupplicant",
        "recovery/root/vendor/firmware/gatekeeper.elf",
        "recovery/root/vendor/etc/init/tsupplicant.rc",
        "recovery/root/vendor/etc/init/"
        "android.hardware.gatekeeper@1.0-service.trusty.rc",
        "recovery/root/vendor/bin/sprdstorageproxyd",
        "recovery/root/vendor/etc/init/storageproxyd_recovery.rc",
        "recovery/root/system/bin/rmx3834-prodnv-setup.sh",
        "recovery/root/init.recovery.ums9230_hulk.rc",
        "recovery/root/init.recovery.common.rc",
        "tests/test_tsupplicant_closure.py",
        "recovery/OVERLAY_AUDIT.md",
        "README.md",
        "AGENTS.md",
        "ci/build_orangefox.sh",
        ".github/workflows/build-orangefox.yml",
    )
    CHECK = "check_stage1_tsupplicant_closure"

    def test_stage1_valid_fixture_passes(self) -> None:
        self.assertCheckPasses(self.root)

    def test_stage1_rejects_artifact_errors(self) -> None:
        ts = "recovery/root/vendor/bin/tsupplicant"
        ta = "recovery/root/vendor/firmware/gatekeeper.elf"

        def set_mode(rel: str, mode: int):
            def mutate(root: Path) -> None:
                os.chmod(root / rel, mode)
            return mutate

        def corrupt_ts_magic(root: Path) -> None:
            path = root / ts
            data = bytearray(path.read_bytes())
            data[:4] = b"NOPE"
            path.write_bytes(bytes(data))

        def corrupt_ta_magic(root: Path) -> None:
            path = root / ta
            data = bytearray(path.read_bytes())
            data[:4] = b"NOPE"
            path.write_bytes(bytes(data))

        def corrupt_ta_embedded_elf(root: Path) -> None:
            path = root / ta
            data = bytearray(path.read_bytes())
            data[0x30] = 0
            path.write_bytes(bytes(data))

        cases = (
            (
                "missing-tsupplicant",
                lambda root: (root / ts).unlink(),
                "missing stock tsupplicant",
            ),
            (
                "tsupplicant-wrong-mode",
                set_mode(ts, 0o644),
                "mode 0644, expected 0755",
            ),
            (
                "tsupplicant-wrong-size",
                lambda root: (root / ts).write_bytes(
                    (root / ts).read_bytes() + b"X"
                ),
                "size 11233, expected 11232",
            ),
            (
                "tsupplicant-not-elf",
                corrupt_ts_magic,
                "is not ELF",
            ),
            (
                "missing-gatekeeper-ta",
                lambda root: (root / ta).unlink(),
                "missing whole ASTO gatekeeper.elf",
            ),
            (
                "gatekeeper-ta-wrong-mode",
                set_mode(ta, 0o755),
                "mode 0755, expected 0644",
            ),
            (
                "gatekeeper-ta-bare-elf",
                lambda root: (root / ta).write_bytes(
                    (root / ta).read_bytes()[0x30:]
                ),
                "whole ASTO, not bare ELF",
            ),
            (
                "gatekeeper-ta-wrong-magic",
                corrupt_ta_magic,
                "is not an ASTO container",
            ),
            (
                "gatekeeper-ta-missing-embedded-elf",
                corrupt_ta_embedded_elf,
                "lacks the embedded ELF magic at offset 0x30",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_stage1_rejects_rc_and_duplicate_errors(self) -> None:
        rc = "recovery/root/vendor/etc/init/tsupplicant.rc"

        def remove_comments(root: Path) -> None:
            path = root / rc
            lines = [
                line
                for line in path.read_text(encoding="utf-8").splitlines()
                if not line.lstrip().startswith("#")
            ]
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        def add_duplicate_service(root: Path) -> None:
            write_file(
                root / "recovery/root/vendor/etc/init/duplicate_tsupplicant.rc",
                "service vendor.tsupplicant /vendor/bin/tsupplicant\n"
                "    class core\n",
            )

        cases = (
            (
                "missing-tsupplicant-rc",
                lambda root: (root / rc).unlink(),
                "missing recovery/root/vendor/etc/init/tsupplicant.rc",
            ),
            (
                "wrong-service-args",
                lambda root: replace_text(
                    root / rc,
                    "odm/firmware odm/firmware/fingerprint vendor/firmware",
                    "odm/firmware vendor/firmware",
                ),
                "service header",
            ),
            (
                "add-disabled",
                lambda root: append_text(root / rc, "    disabled\n"),
                "must not contain disabled",
            ),
            (
                "add-oneshot",
                lambda root: append_text(root / rc, "    oneshot\n"),
                "must not contain oneshot",
            ),
            (
                "add-property-trigger",
                lambda root: append_text(
                    root / rc,
                    "on property:vendor.sprd.tsupplicant.enabled=1\n"
                    "    start vendor.tsupplicant\n",
                ),
                "must not define action triggers",
            ),
            (
                "add-storage-proxy-option",
                lambda root: append_text(
                    root / rc, "    setenv STORAGE_PROXY sprdstorageproxyd\n"
                ),
                "must not reference storage proxies",
            ),
            (
                "missing-rc-comment",
                remove_comments,
                "must include a concise comment",
            ),
            (
                "wrong-seclabel",
                lambda root: replace_text(
                    root / rc,
                    "seclabel u:r:recovery:s0",
                    "seclabel u:r:tee:s0",
                ),
                "options",
            ),
            (
                "duplicate-service-name",
                add_duplicate_service,
                "duplicate service name(s): vendor.tsupplicant",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_stage1_rejects_closure_and_stage2_errors(self) -> None:
        gk_rc = (
            "recovery/root/vendor/etc/init/"
            "android.hardware.gatekeeper@1.0-service.trusty.rc"
        )
        board = "recovery/root/init.recovery.ums9230_hulk.rc"
        common = "recovery/root/init.recovery.common.rc"
        cases = (
            (
                "gatekeeper-rc-not-class-hal",
                lambda root: replace_text(root / gk_rc, "class hal", "class core"),
                "gatekeeper rc must keep class hal",
            ),
            (
                "board-hal-before-core",
                lambda root: replace_text(
                    root / board,
                    "    class_start core\n    class_start hal\n",
                    "    class_start hal\n    class_start core\n",
                ),
                "class_start core before class_start hal",
            ),
            (
                "deferred-keyring-changed",
                lambda root: replace_text(
                    root / common,
                    "    install_keyring\n",
                    "    install_keyring\n    install_keyring\n",
                ),
                "deferred install_keyring block changed",
            ),
            (
                "stage2-extra-storage-proxy-path",
                lambda root: write_file(
                    root / "recovery/root/vendor/bin/libsprdstorage_helper.so",
                    "x",
                ),
                "forbidden Stage 2 storage proxy path",
            ),
            (
                "stage2-unrelated-proxy-rc",
                lambda root: write_file(
                    root / "recovery/root/vendor/etc/init/"
                    "storageproxyd_recovery.rc",
                    "service vendor.nsproxy /vendor/bin/sprdstorageproxyd -f ns\n"
                    "    class core\n",
                ),
                "forbidden Stage 2 storage proxy rc",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_stage1_rejects_test_coverage_errors(self) -> None:
        tests = "tests/test_tsupplicant_closure.py"
        cases = (
            (
                "missing-tests",
                lambda root: (root / tests).unlink(),
                "Stage 1 closure tests missing: %s" % tests,
            ),
            (
                "missing-coverage-marker",
                lambda root: replace_text(
                    root / tests,
                    "test_gatekeeper_ta_whole_asto_container",
                    "test_other",
                ),
                "Stage 1 closure tests lack coverage marker(s): "
                "test_gatekeeper_ta_whole_asto_container",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_stage1_rejects_docs_audit_build_and_workflow_errors(self) -> None:
        audit = "recovery/OVERLAY_AUDIT.md"
        readme = "README.md"
        agents = "AGENTS.md"
        build = "ci/build_orangefox.sh"
        workflow = ".github/workflows/build-orangefox.yml"
        heading = "## 20. Stage 1: stock tsupplicant TAM loader closure"
        cases = (
            (
                "missing-audit-section",
                lambda root: replace_text(root / audit, heading, "## 20. Other"),
                "Stage 1 audit section 20 missing or mistitled",
            ),
            (
                "incomplete-audit-section",
                lambda root: replace_text(
                    root / audit, "fize_sizse is 90448", "fize_sizse is unknown"
                ),
                "Stage 1 audit section 20 is incomplete",
            ),
            (
                "readme-missing-marker",
                lambda root: replace_text(
                    root / readme,
                    "2b9fd66cf8d3e45ac51690ac0d80042c3d79408c9b07e36fd721b063e1c7e343",
                    "0" * 64,
                ),
                "README.md missing Stage 1 marker(s)",
            ),
            (
                "agents-missing-marker",
                lambda root: replace_text(
                    root / agents,
                    "6132b71ff6764901e8e18996ca343202589714f5325164a561263b0e49dd6e0d",
                    "1" * 64,
                ),
                "AGENTS.md missing Stage 1 marker(s)",
            ),
            (
                "missing-build-script",
                lambda root: (root / build).unlink(),
                "Stage 1 build wiring invalid: missing ci/build_orangefox.sh",
            ),
            (
                "missing-build-marker",
                lambda root: replace_text(
                    root / build,
                    "verify_stage1_tsupplicant_closure",
                    "verify_other_stage",
                ),
                "missing marker verify_stage1_tsupplicant_closure",
            ),
            (
                "missing-workflow",
                lambda root: (root / workflow).unlink(),
                "Stage 1 GitHub Actions workflow invalid",
            ),
            (
                "workflow-missing-step-marker",
                lambda root: replace_text(
                    root / workflow,
                    "Verify Stage 1 tsupplicant and ASTO Gatekeeper TA payload",
                    "Verify other payload",
                ),
                "workflow payload verification missing Verify Stage 1",
            ),
            (
                "workflow-missing-ta-hash",
                lambda root: replace_text(
                    root / workflow,
                    "6132b71ff6764901e8e18996ca343202589714f5325164a561263b0e49dd6e0d",
                    "2" * 64,
                ),
                "workflow payload verification missing "
                "6132b71ff6764901e8e18996ca343202589714f5325164a561263b0e49dd6e0d",
            ),
            (
                "workflow-missing-pre-pin-gate",
                lambda root: replace_text(
                    root / workflow,
                    "adb -s YOUR_DEVICE_SERIAL shell \"ps -A | grep -iE "
                    "'tsupp|storageproxy|gatekeeper|hwservicemanager'\"",
                    "adb shell ps",
                ),
                "workflow payload verification missing "
                "adb -s YOUR_DEVICE_SERIAL shell",
            ),
        )
        self.assertMutationFails(cases, "")


class ValidateStaticStage2ProdnvProxyTests(Run11ValidatorTestCase):
    FIXTURE_FILES = (
        "recovery/root/vendor/bin/sprdstorageproxyd",
        "recovery/root/system/lib64/prodproxy/libbase.so",
        "recovery/root/system/etc/ld.config.txt",
        "recovery/root/vendor/etc/init/storageproxyd_recovery.rc",
        "recovery/root/system/bin/rmx3834-prodnv-setup.sh",
        "recovery/root/vendor/bin/tsupplicant",
        "recovery/root/vendor/firmware/gatekeeper.elf",
        "recovery/root/vendor/etc/init/tsupplicant.rc",
        "recovery/root/vendor/etc/init/"
        "android.hardware.gatekeeper@1.0-service.trusty.rc",
        "recovery/root/init.recovery.ums9230_hulk.rc",
        "recovery/root/init.recovery.common.rc",
        "tests/test_prodnv_stage2.py",
        "recovery/OVERLAY_AUDIT.md",
        "README.md",
        "AGENTS.md",
        "tools/prepare_recovery.py",
        "ci/build_orangefox.sh",
        ".github/workflows/build-orangefox.yml",
    )
    CHECK = "check_stage2_prodnv_proxy"
    PROXY = "recovery/root/vendor/bin/sprdstorageproxyd"
    LIBBASE = "recovery/root/system/lib64/prodproxy/libbase.so"
    LIBBASE_DIR = "recovery/root/system/lib64/prodproxy"
    LD_CONFIG = "recovery/root/system/etc/ld.config.txt"
    RC = "recovery/root/vendor/etc/init/storageproxyd_recovery.rc"
    HELPER = "recovery/root/system/bin/rmx3834-prodnv-setup.sh"
    BOARD = "recovery/root/init.recovery.ums9230_hulk.rc"
    COMMON = "recovery/root/init.recovery.common.rc"

    def test_stage2_valid_fixture_passes(self) -> None:
        self.assertCheckPasses(self.root)

    def test_stage2_rejects_artifact_errors(self) -> None:
        proxy = self.PROXY
        libbase = self.LIBBASE
        rc = self.RC
        helper = self.HELPER

        def set_mode(rel: str, mode: int) -> Callable[[Path], None]:
            def mutate(root: Path) -> None:
                os.chmod(root / rel, mode)
            return mutate

        def mutate_bytes(rel: str, transform) -> Callable[[Path], None]:
            def mutate(root: Path) -> None:
                path = root / rel
                path.write_bytes(transform(path.read_bytes()))
            return mutate

        cases = (
            (
                "missing-proxy",
                lambda root: (root / proxy).unlink(),
                "missing stock sprdstorageproxyd",
            ),
            (
                "proxy-wrong-mode",
                set_mode(proxy, 0o644),
                "mode 0644, expected 0755",
            ),
            (
                "proxy-extra-byte",
                mutate_bytes(proxy, lambda data: data + b"X"),
                "size 96777, expected 96776",
            ),
            (
                "proxy-not-elf",
                mutate_bytes(proxy, lambda data: b"NOPE" + data[4:]),
                "is not ELF",
            ),
            (
                "proxy-bad-hash",
                mutate_bytes(proxy, lambda data: data[:-1] + bytes([data[-1] ^ 1])),
                "SHA-256",
            ),
            (
                "missing-libbase",
                lambda root: (root / libbase).unlink(),
                "missing stock VNDK33 libbase.so",
            ),
            (
                "libbase-wrong-mode",
                set_mode(libbase, 0o755),
                "mode 0755, expected 0644",
            ),
            (
                "libbase-extra-byte",
                mutate_bytes(libbase, lambda data: data + b"X"),
                "size 251153, expected 251152",
            ),
            (
                "libbase-not-elf",
                mutate_bytes(libbase, lambda data: b"NOPE" + data[4:]),
                "is not ELF",
            ),
            (
                "libbase-bad-hash",
                mutate_bytes(
                    libbase,
                    lambda data: data[:-1] + bytes([data[-1] ^ 1]),
                ),
                "SHA-256",
            ),
            (
                "libbase-missing-tokenize",
                mutate_bytes(
                    libbase, lambda data: data.replace(b"Tokenize", b"Tokenizf")
                ),
                "does not export the required",
            ),
            (
                "missing-rc",
                lambda root: (root / rc).unlink(),
                "missing recovery/root/vendor/etc/init/storageproxyd_recovery.rc",
            ),
            (
                "rc-wrong-mode",
                set_mode(rc, 0o755),
                "mode 0755, expected 0644",
            ),
            (
                "rc-no-newline",
                mutate_bytes(rc, lambda data: data.rstrip(b"\n")),
                "must end with a trailing newline",
            ),
            (
                "rc-nul-byte",
                mutate_bytes(rc, lambda data: data + b"\x00"),
                "contains NUL bytes",
            ),
            (
                "missing-helper",
                lambda root: (root / helper).unlink(),
                "missing recovery/root/system/bin/rmx3834-prodnv-setup.sh",
            ),
            (
                "helper-wrong-mode",
                set_mode(helper, 0o644),
                "mode 0644, expected 0755",
            ),
            (
                "helper-no-newline",
                mutate_bytes(helper, lambda data: data.rstrip(b"\n")),
                "must end with a trailing newline",
            ),
            (
                "helper-missing-mount-marker",
                lambda root: replace_text(
                    root / helper,
                    "MOUNT_POINT=/mnt/vendor",
                    "MOUNT_POINT=/mnt/other",
                ),
                "MOUNT_POINT=/mnt/vendor",
            ),
            (
                "helper-creates-productinfo",
                lambda root: append_text(
                    root / helper, 'mkdir -p "$PRODUCTINFO_DIR"\n'
                ),
                "must never create productinfo/sprd_ss",
            ),
            (
                "helper-starts-extra-proxy",
                lambda root: append_text(
                    root / helper, "start vendor.rpmbproxy\n"
                ),
                "must start only vendor.prodproxy",
            ),
            (
                "helper-stops-service",
                lambda root: append_text(
                    root / helper, "stop vendor.tsupplicant\n"
                ),
                "must not stop/restart services",
            ),
            (
                "helper-missing-fail-closed",
                lambda root: replace_text(
                    root / helper,
                    "refusing empty directory fallback",
                    "refusing fallback",
                ),
                "must fail closed when prodNV lacks",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_stage2_rejects_rc_errors(self) -> None:
        rc = self.RC

        def remove_comments(root: Path) -> None:
            path = root / rc
            lines = [
                line
                for line in path.read_text(encoding="utf-8").splitlines()
                if not line.lstrip().startswith("#")
            ]
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        cases = (
            (
                "missing-comment",
                remove_comments,
                "must include a concise comment",
            ),
            (
                "wrong-proxy-args",
                lambda root: replace_text(
                    root / rc, "-f prodnv", "-f ns"
                ),
                "vendor.prodproxy service header",
            ),
            (
                "proxy-gets-user",
                lambda root: append_text(root / rc, "    user system\n"),
                "vendor.prodproxy must omit user",
            ),
            (
                "wrong-seclabel",
                lambda root: replace_text(
                    root / rc,
                    "seclabel u:r:recovery:s0",
                    "seclabel u:r:tee:s0",
                ),
                "options",
            ),
            (
                "missing-setenv",
                lambda root: replace_text(
                    root / rc,
                    "    setenv LD_LIBRARY_PATH /system/lib64/prodproxy:"
                    "/vendor/lib64:/vendor/lib64/hw:/system/lib64\n",
                    "",
                ),
                "options",
            ),
            (
                "setenv-wrong-order",
                lambda root: replace_text(
                    root / rc,
                    "    seclabel u:r:recovery:s0\n"
                    "    setenv LD_LIBRARY_PATH /system/lib64/prodproxy:"
                    "/vendor/lib64:/vendor/lib64/hw:/system/lib64\n",
                    "    setenv LD_LIBRARY_PATH /system/lib64/prodproxy:"
                    "/vendor/lib64:/vendor/lib64/hw:/system/lib64\n"
                    "    seclabel u:r:recovery:s0\n",
                ),
                "options",
            ),
            (
                "setenv-without-prodproxy",
                lambda root: replace_text(
                    root / rc,
                    "setenv LD_LIBRARY_PATH /system/lib64/prodproxy:"
                    "/vendor/lib64:/vendor/lib64/hw:/system/lib64",
                    "setenv LD_LIBRARY_PATH "
                    "/vendor/lib64:/vendor/lib64/hw:/system/lib64",
                ),
                "options",
            ),
            (
                "add-mkdir",
                lambda root: append_text(
                    root / rc, "    mkdir /mnt/vendor/productinfo\n"
                ),
                "must not create directories",
            ),
            (
                "add-trigger",
                lambda root: append_text(
                    root / rc,
                    "\non property:vendor.sprd.storageproxyd.enabled=1\n"
                    "    start vendor.prodproxy\n",
                ),
                "must not define action triggers",
            ),
            (
                "add-forbidden-proxy",
                lambda root: append_text(
                    root / rc, "    setenv PROXY vendor.nsproxy\n"
                ),
                "must not contain stock triggers or unrelated storage proxies",
            ),
            (
                "extra-service",
                lambda root: append_text(
                    root / rc,
                    "\nservice vendor.extra /vendor/bin/sprdstorageproxyd -f ns\n"
                    "    disabled\n",
                ),
                "expected exactly two service sections",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_stage2_rejects_scope_fallback_and_board_errors(self) -> None:
        board = self.BOARD
        common = self.COMMON

        def add_legacy_symlink(root: Path) -> None:
            link = root / "recovery/root/vendor/lib64/prodproxy"
            link.parent.mkdir(parents=True, exist_ok=True)
            os.symlink("/system/lib64/prodproxy", link)

        cases = (
            (
                "common-restores-productinfo-mkdir",
                lambda root: replace_text(
                    root / common,
                    "    mkdir /data/vendor/local/otpdata 0777 system root\n",
                    "    mkdir /mnt/vendor/productinfo 0771 system root\n"
                    "    mkdir /data/vendor/local/otpdata 0777 system root\n",
                ),
                "retains rootfs /mnt/vendor productinfo fallback",
            ),
            (
                "deferred-keyring-changed",
                lambda root: replace_text(
                    root / common,
                    "    install_keyring\n",
                    "    install_keyring\n    install_keyring\n",
                ),
                "deferred install_keyring block changed",
            ),
            (
                "stock-storageproxyd-rc-present",
                lambda root: write_file(
                    root
                    / "recovery/root/vendor/etc/init/"
                    "storageproxyd_android.rc",
                    "service vendor.nsproxy /vendor/bin/sprdstorageproxyd -f ns\n",
                ),
                "forbidden stock storageproxyd_android.rc path",
            ),
            (
                "extra-storage-proxy-path",
                lambda root: write_file(
                    root / "recovery/root/vendor/lib64/libsprdstorage.so",
                    "x",
                ),
                "forbidden extra Stage 2 storage-proxy path",
            ),
            (
                "global-system-libbase",
                lambda root: write_file(
                    root / "recovery/root/system/lib64/libbase.so",
                    "x",
                ),
                "forbidden global/extra libbase.so path",
            ),
            (
                "legacy-vendor-libbase-file",
                lambda root: write_file(
                    root / "recovery/root/vendor/lib64/prodproxy/libbase.so",
                    "x",
                ),
                "forbidden legacy vendor prodproxy path",
            ),
            (
                "legacy-vendor-prodproxy-empty-dir",
                lambda root: (
                    root / "recovery/root/vendor/lib64/prodproxy"
                ).mkdir(parents=True),
                "forbidden legacy vendor prodproxy path",
            ),
            (
                "legacy-vendor-prodproxy-symlink",
                add_legacy_symlink,
                "forbidden legacy vendor prodproxy path",
            ),
            (
                "legacy-vendor-path-in-rc",
                lambda root: append_text(
                    root / board,
                    "\nservice vendor.other /bin/true\n"
                    "    setenv LD_LIBRARY_PATH /vendor/lib64/prodproxy\n",
                ),
                "forbidden legacy vendor prodproxy path in rc",
            ),
            (
                "extra-prodproxy-file",
                lambda root: write_file(
                    root / self.LIBBASE_DIR / "libc++.so",
                    "x",
                ),
                "unexpected file under per-service prodproxy library directory",
            ),
            (
                "extra-prodproxy-subdir",
                lambda root: (
                    root / self.LIBBASE_DIR / "nested"
                ).mkdir(parents=True),
                "unexpected directory under per-service prodproxy library directory",
            ),
            (
                "ld-config-changed",
                lambda root: append_text(root / self.LD_CONFIG, "# changed\n"),
                "expected unchanged",
            ),
            (
                "ld-config-prodproxy",
                lambda root: append_text(
                    root / self.LD_CONFIG,
                    "namespace.prodproxy.search.paths = /system/lib64/prodproxy\n",
                ),
                "must not add a prodproxy linker path/namespace",
            ),
            (
                "prodproxy-path-in-other-rc",
                lambda root: append_text(
                    root / board,
                    "\nservice vendor.other /bin/true\n"
                    "    setenv LD_LIBRARY_PATH /system/lib64/prodproxy\n",
                ),
                "forbidden per-service prodproxy LD path outside",
            ),
            (
                "common-missing-restorecon",
                lambda root: replace_text(
                    root / common,
                    "restorecon_recursive /vendor/lib64\n",
                    "",
                ),
                "must keep restorecon_recursive /vendor/lib64",
            ),
            (
                "unrelated-proxy-rc",
                lambda root: write_file(
                    root
                    / "recovery/root/vendor/etc/init/extra_proxy.rc",
                    "service vendor.teensproxy /vendor/bin/sprdstorageproxyd "
                    "-f teens\n    disabled\n",
                ),
                "forbidden stock/unrelated storage proxy",
            ),
            (
                "rootfs-mkdir-in-rc",
                lambda root: append_text(
                    root / board,
                    "\non boot\n"
                    "    mkdir /mnt/vendor/productinfo 0771 system root\n",
                ),
                "forbidden rootfs productinfo/mnt/vendor mkdir fallback",
            ),
            (
                "board-missing-helper-start",
                lambda root: replace_text(
                    root / board,
                    "    class_start early_hal\n"
                    "    start vendor.sprdstorage-setup\n",
                    "    class_start early_hal\n",
                ),
                "board rc on boot commands",
            ),
            (
                "board-helper-before-classes",
                lambda root: replace_text(
                    root / board,
                    "    class_start early_hal\n"
                    "    start vendor.sprdstorage-setup\n",
                    "    start vendor.sprdstorage-setup\n"
                    "    class_start early_hal\n",
                ),
                "board rc on boot commands",
            ),
            (
                "board-direct-proxy-start",
                lambda root: append_text(
                    root / board,
                    "\non property:foo=bar\n"
                    "    start vendor.prodproxy\n",
                ),
                "must not start vendor.prodproxy or unrelated proxies directly",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_stage2_rejects_test_coverage_and_audit_errors(self) -> None:
        tests = "tests/test_prodnv_stage2.py"
        audit = "recovery/OVERLAY_AUDIT.md"
        heading = "## 21. Stage 2: prodNV storage proxy and fail-closed mount gate"
        cases = (
            (
                "missing-tests",
                lambda root: (root / tests).unlink(),
                "Stage 2 tests missing: %s" % tests,
            ),
            (
                "missing-test-marker",
                lambda root: replace_text(
                    root / tests,
                    "test_helper_fail_closed_mount_and_start_only_proxy",
                    "test_other",
                ),
                "Stage 2 tests lack coverage marker(s): "
                "test_helper_fail_closed_mount_and_start_only_proxy",
            ),
            (
                "missing-libbase-test-marker",
                lambda root: replace_text(
                    root / tests,
                    "test_stock_vndk33_libbase_overlay_exact",
                    "test_other",
                ),
                "Stage 2 tests lack coverage marker(s): "
                "test_stock_vndk33_libbase_overlay_exact",
            ),
            (
                "missing-maps-gate-test-marker",
                lambda root: replace_text(
                    root / tests,
                    "test_hardware_pre_pin_gate_requires_rootfs_libbase_mapping",
                    "test_other",
                ),
                "Stage 2 tests lack coverage marker(s): "
                "test_hardware_pre_pin_gate_requires_rootfs_libbase_mapping",
            ),
            (
                "missing-audit-section",
                lambda root: replace_text(root / audit, heading, "## 21. Other"),
                "Stage 2 audit section 21 missing or mistitled",
            ),
            (
                "incomplete-audit-section",
                lambda root: replace_text(
                    root / audit,
                    "system/lib64/prodproxy/libbase.so",
                    "vendor/lib64/other/libbase.so",
                ),
                "Stage 2 audit section 21 is incomplete",
            ),
            (
                "missing-audit-maps-gate-marker",
                lambda root: replace_text(
                    root / audit,
                    "STAGE2_LIBBASE_MAPS_COMMAND",
                    "OTHER_MAPS_COMMAND",
                ),
                "Stage 2 audit section 21 is incomplete",
            ),
            (
                "missing-audit-legacy-marker",
                lambda root: replace_text(
                    root / audit,
                    "vendor/lib64/prodproxy",
                    "vendor/lib64/other",
                ),
                "Stage 2 audit section 21 is incomplete",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_stage2_rejects_docs_build_and_workflow_errors(self) -> None:
        build = "ci/build_orangefox.sh"
        workflow = ".github/workflows/build-orangefox.yml"
        cases = (
            (
                "missing-readme-proxy-hash",
                lambda root: replace_text(
                    root / "README.md",
                    "1dc7403462f9ba422b21440cbe4ad825774a76e67b3727ec1d80a7cc3388b473",
                    "0" * 64,
                ),
                "README.md missing Stage 2 marker(s)",
            ),
            (
                "missing-agents-libbase-marker",
                lambda root: replace_text(
                    root / "AGENTS.md",
                    "setenv LD_LIBRARY_PATH /system/lib64/prodproxy:"
                    "/vendor/lib64:/vendor/lib64/hw:/system/lib64",
                    "setenv LD_LIBRARY_PATH /vendor/lib64:/system/lib64",
                ),
                "AGENTS.md missing Stage 2 marker(s)",
            ),
            (
                "missing-build-script",
                lambda root: (root / build).unlink(),
                "Stage 2 build wiring invalid: missing ci/build_orangefox.sh",
            ),
            (
                "missing-build-function-marker",
                lambda root: replace_text(
                    root / build,
                    "verify_stage2_prodnv_proxy",
                    "verify_other_stage",
                ),
                "Stage 2 build wiring invalid: missing marker "
                "verify_stage2_prodnv_proxy",
            ),
            (
                "missing-build-result-marker",
                lambda root: replace_text(
                    root / build, "STAGE2_RESULT", "STAGE2_OTHER"
                ),
                "Stage 2 build wiring invalid: missing marker STAGE2_RESULT",
            ),
            (
                "missing-build-libbase-hash",
                lambda root: replace_text(
                    root / build,
                    "0504e8d6b8c362e2b3d5ee4f14e8ce719176109e01a3ac2a277af6fabbc82ed9",
                    "0" * 64,
                ),
                "Stage 2 build wiring invalid: missing marker "
                "0504e8d6b8c362e2b3d5ee4f14e8ce719176109e01a3ac2a277af6fabbc82ed9",
            ),
            (
                "missing-build-maps-gate-marker",
                lambda root: replace_text(
                    root / build,
                    "stage2_libbase_maps_gate:",
                    "other_libbase_maps_gate:",
                ),
                "Stage 2 build wiring invalid: missing marker "
                "stage2_libbase_maps_gate:",
            ),
            (
                "missing-prepare-recovery-marker",
                lambda root: replace_text(
                    root / "tools/prepare_recovery.py",
                    'PRODPROXY_REL = "system/lib64/prodproxy"',
                    'PRODPROXY_REL = "system/lib64/other"',
                ),
                "Stage 2 prepare_recovery.py prodproxy rootfs contract failed: "
                "missing marker PRODPROXY_REL",
            ),
            (
                "missing-prepare-legacy-guard",
                lambda root: replace_text(
                    root / "tools/prepare_recovery.py",
                    "if _is_legacy_prodproxy_path(rel):",
                    "if False:",
                ),
                "legacy vendor prodproxy path must be protected",
            ),
            (
                "missing-workflow",
                lambda root: (root / workflow).unlink(),
                "Stage 2 GitHub Actions workflow invalid: missing "
                ".github/workflows/build-orangefox.yml",
            ),
            (
                "missing-workflow-step-marker",
                lambda root: replace_text(
                    root / workflow,
                    "Verify Stage 2 prodNV storage proxy payload",
                    "Verify other payload",
                ),
                "workflow payload verification missing Verify Stage 2",
            ),
            (
                "missing-workflow-artifact-marker",
                lambda root: replace_text(
                    root / workflow,
                    "STAGE2_PRODNV_PROXY_PAYLOAD_VERIFIED.txt",
                    "OTHER_PAYLOAD_VERIFIED.txt",
                ),
                "workflow payload verification missing "
                "STAGE2_PRODNV_PROXY_PAYLOAD_VERIFIED.txt",
            ),
            (
                "missing-workflow-client-tn",
                lambda root: replace_text(
                    root / workflow, "client.tn", "client_tn"
                ),
                "workflow payload verification missing client.tn",
            ),
            (
                "missing-workflow-line-330",
                lambda root: replace_text(
                    root / workflow, "line 330", "line three thirty"
                ),
                "workflow payload verification missing line 330",
            ),
            (
                "missing-workflow-libbase-path",
                lambda root: replace_text(
                    root / workflow,
                    "system/lib64/prodproxy/libbase.so",
                    "system/lib64/prodproxy/other.so",
                ),
                "workflow payload verification missing "
                "system/lib64/prodproxy/libbase.so",
            ),
            (
                "missing-workflow-cannot-link",
                lambda root: replace_text(
                    root / workflow, "CANNOT LINK", "link failure"
                ),
                "workflow payload verification missing CANNOT LINK",
            ),
            (
                "missing-workflow-legacy-marker",
                lambda root: replace_text(
                    root / workflow,
                    "LEGACY_LIBBASE_REL",
                    "OTHER_LEGACY",
                ),
                "workflow payload verification missing LEGACY_LIBBASE_REL",
            ),
            (
                "missing-workflow-rootfs-maps-marker",
                lambda root: replace_text(
                    root / workflow,
                    "rootfs /system/lib64/prodproxy/libbase.so",
                    "other /system/lib64/prodproxy/libbase.so",
                ),
                "workflow payload verification missing "
                "rootfs /system/lib64/prodproxy/libbase.so",
            ),
        )
        self.assertMutationFails(cases, "")


class ValidateStaticFoxThemePatchTests(Run11ValidatorTestCase):
    FIXTURE_FILES = (
        "tools/patch_fox_theme.py",
        "tests/test_patch_fox_theme.py",
        "ci/build_orangefox.sh",
        ".github/workflows/build-orangefox.yml",
    )
    CHECK = "check_fox_theme_patch"

    def test_fox_theme_patch_valid_fixture_passes(self) -> None:
        self.assertCheckPasses(self.root)

    def test_fox_theme_patch_rejects_tool_and_test_errors(self) -> None:
        tool = "tools/patch_fox_theme.py"
        tests = "tests/test_patch_fox_theme.py"
        cases = (
            (
                "missing-tool",
                lambda root: (root / tool).unlink(),
                "theme patch tool missing: tools/patch_fox_theme.py",
            ),
            (
                "syntax-error-tool",
                lambda root: append_text(
                    root / tool, "\nif True print('x')\n"
                ),
                "has a Python syntax error",
            ),
            (
                "missing-tool-marker",
                lambda root: replace_text(
                    root / tool, "ws_cards_y5", "ws_cards_other"
                ),
                "tools/patch_fox_theme.py missing theme patch marker(s): "
                "ws_cards_y5",
            ),
            (
                "missing-tests",
                lambda root: (root / tests).unlink(),
                "theme patch tests missing: tests/test_patch_fox_theme.py",
            ),
            (
                "missing-test-coverage",
                lambda root: replace_text(
                    root / tests,
                    "origin/fox_12.1",
                    "upstream-only",
                ),
                "lacks coverage marker(s): origin/fox_12.1",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_fox_theme_patch_rejects_build_wiring_errors(self) -> None:
        build = "ci/build_orangefox.sh"
        cases = (
            (
                "missing-build-script",
                lambda root: (root / build).unlink(),
                "theme patch build wiring missing: ci/build_orangefox.sh",
            ),
            (
                "missing-patch-call-order",
                lambda root: replace_text(
                    root / build,
                    "  patch_graphics_drm\n"
                    "  patch_fox_theme\n"
                    "  patch_flashlight\n"
                    "  prepare_workspace_stubs",
                    "  patch_graphics_drm\n"
                    "  patch_flashlight\n"
                    "  prepare_workspace_stubs",
                ),
                "patch_fox_theme called after graphics patch",
            ),
            (
                "missing-marker-check",
                lambda root: replace_text(
                    root / build,
                    '<variable name="card4_btn_y" value="1432+%cutout_w%"/>',
                    '<variable name="card4_btn_y" value="9999"/>',
                ),
                "card4_btn_y",
            ),
            (
                "missing-pages-cpp-guard-check",
                lambda root: replace_text(
                    root / build,
                    "if (height_res_attr) {",
                    "if (missing_height_attr) {",
                ),
                "if (height_res_attr) {",
            ),
            (
                "missing-artifact",
                lambda root: replace_text(
                    root / build,
                    "FOX_THEME_PATCHED.txt",
                    "FOX_THEME_OTHER.txt",
                ),
                "FOX_THEME_PATCHED.txt",
            ),
            (
                "missing-summary",
                lambda root: replace_text(
                    root / build, "fox_theme_patch", "fox_other_field"
                ),
                "fox_theme_patch",
            ),
        )
        self.assertMutationFails(cases, "")

    def test_fox_theme_patch_rejects_github_workflow_errors(self) -> None:
        workflow = ".github/workflows/build-orangefox.yml"
        cases = (
            (
                "missing-workflow",
                lambda root: (root / workflow).unlink(),
                "theme patch GitHub workflow missing: "
                ".github/workflows/build-orangefox.yml",
            ),
            (
                "wrong-patch-order",
                lambda root: replace_text(
                    root / workflow,
                    "Apply RMX3834 run-17 fox_12.1 720x1600 theme patch",
                    "Apply RMX3834 run-17 theme patch",
                ),
                "patch order graphics_drm -> fox_theme -> flashlight -> "
                "prepare stubs",
            ),
            (
                "missing-workflow-artifact",
                lambda root: replace_text(
                    root / workflow,
                    "FOX_THEME_PATCHED.txt",
                    "FOX_THEME_OTHER.txt",
                ),
                "FOX_THEME_PATCHED.txt",
            ),
            (
                "missing-action-stub-check",
                lambda root: replace_text(
                    root / workflow,
                    "test -s bootable/recovery/gui/action.cpp",
                    "test -s bootable/recovery/gui/action_other.cpp",
                ),
                "test -s bootable/recovery/gui/action.cpp",
            ),
            (
                "missing-theme-stub-check",
                lambda root: replace_text(
                    root / workflow,
                    "test -s bootable/recovery/gui/pages.cpp",
                    "test -s bootable/recovery/gui/pages_other.cpp",
                ),
                "test -s bootable/recovery/gui/pages.cpp",
            ),
            (
                "wrong-artifact-suffix",
                lambda root: replace_text(
                    root / workflow,
                    "${{ env.RUN_ATTEMPT }}-next-fbe",
                    "${{ env.RUN_ATTEMPT }}-other",
                ),
                "upload-artifact -next-fbe suffix",
            ),
        )
        self.assertMutationFails(cases, "")


class ValidateStaticMainTests(unittest.TestCase):
    def test_main_rejects_missing_root_directory(self) -> None:
        with tempfile.TemporaryDirectory(prefix="rmx3834-validate-main-") as tmp:
            missing = Path(tmp) / "does-not-exist"
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                rc = validator.main(["--root", str(missing)])
        self.assertEqual(rc, 2)
        self.assertIn("root directory not found", stream.getvalue())


if __name__ == "__main__":
    unittest.main()
