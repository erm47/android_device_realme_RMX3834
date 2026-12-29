#!/usr/bin/env python3
"""Tests for tools/patch_graphics_drm.py (stdlib unittest only).

Covers:
  * synthetic minimal C++ fixture with all exact upstream anchors;
  * successful atomic patch, mode preservation, SHA-256/line-delta report;
  * idempotency (second run verifies and does not rewrite the file);
  * --dry-run and --check pass/fail behavior;
  * missing/ambiguous anchor failures and file atomicity (unchanged bytes,
    inode, mtime, and no leftover temporary files);
  * optional temp-copy test against the upstream graphics_drm.cpp reference,
    skipped cleanly when the reference is absent;
  * optional isolated g++ stub tests of plane_prop_takes() and the
    update_plane_fb() blank-state guard, skipped cleanly when g++ is
    unavailable, plus balanced-delimiter syntax verification.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
DEVICE_DIR = os.path.dirname(TESTS_DIR)
TOOLS_DIR = os.path.join(DEVICE_DIR, "tools")
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import patch_graphics_drm as patcher  # noqa: E402

PATCHER = os.path.join(TOOLS_DIR, "patch_graphics_drm.py")
UPSTREAM_REFERENCE_CANDIDATES = (
    "/tmp/rmx3834/ofox_graphics_drm.cpp",
    "/tmp/rmx3834/upstream_graphics_drm.cpp",
)
UPSTREAM_REFERENCE = next(
    (
        candidate
        for candidate in UPSTREAM_REFERENCE_CANDIDATES
        if os.path.isfile(candidate)
    ),
    UPSTREAM_REFERENCE_CANDIDATES[0],
)
GXX = shutil.which("g++")

if os.path.isdir("/tmp/rmx3834") and os.access("/tmp/rmx3834", os.W_OK):
    TEST_TMP_BASE = "/tmp/rmx3834"
else:
    TEST_TMP_BASE = tempfile.gettempdir()

SYNTHETIC_FIXTURE = """// Synthetic minimal C++ fixture for patch_graphics_drm tests.
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define NUM_PLANES 4
#define DEFAULT_NUM_LMS 2

struct Plane {
  drmModePlane *plane;
  drmModeObjectProperties *props;
  drmModePropertyRes **props_info;
};

static uint32_t number_of_lms = DEFAULT_NUM_LMS;
static uint32_t drm_fd = 1;
static struct Plane plane_res[NUM_PLANES];
static struct Connector conn_res;
static struct Crtc crtc_res;
static drmModeAtomicReqPtr atomic_req;
static drmModeCrtc *main_monitor_crtc;
static uint32_t current_buffer;
static bool current_blank_state = true;
static struct Surface *drm_surfaces[2];
static uint32_t fb_prop_id;

static uint32_t get_topology_lm_number(uint32_t fd, uint64_t blob_id) {
  (void)fd;
  (void)blob_id;
  return DEFAULT_NUM_LMS;
}

static int find_plane_prop_id(uint32_t obj_id, const char *prop_name,
                              Plane *plane_res) {
  int i, j = 0;
  int prop_count = 0;
  struct Plane *obj = NULL;

  for (i = 0; i < NUM_PLANES; ++i) {
    obj = &plane_res[i];
    if (!obj || obj->plane->plane_id != obj_id)
      continue;
    prop_count = (int)obj->props->count_props;
    for (j = 0; j < prop_count; ++j)
      if (!strcmp(obj->props_info[j]->name, prop_name))
       return obj->props_info[j]->prop_id;
    break;
  }

  return 0;
}

static int atomic_add_prop_to_plane(Plane *plane_res, drmModeAtomicReq *req,
                                    uint32_t obj_id, const char *prop_name,
                                    uint64_t value) {
  uint32_t prop_id;

  prop_id = find_plane_prop_id(obj_id, prop_name, plane_res);
  if (prop_id == 0) {
    printf("Could not find obj_id = %d\\n", obj_id);
    return -EINVAL;
  }

  if (drmModeAtomicAddProperty(req, obj_id, prop_id, value) < 0) {
    printf("Could not add prop_id = %d for obj_id %d\\n",
            prop_id, obj_id);
    return -EINVAL;
  }

  return 0;
}

