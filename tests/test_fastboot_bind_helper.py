#!/usr/bin/env python3
"""Host-side tests for the RMX3834 fastboot configfs UDC bind retry helper.

Standalone stdlib unittest suite.  It runs the real POSIX helper script against
temporary fake gadget/sysfs trees, fake getprop/log/sleep commands, and checks
the helper + init.recovery.usb.rc contract statically.

Run:
    python3 -m unittest tests/test_fastboot_bind_helper.py -v
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HELPER = REPO_ROOT / "recovery" / "root" / "system" / "bin" / "rmx3834-usb-fastboot-bind.sh"
USB_RC = REPO_ROOT / "recovery" / "root" / "init.recovery.usb.rc"
CONTROLLER = "musb-hdrc.1.auto"
SH = shutil.which("sh")


def _write_exec(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


class HelperFixture:
    """Temporary recovery root with fake getprop/log/sleep and gadget files."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.bin_dir = root / "bin"
        self.props_dir = root / "props"
        self.hooks_dir = root / "hooks"
        self.log_file = root / "helper.log"
        self.sleep_log = root / "sleep.log"
        self.sleep_count = root / "sleep.count"
        self.gadget = root / "config" / "usb_gadget" / "g1"
        self.udc = self.gadget / "UDC"
        self.udc_class = root / "sys" / "class" / "udc"

        for path in (self.bin_dir, self.props_dir, self.hooks_dir, self.gadget, self.udc_class):
            path.mkdir(parents=True, exist_ok=True)
        self.udc.write_text("", encoding="utf-8")
        (self.udc_class / CONTROLLER).write_text("", encoding="utf-8")

        self.set_prop("sys.usb.state", "fastboot")
        self.set_prop("sys.usb.config", "fastboot")
        self.set_prop("sys.usb.configfs", "1")
        self.set_prop("sys.usb.ffs.ready", "1")
        self.set_prop("sys.usb.controller", CONTROLLER)

        props_q = shlex.quote(str(self.props_dir))
        log_q = shlex.quote(str(self.log_file))
        sleep_log_q = shlex.quote(str(self.sleep_log))
        count_q = shlex.quote(str(self.sleep_count))
        hooks_q = shlex.quote(str(self.hooks_dir))

        _write_exec(
            self.bin_dir / "getprop",
            "#!/bin/sh\n"
            "f=%s/\"$1\"\n"
            "if [ -f \"$f\" ]; then\n"
            "    cat \"$f\"\n"
            "fi\n" % props_q,
        )
        _write_exec(
            self.bin_dir / "log",
            "#!/bin/sh\n"
            "printf '%%s\\n' \"$*\" >> %s\n" % log_q,
        )
        _write_exec(
            self.bin_dir / "sleep",
            "#!/bin/sh\n"
            "printf '%%s\\n' \"$1\" >> %s\n"
            "n=0\n"
            "if [ -f %s ]; then n=$(cat %s); fi\n"
            "n=$((n + 1))\n"
            "printf '%%s' \"$n\" > %s\n"
            "h=%s/\"$n\"\n"
            "if [ -x \"$h\" ]; then \"$h\"; fi\n"
            "exit 0\n"
            % (sleep_log_q, count_q, count_q, count_q, hooks_q),
        )

    def set_prop(self, name: str, value: str) -> None:
        (self.props_dir / name).write_text(value, encoding="utf-8")

    def make_udc_unwritable_dir(self) -> None:
        self.udc.unlink()
        self.udc.mkdir()

    def after_sleep(self, number: int, commands: str) -> None:
        _write_exec(self.hooks_dir / str(number), "#!/bin/sh\n" + commands + "\n")

    def sleep_intervals(self) -> list:
        if not self.sleep_log.exists():
            return []
        return self.sleep_log.read_text(encoding="utf-8").splitlines()

    def log_text(self) -> str:
        if not self.log_file.exists():
            return ""
        return self.log_file.read_text(encoding="utf-8")

    def run(self, timeout: int = 20) -> subprocess.CompletedProcess:
        env = os.environ.copy()
        env["PATH"] = "%s:%s" % (self.bin_dir, env.get("PATH", "/usr/bin:/bin"))
        env["RMX3834_USB_GADGET_DIR"] = str(self.gadget)
        env["RMX3834_USB_UDC_PATH"] = str(self.udc)
        env["RMX3834_USB_UDC_CLASS_DIR"] = str(self.udc_class)
        return subprocess.run(
            [SH, str(HELPER)],
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )


