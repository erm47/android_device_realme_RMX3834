#!/usr/bin/env python3
"""Patch OrangeFox fox_12.1 minuitwrp/graphics_drm.cpp for RMX3834 sprd-drm.

The upstream file splits a mode across DEFAULT_NUM_LMS (2) planes and always
writes the plane "zpos" property.  On RMX3834 the sprd-drm connector has no
"mode_properties" property, while its "zpos" plane property is immutable
(planes have fixed zpos).  Linux 5.15 atomic property validation rejects
writes to immutable properties with -EINVAL, so drm_blank/setup_pipeline and
update_plane_fb fail with -22.

This patch:
  * adds plane_prop_takes() to check that a plane property exists, is not
    immutable, and (for range properties) accepts the requested value;
  * skips the "zpos" atomic write when plane_prop_takes() rejects it;
  * defaults number_of_lms to 1 when the connector has no "mode_properties"
    and enforces the resulting plane count/range bounds;
  * logs the selected number_of_lms and first plane_id;
  * skips update_plane_fb() while the pipeline is blanked, because
    teardown_pipeline() cleared the plane CRTC_ID and Linux DRM atomic
    validation rejects a plane FB update with no CRTC attached (-EINVAL).

Usage:
    python3 tools/patch_graphics_drm.py <path/to/graphics_drm.cpp>
    python3 tools/patch_graphics_drm.py --check <path/to/graphics_drm.cpp>
    python3 tools/patch_graphics_drm.py --dry-run <path/to/graphics_drm.cpp>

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


# ---------------------------------------------------------------------------
# Exact upstream anchors (OrangeFox fox_12.1 minuitwrp/graphics_drm.cpp)

OLD_INITIAL_PLANE_CHECK = (
    "  if (!plane_options || !plane_options->planes || "
    "(plane_options->count_planes < number_of_lms))\n"
)
NEW_INITIAL_PLANE_CHECK = (
    "  if (!plane_options || !plane_options->planes || "
    "plane_options->count_planes == 0)\n"
)

OLD_HELPER_INSERTION_POINT = (
    "static int atomic_populate_plane(int plane, "
    "drmModeAtomicReqPtr atomic_req) {\n"
)

OLD_ZPOS_CALL = (
    "  atomic_add_prop_to_plane(plane_res, atomic_req,\n"
    "                           plane_res[plane].plane->plane_id, "
    '"zpos", zpos);\n'
)

NEW_ZPOS_BLOCK = (
    "  if (plane_prop_takes(plane_res[plane].plane->plane_id, "
    '"zpos",\n'
    "                       (uint64_t)zpos, plane_res)) {\n"
    "    if (atomic_add_prop_to_plane(plane_res, atomic_req,\n"
    "                                 plane_res[plane].plane->plane_id, "
    '"zpos",\n'
    "                                 zpos))\n"
    "      return -EINVAL;\n"
    "  } else {\n"
    '    printf("Skipping zpos=%d for plane_id=%u\\n", zpos,\n'
    "           plane_res[plane].plane->plane_id);\n"
    "  }\n"
)

OLD_CONNECTOR_BLOCK = (
    "  conn_res.props_info = static_cast<drmModePropertyRes **>\n"
    "                         (calloc(conn_res.props->count_props,\n"
    "                         sizeof(conn_res.props_info)));\n"
    "  if (!conn_res.props_info)\n"
    "    return NULL;\n"
    "  else {\n"
    "    for (int j = 0; j < (int)conn_res.props->count_props; ++j) {\n"
    "      conn_res.props_info[j] = drmModeGetProperty(drm_fd,\n"
    "                                 conn_res.props->props[j]);\n"
    "\n"
    "      /* Get preferred mode information and extract the\n"
    "       * number of layer mixers needed from the topology name.\n"
    "       */\n"
    '      if (!strcmp(conn_res.props_info[j]->name, '
    '"mode_properties")) {\n'
    "        number_of_lms = get_topology_lm_number(drm_fd, "
    "conn_res.props->prop_values[j]);\n"
    '        printf("number of lms in topology %d\\n", number_of_lms);\n'
    "      }\n"
    "    }\n"
    "  }\n"
)

NEW_CONNECTOR_BLOCK = (
    "  conn_res.props_info = static_cast<drmModePropertyRes **>\n"
    "                         (calloc(conn_res.props->count_props,\n"
    "                         sizeof(conn_res.props_info)));\n"
    "  bool has_mode_properties = false;\n"
    "  if (!conn_res.props_info)\n"
    "    return NULL;\n"
    "  else {\n"
    "    for (int j = 0; j < (int)conn_res.props->count_props; ++j) {\n"
    "      conn_res.props_info[j] = drmModeGetProperty(drm_fd,\n"
    "                                 conn_res.props->props[j]);\n"
    "\n"
    "      /* Get preferred mode information and extract the\n"
    "       * number of layer mixers needed from the topology name.\n"
    "       */\n"
    '      if (!strcmp(conn_res.props_info[j]->name, '
    '"mode_properties")) {\n'
    "        has_mode_properties = true;\n"
    "        number_of_lms = get_topology_lm_number(drm_fd, "
    "conn_res.props->prop_values[j]);\n"
    '        printf("number of lms in topology %d\\n", number_of_lms);\n'
    "      }\n"
    "    }\n"
    "  }\n"
    "\n"
    "  if (!has_mode_properties) {\n"
    "    number_of_lms = 1;\n"
    '    printf("no mode_properties in connector; '
    'defaulting number_of_lms=1\\n");\n'
    "  }\n"
    "\n"
    "  if (plane_options->count_planes < number_of_lms)\n"
    "    return NULL;\n"
    "\n"
    "  if (number_of_lms < 1 || number_of_lms > NUM_PLANES)\n"
    "    return NULL;\n"
)

OLD_PLANE_SETUP_TAIL = (
    "    for (j = 0; j < obj->props->count_props; ++j)\n"
    "      obj->props_info[j] = drmModeGetProperty(drm_fd, "
    "obj->props->props[j]);\n"
    "  }\n"
    "\n"
    "  drmModeFreePlaneResources(plane_options);\n"
)

NEW_PLANE_SETUP_TAIL = (
    "    for (j = 0; j < obj->props->count_props; ++j)\n"
    "      obj->props_info[j] = drmModeGetProperty(drm_fd, "
    "obj->props->props[j]);\n"
    "  }\n"
    "\n"
    '  printf("using number_of_lms=%u first_plane_id=%u\\n",\n'
    "         number_of_lms, plane_res[0].plane->plane_id);\n"
    "\n"
    "  drmModeFreePlaneResources(plane_options);\n"
)

OLD_UPDATE_PLANE_FB_ANCHOR = (
    "static void update_plane_fb() {\n"
    "  uint32_t i, prop_id;\n"
    "\n"
    "  /* Set atomic req */\n"
)

NEW_UPDATE_PLANE_FB_GUARD = (
    "static void update_plane_fb() {\n"
    "  uint32_t i, prop_id;\n"
    "\n"
    "  /* A blanked pipeline has no CRTC attached; DRM atomic validation\n"
    "   * rejects a plane FB update with \"FB set but no CRTC\" (-EINVAL).\n"
    "   * The next unblank restores the pipeline via setup_pipeline().\n"
    "   */\n"
    "  if (current_blank_state)\n"
    "    return;\n"
    "\n"
    "  /* Set atomic req */\n"
)

# DRM_MODE_PROP_RANGE and DRM_MODE_PROP_IMMUTABLE are defined in
# libdrm's <drm_mode.h>, which is included by the existing
# #include <xf86drmMode.h> at the top of upstream graphics_drm.cpp.
HELPER_DEFINITION = """\
static bool plane_prop_takes(uint32_t obj_id, const char *prop_name,
                             uint64_t value, Plane *plane_res) {
  int i, j = 0;
  int prop_count = 0;
  struct Plane *obj = NULL;

  if (!plane_res || !prop_name)
    return false;

  for (i = 0; i < NUM_PLANES; ++i) {
    obj = &plane_res[i];
    if (!obj || !obj->plane || obj->plane->plane_id != obj_id)
      continue;
    if (!obj->props || !obj->props_info)
      return false;
    prop_count = (int)obj->props->count_props;
    for (j = 0; j < prop_count; ++j) {
      drmModePropertyRes *prop = obj->props_info[j];
      if (!prop)
        continue;
      if (strcmp(prop->name, prop_name) != 0)
        continue;
      if (prop->flags & DRM_MODE_PROP_IMMUTABLE)
        return false;
      if ((prop->flags & DRM_MODE_PROP_RANGE) &&
          (prop->count_values < 2 || !prop->values ||
           value < prop->values[0] || value > prop->values[1]))
        return false;
      return true;
    }
    return false;
  }

  return false;
}"""

NEW_HELPER_BLOCK = (
    HELPER_DEFINITION + "\n\n" + OLD_HELPER_INSERTION_POINT
)

PATCH_TRANSFORMS: Sequence[Tuple[str, str, str]] = (
    (
        "initial plane count check",
        OLD_INITIAL_PLANE_CHECK,
        NEW_INITIAL_PLANE_CHECK,
    ),
    (
        "connector mode_properties block",
        OLD_CONNECTOR_BLOCK,
        NEW_CONNECTOR_BLOCK,
    ),
    (
        "zpos unconditional call",
        OLD_ZPOS_CALL,
        NEW_ZPOS_BLOCK,
    ),
    (
        "plane setup tail",
        OLD_PLANE_SETUP_TAIL,
        NEW_PLANE_SETUP_TAIL,
    ),
    (
        "update_plane_fb blank state guard",
        OLD_UPDATE_PLANE_FB_ANCHOR,
        NEW_UPDATE_PLANE_FB_GUARD,
    ),
    (
        "atomic_populate_plane signature (helper insertion point)",
        OLD_HELPER_INSERTION_POINT,
        NEW_HELPER_BLOCK,
    ),
)

# Invariants checked after patching and by --check.  Keep the five required
# markers first; the rest strengthen the verification.
REQUIRED_PRESENT: Sequence[Tuple[str, str]] = (
    ("plane_prop_takes", "static bool plane_prop_takes("),
    ("DRM_MODE_PROP_IMMUTABLE", "DRM_MODE_PROP_IMMUTABLE"),
    ("has_mode_properties", "has_mode_properties"),
    ("number_of_lms_1", "number_of_lms = 1"),
    ("zpos_conditional", "if (plane_prop_takes("),
    ("zpos_skip_printf", "Skipping zpos="),
    (
        "mode_properties_fallback",
        "no mode_properties in connector; defaulting number_of_lms=1",
    ),
    ("lm_range_guard", "if (number_of_lms < 1 || number_of_lms > NUM_PLANES)"),
    ("plane_count_guard", "if (plane_options->count_planes < number_of_lms)"),
    ("plane_diag_printf", "using number_of_lms="),
    ("flip_blank_guard", "if (current_blank_state)"),
)

REQUIRED_ABSENT: Sequence[Tuple[str, str]] = (
    ("unconditional_old_zpos_call", OLD_ZPOS_CALL),
    ("old_initial_plane_count_check", OLD_INITIAL_PLANE_CHECK),
    ("old_connector_block", OLD_CONNECTOR_BLOCK),
    ("old_update_plane_fb_anchor", OLD_UPDATE_PLANE_FB_ANCHOR),
)

# Markers used to detect a partially patched/drifted file before attempting
# exact-anchor replacements.  None of these appear in pristine upstream.
PARTIAL_PATCH_MARKERS: Sequence[Tuple[str, str]] = (
    ("plane_prop_takes", "plane_prop_takes"),
    ("DRM_MODE_PROP_IMMUTABLE", "DRM_MODE_PROP_IMMUTABLE"),
    ("has_mode_properties", "has_mode_properties"),
    ("number_of_lms = 1", "number_of_lms = 1"),
    ("Skipping zpos=", "Skipping zpos="),
    ("using number_of_lms=", "using number_of_lms="),
    ("flip blank guard", "if (current_blank_state)"),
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
    helper_defs = text.count("static bool plane_prop_takes(")
    if helper_defs != 1:
        failures.append(
            "expected exactly 1 plane_prop_takes definition, found %d"
            % helper_defs
        )
    flip_guards = text.count("if (current_blank_state)")
    if flip_guards != 1:
        failures.append(
            "expected exactly 1 update_plane_fb blank guard, found %d"
            % flip_guards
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
            "Patch OrangeFox fox_12.1 minuitwrp/graphics_drm.cpp for "
            "RMX3834 sprd-drm (no mode_properties, immutable zpos)."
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
    parser.add_argument("path", help="path to graphics_drm.cpp")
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