static int atomic_populate_plane(int plane, drmModeAtomicReqPtr atomic_req) {
  int width = main_monitor_crtc->mode.hdisplay;
  int zpos = 0;

  /* populate z-order property required for 4 layer mixer */
  if (number_of_lms == 4)
    zpos = plane >> 1;

  atomic_add_prop_to_plane(plane_res, atomic_req,
                           plane_res[plane].plane->plane_id, "zpos", zpos);

  if (atomic_add_prop_to_plane(plane_res, atomic_req,
                               plane_res[plane].plane->plane_id, "FB_ID",
                               drm_surfaces[current_buffer]->fb_id))
    return -EINVAL;

  return width ? 0 : 0;
}

static void update_plane_fb() {
  uint32_t i, prop_id;

  /* Set atomic req */
  drmModeAtomicReqPtr atomic_req = drmModeAtomicAlloc();
  if (!atomic_req) {
     printf("Atomic Alloc failed. Could not update fb_id\\n");
     return;
  }

  /* Add conn-crtc association property required
   * for driver to recognize quadpipe topology.
   */
  add_prop(&conn_res, connector, Connector, main_monitor_connector->connector_id,
           "CRTC_ID", main_monitor_crtc->crtc_id);

  /* Add property */
  for(i = 0; i < number_of_lms; i++)
    drmModeAtomicAddProperty(atomic_req, plane_res[i].plane->plane_id,
                             fb_prop_id, drm_surfaces[current_buffer]->fb_id);

  /* Commit changes */
  int32_t ret;
  ret = drmModeAtomicCommit(drm_fd, atomic_req,
                 DRM_MODE_ATOMIC_ALLOW_MODESET, NULL);

  drmModeAtomicFree(atomic_req);

  if (ret)
    printf("Atomic commit failed ret=%d\\n", ret);

}

