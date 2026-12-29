# RMX3834 DRM / UI / input / torch / vibrator audit

Scope: run-10 fastboot-path failure evidence used to prepare the run-11 fix.
Files changed by this audit:

- `tools/patch_graphics_drm.py` — adds the blank-state guard to
  `update_plane_fb()` while keeping all five existing run-8 transforms.
- `tests/test_patch_graphics_drm.py` — fixture/tests for the new anchor,
  drift detection, and an optional `g++` guard-behavior stub test.
- `recovery/DRM_UI_AUDIT.md` — this report.

No theme or overlay asset was added or changed: the evidence below does not
support an asset override.

## 1. Fastboot-path DRM atomic failure (confirmed from source + log)

Evidence log:
`$HOME/Documents/Codex/2026-12-29/i-co/outputs/rmx3834/recovery.log`
(run-10 recovery log; 721 lines).

Observed sequence:

- Startup succeeds with the run-8 patch: lines 119-122 report
  `no mode_properties in connector; defaulting number_of_lms=1`,
  `using number_of_lms=1 first_plane_id=31`, `Skipping zpos=0 for plane_id=31`,
  `Atomic Commit succeedUsing drm graphics.`
- Fastboot blank: line 636 `Entered Fastboot mode...`, line 638
  `Set page: 'fastboot'`, line 643 `Atomic Commit succeed` (teardown).
- While blanked: 24 occurrences of `Atomic commit failed ret=-22` from
  line 645 through line 714, alternating with redraw/overlay messages.
- Unblank: line 715 `Skipping zpos=0 for plane_id=31`, line 716
  `Atomic Commit succeed` and brightness 1024.

Root cause in upstream `minuitwrp/graphics_drm.cpp` (fox_12.1):

1. `drm_blank(true)` calls `teardown_pipeline()`, which sets connector
   `CRTC_ID=0`, CRTC `MODE_ID=0`/`ACTIVE=0`, and for every plane
   `CRTC_ID=0` and `FB_ID=0`, then sets `current_blank_state = true`.
2. UI redraws while blanked call `drm_flip()` -> `update_plane_fb()`. That
   function adds connector `CRTC_ID` and plane `FB_ID`, but never re-adds
   plane `CRTC_ID`; the plane remains detached (`CRTC_ID=0`).
3. Linux DRM atomic plane validation rejects a plane with an FB but no CRTC
   (`-EINVAL`, ret `-22`) for every blanked flip.
4. `drm_blank(false)` later succeeds because `setup_pipeline()` restores the
   complete plane state (`CRTC_ID`, `FB_ID`, source/CRTC rectangles).

Fix applied by `tools/patch_graphics_drm.py`: at the top of
`update_plane_fb()`, return while `current_blank_state` is true. Copy and
buffer-toggle behavior in `drm_flip()` is unchanged, so the existing unblank
path (`setup_pipeline()`) still restores the display; blanked flips simply no
longer issue invalid atomic commits. This is verified against the upstream
source but has **not** been rebuilt or hardware-tested yet (run-11 pending).

The run-8 hardware-confirmed fixes remain unchanged: single-LM fallback when
the connector has no `mode_properties`, immutable/out-of-range `zpos` skip,
plane-count/LM range guards, and diagnostic logging.

## 2. `indeterminate033` resource message (confirmed benign)

`recovery.log:195`:
`Failed to load image from Light/Progress/indeterminate033, error -1`.

This is upstream OrangeFox `gui/resources.cpp` `AnimationResource` probing
frames sequentially; it starts at frame 1 and stops when loading fails.
OrangeFox's theme supplies `indeterminate001` through `indeterminate032`, so
the failed probe for frame 033 is expected and not a missing-asset defect. No
override frame was added.

## 3. Vibrator (confirmed unsupported lookup; no safe overlay fix)

- `recovery.log` contains 28 occurrences of
  `Cannot find file /sys/class/timed_output/vibrator/enable` (including lines
  639-721 during the fastboot/blank loop).
- Stock DTS `/opt/rmx3834/rmx3834-work/dts/vboot_0.dts:1704` defines
  `vibrator@1b90 { compatible = "sprd,sc2730-vibrator"; reg = <0x1b90>; }`.
- The ramdisk ships `lib/modules/sc27xx-vibra.ko`; its input/FF registration
  matches kernel log `input: sc27xx:vibrator ... input39`, not a timed-output
  or LED-class sysfs node.
- OrangeFox `minuitwrp/events.cpp` only supports QTI/Samsung compile paths or
  the hardcoded `/sys/class/leds/vibrator/{duration,activate}` then
  `/sys/class/timed_output/vibrator/enable` fallback.
- `OF_VIB_PATH` does not exist anywhere in OrangeFox `origin/fox_12.1`; the
  value seen in the gopartner reference board config has no effect in this
  source tree.

A real fix needs an OrangeFox `events.cpp`/FF-input or HAL change outside this
device-tree-only file scope; no fake sysfs path was added.