@unittest.skipUnless(SH, "host sh not available")
class FastbootBindHelperTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="rmx3834-fb-bind-")
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def new_fixture(self, name: str = "fixture") -> HelperFixture:
        root = self.tmp / name
        root.mkdir()
        return HelperFixture(root)

    def test_delayed_success_on_second_attempt(self) -> None:
        fx = self.new_fixture()
        fx.make_udc_unwritable_dir()
        udc_q = shlex.quote(str(fx.udc))
        fx.after_sleep(
            1,
            "rmdir %s\n: > %s\nchmod 0666 %s" % (udc_q, udc_q, udc_q),
        )
        result = fx.run()
        self.assertEqual(result.returncode, 0, result.stderr + fx.log_text())
        self.assertTrue(fx.udc.is_file())
        self.assertEqual(fx.udc.read_text(encoding="utf-8"), CONTROLLER)
        self.assertEqual(fx.sleep_intervals(), ["0.2"])
        log = fx.log_text()
        self.assertIn("attempt 1/50: writing %s" % CONTROLLER, log)
        self.assertIn("attempt 2/50: writing %s" % CONTROLLER, log)
        self.assertIn("bind succeeded on attempt 2/50", log)
        self.assertNotIn("attempt 3/50", log)

    def test_already_bound_exits_zero_without_writes(self) -> None:
        fx = self.new_fixture()
        fx.udc.write_text(CONTROLLER + "\n", encoding="utf-8")
        before_stat = fx.udc.stat()
        result = fx.run()
        self.assertEqual(result.returncode, 0, result.stderr + fx.log_text())
        self.assertEqual(fx.sleep_intervals(), [])
        log = fx.log_text()
        self.assertIn("already bound to %s" % CONTROLLER, log)
        self.assertNotIn("writing", log)
        self.assertNotIn("attempt ", log)
        self.assertEqual(fx.udc.read_text(encoding="utf-8"), CONTROLLER + "\n")
        self.assertEqual(fx.udc.stat().st_ino, before_stat.st_ino)

    def test_mode_change_before_start_aborts_without_writing(self) -> None:
        cases = (
            ("state", "sys.usb.state", "adb"),
            ("config", "sys.usb.config", "none"),
            ("configfs", "sys.usb.configfs", "0"),
            ("ffs_ready", "sys.usb.ffs.ready", "0"),
        )
        for label, prop, value in cases:
            with self.subTest(prop=prop, value=value):
                fx = self.new_fixture(label)
                fx.set_prop(prop, value)
                result = fx.run()
                self.assertEqual(result.returncode, 0, result.stderr + fx.log_text())
                self.assertEqual(fx.udc.read_text(encoding="utf-8"), "")
                self.assertEqual(fx.sleep_intervals(), [])
                log = fx.log_text()
                self.assertIn("skip: mode changed before bind", log)
                self.assertNotIn("writing", log)
                self.assertNotIn("attempt ", log)

    def test_mode_change_during_retry_aborts_without_writing(self) -> None:
        fx = self.new_fixture()
        fx.make_udc_unwritable_dir()
        prop_q = shlex.quote(str(fx.props_dir / "sys.usb.config"))
        fx.after_sleep(1, "printf 'none' > %s" % prop_q)
        result = fx.run()
        self.assertEqual(result.returncode, 0, result.stderr + fx.log_text())
        self.assertEqual(fx.sleep_intervals(), ["0.2"])
        log = fx.log_text()
        self.assertIn("attempt 1/50: writing %s" % CONTROLLER, log)
        self.assertIn("abort on attempt 2/50: mode changed", log)
        self.assertNotIn("attempt 3/50", log)
        self.assertTrue(fx.udc.is_dir())

    def test_controller_appears_late(self) -> None:
        fx = self.new_fixture()
        fx.set_prop("sys.usb.controller", "")
        controller_q = shlex.quote(str(fx.props_dir / "sys.usb.controller"))
        fx.after_sleep(
            2,
            "printf '%%s' %s > %s" % (shlex.quote(CONTROLLER), controller_q),
        )
        result = fx.run()
        self.assertEqual(result.returncode, 0, result.stderr + fx.log_text())
        self.assertEqual(fx.udc.read_text(encoding="utf-8"), CONTROLLER)
        self.assertEqual(fx.sleep_intervals(), ["0.2", "0.2"])
        log = fx.log_text()
        self.assertIn("attempt 1/50: sys.usb.controller empty", log)
        self.assertIn("attempt 2/50: sys.usb.controller empty", log)
        self.assertIn("bind succeeded on attempt 3/50", log)

    def test_controller_missing_from_udc_class_retries(self) -> None:
        fx = self.new_fixture()
        class_file = fx.udc_class / CONTROLLER
        class_file.unlink()
        class_q = shlex.quote(str(class_file))
        fx.after_sleep(1, ": > %s" % class_q)
        result = fx.run()
        self.assertEqual(result.returncode, 0, result.stderr + fx.log_text())
        self.assertEqual(fx.udc.read_text(encoding="utf-8"), CONTROLLER)
        log = fx.log_text()
        self.assertIn("not present in", log)
        self.assertIn("bind succeeded on attempt 2/50", log)

    def test_timeout_on_unwritable_udc_is_bounded(self) -> None:
        fx = self.new_fixture()
        fx.make_udc_unwritable_dir()
        started = time.monotonic()
        result = fx.run(timeout=15)
        elapsed = time.monotonic() - started
        self.assertEqual(result.returncode, 1, result.stderr + fx.log_text())
        self.assertLess(elapsed, 10.0)
        self.assertEqual(fx.sleep_intervals(), ["0.2"] * 49)
        log = fx.log_text()
        self.assertIn("attempt 1/50: writing %s to UDC" % CONTROLLER, log)
        self.assertIn("attempt 50/50: writing %s to UDC" % CONTROLLER, log)
        self.assertIn("bind write failed", log)
        self.assertIn("bind failed: timed out after 50 attempts", log)
        self.assertNotIn("bind succeeded", log)
        self.assertTrue(fx.udc.is_dir())

    def test_missing_gadget_fails_clearly(self) -> None:
        fx = self.new_fixture()
        shutil.rmtree(fx.gadget)
        result = fx.run()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(fx.sleep_intervals(), [])
        self.assertIn("gadget missing", fx.log_text())

    def test_preexisting_links_and_attributes_are_untouched(self) -> None:
        fx = self.new_fixture()
        (fx.gadget / "functions" / "ffs.fastboot").mkdir(parents=True)
        (fx.gadget / "functions" / "ffs.fastboot" / "marker").write_text("x", encoding="utf-8")
        (fx.gadget / "configs" / "b.1").mkdir(parents=True)
        f1 = fx.gadget / "configs" / "b.1" / "f1"
        f1.symlink_to("../../functions/ffs.fastboot")
        id_product = fx.gadget / "idProduct"
        id_product.write_text("0x4EE0", encoding="utf-8")
        config_string = fx.gadget / "configs" / "b.1" / "configuration"
        config_string.write_text("fastboot", encoding="utf-8")
        f1_before = (f1.lstat().st_ino, os.readlink(f1))

        result = fx.run()
        self.assertEqual(result.returncode, 0, result.stderr + fx.log_text())
        self.assertEqual(fx.udc.read_text(encoding="utf-8"), CONTROLLER)
        self.assertTrue(f1.is_symlink())
        self.assertEqual((f1.lstat().st_ino, os.readlink(f1)), f1_before)
        self.assertEqual(id_product.read_text(encoding="utf-8"), "0x4EE0")
        self.assertEqual(config_string.read_text(encoding="utf-8"), "fastboot")

    def test_logger_failure_does_not_break_bind(self) -> None:
        fx = self.new_fixture()
        _write_exec(fx.bin_dir / "log", "#!/bin/sh\nexit 1\n")
        result = fx.run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(fx.udc.read_text(encoding="utf-8"), CONTROLLER)