static void *drm_init(void) {
  drmModePlaneRes *plane_options = NULL;

 /* Get possible plane_ids */
  if (!plane_options || !plane_options->planes || (plane_options->count_planes < number_of_lms))
    return NULL;

  /* Set crtc resources */
  crtc_res.props = 0;
  if (!crtc_res.props)
    return NULL;

  crtc_res.props_info = static_cast<drmModePropertyRes **>
                           (calloc(crtc_res.props->count_props,
                           sizeof(crtc_res.props_info)));
  if (!crtc_res.props_info)
    return NULL;
  else
    for (int j = 0; j < (int)crtc_res.props->count_props; ++j)
      crtc_res.props_info[j] = drmModeGetProperty(drm_fd,
                                   crtc_res.props->props[j]);

  /* Set connector resources */
  conn_res.props = 0;
  if (!conn_res.props)
    return NULL;

  conn_res.props_info = static_cast<drmModePropertyRes **>
                         (calloc(conn_res.props->count_props,
                         sizeof(conn_res.props_info)));
  if (!conn_res.props_info)
    return NULL;
  else {
    for (int j = 0; j < (int)conn_res.props->count_props; ++j) {
      conn_res.props_info[j] = drmModeGetProperty(drm_fd,
                                 conn_res.props->props[j]);

      /* Get preferred mode information and extract the
       * number of layer mixers needed from the topology name.
       */
      if (!strcmp(conn_res.props_info[j]->name, "mode_properties")) {
        number_of_lms = get_topology_lm_number(drm_fd, conn_res.props->prop_values[j]);
        printf("number of lms in topology %d\\n", number_of_lms);
      }
    }
  }

  /* Set plane resources */
  for(uint32_t i = 0; i < number_of_lms; ++i) {
    plane_res[i].plane = drmModeGetPlane(drm_fd, plane_options->planes[i]);
    if (!plane_res[i].plane)
      return NULL;
  }

  for (uint32_t i = 0; i < number_of_lms; ++i) {
    struct Plane *obj = &plane_res[i];
    unsigned int j;
    obj->props = drmModeObjectGetProperties(drm_fd, obj->plane->plane_id,
                    DRM_MODE_OBJECT_PLANE);
    if (!obj->props)
      continue;
    obj->props_info = static_cast<drmModePropertyRes **>
                         (calloc(obj->props->count_props, sizeof(*obj->props_info)));
    if (!obj->props_info)
      continue;
    for (j = 0; j < obj->props->count_props; ++j)
      obj->props_info[j] = drmModeGetProperty(drm_fd, obj->props->props[j]);
  }

  drmModeFreePlaneResources(plane_options);
  plane_options = NULL;

  uint32_t prop_id;
  prop_id = find_plane_prop_id(plane_res[0].plane->plane_id, "FB_ID", plane_res);
  fb_prop_id = prop_id;

  return (void *)drm_surfaces[0];
}
"""

REQUIRED_MARKERS = (
    "marker plane_prop_takes=present",
    "marker DRM_MODE_PROP_IMMUTABLE=present",
    "marker has_mode_properties=present",
    "marker number_of_lms_1=present",
    "marker unconditional_old_zpos_call=absent",
    "marker flip_blank_guard=present",
    "marker old_update_plane_fb_anchor=absent",
)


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


def cpp_code_skeleton(text: str) -> str:
    """Remove C/C++ comments and string/char literals for delimiter checks."""
    out = []
    i = 0
    n = len(text)
    state = "code"
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if state == "code":
            if ch == "/" and nxt == "/":
                state = "line"
                i += 2
            elif ch == "/" and nxt == "*":
                state = "block"
                i += 2
            elif ch == '"':
                state = "string"
                out.append(" ")
                i += 1
            elif ch == "'":
                state = "char"
                out.append(" ")
                i += 1
            else:
                out.append(ch)
                i += 1
        elif state == "line":
            if ch == "\n":
                state = "code"
                out.append("\n")
            i += 1
        elif state == "block":
            if ch == "*" and nxt == "/":
                state = "code"
                i += 2
            else:
                i += 1
        elif state == "string":
            if ch == "\\":
                i += 2
            elif ch == '"':
                state = "code"
                i += 1
            else:
                i += 1
        else:  # char
            if ch == "\\":
                i += 2
            elif ch == "'":
                state = "code"
                i += 1
            else:
                i += 1
    return "".join(out)


def delimiter_problem(text: str):
    """Return None if (), [], {} are balanced in code, else a description."""
    skeleton = cpp_code_skeleton(text)
    pairs = {")": "(", "]": "[", "}": "{"}
    stack = []
    for index, ch in enumerate(skeleton):
        if ch in "([{":
            stack.append(ch)
        elif ch in ")]}":
            if not stack or stack[-1] != pairs[ch]:
                return "unexpected %r at skeleton offset %d" % (ch, index)
            stack.pop()
    if stack:
        return "unclosed delimiters: %r" % (stack,)
    return None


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


def extract_helper(text: str) -> str:
    return extract_function(text, "static bool plane_prop_takes(")


GPP_STUB_MAIN = r"""
int main() {
  Plane res[NUM_PLANES] = {};
  drmModePlane plane1 = {20};
  drmModeObjectProperties objprops = {1};
  drmModePropertyRes *infos[1] = {NULL};
  uint64_t range02[2] = {0, 2};
  uint64_t range00[2] = {0, 0};

  drmModePropertyRes zpos = {1, DRM_MODE_PROP_RANGE, "zpos", 2, range02};
  infos[0] = &zpos;
  res[1].plane = &plane1;
  res[1].props = &objprops;
  res[1].props_info = infos;

  if (!plane_prop_takes(20, "zpos", 1, res)) return 1;
  if (!plane_prop_takes(20, "zpos", 0, res)) return 2;
  if (!plane_prop_takes(20, "zpos", 2, res)) return 3;
  if (plane_prop_takes(20, "zpos", 3, res)) return 4;
  if (plane_prop_takes(99, "zpos", 1, res)) return 5;
  if (plane_prop_takes(20, "nope", 1, res)) return 6;

  drmModePropertyRes immutable = {
      2, DRM_MODE_PROP_RANGE | DRM_MODE_PROP_IMMUTABLE, "zpos", 2, range02};
  infos[0] = &immutable;
  if (plane_prop_takes(20, "zpos", 1, res)) return 7;

  drmModePropertyRes nonrange = {3, 0, "zpos", 0, range00};
  infos[0] = &nonrange;
  if (!plane_prop_takes(20, "zpos", 1, res)) return 8;

  drmModePropertyRes shortrange = {
      4, DRM_MODE_PROP_RANGE, "zpos", 1, range00};
  infos[0] = &shortrange;
  if (plane_prop_takes(20, "zpos", 0, res)) return 9;

  drmModePropertyRes emptyname = {5, 0, "", 0, range00};
  infos[0] = &emptyname;
  if (plane_prop_takes(20, "zpos", 1, res)) return 10;

  drmModePropertyRes nullvalues = {6, DRM_MODE_PROP_RANGE, "zpos", 2, NULL};
  infos[0] = &nullvalues;
  if (plane_prop_takes(20, "zpos", 1, res)) return 16;

  infos[0] = &zpos;
  res[1].props = NULL;
  if (plane_prop_takes(20, "zpos", 1, res)) return 11;
  res[1].props = &objprops;
  res[1].props_info = NULL;
  if (plane_prop_takes(20, "zpos", 1, res)) return 12;
  res[1].props_info = infos;
  res[1].plane = NULL;
  if (plane_prop_takes(20, "zpos", 1, res)) return 13;

  res[1].plane = &plane1;
  if (plane_prop_takes(20, NULL, 1, res)) return 14;
  if (plane_prop_takes(20, "zpos", 1, NULL)) return 15;

  printf("plane_prop_takes stub tests passed\n");
  return 0;
}
"""

GPP_GUARD_PREFIX = r"""
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define NUM_PLANES 2
#define DRM_MODE_ATOMIC_ALLOW_MODESET 0

