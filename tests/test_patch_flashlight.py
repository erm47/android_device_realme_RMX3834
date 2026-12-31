#!/usr/bin/env python3
"""Tests for tools/patch_flashlight.py (stdlib unittest only).

Covers:
  * synthetic minimal C++ fixture with the exact upstream anchors;
  * successful atomic patch, mode preservation, SHA-256/line-delta report;
  * idempotency (second run verifies and does not rewrite the file);
  * --dry-run and --check pass/fail behavior;
  * missing/ambiguous anchor and malformed-source failures plus atomicity
    (unchanged bytes, inode, mtime, mode and no leftover temporary files);
  * exact-anchor verification against the real upstream
    origin/fox_12.1:gui/action.cpp via `git show` from the reference repo;
  * a compiled g++ stub test of the on/off magic strings and trailing newline,
    of_flash_on state toggle, node-missing and write-failure handling, generic
    LED path behavior and unchanged OF_FL_PATH2 generic LED path;
  * source-level checks that the generic brightness/max_brightness path and
    the OF_FL_PATH2 generic LED code remain untouched.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
DEVICE_DIR = os.path.dirname(TESTS_DIR)
TOOLS_DIR = os.path.join(DEVICE_DIR, "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import patch_flashlight as patcher  # noqa: E402

PATCHER = os.path.join(TOOLS_DIR, "patch_flashlight.py")
UPSTREAM_REPO = "/opt/rmx3834/rmx3834-work/ref/orangefox_recovery"
UPSTREAM_REF = "origin/fox_12.1:gui/action.cpp"
GIT = shutil.which("git")
GXX = shutil.which("g++")

if os.path.isdir("/tmp/rmx3834") and os.access("/tmp/rmx3834", os.W_OK):
    TEST_TMP_BASE = "/tmp/rmx3834"
else:
    TEST_TMP_BASE = tempfile.gettempdir()

SYNTHETIC_FIXTURE = """// Synthetic minimal C++ fixture for patch_flashlight tests.
#include <string>

static void placeholder_before(void) {
}

int GUIAction::flashlightImpl(std::string arg __unused)
{
    string enable_flash;
    DataManager::GetValue(OF_FLASHLIGHT_ENABLE_STR, enable_flash);
    if (enable_flash == "1") {
\t\tstd::string path_one, path_two,
\t\t\t\t\tfl_one_on, fl_two_on,
\t\t\t\t\tmax_one, max_two,
\t\t\t\t\tbright_one, bright_two,
\t\t\t\t\tmax_brt_one, max_brt_two,
\t\t\t\t\tfl_used;
\t\t
\t\t// get maintainer flash files
\t\tDataManager::GetValue("of_fl_path_1", path_one);
\t\tDataManager::GetValue("of_fl_path_2", path_two);
\t\tDataManager::GetValue("of_flash_on", fl_used);
\t\t
\t\tif (path_one.empty() && path_two.empty()) {
\t\t\t// maintainer not set flash paths
\t\t\tif (TWFunc::Path_Exists("/sys/class/leds/flashlight/brightness")) {
\t\t\t\t// use flashlight for old devices
\t\t\t\tpath_one = "/sys/class/leds/flashlight";
\t\t\t} else {
\t\t\t\t// use flashlight for new devices
\t\t\t\tpath_one = "/sys/class/leds/led:torch_0";
\t\t\t\tpath_two = "/sys/class/leds/led:switch_0";
\t\t\t}
\t\t} else if (path_one.empty() && !path_two.empty()) {
\t\t\tpath_one = path_two;
\t\t\tpath_two = "";
\t\t}
\t\t
\t\tif (!path_one.empty()) {
\t\t\tbright_one = path_one + "/brightness";
\t\t\tmax_one = path_one + "/max_brightness";
\t\t\tif (TWFunc::Path_Exists(max_one)) {
\t\t\t\tTWFunc::read_file(max_one, max_brt_one);
\t\t\t} else {
\t\t\t\tmax_brt_one = "1";
\t\t\t}
\t\t\tif (TWFunc::Path_Exists(bright_one)) {
\t\t\t\tTWFunc::read_file(bright_one, fl_one_on);
\t\t\t\t// If we use flashlight first time after reboot, always enable it
\t\t\t\tif (fl_one_on == "0" || fl_used == "0") {
\t\t\t\t\tTWFunc::write_to_file(bright_one, max_brt_one);
          DataManager::SetValue("of_flash_on", "1");
\t\t\t\t} else {
\t\t\t\t\tTWFunc::write_to_file(bright_one, "0");
          DataManager::SetValue("of_flash_on", "0");
\t\t\t\t}
\t\t\t} else {
\t\t\t\tgui_print_color("warning", "Flashlight file not found!\\n");
\t\t\t\treturn 0;
\t\t\t}
\t\t}
\t\t
\t\tif (!path_two.empty()) {
\t\t\tbright_two = path_two + "/brightness";
\t\t\tmax_two = path_two + "/max_brightness";
\t\t\tif (TWFunc::Path_Exists(bright_two)) {
\t\t\t\tif (!TWFunc::Path_Exists(max_two)) {
\t\t\t\t\tmax_brt_two = "1";
\t\t\t\t} else {
\t\t\t\t\tTWFunc::read_file(max_two, max_brt_two);
\t\t\t\t}
\t\t\t\tTWFunc::read_file(bright_two, fl_two_on);
\t\t\t\tif ((fl_two_on == "0" && fl_one_on == "0") || fl_used == "0") {
\t\t\t\t\tTWFunc::write_to_file(bright_two, max_brt_two);
          DataManager::SetValue("of_flash_on", "1");
\t\t\t\t} else {
\t\t\t\t\tTWFunc::write_to_file(bright_two, "0");
          DataManager::SetValue("of_flash_on", "0");
\t\t\t\t}
\t\t\t}
\t\t}
  }
  return 0;
}

