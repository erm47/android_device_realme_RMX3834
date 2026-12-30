#!/usr/bin/env python3
"""Tests for tools/patch_fox_theme.py (stdlib unittest only).

Covers:
  * synthetic minimal theme/source fixture containing every exact upstream
    anchor once, with well-formed XML around the patched blocks;
  * successful multi-file atomic patch, mode preservation, SHA-256/line-delta
    report, XML well-formedness and no leftover temporary files;
  * idempotency (second run verifies and does not rewrite any file);
  * --dry-run and --check pass/fail behavior and drift detection;
  * missing/ambiguous anchors fail atomically for every target file, leaving
    all files untouched;
  * partial or mixed patch tree states are refused without writing;
  * 720x1600 layout coordinate verification for About cards, Time zone /
    language rows, Theme workshop rows/captions, flash-image-confirm list and
    slider/button clearances above the y=1552..1600 gesture strip;
  * splash.xml resolution typo fix and gui/pages.cpp missing-height guard;
  * optional temp-copy test against the local upstream fox_12.1 reference git
    repository, skipped cleanly when it is absent.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
DEVICE_DIR = os.path.dirname(TESTS_DIR)
TOOLS_DIR = os.path.join(DEVICE_DIR, "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import patch_fox_theme as patcher  # noqa: E402

PATCHER = os.path.join(TOOLS_DIR, "patch_fox_theme.py")
UPSTREAM_GIT_DIR = "/opt/rmx3834/rmx3834-work/ref/orangefox_recovery/.git"
UPSTREAM_REF = "origin/fox_12.1"
GIT = shutil.which("git")

if os.path.isdir("/tmp/rmx3834") and os.access("/tmp/rmx3834", os.W_OK):
    TEST_TMP_BASE = "/tmp/rmx3834"
else:
    TEST_TMP_BASE = tempfile.gettempdir()

# Locked runtime panel geometry for the RMX3834 stock fox_12.1 theme:
# 720x1600 physical, theme scale width=720/1080=2/3, height=1600/1600=1.
# navbar.xml adds 96 to screen_h for the gesture area: screen_h=1696,
# gesture strip starts at 1600-48=1552.
PANEL_H = 1600
GESTURE_TOP = 1552
SCREEN_H = 1696
CAPTION_H = 30       # caption font 36*2/3=24px + FreeType max-height pad
BODY1_H = 35         # body1 font 42*2/3=28px + pad
ABOUT_NAME_H = 43    # font_l 52*2/3~35px + pad
ABOUT_CARD_H = 224   # card.svg 1080x336 scaled by 2/3 both axes
WORKSHOP_R = 84      # style_shadow 252x252 scaled by 2/3 -> 168/2
STYLE_BTN_H = 108    # db.png 264x108 scaled width only -> high 108
MB_H_HIDE = 120
LB_L1 = 90
LB_GROUP_L2 = 260
FLASH_BTN_Y = SCREEN_H - 579   # row_btn2_y -> 1117
FLASH_BTN_H = 108              # btn_h
SLIDER_TEXT_Y = SCREEN_H - 425  # 1271
SLIDER_Y = SCREEN_H - 320       # 1376
SLIDER_MAX_H = 128  # conservative (SVG 984x128 scaled 2/3 -> 85)

EXPECTED_RELPATHS = (
    "gui/theme/portrait_hdpi/resources/vars.xml",
    "gui/theme/portrait_hdpi/pages/settings.xml",
    "gui/theme/portrait_hdpi/pages/customization.xml",
    "gui/theme/portrait_hdpi/pages/install.xml",
    "gui/theme/portrait_hdpi/splash.xml",
    "gui/pages.cpp",
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def run_patcher(*args):
    return subprocess.run(
        [sys.executable, PATCHER] + list(args),
        capture_output=True,
        text=True,
        timeout=60,
    )


def addlo(expr: str) -> int:
    """Resolve simple %cutout_w%+N / N+%cutout_w% expressions with cutout=0."""
    text = expr.replace("%cutout_w%", "0")
    parts = [part.strip() for part in text.split("+")]
    total = 0
    for part in parts:
        if part == "":
            continue
        total += int(part)
    return total


def parse_xml(path: str) -> ET.Element:
    with open(path, "r", encoding="utf-8") as handle:
        return ET.fromstring(handle.read())


def variables_from_vars_xml(path: str) -> dict:
    root = parse_xml(path)
    result = {}
    for node in root.iter("variable"):
        name = node.attrib.get("name")
        value = node.attrib.get("value", "")
        if name:
            result[name] = value
    return result


def text_of(node: ET.Element) -> str:
    return "".join(node.itertext()).strip()


def child_placement(node: ET.Element) -> ET.Element:
    placement = node.find("placement")
    if placement is None:
        raise AssertionError("element has no placement child")
    return placement


def find_by_text(root: ET.Element, tag: str, text: str) -> ET.Element:
    for node in root.iter(tag):
        if text_of(node) == text:
            return node
    raise AssertionError("no <%s> with text %r" % (tag, text))


def build_synthetic_tree(root_dir: str) -> None:
    """Create a minimal tree containing all exact old anchors as valid files."""
    paths = {
        "vars": os.path.join(
            root_dir, "gui/theme/portrait_hdpi/resources/vars.xml"
        ),
        "settings": os.path.join(
            root_dir, "gui/theme/portrait_hdpi/pages/settings.xml"
        ),
        "customization": os.path.join(
            root_dir, "gui/theme/portrait_hdpi/pages/customization.xml"
        ),
        "install": os.path.join(
            root_dir, "gui/theme/portrait_hdpi/pages/install.xml"
        ),
        "splash": os.path.join(
            root_dir, "gui/theme/portrait_hdpi/splash.xml"
        ),
        "pages": os.path.join(root_dir, "gui/pages.cpp"),
    }
    for path in paths.values():
        os.makedirs(os.path.dirname(path), exist_ok=True)

    vars_xml = (
        '<?xml version="1.0"?>\n<recovery>\n\t<variables>\n'
        + patcher.OLD_WS_CARDS
        + patcher.OLD_CARDTXT
        + patcher.OLD_CARDS
        + patcher.OLD_MTAGS
        + patcher.OLD_IMAGES
        + "\t</variables>\n</recovery>\n"
    )
    settings_xml = (
        '<?xml version="1.0"?>\n<recovery>\n\t<pages>\n'
        '\t\t<page name="ext_time">\n'
        + patcher.OLD_EXT_TZ_LIST
        + "\t\t\t</listbox>\n"
        + patcher.OLD_EXT_OPTIONS
        + "\t\t\t\t</listitem>\n\t\t\t</listbox>\n"
        + patcher.OLD_EXT_OFFSET
        + patcher.OLD_EXT_LANGUAGE
        + "\t\t</page>\n\t</pages>\n</recovery>\n"
    )
    customization_xml = (
        '<?xml version="1.0"?>\n<recovery>\n\t<pages>\n'
        '\t\t<page name="ext_custom_theme">\n'
        + patcher.OLD_CUSTOM_FOX
        + patcher.OLD_CUSTOM_THEMES
        + patcher.OLD_CUSTOM_ACCENT
        + "\t\t</page>\n\t</pages>\n</recovery>\n"
    )
    install_xml = (
        '<?xml version="1.0"?>\n<recovery>\n\t<pages>\n'
        '\t\t<page name="flash_image_confirm">\n'
        + patcher.OLD_FLASH_PART
        + patcher.OLD_FLASH_OPTIONS_CAPTION
        + patcher.OLD_FLASH_OPTIONS_LIST
        + "\t\t</page>\n\t</pages>\n</recovery>\n"
    )
    splash_xml = (
        '<?xml version="1.0"?>\n<recovery>\n'
        "\t<details>\n"
        + patcher.OLD_SPLASH_RES
        + "\t\t<themeversion>3</themeversion>\n"
        "\t</details>\n</recovery>\n"
    )
    pages_cpp = (
        "// Synthetic minimal gui/pages.cpp fixture for patch_fox_theme tests.\n"
        "namespace {\n"
        "struct Stub {\n"
        "int LoadDetails() {\n"
        "\txml_node<>* resolution = 0;\n"
        "\txml_attribute<>* resize_attr = 0;\n"
        "\tint height = 0;\n"
        + patcher.OLD_PAGESCPP_GUARD
        + "\treturn height;\n"
        "}\n"
        "};\n"
        "}  // namespace\n"
    )
    contents = {
        paths["vars"]: vars_xml,
        paths["settings"]: settings_xml,
        paths["customization"]: customization_xml,
        paths["install"]: install_xml,
        paths["splash"]: splash_xml,
        paths["pages"]: pages_cpp,
    }
    for path, text in contents.items():
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
    os.chmod(paths["vars"], 0o640)
    os.chmod(paths["pages"], 0o600)


def tree_snapshot(root_dir: str) -> dict:
    snapshot = {}
    for dirpath, dirnames, filenames in os.walk(root_dir):
        dirnames.sort()
        for name in sorted(filenames):
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, root_dir)
            with open(path, "rb") as handle:
                data = handle.read()
            st = os.stat(path)
            snapshot[rel] = (
                data,
                stat.S_IMODE(st.st_mode),
                st.st_ino,
                st.st_mtime_ns,
            )
    return snapshot


def assert_no_temp_files(testcase: unittest.TestCase, root_dir: str) -> None:
    for _dirpath, _dirnames, filenames in os.walk(root_dir):
        for name in filenames:
            testcase.assertFalse(
                name.endswith(".tmp") or name.startswith("."),
                "leftover temporary file: %s" % name,
            )


class PatchFoxThemeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.mkdtemp(
            prefix="rmx3834-fox-theme-test-", dir=TEST_TMP_BASE
        )
        self.addCleanup(shutil.rmtree, self.tmpdir, ignore_errors=True)
        self.tree = os.path.join(self.tmpdir, "recovery")
        os.makedirs(self.tree)
        build_synthetic_tree(self.tree)

    def path_of(self, relpath: str) -> str:
        return os.path.join(self.tree, relpath)

    def read_rel(self, relpath: str) -> str:
        with open(self.path_of(relpath), "r", encoding="utf-8") as handle:
            return handle.read()

    def write_rel(self, relpath: str, text: str) -> None:
        with open(self.path_of(relpath), "w", encoding="utf-8", newline="") as handle:
            handle.write(text)

    def replace_rel(self, relpath: str, old: str, new: str) -> None:
        text = self.read_rel(relpath)
        self.assertIn(old, text)
        self.write_rel(relpath, text.replace(old, new, 1))

    def test_expected_file_specs_and_fixture_anchors(self) -> None:
        self.assertEqual(
            tuple(spec.relpath for spec in patcher.FILE_SPECS),
            EXPECTED_RELPATHS,
        )
        for spec in patcher.FILE_SPECS:
            path = self.path_of(spec.relpath)
            self.assertTrue(os.path.isfile(path), path)
            with open(path, "r", encoding="utf-8") as handle:
                text = handle.read()
            for transform in spec.transforms:
                self.assertEqual(
                    text.count(transform.old),
                    1,
                    "%s anchor %s" % (spec.relpath, transform.name),
                )
            ok, failures = patcher.check_file_invariants(text, spec)
            self.assertFalse(ok)
            self.assertTrue(failures)
            if spec.is_xml:
                ET.fromstring(text)

    def test_successful_patch_atomic_report_and_xml(self) -> None:
        before = tree_snapshot(self.tree)
        result = run_patcher(self.tree)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        after = tree_snapshot(self.tree)
        self.assertIn("PATCHED: " + self.tree, result.stdout.splitlines())
        self.assertNotIn("Traceback", result.stderr)

        for spec in patcher.FILE_SPECS:
            rel = spec.relpath
            self.assertNotEqual(before[rel][0], after[rel][0], rel)
            # Permissions preserved; same-directory replace changes inode.
            self.assertEqual(before[rel][1], after[rel][1], rel)
            self.assertNotEqual(before[rel][2], after[rel][2], rel)
            self.assertIn("path=" + self.path_of(rel), result.stdout.splitlines())
            self.assertIn(
                "sha256_before=" + sha256_bytes(before[rel][0]),
                result.stdout.splitlines(),
            )
            self.assertIn(
                "sha256_after=" + sha256_bytes(after[rel][0]),
                result.stdout.splitlines(),
            )
            for transform in spec.transforms:
                self.assertIn(
                    "marker %s=present" % transform.name,
                    result.stdout.splitlines(),
                )
                self.assertIn(
                    "marker old_%s=absent" % transform.name,
                    result.stdout.splitlines(),
                )
            if spec.is_xml:
                parsed = parse_xml(self.path_of(rel))
                self.assertEqual(parsed.tag, "recovery")
        self.assertIn(
            "marker splash_resizing=absent", result.stdout.splitlines()
        )
        self.assertIn("line_count_delta=+4", result.stdout.splitlines())
        assert_no_temp_files(self, self.tree)

    def test_idempotent_second_run_does_not_rewrite(self) -> None:
        first = run_patcher(self.tree)
        self.assertEqual(first.returncode, 0, first.stderr)
        snapshot = tree_snapshot(self.tree)
        second = run_patcher(self.tree)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(second.stderr, "")
        self.assertIn(
            "ALREADY PATCHED: %s verified (no write needed)" % self.tree,
            second.stdout,
        )
        self.assertEqual(tree_snapshot(self.tree), snapshot)
        assert_no_temp_files(self, self.tree)

    def test_dry_run_reports_but_does_not_modify(self) -> None:
        before = tree_snapshot(self.tree)
        result = run_patcher("--dry-run", self.tree)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertIn("DRY RUN: %s would be patched (no write)" % self.tree, result.stdout)
        self.assertEqual(tree_snapshot(self.tree), before)
        self.assertNotIn("PATCHED: " + self.tree, result.stdout.splitlines())
        self.assertIn("line_count_delta=+4", result.stdout.splitlines())
        assert_no_temp_files(self, self.tree)

    def test_check_fails_on_pristine_then_passes_and_detects_drift(self) -> None:
        before = tree_snapshot(self.tree)
        pristine = run_patcher("--check", self.tree)
        self.assertEqual(pristine.returncode, 1)
        self.assertIn("CHECK FAIL:", pristine.stderr)
        self.assertIn("marker workshop_row_y=missing", pristine.stdout)
        self.assertIn("marker old_workshop_row_y=present", pristine.stdout)
        self.assertEqual(tree_snapshot(self.tree), before)

        patched = run_patcher(self.tree)
        self.assertEqual(patched.returncode, 0, patched.stderr)
        patched_snapshot = tree_snapshot(self.tree)
        ok = run_patcher("--check", self.tree)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertIn("CHECK PASS:", ok.stdout)
        self.assertEqual(tree_snapshot(self.tree), patched_snapshot)

        drifted = patched_snapshot[EXPECTED_RELPATHS[4]][0].decode("utf-8").replace(
            'height="1920"', 'h="1920"', 1
        )
        self.write_rel(EXPECTED_RELPATHS[4], drifted)
        drift_snapshot = tree_snapshot(self.tree)
        failed = run_patcher("--check", self.tree)
        self.assertEqual(failed.returncode, 1)
        self.assertIn("CHECK FAIL:", failed.stderr)
        self.assertIn("splash_resolution_height", failed.stderr)
        self.assertEqual(tree_snapshot(self.tree), drift_snapshot)
        assert_no_temp_files(self, self.tree)

    def test_missing_anchor_fails_atomically_for_every_target(self) -> None:
        for spec in patcher.FILE_SPECS:
            for transform in spec.transforms:
                with self.subTest(file=spec.relpath, anchor=transform.name):
                    tree = os.path.join(
                        self.tmpdir, "missing-%s-%s" % (
                            os.path.basename(spec.relpath),
                            transform.name,
                        )
                    )
                    build_synthetic_tree(tree)
                    victim = os.path.join(tree, spec.relpath)
                    with open(victim, "r", encoding="utf-8") as handle:
                        text = handle.read()
                    self.assertIn(transform.old, text)
                    with open(victim, "w", encoding="utf-8", newline="") as handle:
                        handle.write(text.replace(transform.old, "", 1))
                    before = tree_snapshot(tree)
                    result = run_patcher(tree)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("ERROR:", result.stderr)
                    self.assertIn("missing expected source anchor", result.stderr)
                    self.assertIn(transform.name, result.stderr)
                    self.assertIn(spec.relpath, result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(tree_snapshot(tree), before)
                    assert_no_temp_files(self, tree)

    def test_ambiguous_anchor_fails_atomically(self) -> None:
        rel = EXPECTED_RELPATHS[0]
        self.replace_rel(
            rel, patcher.OLD_CARDS, patcher.OLD_CARDS + patcher.OLD_CARDS
        )
        before = tree_snapshot(self.tree)
        result = run_patcher(self.tree)
        self.assertEqual(result.returncode, 1)
        self.assertIn("ambiguous source anchor (2 matches): about_card_y", result.stderr)
        self.assertEqual(tree_snapshot(self.tree), before)
        assert_no_temp_files(self, self.tree)

    def test_partial_patch_state_is_refused_without_writing(self) -> None:
        patched = run_patcher(self.tree)
        self.assertEqual(patched.returncode, 0, patched.stderr)
        rel = EXPECTED_RELPATHS[1]
        self.replace_rel(rel, patcher.NEW_EXT_LANGUAGE, patcher.OLD_EXT_LANGUAGE)
        before = tree_snapshot(self.tree)

        check = run_patcher("--check", self.tree)
        self.assertEqual(check.returncode, 1)
        self.assertIn("CHECK FAIL:", check.stderr)
        self.assertIn("ext_time_language_y", check.stderr)
        self.assertEqual(tree_snapshot(self.tree), before)

        refused = run_patcher(self.tree)
        self.assertEqual(refused.returncode, 1)
        self.assertIn("partial/unknown patch state", refused.stderr)
        self.assertEqual(tree_snapshot(self.tree), before)
        assert_no_temp_files(self, self.tree)

    def test_mixed_patched_and_pristine_tree_is_refused(self) -> None:
        patched = run_patcher(self.tree)
        self.assertEqual(patched.returncode, 0, patched.stderr)
        rel = EXPECTED_RELPATHS[4]
        pristine_tree = os.path.join(self.tmpdir, "pristine")
        build_synthetic_tree(pristine_tree)
        shutil.copy2(os.path.join(pristine_tree, rel), self.path_of(rel))
        before = tree_snapshot(self.tree)
        refused = run_patcher(self.tree)
        self.assertEqual(refused.returncode, 1)
        self.assertIn("patched and others are unpatched", refused.stderr)
        self.assertIn("refusing to write", refused.stderr)
        self.assertEqual(tree_snapshot(self.tree), before)
        assert_no_temp_files(self, self.tree)

    def test_nonexistent_tree_and_file_fail_cleanly(self) -> None:
        missing_tree = os.path.join(self.tmpdir, "does-not-exist")
        result = run_patcher(missing_tree)
        self.assertEqual(result.returncode, 1)
        self.assertIn("theme tree not found:", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

        os.unlink(self.path_of(EXPECTED_RELPATHS[5]))
        before = tree_snapshot(self.tree)
        result = run_patcher(self.tree)
        self.assertEqual(result.returncode, 1)
        self.assertIn("file not found:", result.stderr)
        self.assertIn("gui/pages.cpp", result.stderr)
        self.assertEqual(tree_snapshot(self.tree), before)
        assert_no_temp_files(self, self.tree)

    def _patch_ok(self) -> None:
        result = run_patcher(self.tree)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_about_cards_layout_fits_above_gesture_strip(self) -> None:
        self._patch_ok()
        variables = variables_from_vars_xml(self.path_of(EXPECTED_RELPATHS[0]))
        expected = {
            "card1_y": "516+%cutout_w%",
            "card2_y": "744+%cutout_w%",
            "card3_y": "972+%cutout_w%",
            "card4_y": "1200+%cutout_w%",
            "card4_btn_y": "1432+%cutout_w%",
            "card_img1_y": "564+%cutout_w%",
            "card_img2_y": "792+%cutout_w%",
            "card_img3_y": "1020+%cutout_w%",
            "card_img4_y": "1248+%cutout_w%",
            "cardtxt_1": "624+%cutout_w%",
            "cardtxt_2": "676+%cutout_w%",
            "cardtxt_3": "852+%cutout_w%",
            "cardtxt_4": "904+%cutout_w%",
            "cardtxt_5": "1080+%cutout_w%",
            "cardtxt_6": "1132+%cutout_w%",
            "cardtxt_7": "1308+%cutout_w%",
        }
        for name, value in expected.items():
            self.assertEqual(variables[name], value, name)

        cards = [
            addlo(variables["card%d_y" % i]) for i in range(1, 5)
        ]
        self.assertEqual(cards, [516, 744, 972, 1200])
        # About logo bottom row2_1a_y=510; card1 starts below it.
        self.assertGreater(cards[0], 510)
        for index, card_y in enumerate(cards, start=1):
            card_end = card_y + ABOUT_CARD_H
            self.assertLessEqual(card_end, GESTURE_TOP, index)
            image_y = addlo(variables["card_img%d_y" % index])
            self.assertEqual(image_y - card_y, 48, index)
            self.assertGreaterEqual(image_y, card_y, index)
            self.assertLessEqual(image_y + 128, card_end, index)
            if index < 4:
                first = addlo(variables["cardtxt_%d" % (2 * index - 1)])
                second = addlo(variables["cardtxt_%d" % (2 * index)])
                self.assertEqual(first - card_y, 108, index)
                self.assertEqual(second - card_y, 160, index)
                self.assertLessEqual(image_y + ABOUT_NAME_H, first, index)
                self.assertLessEqual(first + BODY1_H, second, index)
                self.assertLessEqual(second + BODY1_H, card_end, index)
            else:
                # Maintainer card only has cardtxt_7 ("Maintainer" label).
                only = addlo(variables["cardtxt_7"])
                self.assertEqual(only - card_y, 108)
                self.assertLessEqual(image_y + ABOUT_NAME_H, only)
                self.assertLessEqual(only + BODY1_H, card_end)
            if index > 1:
                self.assertGreaterEqual(card_y, cards[index - 2] + ABOUT_CARD_H)

        btn_y = addlo(variables["card4_btn_y"])
        self.assertEqual(btn_y, 1432)
        self.assertGreaterEqual(btn_y, cards[-1] + ABOUT_CARD_H)
        self.assertLessEqual(btn_y + STYLE_BTN_H, GESTURE_TOP)

    def test_workshop_rows_and_captions_fit_above_gesture_strip(self) -> None:
        self._patch_ok()
        variables = variables_from_vars_xml(self.path_of(EXPECTED_RELPATHS[0]))
        centers = [
            addlo(variables["ws_cards_y%d" % i]) for i in range(1, 6)
        ]
        self.assertEqual(centers, [430, 690, 940, 1160, 1380])

        custom = parse_xml(self.path_of(EXPECTED_RELPATHS[2]))
        captions = {}
        for text_node in custom.iter("text"):
            if text_node.find("placement") is None:
                continue
            content = text_of(text_node)
            if content in (
                "{@theme_fox_style}",
                "{@theme_custom_style}",
                "{@theme_accent}",
            ):
                captions[content] = int(child_placement(text_node).attrib["y"])
        self.assertEqual(
            captions,
            {
                "{@theme_fox_style}": 286,
                "{@theme_custom_style}": 560,
                "{@theme_accent}": 816,
            },
        )
        # Card visual bounds are centre y +/- 84 (168px shadow scaled 2/3).
        rows = [(c, c - WORKSHOP_R, c + WORKSHOP_R) for c in centers]
        self.assertGreater(rows[0][1], captions["{@theme_fox_style}"] + CAPTION_H)
        self.assertGreater(captions["{@theme_custom_style}"], rows[0][2])
        self.assertGreater(
            rows[1][1], captions["{@theme_custom_style}"] + CAPTION_H
        )
        self.assertGreater(captions["{@theme_accent}"], rows[1][2])
        self.assertGreater(
            rows[2][1], captions["{@theme_accent}"] + CAPTION_H
        )
        for index in range(1, len(rows)):
            self.assertGreater(rows[index][1], rows[index - 1][2])
        self.assertLessEqual(rows[-1][2], GESTURE_TOP)
        # 22px title glyphs end well above the first caption.
        self.assertGreater(rows[0][1], 170)

    def test_regional_time_and_language_layout(self) -> None:
        self._patch_ok()
        settings = parse_xml(self.path_of(EXPECTED_RELPATHS[1]))
        page = settings.find(".//page[@name='ext_time']")
        self.assertIsNotNone(page)

        tz_list = None
        options_list = None
        for listbox in page.iter("listbox"):
            style = listbox.attrib.get("style")
            if style == "radiobox_group":
                tz_list = listbox
            elif style == "settingslist_group":
                options_list = listbox
        self.assertIsNotNone(tz_list)
        self.assertIsNotNone(options_list)

        tz_placement = child_placement(tz_list)
        self.assertEqual(tz_placement.attrib["y"], "%row1_2_y%")
        self.assertEqual(tz_placement.attrib["h"], "540")
        tz_top = 360  # row1_2_y=360+%cutout_w%
        tz_bottom = tz_top + int(tz_placement.attrib["h"])
        self.assertEqual(tz_bottom, 900)

        options_caption = find_by_text(page, "text", "{@options_cptn}")
        self.assertEqual(child_placement(options_caption).attrib["y"], "916")
        opts_placement = child_placement(options_list)
        self.assertEqual(opts_placement.attrib["y"], "966")
        self.assertEqual(opts_placement.attrib["h"], "%lb_group_l2%")
        opts_bottom = 966 + LB_GROUP_L2
        self.assertEqual(opts_bottom, 1226)
        self.assertLessEqual(tz_bottom, 916)
        self.assertLessEqual(916 + CAPTION_H, 966)

        offset_caption = find_by_text(page, "text", "{@tz_offset}")
        self.assertEqual(child_placement(offset_caption).attrib["y"], "1246")
        offset_value = find_by_text(page, "text", "{@sel_tz_offset}")
        self.assertEqual(child_placement(offset_value).attrib["y"], "1296")
        offset_button = None
        lang_button = None
        for button in page.iter("button"):
            actions = [a.text for a in button.iter("action") if a.text]
            if "ext_time_offset" in actions:
                offset_button = button
            if "ext_time_lang" in actions:
                lang_button = button
        self.assertIsNotNone(offset_button)
        self.assertIsNotNone(lang_button)
        offset_btn = child_placement(offset_button)
        self.assertEqual(offset_btn.attrib["y"], "1246")
        self.assertEqual(offset_btn.attrib["h"], "%mb_h_hide%")
        self.assertLessEqual(opts_bottom, 1246)
        self.assertLessEqual(1246 + CAPTION_H, 1296)
        self.assertLessEqual(1296 + BODY1_H, 1246 + MB_H_HIDE)

        lang_caption = find_by_text(page, "text", "{@language_cptn}")
        self.assertEqual(child_placement(lang_caption).attrib["y"], "1390")
        lang_value = find_by_text(page, "text", "%tw_language_display%")
        self.assertEqual(child_placement(lang_value).attrib["y"], "1440")
        lang_btn = child_placement(lang_button)
        self.assertEqual(lang_btn.attrib["y"], "1390")
        self.assertEqual(lang_btn.attrib["h"], "%mb_h_hide%")
        self.assertLessEqual(1246 + MB_H_HIDE, 1390)
        self.assertLessEqual(1390 + CAPTION_H, 1440)
        self.assertLessEqual(1390 + MB_H_HIDE, GESTURE_TOP)

    def test_flash_image_confirm_layout(self) -> None:
        self._patch_ok()
        install = parse_xml(self.path_of(EXPECTED_RELPATHS[3]))
        page = install.find(".//page[@name='flash_image_confirm']")
        self.assertIsNotNone(page)

        part_list = page.find("partitionlist")
        self.assertIsNotNone(part_list)
        part_place = child_placement(part_list)
        self.assertEqual(part_place.attrib["y"], "%row2_2a_y%")
        self.assertEqual(part_place.attrib["h"], "360")
        part_top = 570  # row2_2a_y=570+%cutout_w%
        part_bottom = part_top + 360
        self.assertEqual(part_bottom, 930)

        options_caption = find_by_text(page, "text", "{@options_cptn}")
        self.assertEqual(child_placement(options_caption).attrib["y"], "950")
        options_list = None
        for listbox in page.iter("listbox"):
            if listbox.attrib.get("style") == "settingslist":
                options_list = listbox
        self.assertIsNotNone(options_list)
        opts_place = child_placement(options_list)
        self.assertEqual(opts_place.attrib["y"], "995")
        self.assertEqual(opts_place.attrib["h"], "%lb_l1%")
        opts_bottom = 995 + LB_L1
        self.assertEqual(opts_bottom, 1085)
        self.assertLessEqual(part_bottom, 950)
        self.assertLessEqual(950 + CAPTION_H, 995)
        self.assertLessEqual(opts_bottom, FLASH_BTN_Y)

        # Advanced button (row_btn2_y=screen_h-579=1117, height 108).
        self.assertLessEqual(FLASH_BTN_Y + FLASH_BTN_H, SLIDER_TEXT_Y)
        self.assertLessEqual(SLIDER_TEXT_Y + CAPTION_H, SLIDER_Y)
        self.assertLessEqual(SLIDER_Y + SLIDER_MAX_H, GESTURE_TOP)

    def test_splash_typo_and_pages_cpp_height_guard(self) -> None:
        self._patch_ok()
        splash = parse_xml(self.path_of(EXPECTED_RELPATHS[4]))
        resolution = splash.find(".//resolution")
        self.assertIsNotNone(resolution)
        self.assertEqual(
            resolution.attrib, {"width": "1080", "height": "1920"}
        )
        splash_text = self.read_rel(EXPECTED_RELPATHS[4])
        self.assertNotIn('h="1920"', splash_text)
        self.assertNotIn("resizing", splash_text)
        self.assertEqual(
            splash_text.count('<resolution width="1080" height="1920"/>'), 1
        )

        pages_text = self.read_rel(EXPECTED_RELPATHS[5])
        self.assertEqual(pages_text.count(patcher.NEW_PAGESCPP_GUARD), 1)
        self.assertNotIn(patcher.OLD_PAGESCPP_GUARD, pages_text)
        self.assertEqual(pages_text.count("if (height_res_attr)"), 1)
        self.assertLess(
            pages_text.index("if (height_res_attr)"),
            pages_text.index("height_res_attr->value()"),
        )
        self.assertEqual(pages_text.count("screen_original_h"), 2)
        # Cheap balanced-delimiter check for the synthetic C++ wrapper.
        skeleton = re.sub(r"//[^\n]*", "", pages_text)
        self.assertEqual(skeleton.count("{"), skeleton.count("}"))
        self.assertEqual(skeleton.count("("), skeleton.count(")"))

    @unittest.skipUnless(
        GIT and os.path.isdir(UPSTREAM_GIT_DIR),
        "upstream fox_12.1 reference git repository unavailable",
    )
    def test_upstream_reference_temp_copy(self) -> None:
        tree = os.path.join(self.tmpdir, "upstream-copy")
        env = os.environ.copy()
        env["GIT_NO_LAZY_FETCH"] = "1"
        for rel in EXPECTED_RELPATHS:
            target = os.path.join(tree, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            result = subprocess.run(
                [
                    GIT,
                    "--git-dir=" + UPSTREAM_GIT_DIR,
                    "show",
                    "%s:%s" % (UPSTREAM_REF, rel),
                ],
                env=env,
                capture_output=True,
                timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            with open(target, "wb") as handle:
                handle.write(result.stdout)

        check_before = run_patcher("--check", tree)
        self.assertEqual(check_before.returncode, 1)
        self.assertIn("CHECK FAIL:", check_before.stderr)

        patch = run_patcher(tree)
        self.assertEqual(patch.returncode, 0, patch.stderr)
        self.assertEqual(patch.stderr, "")
        self.assertIn("PATCHED: " + tree, patch.stdout.splitlines())
        self.assertIn("line_count_delta=+4", patch.stdout.splitlines())

        for rel in EXPECTED_RELPATHS[:5]:
            parsed = parse_xml(os.path.join(tree, rel))
            self.assertEqual(parsed.tag, "recovery")

        # Layout verification helpers also run against the real full files.
        variables = variables_from_vars_xml(
            os.path.join(tree, EXPECTED_RELPATHS[0])
        )
        cards = [addlo(variables["card%d_y" % i]) for i in range(1, 5)]
        self.assertEqual(cards, [516, 744, 972, 1200])
        btn_y = addlo(variables["card4_btn_y"])
        self.assertLessEqual(btn_y + STYLE_BTN_H, GESTURE_TOP)
        centers = [
            addlo(variables["ws_cards_y%d" % i]) for i in range(1, 6)
        ]
        self.assertLessEqual(centers[-1] + WORKSHOP_R, GESTURE_TOP)
        # Verify real upstream files contain only one active anchor each.
        for spec in patcher.FILE_SPECS:
            with open(os.path.join(tree, spec.relpath), "r", encoding="utf-8") as handle:
                text = handle.read()
            ok, failures = patcher.check_file_invariants(text, spec)
            self.assertTrue(ok, "%s: %s" % (spec.relpath, failures))

        verify = run_patcher("--check", tree)
        self.assertEqual(verify.returncode, 0, verify.stderr)
        self.assertIn("CHECK PASS:", verify.stdout)
        snapshot = tree_snapshot(tree)
        again = run_patcher(tree)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("ALREADY PATCHED:", again.stdout)
        self.assertEqual(tree_snapshot(tree), snapshot)
        assert_no_temp_files(self, tree)


if __name__ == "__main__":
    unittest.main()