struct drmModePlane {
  uint32_t plane_id;
};

struct drmModeConnector {
  uint32_t connector_id;
};

struct drmModeCrtc {
  uint32_t crtc_id;
};

struct drmModeAtomicReq {
  int dummy;
};
typedef struct drmModeAtomicReq *drmModeAtomicReqPtr;

struct Surface {
  uint32_t fb_id;
};

struct Plane {
  drmModePlane *plane;
};

struct Connector {
  int dummy;
};

struct Crtc {
  int dummy;
};

static bool current_blank_state = true;
static int drm_fd = 1;
static uint32_t number_of_lms = 1;
static int current_buffer = 0;
static uint32_t fb_prop_id = 7;
static struct Plane plane_res[NUM_PLANES];
static struct Connector conn_res;
static struct Crtc crtc_res;
static struct drmModePlane planes[NUM_PLANES] = {{31}, {32}};
static struct drmModeConnector connector = {9};
static struct drmModeCrtc crtc = {5};
static struct drmModeConnector *main_monitor_connector = &connector;
static struct drmModeCrtc *main_monitor_crtc = &crtc;
static struct Surface surfaces[2] = {{101}, {102}};
static struct Surface *drm_surfaces[2] = {&surfaces[0], &surfaces[1]};
static struct drmModeAtomicReq req_obj = {0};

static int alloc_count = 0;
static int free_count = 0;
static int add_prop_count = 0;
static int plane_fb_calls = 0;
static int commit_count = 0;
static uint32_t last_plane_fb_value = 0;