## 4. Torch / flashlight (structurally unsupported path; runtime unproven)

- Stock DTS `/opt/rmx3834/rmx3834-work/dts/dtbo_00_6881792.dts:1590`
  defines `flash-ic@63` with `compatible = "sprd,flash-ocp8137"`,
  `sprd,flash-ic = <0x1fc9>`, `sprd,torch = <1>` and torch/flash GPIOs.
- The ramdisk modules include `sprd_flash_drv.ko`, `flash_ic_ocp8137.ko`,
  `flash_ic_ocp81375.ko` and `flash_ic_sgm3785.ko`. The OCP8137 module
  registers with the sprd flash/misc driver and exposes no LED-class device;
  `leds-sc27xx-bltc.ko` is the PMIC RGB backlight/notification LED driver, not
  the camera torch.
- OrangeFox `gui/action.cpp` `flashlightImpl()` defaults to
  `/sys/class/leds/flashlight/brightness` or
  `/sys/class/leds/led:torch_0` + `/sys/class/leds/led:switch_0` unless
  `OF_FL_PATH1/2` are set. No matching LED sysfs node is created by the stock
  flash drivers.
- The run-10 log contains no flashlight press or `Flashlight file not found!`
  message, so an actual on-device torch failure is unproven; do not guess a
  sysfs path or add an asset.

## 5. Touch / input (driver healthy; jank cause unproven)

Kernel log (`/opt/rmx3834/rmx3834-artifacts/run-10/parsed/klog.txt`):

- Lines 184-232: `chipone-tddi-modules` matches the panel
  (`lcd_icnl9916c_inx_mipi_hd, match pass!`), reads firmware id `0x9959` /
  version `0x0102`, reports X/Y resolution 720x1600, and registers input40
  (`input: chipone-tddi-modules ... input40`) with touchscreen sysfs attrs.
- Line 245: `jiiov-keys` registers input41 (fingerprint/keys); lines 901-902
  register headset jack/keyboard input42/43. No touch-driver error is logged.
- `BoardConfig.mk` sets `TW_INPUT_BLACKLIST := "hbtp_vm"`, which does not
  match `chipone-tddi-modules`; touch initialization proceeds.
- `TW_THEME := portrait_hdpi` scales 0.666667x for 720x1600. No coordinate
  mismatch is evidenced in the logs.

Observed touch "jank" is therefore not attributed to a driver failure by the
available logs; after the DRM guard removes blanked invalid commits, capture
touch/UI timing again to separate input sampling from rendering/fastboot
overlay behavior.

## 6. `ueventd.rc` parse errors (non-fatal; outside this file scope)

Kernel log lines 1042-1055:
`/vendor/etc/ueventd.rc: 43/44: Invalid section keyword found` and
`/vendor/etc/ueventd.rc: 200-204: /sys/ lines must have 5 or 6 entries`.
The file is `recovery/root/vendor/etc/ueventd.rc`: lines 43-44 are
`/vendor/odm/...` paths and lines 200-204 omit the `/sys/` attribute column.
`ueventd` continues parsing (`Coldboot took 0.16 seconds`); no observed
runtime failure. Not edited here because `recovery/root/**` other than optional
theme assets belongs to the other worker.

## 7. Validation performed

- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest
  tests/test_patch_graphics_drm.py -v`:
  **13 tests OK (2 skipped)** — both `g++` stub tests skipped because no C++
  compiler is installed on this host.
- Manual patch of `/tmp/rmx3834/upstream_graphics_drm.cpp` temp copy:
  SHA-256 before `41aba0485d2ac547bc136e756017dcddcd47b5741340d592120dd0d7b5baabd3`,
  after `5c6f45164c6ce8bde853cf26c193d070a3dc015cfd6485c2002b660e2e014d94`,
  line count 931 -> 998 (`+67`), all 11 present markers and 4 absent markers
  verified, `--check` reports `CHECK PASS`.
- Unit coverage includes `--dry-run`, idempotent no-rewrite second run,
  missing/ambiguous anchor atomic failures, removed-guard drift detection,
  and exact-once anchor checks for all six transforms.

## 8. Remaining open items

1. Rebuild/run-11 hardware test: fastboot blank/unblank should show no
   `Atomic commit failed ret=-22` messages and a working fastboot page.
2. Vibrator: decide whether to patch OrangeFox `minuitwrp/events.cpp` for
   `sc27xx-vibra` input FF (or add a supported build path); cannot be fixed
   from device-tree config alone.
3. Torch: verify on device and add OrangeFox sprd-flash support rather than
   guessing an LED sysfs path.
4. Clean up the `ueventd.rc` lines 43-44 / 200-204 overlay parse errors in the
   worker that owns `recovery/root/**`.
5. Re-run the `g++` stub tests in an environment with a compiler (CI or
   maintainer host with `g++`) to execute the guard and `plane_prop_takes`
   runtime stubs.