static void placeholder_after(void) {
}
"""

REQUIRED_MARKERS = (
    "marker sprd_flashlight_write=present",
    "marker sprd_marker_path=present",
    "marker sprd_light_on=present",
    "marker sprd_light_off=present",
    "marker sprd_path_exists=present",
    "marker sprd_write_checked=present",
    "marker sprd_state_toggle=present",
    "marker sprd_state_guard=present",
    "marker path_one_brightness_retained=present",
    "marker path_two_brightness_retained=present",
    "marker path_two_write_on_retained=present",
    "marker path_two_write_off_retained=present",
    "marker old_path_one_start=absent",
)

GPP_STUB_PREFIX = r"""
#include <map>
#include <set>
#include <string>
#include <utility>
#include <vector>

using namespace std;
#define OF_FLASHLIGHT_ENABLE_STR "of_flashlight_enable"

struct GState {
  string torch_enable;
  map<string, string> values;
  map<string, string> files;
  set<string> exists_paths;
  vector<pair<string, string> > writes;
  vector<string> warnings;
  bool write_fail;
  GState() : torch_enable("1"), write_fail(false) {}
};

static GState g;

struct DataManager {
  static void GetValue(const string& key, string& out) {
    map<string, string>::const_iterator it = g.values.find(key);
    out = it == g.values.end() ? "" : it->second;
  }
  static void SetValue(const string& key, const string& val) {
    g.values[key] = val;
  }
};

struct TWFunc {
  static bool Path_Exists(const string& path) {
    return g.exists_paths.count(path) != 0;
  }
  static int read_file(const string& path, string& out) {
    map<string, string>::const_iterator it = g.files.find(path);
    if (it == g.files.end())
      return -1;
    out = it->second;
    return 0;
  }
  static bool write_to_file(const string& path, const string& line) {
    g.writes.push_back(make_pair(path, line));
    if (g.write_fail)
      return false;
    if (g.files.find(path) != g.files.end())
      g.files[path] = line;
    return true;
  }
};