static void track_add_prop(void) { ++add_prop_count; }
#define add_prop(...) track_add_prop()

static drmModeAtomicReqPtr drmModeAtomicAlloc(void) {
  ++alloc_count;
  return &req_obj;
}

static void drmModeAtomicFree(drmModeAtomicReqPtr req) {
  (void)req;
  ++free_count;
}

static int drmModeAtomicAddProperty(drmModeAtomicReqPtr req, uint32_t obj_id,
                                    uint32_t prop_id, uint64_t value) {
  (void)req;
  (void)obj_id;
  (void)prop_id;
  ++plane_fb_calls;
  last_plane_fb_value = (uint32_t)value;
  return 0;
}

static int drmModeAtomicCommit(int fd, drmModeAtomicReqPtr req, uint32_t flags,
                               void *user_data) {
  (void)fd;
  (void)req;
  (void)flags;
  (void)user_data;
  ++commit_count;
  return 0;
}
"""

GPP_GUARD_MAIN = r"""
int main() {
  plane_res[0].plane = &planes[0];
  plane_res[1].plane = &planes[1];

  current_blank_state = true;
  update_plane_fb();
  if (alloc_count != 0 || add_prop_count != 0 || plane_fb_calls != 0 ||
      commit_count != 0 || free_count != 0)
    return 1;

  current_blank_state = false;
  current_buffer = 0;
  update_plane_fb();
  if (alloc_count != 1 || add_prop_count != 1 || plane_fb_calls != 1 ||
      commit_count != 1 || free_count != 1 || last_plane_fb_value != 101)
    return 2;

  current_buffer = 1;
  update_plane_fb();
  if (alloc_count != 2 || add_prop_count != 2 || plane_fb_calls != 2 ||
      commit_count != 2 || free_count != 2 || last_plane_fb_value != 102)
    return 3;

  printf("update_plane_fb blank guard stub tests passed\n");
  return 0;
}
"""

GPP_STUB_PREFIX = r"""
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define NUM_PLANES 4
#define DRM_MODE_PROP_RANGE (1u << 1)
#define DRM_MODE_PROP_IMMUTABLE (1u << 2)

struct drmModePlane {
  uint32_t plane_id;
};

struct drmModeObjectProperties {
  uint32_t count_props;
};

struct drmModePropertyRes {
  uint32_t prop_id;
  uint32_t flags;
  char name[64];
  int count_values;
  uint64_t *values;
};