@unittest.skipUnless(SH, "host sh not available")
class FastbootBindStaticContractTests(unittest.TestCase):
    @staticmethod
    def _active_lines(text: str) -> list:
        lines = []
        for raw in text.splitlines():
            stripped = raw.strip()
            if not stripped or stripped.startswith("#"):
                continue
            lines.append(raw)
        return lines

    def test_helper_script_contract(self) -> None:
        self.assertTrue(HELPER.is_file(), "helper missing: %s" % HELPER)
        text = HELPER.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("#!/system/bin/sh\n"))
        self.assertNotIn("\r\n", text)
        mode = stat.S_IMODE(HELPER.stat().st_mode)
        self.assertEqual(mode, 0o755, "helper mode is %o" % mode)

        active = "\n".join(self._active_lines(text))
        # Required production defaults and runtime property handling.
        self.assertIn("getprop sys.usb.controller", active)
        self.assertIn("sys.usb.state", active)
        self.assertIn("sys.usb.config", active)
        self.assertIn("sys.usb.configfs", active)
        self.assertIn("sys.usb.ffs.ready", active)
        self.assertIn(
            "GADGET_DIR=${RMX3834_USB_GADGET_DIR:-/config/usb_gadget/g1}", active
        )
        self.assertIn(
            "UDC_PATH=${RMX3834_USB_UDC_PATH:-/config/usb_gadget/g1/UDC}", active
        )
        self.assertIn(
            "UDC_CLASS_DIR=${RMX3834_USB_UDC_CLASS_DIR:-/sys/class/udc}", active
        )
        self.assertIn('log -t "$TAG"', active)
        self.assertIn("while [ \"$attempt\" -le \"$MAX_ATTEMPTS\" ]", active)
        self.assertRegex(active, r"(?m)^MAX_ATTEMPTS=50$")
        self.assertRegex(active, r"(?m)^INTERVAL=0\.2$")

        # Never hardcode a controller, never write anything except UDC.
        self.assertNotIn("musb-hdrc", text.lower())
        for forbidden in ("idProduct", "idVendor", "symlink", "/f1", "configs/b.1"):
            self.assertNotIn(forbidden, active)
        self.assertNotIn("none", text.lower())
        self.assertIsNone(re.search(r"(?m)^\s*(rm|unlink|ln)\s", active))
        self.assertIsNone(re.search(r"(?m)^\s*(function\s|local\s|declare\s)", active))
        self.assertNotIn("[[", active)

        # Only the single guarded UDC write redirect exists.
        self.assertEqual(active.count('> "$UDC_PATH"'), 1)
        self.assertNotRegex(active, r">\s*/config/usb_gadget")
        self.assertNotRegex(active, r">\s*/sys/")

        syntax = subprocess.run(
            [SH, "-n", str(HELPER)],
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(syntax.returncode, 0, syntax.stderr)

    def test_usb_rc_service_trigger_and_no_duplicate_bind(self) -> None:
        text = USB_RC.read_text(encoding="utf-8")
        lines = text.splitlines()

        service_header = (
            "service rmx3834-usb-fastboot-bind /system/bin/sh "
            "/system/bin/rmx3834-usb-fastboot-bind.sh"
        )
        service_indices = [i for i, line in enumerate(lines) if line == service_header]
        self.assertEqual(len(service_indices), 1, "helper service definition missing/duplicate")
        options = []
        for line in lines[service_indices[0] + 1:]:
            if not line.startswith("    "):
                break
            options.append(line.strip())
        self.assertIn("user root", options)
        self.assertIn("group root system", options)
        self.assertIn("disabled", options)
        self.assertIn("oneshot", options)
        self.assertIn("seclabel u:r:recovery:s0", options)

        trigger = (
            "on property:sys.usb.state=fastboot && property:sys.usb.config=fastboot "
            "&& property:sys.usb.ffs.ready=1 && property:sys.usb.configfs=1"
        )
        trigger_indices = [i for i, line in enumerate(lines) if line == trigger]
        self.assertEqual(len(trigger_indices), 1, "helper trigger missing/duplicate")
        actions = []
        for line in lines[trigger_indices[0] + 1:]:
            if not line.startswith("    "):
                break
            actions.append(line.strip())
        self.assertEqual(actions, ["start rmx3834-usb-fastboot-bind"])

        active = "\n".join(self._active_lines(text))
        self.assertNotIn("/sys/class/android_usb", active)
        # Existing overlay keeps its two combined-ADB bind actions only; the
        # helper addition must not add another idProduct/config/f1/UDC bind.
        self.assertEqual(
            len(re.findall(r"(?m)^\s*write\s+/config/usb_gadget/g1/idProduct\b", active)),
            2,
        )
        self.assertEqual(
            len(
                re.findall(
                    r"(?m)^\s*symlink\s+\S+\s+/config/usb_gadget/g1/configs/b\.1/f1\s*$",
                    active,
                )
            ),
            2,
        )
        self.assertEqual(
            len(re.findall(r"(?m)^\s*write\s+/config/usb_gadget/g1/UDC\b", active)),
            2,
        )


if __name__ == "__main__":
    unittest.main()
