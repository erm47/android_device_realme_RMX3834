# AGENTS.md — RMX3834 OrangeFox Recovery

Operating notes for agents working on the Realme Note 50 OrangeFox recovery
device tree. Keep these facts current as hardware/CI verification advances.

## Project and goal

- Device: **Realme Note 50** (`RMX3834` / model `RE5C9F` / board
  `ums9230_hulk`), Unisoc UMS9230 / Tiger T612, stock Android 15 (stock build
  `RMX3834export_15.H.05`).
- Stock fingerprint:
  `realme/RMX3834/RE5C9F:15/AP3A.240905.015.A2/T.R4T2.1777915073:user/release-keys`
- Working tree:
  `$HOME/android/realme_note50/device/realme/RMX3834` (placed as
  `device/realme/RMX3834` in an OrangeFox `fox_12.1` / R12.0 source tree).
- Goal: build-ready OrangeFox `fox_12.1` (R12.0) recovery device tree for
  product `twrp_RMX3834` / lunch `twrp_RMX3834-eng`, structured for future
  reuse by a **crDroid Android 17 full-ROM** product. SUSFS kernel and
  full-ROM work are deferred/not started.
- Current status: **Run-7 build `52072117086` (commit `4afbb04`) completed
  2026-12-27T07:58:10Z; the build step succeeded and artifact
  `OrangeFox-RMX3834-fox_12.1-run-7-1` was uploaded.** The CI verify step
  failed only on the verifier path bug (`sbin/recovery` vs
  `system/bin/recovery`), not a build/payload failure; the bug is fixed
  locally and the fixed verifier passes 9/9. Run-7 remains **phone-untested**
  with hardware logs awaited. CI **run 6** (run id `51987249720`, run number
  6) succeeded on commit `2b660a3478`; the LK/kernel framing audit is
  **complete**: run-6's PLATFORM(4) + RECOVERY two-fragment layout is **not a
  boot blocker by itself**, and the locked no-repack decision stands. **Run 6
  has not been tested on RMX3834 yet** (run-5 froze on hardware at the static
  realme logo; stock recovery remains reachable only with stock `vendor_boot`).
  On 2026-12-27, the user confirmed a repacked stock `vendor_boot` boots
  recovery on RMX3834 and a local stock repack reproduces stock byte-for-byte,
  clearing the repack tooling but not proving the freeze root cause. See
  [Hardware status](#hardware-status-run-5-freeze-and-run-6-pending-test),
  [USB configfs overlay fix](#usb-configfs-overlay-fix-committed-built-unverified-on-hardware),
  and [Run-7 diagnostic build](#run-7-diagnostic-build).

## Hard constraints and working style

- **Do NOT download anything.**
- Stock dump is **read-only**:
  `"/opt/rmx3834/android_snapshot/realme note 50 backup (A15) (ERM phone)/"`
- Never copy multi-GB stock blobs (`system`, `vendor`, `product`, `ODM`,
  `super`) into the device tree. Only small audited prebuilts/overlay files
  belong here.
- Preserve unrelated files; only modify files in your assigned scope.
- Do NOT create a git repo in `$HOME/android` or the device tree. Use the
  staging clone `/opt/rmx3834/rmx3834-repo` for commits/pushes.
- Do not pursue AVB hypotheses. The run-5 freeze is **explicitly NOT AVB**.
- Never generate fake stock AVB keys or claim stock keys; stock private keys
  are unavailable. Current AVB is AOSP test-key placeholder only.
- Do not issue unsolicited flashing commands. Whole built `vendor_boot` images
  are unsafe for permanent flashing (see locked decisions below).
- User timezone **UTC+2**, **12-hour clock**; user wants **practical, concise
  diagnosis** and clear next actions.
- Delegate with **disjoint file ownership**; do not have multiple agents write
  the same files, and keep `/opt/rmx3834` I/O sequential.

### CRITICAL: `/opt/rmx3834` external USB disk

Exact user operating note (verbatim):

> `dont put so much strain on core_jade as its connection will drop and device will have to be rebooted by user`

`/opt/rmx3834` is an external USB disk. It dropped offline under load at
**19:18 on 2026-12-26** and required a user reboot. Keep I/O there minimal and
sequential:

- avoid large recursive scans/extractions and parallel writes;
- keep temporary work small and clean it up;
- sync only intended files to `/opt/rmx3834/rmx3834-repo` and avoid repeated
  bulk copies/checks.

## Locked build decisions and flashing safety

- `TARGET_PRODUCT=twrp_RMX3834`; `PRODUCT_NAME := twrp_RMX3834` (OrangeFox
  derives `FOX_DEVICE=RMX3834` from `TARGET_PRODUCT`; do not rename it).
- `vendorsetup.sh` exports `FOX_BUILD_DEVICE=RMX3834`, `FOX_AB_DEVICE=1`,
  `FOX_VIRTUAL_AB_DEVICE=1`, `FOX_VENDOR_BOOT_RECOVERY=1`,
  `FOX_VANILLA_BUILD=1`.
- `twrp_RMX3834.mk` sets `PRODUCT_BUILD_VENDOR_BOOT_IMAGE := true` (product
  variable; readonly before `BoardConfig.mk`, so it must stay in the product
  makefile).
- `BoardConfig.mk`: `TARGET_NO_KERNEL := true`,
  `TARGET_NO_RECOVERY := true`, `TW_HAS_NO_RECOVERY_PARTITION := true`,
  `BOARD_VENDOR_BOOTIMAGE_PARTITION_SIZE := 104857600`. Recovery target is
  `vendorbootimage`, **not** `recoveryimage`.
- Vendor boot header v4: page size **4096**, header size **2128**, base
  `0x00000000`, kernel load `0x00008000`, ramdisk load `0x05400000`, tags
  `0x00000100`, DTB address `0x01f00000`; stock A DTB
  `prebuilt/dtb/ums9230_hulk.dtb` (134,558 bytes). Stock bootconfig (57 B):
  ```text
  androidboot.hardware=ums9230_hulk
  androidboot.dtbo_idx=0
  ```
- Cmdline is `console=ttyS1,115200n8` plus bootconfig; built run-5 header has
  `console=ttyS1,115200n8 bootconfig` (single `bootconfig`). The stock header
  repeats `bootconfig bootconfig`; do not manually add/duplicate it because
  AOSP appends bootconfig from non-empty `BOARD_BOOTCONFIG`.
- Fragments: `BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT=true`,
  `BOARD_INCLUDE_RECOVERY_RAMDISK_IN_VENDOR_BOOT=true`,
  `BOARD_RAMDISK_USE_LZ4=true` produce a **4-byte empty PLATFORM fragment**
  plus a separate **RECOVERY** fragment (`recovery`, type 2, LZ4). Stock
  `vendor_boot_a/b` instead contain a single ~36 MB PLATFORM fragment and no
  RECOVERY fragment.
- Fingerprint remains
  `realme/RMX3834/RE5C9F:15/AP3A.240905.015.A2/T.R4T2.1777915073:user/release-keys`.
- AVB: `BOARD_AVB_ENABLE := true` uses the AOSP test key placeholder
  (`external/avb/test/data/testkey_rsa4096.pem`, `SHA256_RSA4096`), not stock
  keys; bootloader acceptance is unverified. Stock private keys are
  unavailable; never invent stock key material.
- **Flashing safety:** a whole built `vendor_boot.img` replaces the stock
  PLATFORM vendor resources (modules/firmware) and is unsafe to flash
  permanently. Intended deployment is either:
  1. the OrangeFox **v4 ZIP ramdisk-only install** (replace only the recovery
     ramdisk fragment), or
  2. `FOX_REFERENCE_VENDOR_BOOT_IMAGE` pointed at a stock `vendor_boot` so the
     stock PLATFORM is preserved.
  Stock PLATFORM-only references cannot be repaired by the current OrangeFox
  repack (`process_reference_vendor_boot_image()` only replaces an existing
  recovery fragment); the workflow fails closed with `DO_NOT_FLASH_WHOLE.txt`
  when PLATFORM remains empty. Whole-image tests (run-5) were **diagnostic
  only**.
- Rejected routes (unchanged): config route A (`INCLUDE=false`) and post-build
  repack routes B/C. Keep all locked `BoardConfig.mk` flags; do not revisit
  repack unless new evidence proves a blocker.
- OrangeFox v4 ZIP installer fail-safe on stock single-PLATFORM `vendor_boot`
  is documented: it aborts with the exact message
  `- I cannot unpack the vendor_boot_<slot> image.`

## Repository, branches, and deployment state

- Canonical repository:
  <https://github.com/erm47/android_device_realme_RMX3834> (old `real-erm`
  URL redirects).
- Branches: `wip` is the WIP snapshot; `orangefox` is the final validated
  default branch. Commits pushed to `orangefox`:
  - `2b660a3` (full build commit `2b660a3478`): overlay USB configfs fix +
    `OVERLAY_AUDIT.md` + `AGENTS.md` (CI run-6 build commit);
  - `31563c2`: `tools/prepare_recovery.py` accounting fix + regression tests;
  - `556ec64`: run-6 artifact verification and LK audit.
- Staging clone: `/opt/rmx3834/rmx3834-repo`, branch `orangefox`. Latest
  recorded CI build commit is `4afbb04` (run 7); prior recorded state was
  `556ec64` (run-6 audit). The run-7 verifier path fix is in
  `tools/verify_diag_image.py` and `tests/test_verify_diag_image.py`. Run-5
  build commit was `d8112cf`.
- Build-config audit found **no makefile defect**.
- CI workflows:
  - `.github/workflows/validate.yml`: runs on push to `main`/`orangefox`,
    `pull_request`, and `workflow_dispatch`.
  - `.github/workflows/build-orangefox.yml`: **manual `workflow_dispatch`
    only** (not push/PR). Run-5 succeeded on `ubuntu-latest`, commit
    `d8112cf`, run id `51742999219` (artifact
    `OrangeFox-RMX3834-fox_12.1-run-5-1`, artifact id `17834535835`).
  - **Run 6 SUCCESS:** run id `51987249720`, run number 6, on commit
    `2b660a3478`; artifact `OrangeFox-RMX3834-fox_12.1-run-6-1.zip` downloaded
    to
    `/opt/rmx3834/rmx3834-artifacts/run-6/OrangeFox-RMX3834-fox_12.1-run-6-1.zip`
    (SHA-256
    `625432462baefedf93986cdbc1b181dd700a0430542e2261fd33846f7b8e2e31`).
  - **Run 7 build:** run id `52072117086`, commit `4afbb04`, completed
    `2026-12-27T07:58:10Z`; build step succeeded and artifact
    `OrangeFox-RMX3834-fox_12.1-run-7-1` uploaded (ZIP SHA-256
    `b9f37c3d5e8dd262f057376abbea38ee8cc5876fadac289695737ba9df3e9167`). CI
    verify step failed only on the verifier path bug fixed locally (see
    [Run-7 diagnostic build](#run-7-diagnostic-build)).

## Hardware status: run-5 freeze and run-6 pending test

**User correction:** stock recovery is reachable **ONLY when stock
`vendor_boot` is flashed**. After flashing a custom `vendor_boot`, reboot or
recovery freezes at the static realme logo with **no USB/ADB/fastboot**. The
freeze is explicitly **NOT AVB**.

### Hardware confirmation (2026-12-27)

User-confirmed on hardware: a repacked stock `vendor_boot` boots recovery on
RMX3834. Locally, `unpack_bootimg` -> `mkbootimg` with the preserved stock
VBMeta/footer reproduced stock `vendor_boot_b` (SHA-256
`dda9db71cd20ce3379571a741611806243f3bcba6270ac1f2345a90597880fb6`) and
stock `vendor_boot_a` (SHA-256
`b8fc5aa9c2d6fccc610c8ccd777154471a32f4ade3255860b6ab24ac785b13c2`)
byte-for-byte. The local stock repack is byte-identical to stock and the
repack tooling is cleared; this does **not** prove the freeze root cause. The
OrangeFox-built `vendor_boot` remains the remaining suspect: run-7 build
`52072117086` is now built and locally verified, but remains phone-untested
pending awaited hardware-test logs.

- **Run 6** succeeded and built the configfs/USB-fixed image, but has **not
  been tested on RMX3834 yet**:
  - built `vendor_boot.img` and `OrangeFox-R12.0-Unofficial-RMX3834.img`:
    SHA-256 `c0113a160e4cf56ba36261e22541e1f629ec932fe003decf07cdb049e0754614`;
  - inner OrangeFox ZIP SHA-256
    `732a59b3b4e8cd5fd41d3cb589862abebdf43d9b7b8e9091921c21444a361e44`;
  - verified built RECOVERY CPIO (decoded 93,873,664 B, 1,329 entries)
    contains all 36 overlay files matching source, including
    `init.recovery.common.rc` (`2f44b37f...`) and `init.recovery.usb.rc`
    (`b99628ed...`).
- Run-5 built and froze on hardware. Both these images freeze identically:
  - **plain** image: 4-byte PLATFORM + 38,017,250 B RECOVERY fragment;
  - **merged** image: stock A PLATFORM (36,105,869 B) + the same RECOVERY
    fragment.
- Validated image internals:
  - header/DTB/bootconfig values above are stock-derived;
  - RECOVERY LZ4/CPIO is valid: 93,871,104 B newc CPIO, 1,330 entries,
    166 `.ko` modules matching stock `g0ff`, dependency closure complete;
  - fragment table is 216 B = 2 entries x 108 B: entry 0 type 1 PLATFORM,
    entry 1 type 2 RECOVERY named `recovery`; offsets tightly packed and
    matching the stock v4 layout;
  - LK `vendor_boot` v4 parser confirmed header offsets: `0x834` dtb_size,
    `0x840` table_size, `0x844` entry_num, `0x848` entry_size, `0x84c`
    bootconfig_size.

### LK vendor_boot fragment audit (verified)

Source from the ramdisk-tooling worker: `/tmp/rmx3834/uboot.elf` and
`/tmp/rmx3834/uboot.asm`.

- RMX3834 LK does **NOT** select/filter/concatenate `vendor_boot` fragment
  table entries by type.
- Parser raw `0x9114` reads vendor ramdisk size/offset and table descriptors,
  ignores `entry_num`/`entry_size` (offsets `0x844`/`0x848`), stores whole
  vendor ramdisk offset/size at globals `+0x58`/`+0x88`, and handoff `0xd65c`
  loads the entire vendor ramdisk as one chunk.
- Implication: fragment table type RECOVERY vs PLATFORM is ignored by LK;
  stock `boot_a/b` have `ramdisk_size=0`, and `init_boot` supplies the generic
  ramdisk.

### Follow-up LK/kernel framing audit (complete)

Follow-up audit complete (no repo files changed). **Conclusion: run-6's
PLATFORM(4) + RECOVERY two-fragment layout is NOT a boot blocker by itself;
framing is ruled out as a blocker.**

- Working gopartner RMX3760 TWRP image uses the identical layout/prefix:
  PLATFORM 4 B @0 + RECOVERY 51,082,953 B @4, raw prefix
  `02 21 4c 18 02 21 4c 18`, and boots userspace (ADB, blank display).
- Isolate/gopartner stream measurements: stock A 36,105,869 B single PLATFORM;
  stock B 36,140,535 B single PLATFORM; run-5 38,017,254 B; run-6 38,019,872 B;
  merged stock-A + run-5 74,123,119 B with frames at `0x0` and `0x226ee8d`.
- Stock kernel 5.15.178 (`prebuilt/kernel`) disassembly verified: `unlz4`
  accepts repeated legacy LZ4 magic words between blocks, exact-exhaustion
  legacy streams, and concatenated frames; `unpack_to_rootfs` CPIO state
  machine accepts concatenated newc archives separated by zero padding ending
  4-byte aligned; final state must be `Reset(7)`. Invalid states/magic produce
  explicit errors.
- Streaming validator modeled the kernel states on all six streams (stock A,
  stock B, gopartner, run-5, run-6, merged): all **PASS**, ended in
  `Reset(7)`, full input consumed, no junk/padding/trailer errors.
  - Run-6: 12 LZ4 blocks, max compressed block 4,145,413 < `0x808090` cap,
    decompressed 93,873,664 B (`0x5986600`), 1,101 CPIO entries (985 regular,
    116 dir), trailer at `0x59864a4`, 224 trailing zeros (`0xe0`).
  - Merged: 22 blocks, 169,650,176 B, 2,014 entries; archive 1 ends at
    `0x4844bff` with 80 zeros to `0x4844c00`; archive 2 parses cleanly from
    the aligned `'0'` byte.
- Proven vs hypothesis: framing is ruled out as a blocker. The boot freeze
  cause is not yet proven on hardware; the leading explanation remains the
  run-5 overlay defect (legacy `android0` USB paths + removed configfs
  gadget), fixed in run-6 and awaiting phone test. Remaining unproven
  possibilities are payload/runtime causes: overlay init scripts, SELinux,
  modules, firmware, DTB/bootconfig. Do not overclaim.
- Decision unchanged: reject config route A (`INCLUDE=false`) and post-build
  repack routes B/C; keep all locked `BoardConfig.mk` flags. Whole-image tests
  remain diagnostic only; intended deployment is OrangeFox v4 ZIP ramdisk-only
  install or `FOX_REFERENCE_VENDOR_BOOT_IMAGE` with stock `vendor_boot`. Do not
  revisit repack unless new evidence proves a blocker.

### USB configfs overlay fix (committed, built, unverified on hardware)

Run-5 overlay defect: it removed the stock configfs USB gadget setup from
`init.recovery.common.rc` and left upstream OrangeFox
`init.recovery.usb.rc` writing the legacy
`/sys/class/android_usb/android0` interface.

The configfs/USB overlay fix, `OVERLAY_AUDIT.md`, and `AGENTS.md` are
committed in `2b660a3` and built in CI run 6; the fix is **not yet
phone-tested**:

- `recovery/root/init.recovery.common.rc`: restored stock-style configfs
  gadget setup on init (`g1`, OrangeFox IDs `18D1:D001` / `18D1:4EE0`,
  `ffs.adb`/`ffs.fastboot`, functionfs mounts) and sets
  `sys.usb.configfs 1` on boot. 151 lines, 5,843 B, SHA-256
  `2f44b37f7212bd7722c3b9f21bf1ba4c17f18ef11112c937d40c07a30579d453`.
- `recovery/root/init.recovery.usb.rc`: new configfs-only replacement (no
  legacy `android0` paths; relies on OrangeFox `init.rc` configfs bind
  triggers; adds sideload `adbd` start and `mtp,adb` / `mass_storage,adb`
  configfs fallbacks). 48 lines, 2,453 B, SHA-256
  `b99628ed3daeb0358ad15dc4c8223066ce204fafc0fa9326f4e780dd7cda60c0`.
- `recovery/OVERLAY_AUDIT.md` updated; `recovery/root/` inventory is now
  36 files / 2,555,949 B (14 curated + 22 stock binaries).

Hardware verification of the configfs fix (run-7) is still pending; **do not
claim fixed on hardware**. Test the run-7 artifact on RMX3834 and confirm USB
enumeration: `18d1:d001` ADB/sideload or `18d1:4ee0` fastboot.

- OrangeFox `init.rc` early-init sets `sys.usb.configfs 0`, while its configfs
  triggers require `sys.usb.configfs=1` plus `sys.usb.ffs.ready=1`.
- The stock/most-modern kernel requires the configfs gadget at
  `/config/usb_gadget/g1` with `ffs.adb`/`ffs.fastboot` and functionfs mounts;
  setting `sys.usb.configfs 1` on boot/init is needed.
- Working gopartner RMX3760 TWRP evidence uses configfs + ADB, but with
  controller `musb-hdrc.1.auto`; **do NOT copy it** because RMX3834 stock
  `prop.default`/`system.prop` use `sys.usb.controller=musb-hdrc.0.auto`.
  OrangeFox USB IDs: `18D1:D001` ADB, `18D1:4EE0` fastboot. Stock configfs
  block in `init.recovery.common.rc` uses `idVendor 0x1782`, `idProduct
  0x4d00`.
- Display/static logo may be a minui DRM failure while userspace is alive; do
  not change DRM/minui until recovery logs justify it.

### Other relevant evidence

- Stock `init_boot_a/b` untouched (8,388,608 B each; first-stage `/init`
  3,473,832 B static ELF, 21 entries). Stock `dtbo_a` is 8 MiB padded; stock
  `vendor_boot_a/b` are 104,857,600 B each, single PLATFORM fragment, no
  RECOVERY fragment, slots not byte-identical.
- Stock PLATFORM contains the stock recovery binary,
  `system/lib64/librecovery_ui.so`, `recovery.fstab`, and
  `init.recovery.common.rc`. The stock `common.rc` configfs block sets
  `sys.usb.configfs 1` on boot and has stock triggers `adb`, `vser`, `gser`
  and `vser`.
- Gopartner board rc starts extra HAL services but has caveats: controller
  difference, missing root fstab, no `load_modules` service definition, and
  unresolved `issue_atomic/graphics_drm.cpp` conflict. Do not copy it
  blindly.
- `issue_atomic/` is intentionally empty. Keep upstream OrangeFox
  `minuitwrp/graphics_drm.cpp` (atomic DRM); the RMX3760 legacy
  `graphics_drm.cpp` has audited error-path defects and no RMX3834
  validation. Static validator warns only because optional
  `issue_atomic/graphics_drm.cpp` is absent.
- Overlay provenance: `recovery/root/` has 36 files / 2,555,949 B (14 curated
  config/rc/fstab/flags files + 22 stock closure binaries); per-file hashes
  and rationale are in `recovery/OVERLAY_AUDIT.md`. The stock merge tooling is
  `tools/prepare_recovery.py` with `extract_ramdisk.py` and `lz4_legacy.py`.
- Build-config audit found no makefile defect.

## Run-7 diagnostic build

Run-7 adds a diagnostic payload to the recovery ramdisk for hardware bring-up;
build `52072117086` (commit `4afbb04`) completed `2026-12-27T07:58:10Z` and is
locally verified, but run-7 remains **phone-untested** with hardware logs
awaited. See [Run-7 build result](#run-7-build-result-52072117086) and
[Hardware confirmation](#hardware-confirmation-2026-12-27).

- `BoardConfig.mk` adds `ignore_loglevel` to `BOARD_KERNEL_CMDLINE` (LK
  key-dedup merge appends it; the DTB `loglevel=1` remains), enabling verbose
  console/pstore logging.
- An early `rmx3834-diag` recovery service in
  `recovery/root/init.recovery.common.rc` (`seclabel u:r:recovery:s0`) runs
  `recovery/root/system/bin/rmx3834-diag.sh`; the configfs gadget setup is
  preserved.
- The script snapshots boot state to raw `misc` slot `0x20000` and writes a
  heartbeat ring at `0x40000`/`0x60000`, each region <=128 KiB, framed by
  markers `RMX3834_DIAG_BEGIN` / `RMX3834_DIAG_END`. Stock `misc` data at
  `0x800`/`0x8000` is left untouched.
- `.github/workflows/build-orangefox.yml` runs `tools/verify_diag_image.py`
  against the built `vendor_boot.img` and writes `DIAG_PAYLOAD_VERIFIED.txt`;
  the run-7 verifier path bug and local fix are recorded below.

### Run-7 build result (52072117086)

- Build `52072117086` (commit `4afbb04`) completed `2026-12-27T07:58:10Z`.
  Build step succeeded and artifact `OrangeFox-RMX3834-fox_12.1-run-7-1` was
  uploaded (artifact ZIP SHA-256
  `b9f37c3d5e8dd262f057376abbea38ee8cc5876fadac289695737ba9df3e9167`);
  extracted artifact ready at
  `/opt/rmx3834/rmx3834-artifacts/run-7/extracted/`.
- `vendor_boot.img` and `OrangeFox-R12.0-Unofficial-RMX3834.img` SHA-256
  `e8de50f1a01ff20b42f35218b46b304680f7bae6c8181932f4e9d098da98b40f`;
  `OrangeFox-R12.0-Unofficial-RMX3834.zip` SHA-256
  `ecc87b1eee21c45d3ddba6a5b7fbfa097c4c7e1adf92394c365d02b89fe82837`.
- Header: vendor_boot v4, page 4096, header_size 2128, cmdline
  `console=ttyS1,115200n8 ignore_loglevel bootconfig`; fragments PLATFORM(1)
  4 B + RECOVERY(2) 38,027,363 B named `recovery`. Decompressed CPIO:
  93,882,880 B; `system/bin/rmx3834-diag.sh` mode 0755, size 8478 B. ZIP
  inner `vendor_ramdisk_recovery.cpio` SHA-256
  `fc1b63cfe080b7217755d09448f23b7fb50a5fad1fe2a28a041d615d0db4d42f`
  matches the RECOVERY fragment.
- CI job step `Verify run-7 diagnostic payload in vendor_boot.img` failed only
  because `tools/verify_diag_image.py` wrongly expected `sbin/recovery` instead
  of `system/bin/recovery` (verifier path bug, not a build/payload failure).
  Fixed in `tools/verify_diag_image.py` and
  `tests/test_verify_diag_image.py`; the local fixed verifier passes 9/9 with
  summary at
  `/opt/rmx3834/rmx3834-artifacts/run-7/extracted/DIAG_PAYLOAD_VERIFIED.txt`.
- Run-7 remains phone-untested; hardware-test logs awaited.

Whole built `vendor_boot` images remain **diagnostic-only**; do not flash them
whole and do not issue flashing commands.

## Validation and tooling state

- Static validator:
  `PYTHONDONTWRITEBYTECODE=1 python3 .github/scripts/validate_static.py`
  **PASS: 61 passed, 0 failed, 1 expected warning** (absent optional
  `issue_atomic/graphics_drm.cpp`).
- Unit tests including the fixed run-7 verifier:
  `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test*.py' -v`
  **36 tests OK (2 skipped)**; stock-fixture tests skip off the maintainer
  environment. The local fixed verifier passes 9/9.
- Run-7 artifact ready at
  `/opt/rmx3834/rmx3834-artifacts/run-7/extracted/`; build commit is
  `4afbb04`. Clean up any new cache/scratch before commits; do not leave
  unrelated files modified.

## Next steps

1. Hardware-test the run-7 artifact on RMX3834 and collect logs; confirm USB
   enumeration `18d1:d001` ADB/sideload or `18d1:4ee0` fastboot. Run-7 is
   diagnostic-only and phone-untested; do not claim fixed on hardware until
   verified.
2. Follow-up LK/kernel framing audit is **complete** (evidence above): run-6's
   PLATFORM(4) + RECOVERY layout is not a boot blocker by itself. Do not revisit
   repack unless new evidence proves a blocker.
3. After on-device verification, refresh `README.md` and docs, including the
   stale `docs/HARDWARE_KEYS_UBOOT.md` module-mismatch claim.