struct Plane {
  drmModePlane *plane;
  drmModeObjectProperties *props;
  drmModePropertyRes **props_info;
};
"""


class PatchGraphicsDrmTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(
            prefix="rmx3834-graphics-drm-test-", dir=TEST_TMP_BASE
        )
        self.addCleanup(shutil.rmtree, self.tmpdir, ignore_errors=True)
        self.path = os.path.join(self.tmpdir, "graphics_drm.cpp")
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
        for marker in REQUIRED_MARKERS:
            self.assertIn(marker, stdout.splitlines())

    def test_fixture_contains_each_anchor_exactly_once(self):
        for label, old, _new in patcher.PATCH_TRANSFORMS:
            self.assertEqual(
                SYNTHETIC_FIXTURE.count(old), 1, "anchor count for %s" % label
            )
        ok, failures = patcher.check_invariants(SYNTHETIC_FIXTURE)
        self.assertFalse(ok)
        self.assertTrue(failures)

    def test_successful_patch_atomic_report_and_balanced_syntax(self):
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

        self.assertIn("static bool plane_prop_takes(", after_text)
        self.assertEqual(
            after_text.count("static bool plane_prop_takes("), 1
        )
        # libdrm's drmModePropertyRes.name is a char array; testing its
        # address with !prop->name triggers clang -Wpointer-bool-conversion
        # under Android's -Werror build.
        self.assertNotIn("!prop->name", after_text)
        self.assertIn("DRM_MODE_PROP_IMMUTABLE", after_text)
        self.assertIn("DRM_MODE_PROP_RANGE", after_text)
        self.assertIn("has_mode_properties = false;", after_text)
        self.assertIn("has_mode_properties = true;", after_text)
        self.assertIn("number_of_lms = 1;", after_text)
        self.assertIn("if (plane_prop_takes(", after_text)
        self.assertIn("Skipping zpos=", after_text)
        self.assertIn(
            "no mode_properties in connector; defaulting number_of_lms=1",
            after_text,
        )
        self.assertIn(
            "if (plane_options->count_planes < number_of_lms)", after_text
        )
        self.assertIn(
            "if (number_of_lms < 1 || number_of_lms > NUM_PLANES)", after_text
        )
        self.assertIn('printf("using number_of_lms=%u first_plane_id=%u\\n",', after_text)
        self.assertIn("if (current_blank_state)", after_text)
        self.assertEqual(after_text.count("if (current_blank_state)"), 1)
        self.assertLess(
            after_text.index("if (current_blank_state)"),
            after_text.index("/* Set atomic req */"),
        )
        self.assertNotIn(patcher.OLD_ZPOS_CALL, after_text)
        self.assertNotIn(patcher.OLD_INITIAL_PLANE_CHECK, after_text)
        self.assertNotIn(patcher.OLD_CONNECTOR_BLOCK, after_text)
        self.assertNotIn(patcher.OLD_UPDATE_PLANE_FB_ANCHOR, after_text)

        # zpos calculation is preserved before the conditional zpos write.
        self.assertLess(
            after_text.index("if (number_of_lms == 4)"),
            after_text.index("if (plane_prop_takes("),
        )
        self.assertIn("zpos = plane >> 1;", after_text)

        # Same-directory replacement preserves permissions and leaves no temp.
        self.assertEqual(stat.S_IMODE(after_st.st_mode), 0o640)
        self.assertNotEqual(before_st.st_ino, after_st.st_ino)
        self.assert_no_temp_leftovers()
        self.assertIsNone(delimiter_problem(after_text))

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
        self.assertEqual(
            self.read_text(), patched_text
        )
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
        self.assertIn(
            "sha256_before=" + sha256_bytes(before[0]), lines
        )
        self.assertIn(
            "sha256_after=" + sha256_bytes(expected_patched), lines
        )
        self.assertNotEqual(
            sha256_bytes(before[0]), sha256_bytes(expected_patched)
        )
        self.assert_no_temp_leftovers()

    def test_check_fails_on_pristine_then_passes_and_detects_drift(self):
        before = self.snapshot()
        pristine = run_patcher("--check", self.path)
        self.assertEqual(pristine.returncode, 1)
        self.assertIn("CHECK FAIL:", pristine.stderr)
        self.assertIn("marker plane_prop_takes=missing", pristine.stdout)
        self.assertIn("marker unconditional_old_zpos_call=present", pristine.stdout)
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
            "    number_of_lms = 1;\n", "    number_of_lms = 2;\n", 1
        )
        self.write_fixture(drifted)
        drift_snapshot = self.snapshot()
        failed = run_patcher("--check", self.path)
        self.assertEqual(failed.returncode, 1)
        self.assertIn("CHECK FAIL:", failed.stderr)
        self.assertIn("missing required marker number_of_lms_1", failed.stderr)
        self.assertEqual(self.snapshot(), drift_snapshot)
        self.assert_no_temp_leftovers()

    def test_removed_blank_guard_is_partial_drift(self):
        patched = run_patcher(self.path)
        self.assertEqual(patched.returncode, 0, patched.stderr)
        patched_text = self.read_text()
        unguarded = patched_text.replace(
            patcher.NEW_UPDATE_PLANE_FB_GUARD,
            patcher.OLD_UPDATE_PLANE_FB_ANCHOR,
            1,
        )
        self.assertNotEqual(unguarded, patched_text)
        self.write_fixture(unguarded)
        before = self.snapshot()

        check = run_patcher("--check", self.path)
        self.assertEqual(check.returncode, 1)
        self.assertIn("CHECK FAIL:", check.stderr)
        self.assertIn("missing required marker flip_blank_guard", check.stderr)
        self.assertIn("unexpected old code still present: "
                      "old_update_plane_fb_anchor", check.stderr)
        self.assertEqual(self.snapshot(), before)

        refused = run_patcher(self.path)
        self.assertEqual(refused.returncode, 1)
        self.assertIn("partial/unknown patch state", refused.stderr)
        self.assertEqual(self.snapshot(), before)
        self.assert_no_temp_leftovers()

    def test_missing_anchors_fail_atomically(self):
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

    def test_ambiguous_anchor_fails_atomically(self):
        duplicated = SYNTHETIC_FIXTURE.replace(
            patcher.OLD_ZPOS_CALL,
            patcher.OLD_ZPOS_CALL + patcher.OLD_ZPOS_CALL,
            1,
        )
        self.write_fixture(duplicated)
        before = self.snapshot()
        result = run_patcher(self.path)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ambiguous source anchor (2 matches)", result.stderr)
        self.assertEqual(self.snapshot(), before)
        self.assert_no_temp_leftovers()

    def test_partial_patch_state_is_refused_without_writing(self):
        patched = run_patcher(self.path)
        self.assertEqual(patched.returncode, 0, patched.stderr)
        partial = self.read_text().replace(
            "if (number_of_lms < 1 || number_of_lms > NUM_PLANES)\n"
            "    return NULL;\n",
            "",
            1,
        )
        self.assertNotEqual(partial, self.read_text())
        self.write_fixture(partial)
        before = self.snapshot()
        result = run_patcher(self.path)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("partial/unknown patch state", result.stderr)
        self.assertEqual(self.snapshot(), before)
        self.assert_no_temp_leftovers()

    def test_nonexistent_file_and_dry_run_missing_anchor_fail(self):
        missing = os.path.join(self.tmpdir, "does-not-exist.cpp")
        result = run_patcher(missing)
        self.assertEqual(result.returncode, 1)
        self.assertIn("ERROR: file not found:", result.stderr)

        broken = SYNTHETIC_FIXTURE.replace(patcher.OLD_CONNECTOR_BLOCK, "", 1)
        self.write_fixture(broken)
        before = self.snapshot()
        dry = run_patcher("--dry-run", self.path)
        self.assertEqual(dry.returncode, 1)
        self.assertIn("connector mode_properties block", dry.stderr)
        self.assertEqual(self.snapshot(), before)
        self.assert_no_temp_leftovers()

    @unittest.skipUnless(
        os.path.isfile(UPSTREAM_REFERENCE),
        "upstream reference %s unavailable" % UPSTREAM_REFERENCE,
    )
    def test_upstream_reference_temp_copy(self):
        with open(UPSTREAM_REFERENCE, "rb") as handle:
            reference_bytes = handle.read()
        upstream_dir = tempfile.mkdtemp(
            prefix="rmx3834-graphics-upstream-test-", dir=TEST_TMP_BASE
        )
        self.addCleanup(shutil.rmtree, upstream_dir, ignore_errors=True)
        copy_path = os.path.join(upstream_dir, "graphics_drm.cpp")
        shutil.copy2(UPSTREAM_REFERENCE, copy_path)

        check_before = run_patcher("--check", copy_path)
        self.assertEqual(check_before.returncode, 1)
        self.assertIn("CHECK FAIL:", check_before.stderr)
        with open(copy_path, "rb") as handle:
            self.assertEqual(handle.read(), reference_bytes)

        patch = run_patcher(copy_path)
        self.assertEqual(patch.returncode, 0, patch.stderr)
        self.assertEqual(patch.stderr, "")
        self.assertIn(
            "sha256_before=" + sha256_bytes(reference_bytes),
            patch.stdout.splitlines(),
        )
        with open(copy_path, "rb") as handle:
            patched = handle.read()
        self.assertIn(
            "sha256_after=" + sha256_bytes(patched),
            patch.stdout.splitlines(),
        )
        patched_text = patched.decode("utf-8")
        before_lines = reference_bytes.decode("utf-8").count("\n")
        after_lines = patched_text.count("\n")
        self.assertIn(
            "line_count_delta=%+d" % (after_lines - before_lines),
            patch.stdout.splitlines(),
        )
        self.assert_required_markers(patch.stdout)
        self.assertIn("PATCHED: " + copy_path, patch.stdout.splitlines())

        self.assertEqual(
            patched_text.count("static bool plane_prop_takes("), 1
        )
        self.assertIn("DRM_MODE_PROP_IMMUTABLE", patched_text)
        self.assertIn("has_mode_properties = false;", patched_text)
        self.assertIn("has_mode_properties = true;", patched_text)
        self.assertIn("number_of_lms = 1;", patched_text)
        self.assertIn("Skipping zpos=", patched_text)
        self.assertIn("if (current_blank_state)", patched_text)
        self.assertEqual(patched_text.count("if (current_blank_state)"), 1)
        self.assertNotIn(patcher.OLD_ZPOS_CALL, patched_text)
        self.assertNotIn(patcher.OLD_UPDATE_PLANE_FB_ANCHOR, patched_text)
        self.assertIsNone(delimiter_problem(reference_bytes.decode("utf-8")))
        self.assertIsNone(delimiter_problem(patched_text))

        verify = run_patcher("--check", copy_path)
        self.assertEqual(verify.returncode, 0, verify.stderr)
        self.assertIn("CHECK PASS:", verify.stdout)
        again = run_patcher(copy_path)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("ALREADY PATCHED:", again.stdout)
        with open(copy_path, "rb") as handle:
            self.assertEqual(handle.read(), patched)
        with open(UPSTREAM_REFERENCE, "rb") as handle:
            self.assertEqual(handle.read(), reference_bytes)

    @unittest.skipUnless(GXX, "g++ compiler unavailable")
    def test_plane_prop_takes_compiles_and_passes_stub_cases(self):
        patch = run_patcher(self.path)
        self.assertEqual(patch.returncode, 0, patch.stderr)
        helper = extract_helper(self.read_text())
        source = (
            GPP_STUB_PREFIX
            + "\n"
            + helper
            + "\n"
            + GPP_STUB_MAIN
        )
        src_path = os.path.join(self.tmpdir, "helper_stub.cpp")
        exe_path = os.path.join(self.tmpdir, "helper_stub")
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
            "stub binary failed rc=%d stderr=%s"
            % (run_result.returncode, run_result.stderr),
        )
        self.assertIn("plane_prop_takes stub tests passed", run_result.stdout)

    @unittest.skipUnless(GXX, "g++ compiler unavailable")
    def test_update_plane_fb_blank_guard_compiles_and_skips_commit(self):
        patch = run_patcher(self.path)
        self.assertEqual(patch.returncode, 0, patch.stderr)
        function = extract_function(
            self.read_text(), "static void update_plane_fb() {"
        )
        source = (
            GPP_GUARD_PREFIX
            + "\n"
            + function
            + "\n"
            + GPP_GUARD_MAIN
        )
        src_path = os.path.join(self.tmpdir, "guard_stub.cpp")
        exe_path = os.path.join(self.tmpdir, "guard_stub")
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
            "guard stub binary failed rc=%d stdout=%s stderr=%s"
            % (run_result.returncode, run_result.stdout, run_result.stderr),
        )
        self.assertIn(
            "update_plane_fb blank guard stub tests passed",
            run_result.stdout,
        )


if __name__ == "__main__":
    unittest.main()