static void gui_print_color(const string& color, const string& msg) {
  g.warnings.push_back(color + ":" + msg);
}
"""

GPP_STUB_MAIN = r"""
int main() {
  const string node = "/sys/devices/virtual/misc/sprd_flash/test";
  g.values["of_flashlight_enable"] = "1";
  g.values["of_fl_path_1"] = node;
  g.values["of_fl_path_2"] = "";
  g.values["of_flash_on"] = "0";
  g.exists_paths.insert(node);

  // First press: off -> on writes 0x0012 with trailing newline.
  GUIAction::flashlightImpl(std::string(""));
  if (g.writes.size() != 1 || g.writes[0].first != node ||
      g.writes[0].second != "0x0012\n")
    return 1;
  if (g.values["of_flash_on"] != "1")
    return 2;

  // Second press: on -> off writes 0x0013 with trailing newline.
  GUIAction::flashlightImpl(std::string(""));
  if (g.writes.size() != 2 || g.writes[1].first != node ||
      g.writes[1].second != "0x0013\n")
    return 3;
  if (g.values["of_flash_on"] != "0")
    return 4;

  // Missing node: no write, state unchanged, warning, no crash.
  g.exists_paths.erase(node);
  g.writes.clear();
  g.warnings.clear();
  GUIAction::flashlightImpl(std::string(""));
  if (!g.writes.empty())
    return 5;
  if (g.values["of_flash_on"] != "0")
    return 6;
  if (g.warnings.empty())
    return 7;

  // Write failure: warning, state unchanged, no crash.
  g.exists_paths.insert(node);
  g.write_fail = true;
  g.writes.clear();
  g.warnings.clear();
  GUIAction::flashlightImpl(std::string(""));
  if (g.writes.size() != 1 || g.writes[0].second != "0x0012\n")
    return 8;
  if (g.values["of_flash_on"] != "0")
    return 9;
  if (g.warnings.empty())
    return 10;
  g.write_fail = false;

  // Generic LED path (normal brightness/max_brightness) stays unchanged.
  const string led = "/sys/class/leds/led:torch_0";
  const string bright = led + "/brightness";
  const string maxp = led + "/max_brightness";
  g.values["of_fl_path_1"] = led;
  g.values["of_fl_path_2"] = "";
  g.values["of_flash_on"] = "0";
  g.exists_paths.clear();
  g.exists_paths.insert(bright);
  g.exists_paths.insert(maxp);
  g.files.clear();
  g.files[maxp] = "255";
  g.files[bright] = "0";
  g.writes.clear();
  g.warnings.clear();
  GUIAction::flashlightImpl(std::string(""));
  if (g.values["of_flash_on"] != "1")
    return 11;
  if (g.writes.size() != 1 || g.writes[0].first != bright ||
      g.writes[0].second != "255")
    return 12;
  g.writes.clear();
  GUIAction::flashlightImpl(std::string(""));
  if (g.values["of_flash_on"] != "0")
    return 13;
  if (g.writes.size() != 1 || g.writes[0].first != bright ||
      g.writes[0].second != "0")
    return 14;

  // OF_FL_PATH2 generic LED path remains functional and writes no magic.
  const string led2 = "/sys/class/leds/led:switch_0";
  const string bright2 = led2 + "/brightness";
  const string maxp2 = led2 + "/max_brightness";
  g.values["of_fl_path_1"] = led;
  g.values["of_fl_path_2"] = led2;
  g.values["of_flash_on"] = "1";
  g.exists_paths.insert(bright);
  g.exists_paths.insert(maxp);
  g.exists_paths.insert(bright2);
  g.exists_paths.insert(maxp2);
  g.files.clear();
  g.files[maxp] = "255";
  g.files[bright] = "1";
  g.files[maxp2] = "255";
  g.files[bright2] = "1";
  g.writes.clear();
  g.warnings.clear();
  GUIAction::flashlightImpl(std::string(""));
  if (g.writes.size() != 2)
    return 15;
  if (g.writes[0].first != bright || g.writes[0].second != "0")
    return 16;
  if (g.writes[1].first != bright2 || g.writes[1].second != "0")
    return 17;
  if (g.values["of_flash_on"] != "0")
    return 18;

  // Empty path configuration still uses upstream default LED fallback.
  const string fallback_old = "/sys/class/leds/flashlight/brightness";
  const string fallback_old_dir = "/sys/class/leds/flashlight";
  const string fallback_bright = fallback_old_dir + "/brightness";
  const string fallback_max = fallback_old_dir + "/max_brightness";
  g.values["of_fl_path_1"] = "";
  g.values["of_fl_path_2"] = "";
  g.values["of_flash_on"] = "0";
  g.exists_paths.clear();
  g.exists_paths.insert(fallback_old);
  g.exists_paths.insert(fallback_bright);
  g.exists_paths.insert(fallback_max);
  g.files.clear();
  g.files[fallback_max] = "7";
  g.files[fallback_bright] = "0";
  g.writes.clear();
  GUIAction::flashlightImpl(std::string(""));
  if (g.writes.size() != 1 || g.writes[0].first != fallback_bright ||
      g.writes[0].second != "7")
    return 19;

  printf("flashlight stub tests passed\n");
  return 0;
}
"""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def run_patcher(*args):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-B", PATCHER, *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )


def extract_function(text: str, signature: str) -> str:
    start = text.find(signature)
    if start < 0:
        raise AssertionError("%s definition not found" % signature)
    brace = text.find("{", start)
    if brace < 0:
        raise AssertionError("%s opening brace not found" % signature)
    depth = 0
    for index in range(brace, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    raise AssertionError("%s closing brace not found" % signature)


class PatchFlashlightTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(
            prefix="rmx3834-flashlight-test-", dir=TEST_TMP_BASE
        )
        self.addCleanup(shutil.rmtree, self.tmpdir, ignore_errors=True)
        self.path = os.path.join(self.tmpdir, "action.cpp")
        self.write_fixture(SYNTHETIC_FIXTURE)

    def write_fixture(self, text: str) -> None:
        with open(self.path, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)

    def read_bytes(self) -> bytes:
        with open(self.path, "rb") as handle:
            return handle.read()

    def read_text(self) -> str:
        return self.read_bytes().decode("utf-8")

    def snapshot(self):
        st = os.stat(self.path)
        return (
            self.read_bytes(),
            stat.S_IMODE(st.st_mode),
            st.st_ino,
            st.st_mtime_ns,
        )

    def assert_no_temp_leftovers(self):
        names = sorted(os.listdir(self.tmpdir))
        self.assertEqual(names, [os.path.basename(self.path)])

    def assert_required_markers(self, stdout: str):
        lines = stdout.splitlines()
        for marker in REQUIRED_MARKERS:
            self.assertIn(marker, lines)

    def test_fixture_contains_each_anchor_exactly_once(self):
        for label, old, _new in patcher.PATCH_TRANSFORMS:
            self.assertEqual(
                SYNTHETIC_FIXTURE.count(old), 1, "anchor count for %s" % label
            )
        ok, failures = patcher.check_invariants(SYNTHETIC_FIXTURE)
        self.assertFalse(ok)
        self.assertTrue(failures)

    def test_successful_patch_atomic_report_and_mode_preservation(self):
        os.chmod(self.path, 0o640)
        before = self.read_bytes()
        before_text = before.decode("utf-8")
        before_st = os.stat(self.path)

        result = run_patcher(self.path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        after = self.read_bytes()
        after_text = after.decode("utf-8")
        after_st = os.stat(self.path)

        self.assertNotEqual(before, after)
        self.assertIn(
            "sha256_before=" + sha256_bytes(before), result.stdout.splitlines()
        )
        self.assertIn(
            "sha256_after=" + sha256_bytes(after), result.stdout.splitlines()
        )
        delta = patcher.line_count(after_text) - patcher.line_count(before_text)
        self.assertGreater(delta, 0)
        self.assertIn("line_count_delta=%+d" % delta, result.stdout.splitlines())
        self.assertIn("PATCHED: " + self.path, result.stdout.splitlines())
        self.assert_required_markers(result.stdout)

        self.assertIn("static int sprd_flashlight_write(", after_text)
        self.assertEqual(
            after_text.count("static int sprd_flashlight_write("), 1
        )
        self.assertIn(
            'path_one == "/sys/devices/virtual/misc/sprd_flash/test"',
            after_text,
        )
        self.assertIn('value = "0x0012\\n";', after_text)
        self.assertIn('value = "0x0013\\n";', after_text)
        self.assertIn('if (state == "0")', after_text)
        self.assertIn('fl_used == "0" ? "1" : "0"', after_text)
        self.assertIn("if (!TWFunc::Path_Exists(node))", after_text)
        self.assertIn("if (!TWFunc::write_to_file(node, value))", after_text)
        self.assertIn('return -1;', after_text)
        self.assertNotIn(patcher.OLD_PATH_ONE_START, after_text)
        # The generic OF_FL_PATH2 block and brightness fallbacks are untouched.
        self.assertIn(
            '\t\tif (!path_two.empty()) {\n'
            '\t\t\tbright_two = path_two + "/brightness";\n'
            '\t\t\tmax_two = path_two + "/max_brightness";\n',
            after_text,
        )
        self.assertIn(
            'TWFunc::write_to_file(bright_two, max_brt_two);', after_text
        )
        self.assertIn('TWFunc::write_to_file(bright_two, "0");', after_text)
        self.assertIn(
            'if (TWFunc::Path_Exists("/sys/class/leds/flashlight/brightness")) {',
            after_text,
        )
        self.assertLess(
            after_text.index('path_one == "/sys/devices/virtual/misc/sprd_flash/test"'),
            after_text.index('bright_one = path_one + "/brightness";'),
        )
        # Everything from the upstream brightness path onward (normal path_one
        # LED handling and the OF_FL_PATH2 generic LED path) is byte-identical.
        tail_anchor = 'bright_one = path_one + "/brightness";\n'
        self.assertEqual(
            after_text[after_text.index(tail_anchor):],
            before_text[before_text.index(tail_anchor):],
        )
        self.assertEqual(stat.S_IMODE(after_st.st_mode), 0o640)
        self.assertNotEqual(before_st.st_ino, after_st.st_ino)
        self.assert_no_temp_leftovers()

    def test_helper_guards_missing_node_write_failure_and_success_only_state(self):
        patched = patcher.patch_text(SYNTHETIC_FIXTURE)
        helper = extract_function(patched, "static int sprd_flashlight_write(")
        node_guard = "if (!TWFunc::Path_Exists(node))"
        write_guard = "if (!TWFunc::write_to_file(node, value))"
        self.assertIn(node_guard, helper)
        self.assertIn(write_guard, helper)
        node_block = helper[
            helper.index(node_guard):helper.index("const char* value")
        ]
        self.assertIn('gui_print_color("warning"', node_block)
        self.assertIn("return -1;", node_block)
        self.assertNotIn("write_to_file", node_block)
        write_block = helper[helper.index(write_guard):]
        self.assertIn('gui_print_color("warning"', write_block)
        self.assertIn("return -1;", write_block)
        self.assertLess(
            helper.index('value = "0x0012\\n";'),
            helper.index(write_guard),
        )
        self.assertLess(
            helper.index('value = "0x0013\\n";'),
            helper.index(write_guard),
        )

        function = extract_function(
            patched, "int GUIAction::flashlightImpl(std::string arg __unused)"
        )
        marker_guard = 'if (path_one == "/sys/devices/virtual/misc/sprd_flash/test") {'
        toggle = (
            'if (sprd_flashlight_write(path_one, fl_used) == 0) {\n'
            '\t\t\t\t\tDataManager::SetValue("of_flash_on", '
            'fl_used == "0" ? "1" : "0");\n'
            "\t\t\t\t}"
        )
        self.assertIn(marker_guard, function)
        self.assertIn(toggle, function)
        marker_block = function[
            function.index(marker_guard):function.index(
                'bright_one = path_one + "/brightness";'
            )
        ]
        self.assertEqual(marker_block.count("SetValue"), 1)
        self.assertEqual(marker_block.count("sprd_flashlight_write"), 1)
        self.assertIn("return 0;", marker_block)

    def test_idempotent_second_run_does_not_rewrite(self):
        first = run_patcher(self.path)
        self.assertEqual(first.returncode, 0, first.stderr)
        before = self.snapshot()
        patched_text = before[0].decode("utf-8")

        second = run_patcher(self.path)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(second.stderr, "")
        self.assertIn("ALREADY PATCHED:", second.stdout)
        self.assert_required_markers(second.stdout)
        self.assertEqual(self.read_text(), patched_text)
        self.assertEqual(self.snapshot(), before)
        self.assert_no_temp_leftovers()

    def test_dry_run_reports_but_does_not_modify(self):
        os.chmod(self.path, 0o644)
        before = self.snapshot()
        result = run_patcher("--dry-run", self.path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertIn("DRY RUN:", result.stdout)
        self.assertEqual(self.snapshot(), before)
        self.assert_required_markers(result.stdout)
        lines = result.stdout.splitlines()
        self.assertNotIn("PATCHED: " + self.path, lines)
        expected_patched = patcher.patch_text(
            before[0].decode("utf-8")
        ).encode("utf-8")
        self.assertIn("sha256_before=" + sha256_bytes(before[0]), lines)
        self.assertIn("sha256_after=" + sha256_bytes(expected_patched), lines)
        self.assertNotEqual(
            sha256_bytes(before[0]), sha256_bytes(expected_patched)
        )
        self.assert_no_temp_leftovers()

    def test_check_fails_on_pristine_then_passes_and_detects_drift(self):
        before = self.snapshot()
        pristine = run_patcher("--check", self.path)
        self.assertEqual(pristine.returncode, 1)
        self.assertIn("CHECK FAIL:", pristine.stderr)
        self.assertIn("marker sprd_flashlight_write=missing", pristine.stdout)
        self.assertIn("marker old_path_one_start=present", pristine.stdout)
        self.assertEqual(self.snapshot(), before)
        self.assert_no_temp_leftovers()

        patched = run_patcher(self.path)
        self.assertEqual(patched.returncode, 0, patched.stderr)
        patched_snapshot = self.snapshot()
        ok = run_patcher("--check", self.path)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertIn("CHECK PASS:", ok.stdout)
        self.assert_required_markers(ok.stdout)
        self.assertEqual(self.snapshot(), patched_snapshot)

        drifted = patched_snapshot[0].decode("utf-8").replace(
            'value = "0x0012\\n";', 'value = "0x0012";', 1
        )
        self.write_fixture(drifted)
        drift_snapshot = self.snapshot()
        failed = run_patcher("--check", self.path)
        self.assertEqual(failed.returncode, 1)
        self.assertIn("CHECK FAIL:", failed.stderr)
        self.assertIn("missing required marker sprd_light_on", failed.stderr)
        self.assertEqual(self.snapshot(), drift_snapshot)
        self.assert_no_temp_leftovers()

    def test_missing_and_ambiguous_anchors_fail_atomically(self):
        for label, old, _new in patcher.PATCH_TRANSFORMS:
            with self.subTest(anchor=label):
                broken = SYNTHETIC_FIXTURE.replace(old, "", 1)
                self.assertNotEqual(broken, SYNTHETIC_FIXTURE)
                self.write_fixture(broken)
                os.chmod(self.path, 0o640)
                before = self.snapshot()
                result = run_patcher(self.path)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("ERROR:", result.stderr)
                self.assertIn("missing expected source anchor", result.stderr)
                self.assertIn(label, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(self.snapshot(), before)
                self.assert_no_temp_leftovers()

        duplicated = SYNTHETIC_FIXTURE.replace(
            patcher.OLD_FLASHLIGHT_SIGNATURE,
            patcher.OLD_FLASHLIGHT_SIGNATURE
            + patcher.OLD_FLASHLIGHT_SIGNATURE,
            1,
        )
        self.write_fixture(duplicated)
        before = self.snapshot()
        result = run_patcher(self.path)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ambiguous source anchor (2 matches)", result.stderr)
        self.assertEqual(self.snapshot(), before)
        self.assert_no_temp_leftovers()

    def test_malformed_source_failures_leave_file_untouched(self):
        cases = (
            ("empty", b""),
            (
                "truncated",
                SYNTHETIC_FIXTURE.split("int GUIAction::flashlightImpl", 1)[0]
                .encode("utf-8"),
            ),
            (
                "invalid-utf8",
                SYNTHETIC_FIXTURE.encode("utf-8") + b"\xff\xfe\n",
            ),
        )
        for name, data in cases:
            with self.subTest(case=name):
                with open(self.path, "wb") as handle:
                    handle.write(data)
                os.chmod(self.path, 0o640)
                before = self.snapshot()
                result = run_patcher(self.path)
                self.assertEqual(result.returncode, 1)
                self.assertIn("ERROR:", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(self.snapshot(), before)
                self.assert_no_temp_leftovers()

        missing = os.path.join(self.tmpdir, "does-not-exist.cpp")
        result = run_patcher(missing)
        self.assertEqual(result.returncode, 1)
        self.assertIn("ERROR: file not found:", result.stderr)

    def test_atomic_replace_failure_leaves_original_untouched(self):
        os.chmod(self.path, 0o640)
        before = self.snapshot()
        stdout = io.StringIO()
        stderr = io.StringIO()
        with mock.patch.object(
            patcher.os, "replace", side_effect=OSError("simulated replace failure")
        ):
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(
                stderr
            ):
                rc = patcher.main([self.path])
        self.assertEqual(rc, 1)
        self.assertIn("ERROR:", stderr.getvalue())
        self.assertIn("simulated replace failure", stderr.getvalue())
        self.assertEqual(self.snapshot(), before)
        self.assert_no_temp_leftovers()

    def test_partial_patch_state_is_refused_without_writing(self):
        partial = SYNTHETIC_FIXTURE.replace(
            patcher.OLD_FLASHLIGHT_SIGNATURE,
            patcher.NEW_FLASHLIGHT_SIGNATURE,
            1,
        )
        self.assertNotEqual(partial, SYNTHETIC_FIXTURE)
        self.write_fixture(partial)
        before = self.snapshot()
        result = run_patcher(self.path)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("partial/unknown patch state", result.stderr)
        self.assertEqual(self.snapshot(), before)
        self.assert_no_temp_leftovers()

        dry = run_patcher("--dry-run", self.path)
        self.assertNotEqual(dry.returncode, 0)
        self.assertEqual(self.snapshot(), before)

    @unittest.skipUnless(
        GIT and os.path.isdir(UPSTREAM_REPO),
        "upstream reference repo %s unavailable" % UPSTREAM_REPO,
    )
    def test_exact_anchor_matches_upstream_origin_fox_12_1_action_cpp(self):
        result = subprocess.run(
            [GIT, "-C", UPSTREAM_REPO, "show", UPSTREAM_REF],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.assertEqual(
            result.returncode,
            0,
            "git show %s failed: %s"
            % (UPSTREAM_REF, result.stderr.decode("utf-8", "replace")),
        )
        upstream_bytes = result.stdout
        upstream_text = upstream_bytes.decode("utf-8")

        for label, old, _new in patcher.PATCH_TRANSFORMS:
            self.assertEqual(
                upstream_text.count(old),
                1,
                "upstream %s anchor count for %s" % (UPSTREAM_REF, label),
            )
        patcher.preflight_anchors(upstream_text)
        self.assertIn("/sys/class/leds/flashlight/brightness", upstream_text)
        self.assertNotIn("sprd_flashlight_write", upstream_text)

        copy_dir = tempfile.mkdtemp(
            prefix="rmx3834-torch-upstream-test-", dir=TEST_TMP_BASE
        )
        self.addCleanup(shutil.rmtree, copy_dir, ignore_errors=True)
        copy_path = os.path.join(copy_dir, "action.cpp")
        with open(copy_path, "wb") as handle:
            handle.write(upstream_bytes)

        check_before = run_patcher("--check", copy_path)
        self.assertEqual(check_before.returncode, 1)
        self.assertIn("CHECK FAIL:", check_before.stderr)
        with open(copy_path, "rb") as handle:
            self.assertEqual(handle.read(), upstream_bytes)

        patch = run_patcher(copy_path)
        self.assertEqual(patch.returncode, 0, patch.stderr)
        self.assertEqual(patch.stderr, "")
        self.assertIn(
            "sha256_before=" + sha256_bytes(upstream_bytes),
            patch.stdout.splitlines(),
        )
        with open(copy_path, "rb") as handle:
            patched = handle.read()
        self.assertIn(
            "sha256_after=" + sha256_bytes(patched),
            patch.stdout.splitlines(),
        )
        patched_text = patched.decode("utf-8")
        before_lines = upstream_text.count("\n")
        after_lines = patched_text.count("\n")
        self.assertIn(
            "line_count_delta=%+d" % (after_lines - before_lines),
            patch.stdout.splitlines(),
        )
        self.assert_required_markers(patch.stdout)
        self.assertIn("PATCHED: " + copy_path, patch.stdout.splitlines())

        self.assertIn("static int sprd_flashlight_write(", patched_text)
        self.assertEqual(
            patched_text.count("static int sprd_flashlight_write("), 1
        )
        self.assertIn('value = "0x0012\\n";', patched_text)
        self.assertIn('value = "0x0013\\n";', patched_text)
        self.assertIn('fl_used == "0" ? "1" : "0"', patched_text)
        self.assertNotIn(patcher.OLD_PATH_ONE_START, patched_text)
        # Verify upstream path_two block survived byte-for-byte.
        path_two_start = (
            '\t\tif (!path_two.empty()) {\n'
            '\t\t\tbright_two = path_two + "/brightness";\n'
        )
        self.assertEqual(upstream_text.count(path_two_start), 1)
        self.assertEqual(patched_text.count(path_two_start), 1)
        self.assertIn(
            path_two_start
            + upstream_text.split(path_two_start, 1)[1].split("\t\t}\n\t\t}\n  }", 1)[0],
            patched_text,
        )

        verify = run_patcher("--check", copy_path)
        self.assertEqual(verify.returncode, 0, verify.stderr)
        self.assertIn("CHECK PASS:", verify.stdout)
        again = run_patcher(copy_path)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("ALREADY PATCHED:", again.stdout)
        with open(copy_path, "rb") as handle:
            self.assertEqual(handle.read(), patched)
        with open(copy_path, "rb") as handle:
            self.assertEqual(handle.read(), patched)
        # Reference repo must remain readable/unchanged by the test.
        second_show = subprocess.run(
            [GIT, "-C", UPSTREAM_REPO, "show", UPSTREAM_REF],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.assertEqual(second_show.returncode, 0)
        self.assertEqual(second_show.stdout, upstream_bytes)

    @unittest.skipUnless(GXX, "g++ compiler unavailable")
    def test_compiled_stub_on_off_state_node_missing_and_generic_leds(self):
        patch = run_patcher(self.path)
        self.assertEqual(patch.returncode, 0, patch.stderr)
        patched_text = self.read_text()
        helper = extract_function(
            patched_text, "static int sprd_flashlight_write("
        )
        function = extract_function(
            patched_text, "int GUIAction::flashlightImpl(std::string arg __unused)"
        )
        source = (
            GPP_STUB_PREFIX
            + "\n"
            + helper
            + "\n"
            + function
            + "\n"
            + GPP_STUB_MAIN
        )
        src_path = os.path.join(self.tmpdir, "flashlight_stub.cpp")
        exe_path = os.path.join(self.tmpdir, "flashlight_stub")
        with open(src_path, "w", encoding="utf-8") as handle:
            handle.write(source)
        compile_result = subprocess.run(
            [
                GXX,
                "-std=c++17",
                "-Wall",
                "-Wextra",
                "-Werror=address",
                src_path,
                "-o",
                exe_path,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(
            compile_result.returncode,
            0,
            "g++ failed:\n%s\n%s"
            % (compile_result.stdout, compile_result.stderr),
        )
        run_result = subprocess.run(
            [exe_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(
            run_result.returncode,
            0,
            "stub binary failed rc=%d stdout=%s stderr=%s"
            % (
                run_result.returncode,
                run_result.stdout,
                run_result.stderr,
            ),
        )
        self.assertIn("flashlight stub tests passed", run_result.stdout)


if __name__ == "__main__":
    unittest.main()
