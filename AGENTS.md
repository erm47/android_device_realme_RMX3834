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
- Current status: **Run-16 is built and hardware-tested on RMX3834 normal
  recovery; run-17 is built and its artifact/inner ZIP payload is verified
  (commit `d8a6ae6`, GitHub Actions run `52727507808`), but it has not been
  tested on RMX3834 hardware yet.**
  Run-14 (commit `db3f801`, GitLab pipeline `3260481295`, build job
  `19389705762`) hardware testing confirmed the KeyMint patchlevel fix: the
  keyblob upgrade succeeded with zero `-33` errors, but `/data` mount then
  waited in `cp_needsCheckpoint()` on HIDL `IBootControl` while lazy service
  `boot-hal-1-2` crash-looped on `__libcpp_verbose_abort` (UI stalled at
  splash). Run-15 added per-service stock `libc++.so`/`libbase.so`
  boot-compat libraries plus the `boot-hal-1-2` rc; hardware testing confirmed
  the compat libs load and the patchlevel props work, but the AOSP 1.2
  wrapper rejected the stock SPRD descriptor (`LegacySupport: ... actually
  vendor.sprd.hardware.boot@1.2::IBootControl`) and the built/live
  `vendor_hwservice_contexts` was 0 B, so `boot-hal-1-2` exited with status 1
  and `/data` stayed unmounted. Run-16 used the stock SPRD HIDL wrapper, added
  `/system/lib64/hw` to the service `LD_LIBRARY_PATH` and overlaid the minimal
  one-line `vendor_hwservice_contexts` label; hardware testing confirmed the stock SPRD
  wrapper registers both `IBootControl` interfaces, `/metadata`, `/odm` and
  metadata-encrypted `/data` (`/dev/block/dm-14`) mount, the patchlevel props
  `2026-11-01`/`2026-07-01` are active and the full OrangeFox UI loads, while
  FBE user-storage decryption, fastbootd detection and minor 720x1600 UI
  layouts remained. Run-17 adds one `install_keyring` under `on init` in
  `recovery/root/init.recovery.common.rc`, a fastboot-only bounded configfs
  UDC bind retry helper
  `recovery/root/system/bin/rmx3834-usb-fastboot-bind.sh` with a disabled
  oneshot service in `recovery/root/init.recovery.usb.rc`, and
  `tools/patch_fox_theme.py` for over-1600 OrangeFox `portrait_hdpi` layouts,
  the `splash.xml` `h="1920"` typo and a `gui/pages.cpp` missing-height guard.
  Gatekeeper Trusty `err=110`
  remains a separate unresolved limitation: `/odm` mounts at 19.032 (dm-4, before the
  first TA request at 23.740); the missing userspace TAM loader (stock
  `vendor.tsupplicant`/`com.android.trusty.tamanager`) that uploads dynamic TA
  `com.android.trusty.gatekeeper` from `/odm/firmware/gatekeeper.elf` causes
  it, and the HAL ignores the failed Trusty session constructor while still
  registering `IGatekeeper/default`. Gatekeeper did not block run-14 metadata
  key retrieval/keyblob upgrade/call to mount metadata-encrypted `/data`;
  run-17 leaves gatekeeper/TAM unchanged.
  Run-12 commit `0bb2f2b` ("Run #12: linker config, keymint/gatekeeper env
  and boot AIDL fixes") built in GitLab pipeline `3258875360` / build job
  `19378803758` on `saas-linux-xlarge-amd64`; artifact
  `OrangeFox-RMX3834-fox_12.1-run-12-1` verified under
  `/opt/rmx3834/rmx3834-artifacts/run-12/` (build summary: commit
  `0bb2f2b`, `run_number: 12`). Run-12 normal-recovery hardware testing
  (live logs under `.../run-12/live/`) verified VINTF processing,
  `keystore2`/KeyMint 2.0 init/startup and the OrangeFox UI, but `/data`
  decryption failed with KeyMint `ErrorCode(-33)` `INVALID_KEY_BLOB`
  because the generated recovery `prop.default` had stale/empty
  `ro.build.version.security_patch` (`2022-04-05`) and
  `ro.vendor.build.security_patch` (empty) while the stock vendor ramdisk has
  `2026-05-01` for both. Run-13 commit `123b7b2` ("Run #13: override stock
  KeyMint security patch props") built in GitLab pipeline `3260181594` /
  build job `19387572599` on `saas-linux-xlarge-amd64` and was hardware-tested
  on RMX3834 normal recovery (device `YOUR_DEVICE_SERIAL`, active slot `_b`):
  OrangeFox UI reached, the KeyMint patchlevel-format warning disappeared and
  KeyMint started (`KmVersion 200`), but `/data` metadata decrypt still failed
  with KeyMint `ErrorCode(-33)` `INVALID_KEY_BLOB`. Trusty log
  `/tmp/rmx3834/trusty_log_run13.txt` lines 711-714 show the TA had OS
  patchlevel `202605` and vendor `20260501`, while the installed Android 17
  keyblob `/metadata/vold/metadata_encryption/key/keymaster_key_blob`
  (218 bytes, mtime 2026-12-24, OS version `170000`) carries tags OS `202611`,
  vendor `20260701` and boot `20260701`. Live active-slot `vbmeta_b`
  (`/tmp/rmx3834/live_vbmeta_b.img`) has
  `com.android.build.boot.security_patch=2026-07-01`, so only recovery's
  OS/vendor properties were too low. Run-14 replaced the run-13
  `STOCK_AUTHORITATIVE_PROPS` allowlist with
  `KEYMINT_PATCHLEVEL_OVERRIDES` in `tools/prepare_recovery.py`, forcing
  `ro.build.version.security_patch=2026-11-01` and
  `ro.vendor.build.security_patch=2026-07-01`; hardware testing confirmed the
  KeyMint keyblob upgrade succeeds with zero `-33` errors, then exposed the
  `boot-hal-1-2`/`IBootControl` pre-UI blocker (`__libcpp_verbose_abort`
  missing from built `libc++`). Run-15 was built and hardware-tested:
  `tools/prepare_recovery.py` copied byte-exact stock
  `libc++.so`/`libbase.so` into protected prepared
  `system/lib64/boot-compat/` and the run-15 `boot-hal-1-2` rc loaded them,
  but the AOSP 1.2 wrapper rejected the stock SPRD descriptor and the live
  `vendor_hwservice_contexts` was 0 B, so `/data` stayed unmounted. Run-16
  replaces the wrapper with the stock SPRD HIDL binary, updates the rc
  `LD_LIBRARY_PATH` with `/system/lib64/hw`, added the one-line
  `vendor_hwservice_contexts` label, kept both AIDL boot services disabled,
  and updated tests/validator/build-script/docs with `RUN_NUMBER` default 16;
  it was built (commit `daef8ef`, GitHub Actions run `52696709749`) and
  hardware-tested: the boot HAL registered, metadata-encrypted `/data` mounted
  as `/dev/block/dm-14`, the full OrangeFox UI loaded and the patchlevel props
  were active, while FBE user storage, fastbootd detection and minor 720x1600
  UI layouts remained. Run-17 adds `install_keyring`, the fastboot UDC retry
  helper and the 720x1600 theme patch with `RUN_NUMBER` default 17.
  The stock `libc++.so`/`libbase.so` compat libraries are not committed under
  `recovery/root`; run-16 commits only the byte-exact stock SPRD wrapper
  binary and one-line hwservice label, and no global `/system/lib64/libc++.so`
  replacement or sepolicy is added. Run-12's linker-config,
  keymint/gatekeeper env/SELinux fixes remain in place.
  Run-11 commits `bd4dbce`, `7ea9263` and `34c65fd` were pushed to GitLab
  `origin/orangefox`; GitLab pipeline `3258401560` / build job `19376042905`
  succeeded on `saas-linux-xlarge-amd64`, and artifact
  `OrangeFox-RMX3834-fox_12.1-run-11-1-artifacts.zip` was downloaded and
  verified under `/opt/rmx3834/rmx3834-artifacts/run-11/` (build summary:
  commit `34c65fd`, `run_number: 11`, job `19376042905`, pipeline
  `3258401560`). Run-11 was hardware-tested on normal recovery (live logs
  under `/opt/rmx3834/rmx3834-artifacts/run-11/live/`; `recovery.log` header
  built Tue Dec 29 04:51:35 2026, pid 290): it reached the OrangeFox
  splash/UI with DRM rendering, then stalled at decryption with `Using
  additional fstab for decryption /etc/additional.fstab`. Logcat showed the
  failures run-12 addressed: the keymint loader failure (`__buffer_bound_check`
  plus rootfs `/system/etc/ld.config.txt` `getattr` denial), gatekeeper
  Trusty `err=110`, and the boot AIDL `__libcpp_verbose_abort` crash-loop.
  Run-11's fastboot blank-state-guard path has no hardware confirmation yet:
  the existing fastboot-path log (built Mon Dec 28 10:09:15 2026, with
  `update_plane_fb -22` and janky touch/theme/vibrator) is from the run-10
  build, and run-10 tested the run-8 DRM startup fixes; fastboot-path
  DRM/touch/torch/vibrator retests remain deferred. Run-11 contributes
  the `recovery/root/**` VINTF, SELinux/init/restorecon, ueventd and boot
  AIDL rc repairs plus the audited `update_plane_fb()` blank-state guard in
  `tools/patch_graphics_drm.py` (keeping the run-8 patch transforms and
  expanded diagnostic payload: `0x80000` klog, `0xA0000` adbd,
  `0xC0000`/`0xE0000` adbd-late added to `0x20000`/`0x40000`/`0x60000`).
  **Historical GitHub Actions run-7 build
  `52072117086` (commit `4afbb04`) completed 2026-12-27T07:58:10Z; the build
  step succeeded and artifact `OrangeFox-RMX3834-fox_12.1-run-7-1` was
  uploaded.** Run-7 was later tested on RMX3834 hardware: userspace is alive,
  but display DRM failed with `-22` (`-EINVAL` due to missing
  `mode_properties` and immutable `zpos` rejection), `adbd` kept restarting
  while configfs gadget `g1` was bound to `musb-hdrc.1.auto`, and `pstore`
  was empty. The historical run-7 GitHub Actions CI verify step had failed
  only on the verifier path bug (`sbin/recovery` vs `system/bin/recovery`),
  not a build/payload failure; the bug was fixed locally. Historical GitHub
  Actions **run 6** (run id `51987249720`, run number 6) succeeded on commit
  `2b660a3478`; the LK/kernel framing audit is **complete**: run-6's
  PLATFORM(4) + RECOVERY two-fragment layout is **not a boot blocker by
  itself**, and the locked no-repack decision stands. On 2026-12-27, the user
  confirmed a repacked stock `vendor_boot` boots recovery on RMX3834 and a
  local stock repack reproduces stock byte-for-byte, clearing the repack
  tooling but not proving the freeze root cause. See
  [Hardware status](#hardware-status-run-5-freeze-run-7-findings-run-11run-12run-13-normal-recovery-results-and-run-14-builthardware-tested),
  [USB configfs overlay fix](#usb-configfs-overlay-fix-committed-built-run-7-hardware-observed),
  [Run-7 diagnostic build](#run-7-diagnostic-build),
  [Run-8 graphics DRM patch and diagnostics](#run-8-graphics-drm-patch-and-diagnostics),
  [Run-11 VINTF, SELinux/init, ueventd and DRM guard](#run-11-vintf-selinuxinit-ueventd-and-drm-guard),
  [Run-12 linker config, service environment/SELinux and boot AIDL repair](#run-12-linker-config-service-environmentselinux-and-boot-aidl-repair),
  [Run-13 KeyMint patchlevel property override](#run-13-keymint-patchlevel-property-override)
  and
  [Run-14 KeyMint patchlevel alignment with installed Android 17 keyblob](#run-14-keymint-patchlevel-alignment-with-installed-android-17-keyblob)
  and
  [Run-15 boot HAL compatibility libraries](#run-15-boot-hal-compatibility-libraries)
  and
  [Run-16 stock SPRD HIDL boot wrapper](#run-16-stock-sprd-hidl-boot-wrapper)
  and
  [Run-17 FBE keyring, fastboot UDC retry and 720x1600 UI patch](#run-17-fbe-keyring-fastboot-udc-retry-and-720x1600-ui-patch).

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
  recovery fragment); the GitLab CI build (`ci/build_orangefox.sh`) fails
  closed with `DO_NOT_FLASH_WHOLE.txt` when PLATFORM remains empty. Whole-image tests (run-5) were **diagnostic
  only**.
- Rejected routes (unchanged): config route A (`INCLUDE=false`) and post-build
  repack routes B/C. Keep all locked `BoardConfig.mk` flags; do not revisit
  repack unless new evidence proves a blocker.
- OrangeFox v4 ZIP installer fail-safe on stock single-PLATFORM `vendor_boot`
  is documented: it aborts with the exact message
  `- I cannot unpack the vendor_boot_<slot> image.`

## Repository, branches, and deployment state

- Canonical repository:
  <https://gitlab.com/erm471/android_device_realme_RMX3834> (formerly
  <https://github.com/erm47/android_device_realme_RMX3834>; CI migrated to
  GitLab CI in `.gitlab-ci.yml`).
- Branches: `wip` is the WIP snapshot; `orangefox` is the final validated
  default branch. Commits pushed to `orangefox`:
  - `2b660a3` (full build commit `2b660a3478`): overlay USB configfs fix +
    `OVERLAY_AUDIT.md` + `AGENTS.md` (CI run-6 build commit);
  - `31563c2`: `tools/prepare_recovery.py` accounting fix + regression tests;
  - `556ec64`: run-6 artifact verification and LK audit.
  - `bd4dbce`, `7ea9263`, `34c65fd`: run-11 (decryption SELinux/VINTF fixes,
    DRM blank guard, GitLab CI, hosted xlarge runner, build-stage nounset fix)
    pushed to GitLab `origin/orangefox`.
- Staging clone: `/opt/rmx3834/rmx3834-repo`, branch `orangefox`. Latest
  recorded CI build is run-14 at commit `db3f801` ("Run #14: align KeyMint
  patchlevel properties"): pipeline `3260481295` / build job `19389705762`
  succeeded on `saas-linux-xlarge-amd64`; artifact
  `OrangeFox-RMX3834-fox_12.1-run-14-1` was hardware-tested on normal recovery
  (device `YOUR_DEVICE_SERIAL`, active slot `_b`): OrangeFox UI reached, the
  KeyMint patchlevel-format warning disappeared and KeyMint started
  (`KmVersion 200`), but `/data` metadata decrypt still failed with KeyMint
  `ErrorCode(-33)` `INVALID_KEY_BLOB` because the installed Android 17 keyblob
  requires OS `202611`/vendor `20260701` (run-13 props were `202605`/
  `20260501`; active `vbmeta_b` already has boot patchlevel `2026-07-01`).
  Gatekeeper Trusty `err=110` remains unresolved and separate: `/odm` mounts
  at 19.032 (dm-4, before the first TA request at 23.740), and the missing
  userspace TAM loader (stock `vendor.tsupplicant`/
  `com.android.trusty.tamanager`) that uploads dynamic TA
  `com.android.trusty.gatekeeper` from `/odm/firmware/gatekeeper.elf` causes
  it; the HAL still registers `IGatekeeper/default`. Gatekeeper did not block
  run-14 metadata key retrieval/keyblob upgrade/call to mount
  metadata-encrypted `/data`; run-17 leaves gatekeeper/TAM unchanged. Run-14
  (commit `db3f801`, pipeline `3260481295`,
  build job `19389705762`) was built and hardware-tested: KeyMint keyblob
  upgrade succeeded with zero `-33` errors, but `/data` mount waited in
  `cp_needsCheckpoint()` on HIDL `IBootControl` while `boot-hal-1-2`
  crash-looped on `__libcpp_verbose_abort`. Run-15 was built and
  hardware-tested: per-service stock boot-compat libraries loaded, but the
  AOSP wrapper rejected the stock SPRD descriptor and the live hwservice
  label was empty, leaving `/data` unmounted. Run-16 added the stock SPRD
  wrapper, updated rc `LD_LIBRARY_PATH` and one-line
  `vendor_hwservice_contexts` label; it was built (commit `daef8ef`,
  GitHub Actions run `52696709749`) and hardware-tested: the boot HAL
  registers, `/metadata` and metadata-encrypted `/data`
  (`/dev/block/dm-14`) mount, and the full OrangeFox UI loads with the
  patchlevel props active, while FBE user storage, fastbootd detection and
  minor 720x1600 UI layouts remained. Run-17 adds `install_keyring`, the
  fastboot-only bounded UDC bind retry helper and the 720x1600 theme patch;
  tests, validator/build-script checks (`RUN_NUMBER` 17) and docs are
  complete; run-17 was built via GitHub Actions run `52727507808` (commit
  `d8a6ae6`) with artifact/inner ZIP payload verified, but is **not tested
  on hardware**. Run-11 history: commits `bd4dbce`, `7ea9263`,
  `34c65fd` built in pipeline `3258401560` / job `19376042905`; artifact
  verified under `.../run-11/`; normal-recovery test reached OrangeFox UI with
  DRM rendering then stalled at decryption with the keymint loader
  (`/system/etc/ld.config.txt` `getattr` denial), gatekeeper `err=110` and
  boot AIDL `__libcpp_verbose_abort` crash-loop. Run-11's fastboot
  blank-state-guard path remains unconfirmed: the existing fastboot-path log
  (built Mon Dec 28 10:09:15 2026, with `update_plane_fb -22` and janky
  touch/theme/vibrator) is from the run-10 build, which tested the run-8 DRM
  startup fixes; fastboot-path DRM/touch/torch/vibrator retests remain
  deferred. Historical run-7 build commit was `4afbb04`; prior recorded state
  was `556ec64` (run-6 audit); run-5 build commit was `d8112cf`.
- Build-config audit found **no makefile defect**.
- CI (GitLab, [`.gitlab-ci.yml`](.gitlab-ci.yml)):
  - `validate` job (stage `validate`, `python:3.11-slim`, timeout 30 min,
    `interruptible: true`): runs on push to `main`/`orangefox`, merge request
    pipelines and web pipelines; runs unit tests with
    `RMX3834_SKIP_STOCK_TESTS=1` and `PYTHONDONTWRITEBYTECODE=1`, `py_compile`
    of all `*.py`, `bash -n` of all `*.sh`, and
    `python3 ci/validate_static.py`.
  - `build-orangefox` job (stage `build`, `ubuntu:22.04` for Docker executors,
    tagged `saas-linux-xlarge-amd64`, timeout 6h, `interruptible: false`,
    `resource_group: build-orangefox-$CI_COMMIT_REF_SLUG`): **manual-only**
    (`when: manual`, `allow_failure: true`) on pushes to `orangefox`/`main` and
    web pipelines; `when: never` on merge request pipelines; runs
    `bash ci/build_orangefox.sh`. Artifacts upload `when: always` from
    `artifacts/` as
    `OrangeFox-RMX3834-fox_12.1-run-${RUN_NUMBER}-${RUN_ATTEMPT}` with 14-day
    expiry. `RUN_NUMBER` defaults to `17` and `RUN_ATTEMPT` to `1`; override
    via pipeline variables for the next run. `REFERENCE_VENDOR_BOOT_URL` and
    `OF_DEFAULT_KEYMASTER_VERSION` are optional pipeline variables; the former
    GitHub artifact route (`REFERENCE_VENDOR_BOOT_ARTIFACT` /
    `REFERENCE_VENDOR_BOOT_RUN_ID`) is unsupported and rejected.
  - Runner selection: `validate` is untagged and runs on the small free
    GitLab.com hosted runner (or an untagged self-managed runner).
    `build-orangefox` is tagged `saas-linux-xlarge-amd64`, the GitLab.com
    hosted Linux xlarge runner (16 vCPU, 64 GB RAM, 200 GB storage), which
    requires GitLab Premium/Ultimate or a trial; on the free plan the job stays
    pending. It clears the fail-closed 45 GiB free-disk floor (the capacity
    check remains) but is below OrangeFox's 300 GB recommended full build
    environment; RAM is above the 32 GB recommendation. Full `fox_12.1`
    sync/build still needs a multi-hour timeout. For a self-managed runner,
    replace the job `tags:` and provide sufficient disk/RAM/timeout.
  - If validation or the build script is changed, run the local checks and
    validator; `ci/build_orangefox.sh` replaces the old build workflow and
    `ci/verify_reference_merge.py` / `ci/summarize_vendor_boot.py` replace its
    inline Python helpers. Do not add GitHub Actions syntax to
    `.gitlab-ci.yml`.
- Historical GitHub Actions (pre-GitLab; `.github/workflows/*.yml` removed):
  - Historical `validate.yml` succeeded on the `orangefox` push (run id
    `51718033505`) and on commit `d8112cf` (run #6).
  - Historical run-5 (`build-orangefox.yml`, manual `workflow_dispatch` on
    `ubuntu-latest`) succeeded on commit `d8112cf`, run id `51742999219`
    (artifact `OrangeFox-RMX3834-fox_12.1-run-5-1`, artifact id
    `17834535835`).
  - Historical run 6 SUCCESS: run id `51987249720`, run number 6, commit
    `2b660a3478`; artifact `OrangeFox-RMX3834-fox_12.1-run-6-1.zip` downloaded
    to
    `/opt/rmx3834/rmx3834-artifacts/run-6/OrangeFox-RMX3834-fox_12.1-run-6-1.zip`
    (SHA-256
    `625432462baefedf93986cdbc1b181dd700a0430542e2261fd33846f7b8e2e31`).
  - Historical run 7 build and hardware test: run id `52072117086`, commit
    `4afbb04`, completed `2026-12-27T07:58:10Z`; build step succeeded and
    artifact `OrangeFox-RMX3834-fox_12.1-run-7-1` uploaded (ZIP SHA-256
    `b9f37c3d5e8dd262f057376abbea38ee8cc5876fadac289695737ba9df3e9167`). CI
    verify step failed only on the verifier path bug fixed locally; run-7 was
    later tested on hardware (see
    [Run-7 hardware findings](#run-7-hardware-findings)).
  - **CI runs 11-15 built via GitLab and run 16 via GitHub Actions/tested;
    run 17 pending:** run-11
    commits `bd4dbce`, `7ea9263` and `34c65fd` built in GitLab pipeline
    `3258401560` / job `19376042905` on `saas-linux-xlarge-amd64`; artifact
    `OrangeFox-RMX3834-fox_12.1-run-11-1-artifacts.zip` was verified under
    `/opt/rmx3834/rmx3834-artifacts/run-11/`. Run-11 was hardware-tested on
    normal recovery (live logs in `.../run-11/live/`): it reached the
    OrangeFox splash/UI with DRM rendering, then stalled at decryption with
    the keymint loader failure (`__buffer_bound_check` + rootfs
    `/system/etc/ld.config.txt` `getattr` denial), gatekeeper Trusty
    `err=110` and the boot AIDL `__libcpp_verbose_abort` crash-loop. Run-12
    commit `0bb2f2b` built in pipeline `3258875360` / job `19378803758` on
    `saas-linux-xlarge-amd64`; artifact verified under
    `/opt/rmx3834/rmx3834-artifacts/run-12/`. Run-12 normal-recovery
    hardware testing (live logs in `.../run-12/live/`) verified VINTF
    processing, `keystore2`/KeyMint 2.0 startup and the OrangeFox UI, but
    `/data` decryption failed with KeyMint `ErrorCode(-33)`
    `INVALID_KEY_BLOB` (stale/empty recovery patchlevels vs stock
    `2026-05-01`); gatekeeper Trusty `err=110` remains unresolved. Run-13
    commit `123b7b2` built in pipeline `3260181594` / job `19387572599` and
    was hardware-tested on normal recovery (device `YOUR_DEVICE_SERIAL`, active
    slot `_b`): UI reached, patchlevel-format warning gone and KeyMint started
    (`KmVersion 200`), but `/data` metadata decrypt still failed `-33` because
    the installed Android 17 keyblob tags OS `202611`/vendor `20260701`/boot
    `20260701` while run-13 props were `202605`/`20260501` (active `vbmeta_b`
    already has boot patchlevel `2026-07-01`). Run-14 (commit `db3f801`,
    pipeline `3260481295` / job `19389705762`) was built and hardware-tested:
    the KeyMint keyblob upgrade succeeded with zero `-33` errors, but `/data`
    mount waited in `cp_needsCheckpoint()` on HIDL `IBootControl` while
    `boot-hal-1-2` crash-looped on `__libcpp_verbose_abort` (UI stalled at
    splash). Run-15 added per-service stock `libc++.so`/`libbase.so`
    boot-compat libraries and the `boot-hal-1-2` rc; hardware testing showed
    the compat libs load, but the AOSP wrapper rejected the stock SPRD
    implementation descriptor and the live hwservice label was empty, leaving
    `/data` unmounted. Run-16 added the stock SPRD wrapper, updated rc
    `LD_LIBRARY_PATH` and one-line `vendor_hwservice_contexts` label; it was
    built and hardware-tested: both `IBootControl` interfaces register,
    `/metadata` and metadata-encrypted `/data` (`/dev/block/dm-14`) mount and
    the full OrangeFox UI loads with the patchlevel props active, while FBE
    user storage, fastbootd detection and minor 720x1600 UI layouts remained.
    Run-17 adds `install_keyring`, the fastboot UDC retry helper and the
    720x1600 theme patch and awaits build/hardware testing. Run-10
    tested the run-8 DRM startup fixes and exposed the fastboot-path `-22`
    failure; run-11/run-12 fastboot blank-state-guard and
    DRM/touch/torch/vibrator retests remain deferred (the existing
    fastboot-path log built Mon Dec 28 10:09:15 2026 is from the run-10
    build).

## Hardware status: run-5 freeze, run-7 findings, run-11/run-12/run-13 normal-recovery results and run-14 built/hardware-tested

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
repack tooling is cleared; this does **not** prove the freeze root cause.
Run-7 build `52072117086` was subsequently tested on hardware and reached
userspace, but display DRM failed with `-22` (`-EINVAL`) and `adbd` kept
restarting; run-8 targeted those findings and run-10 hardware testing
confirmed the run-8 DRM startup fixes while exposing the blanked-fastboot
`-22` and normal-recovery VINTF/SELinux/init/ueventd failures. Run-11 was
built on GitLab CI (pipeline `3258401560` / job `19376042905`, commit
`34c65fd`) and hardware-tested on normal recovery (live logs under
`/opt/rmx3834/rmx3834-artifacts/run-11/live/`; header built Tue Dec 29
04:51:35 2026, pid 290): it reached the OrangeFox splash/UI with DRM
rendering, then stalled at decryption with `Using additional fstab for
decryption /etc/additional.fstab`, with logcat showing the keymint loader
failure (`__buffer_bound_check` + rootfs `/system/etc/ld.config.txt` `getattr`
denial), gatekeeper Trusty `err=110` and the boot AIDL
`__libcpp_verbose_abort` crash-loop. Run-12 was then built on GitLab CI
(pipeline `3258875360` / job `19378803758`, commit `0bb2f2b`) and
hardware-tested on normal recovery (live logs under
`/opt/rmx3834/rmx3834-artifacts/run-12/live/`): VINTF processing,
`keystore2`/KeyMint 2.0 init/startup and the OrangeFox UI were verified, but
`/data` decryption failed with KeyMint `ErrorCode(-33)` `INVALID_KEY_BLOB`
because the generated recovery `prop.default` carried stale/empty
`ro.build.version.security_patch`/`ro.vendor.build.security_patch` values
(`2022-04-05`/empty) versus stock `2026-05-01`. Run-13 (`123b7b2`, pipeline
`3260181594` / job `19387572599`) was built and hardware-tested on normal
recovery (device `YOUR_DEVICE_SERIAL`, active slot `_b`): OrangeFox UI reached,
the patchlevel-format warning disappeared and KeyMint started (`KmVersion
200`), but `/data` metadata decrypt still failed with KeyMint
`ErrorCode(-33)` `INVALID_KEY_BLOB`. Run-14 overrides
`ro.build.version.security_patch=2026-11-01` and
`ro.vendor.build.security_patch=2026-07-01` via
`KEYMINT_PATCHLEVEL_OVERRIDES` and was built and hardware-tested: the KeyMint
keyblob upgrade succeeded with zero `-33` errors, but `/data` mount then
waited in `cp_needsCheckpoint()` on HIDL `IBootControl` while `boot-hal-1-2`
crash-looped on `__libcpp_verbose_abort`, stalling the UI at the splash.
Run-15 added a per-service prepared stock boot-compat directory and the
`boot-hal-1-2` rc; hardware testing confirmed the compat libs load, but the
AOSP wrapper rejected the stock SPRD implementation descriptor and the live
`vendor_hwservice_contexts` was 0 B, so `boot-hal-1-2` exited with status 1
and `/data` stayed unmounted. Run-16 overlaid the stock SPRD HIDL wrapper,
added `/system/lib64/hw` to the service `LD_LIBRARY_PATH` and the one-line
hwservice label; it was built and hardware-tested: both `IBootControl`
interfaces register, `/metadata` and metadata-encrypted `/data`
(`/dev/block/dm-14`) mount, the patchlevel props `2026-11-01`/`2026-07-01`
remain active and the full OrangeFox UI loads, while FBE user storage,
fastbootd detection and minor 720x1600 UI layouts remained. Run-17 adds
`install_keyring`, the fastboot-only bounded UDC retry helper and the 720x1600
theme patch and awaits build/hardware testing. Trusty log
`/tmp/rmx3834/trusty_log_run13.txt` lines 711-714 show TA OS patchlevel
`202605`/vendor `20260501`; the installed Android 17 keyblob
`/metadata/vold/metadata_encryption/key/keymaster_key_blob` (218 bytes, mtime
2026-12-24, OS version `170000`) carries tags OS `202611`, vendor `20260701`
and boot `20260701`, and live active-slot `vbmeta_b`
(`/tmp/rmx3834/live_vbmeta_b.img`) has
`com.android.build.boot.security_patch=2026-07-01`. Gatekeeper Trusty `err=110`
remains unresolved and separate: `/odm` mounts at 19.032 (dm-4, before the
first TA request at 23.740), and the missing userspace TAM loader (stock
`vendor.tsupplicant`/`com.android.trusty.tamanager`) that uploads dynamic TA
`com.android.trusty.gatekeeper` from `/odm/firmware/gatekeeper.elf` causes it;
the HAL ignores the failed Trusty session constructor and still registers
`IGatekeeper/default`. Gatekeeper did not block run-14 metadata key
retrieval/keyblob upgrade/call to mount metadata-encrypted `/data`; run-17
leaves gatekeeper/TAM unchanged (adding `tsupplicant` plus possible storage
proxy checks is a separate future hardware-tested change, to revisit only if
CE/credential unlock still fails after the DE keyring fix). Run-11 and
run-11/run-12/run-13/run-14/run-15/run-16/run-17 fastboot-path
blank-state-guard and
DRM/touch/torch/vibrator retests remain deferred (the existing fastboot log
built Mon Dec 28 10:09:15 2026 is from the run-10 build).

### Run-7 hardware findings

- **Userspace is alive** on the OrangeFox-built run-7 image; it progresses
  into recovery userspace rather than freezing before init.
- **DRM fails with `-22` (`-EINVAL`).** `sprd-drm` has no `mode_properties`
  connector property, so upstream `graphics_drm.cpp` keeps the multi-LM
  default instead of a single LM, and its immutable `zpos` plane property
  rejects the unconditional zpos write with `-EINVAL`.
- **`adbd` keeps restarting while configfs gadget `g1` is bound to
  `musb-hdrc.1.auto`.** This corrects the earlier `musb-hdrc.0.auto`
  assumption taken from the stock `sys.usb.controller` property: the actual
  RMX3834 UDC seen on run-7 hardware is `musb-hdrc.1.auto`, matching
  gopartner's controller. Do not blindly copy the rest of gopartner's board
  rc.
- **`pstore` is empty** (no persistent last-kmsg/ramoops log after the run);
  run-8 adds independent `misc` klog/adbd slots to capture early state without
  pstore.

- **Run 6** succeeded and built the configfs/USB-fixed image; it was not
  separately hardware-tested and is superseded by the run-7 hardware test:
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
- Proven vs hypothesis: framing is ruled out as a blocker. Run-7 hardware
  with the configfs fix reached userspace, so the run-5 static-logo freeze is
  not reproduced; the run-7 failures are display DRM `-EINVAL` (`-22`) and
  restarting `adbd` (see [Run-7 hardware findings](#run-7-hardware-findings)).
  The exact run-5 freeze cause remains unproven; do not overclaim unlogged
  payload/runtime causes.
- Decision unchanged: reject config route A (`INCLUDE=false`) and post-build
  repack routes B/C; keep all locked `BoardConfig.mk` flags. Whole-image tests
  remain diagnostic only; intended deployment is OrangeFox v4 ZIP ramdisk-only
  install or `FOX_REFERENCE_VENDOR_BOOT_IMAGE` with stock `vendor_boot`. Do not
  revisit repack unless new evidence proves a blocker.

### USB configfs overlay fix (committed, built, run-7 hardware-observed)

Run-5 overlay defect: it removed the stock configfs USB gadget setup from
`init.recovery.common.rc` and left upstream OrangeFox
`init.recovery.usb.rc` writing the legacy
`/sys/class/android_usb/android0` interface.

The configfs/USB overlay fix, `OVERLAY_AUDIT.md`, and `AGENTS.md` are
committed in `2b660a3` and built in CI run 6; run-7 hardware showed the
gadget is present and bound, while `adbd` restarts:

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

Run-7 hardware showed configfs gadget `g1` bound to `musb-hdrc.1.auto`, so
the configfs setup is active; however `adbd` restarts repeatedly and USB
ADB/sideload/fastboot stability and enumeration are still unverified. Run-8
adds adbd/klog diagnostic slots to capture why; do not claim USB fixed on
hardware.

- OrangeFox `init.rc` early-init sets `sys.usb.configfs 0`, while its configfs
  triggers require `sys.usb.configfs=1` plus `sys.usb.ffs.ready=1`.
- The stock/most-modern kernel requires the configfs gadget at
  `/config/usb_gadget/g1` with `ffs.adb`/`ffs.fastboot` and functionfs mounts;
  setting `sys.usb.configfs 1` on boot/init is needed.
- Working gopartner RMX3760 TWRP evidence uses configfs + ADB with controller
  `musb-hdrc.1.auto`. Run-7 hardware showed RMX3834's actual UDC is also
  `musb-hdrc.1.auto`, matching gopartner and correcting the earlier
  `musb-hdrc.0.auto` assumption from stock
  `prop.default`/`system.prop` `sys.usb.controller`. Do not blindly copy the
  rest of gopartner's board rc. OrangeFox USB IDs: `18D1:D001` ADB,
  `18D1:4EE0` fastboot. Stock configfs block in `init.recovery.common.rc`
  uses `idVendor 0x1782`, `idProduct 0x4d00`.
- Run-7 hardware logs justified the targeted DRM fix while userspace is alive:
  display fails with `-22` because `sprd-drm` has no `mode_properties` and
  rejects immutable `zpos`; run-8 patches upstream `graphics_drm.cpp` via
  `tools/patch_graphics_drm.py`.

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
- Gopartner board rc starts extra HAL services but has caveats: missing root
  fstab, no `load_modules` service definition, and unresolved
  `issue_atomic/graphics_drm.cpp` conflict. Its `musb-hdrc.1.auto` controller
  matches the run-7 RMX3834 UDC fact, but do not copy the rc blindly.
- `issue_atomic/` is intentionally empty. Upstream OrangeFox
  `minuitwrp/graphics_drm.cpp` is patched in CI by `tools/patch_graphics_drm.py`
  with the audited run-8 fix (`plane_prop_takes` using
  `DRM_MODE_PROP_IMMUTABLE`/range, `has_mode_properties` with
  `number_of_lms = 1` when absent, immutable `zpos` skip, moved plane-count
  check and first `plane_id` logging). The GitLab CI build
  (`ci/build_orangefox.sh`) rejects the old unconditional zpos-add pattern and
  warns if legacy `issue_atomic/graphics_drm.cpp` exists without copying it.
  The RMX3760
  legacy file has audited error-path defects and no RMX3834 validation;
  static validator warns only because optional
  `issue_atomic/graphics_drm.cpp` is absent.
- Overlay provenance: `recovery/root/` has 49 files, 2,623,248 bytes (26
  curated config/rc/VINTF/SELinux/ueventd/fstab/flags/diagnostic text files
  and run-17 helpers, 75,688 bytes, including the run-15/run-16 boot HAL rc,
  the one-line run-16 `vendor_hwservice_contexts` and the run-17 fastboot UDC
  retry shell helper, plus 23 stock binaries, 2,547,560 bytes: 22 closure
  binaries/libraries and the run-16 stock SPRD HIDL boot wrapper); per-file
  hashes, sizes, modes and rationale are in `recovery/OVERLAY_AUDIT.md`
  (run-11 changes in section 14, run-12 changes in section 15, run-13 KeyMint
  patchlevel override and evidence in section 16, run-14 alignment/evidence
  in section 17, run-15 boot HAL compatibility libraries in section 18,
  run-16 stock SPRD wrapper/rc/hwservice label in section 19, and run-17
  FBE keyring/fastboot helper/theme patch in section 20). The stock merge
  tooling is
  `tools/prepare_recovery.py` with `extract_ramdisk.py` and `lz4_legacy.py`.
  Run-14 changed no `recovery/root` files: `tools/prepare_recovery.py`
  defines `KEYMINT_PATCHLEVEL_OVERRIDES` (`ro.build.version.security_patch` ->
  `2026-11-01`, `ro.vendor.build.security_patch` -> `2026-07-01`) and always
  forces those two keys over generated and stock values. Run-15 added
  `BOOT_COMPAT_REL`/`BOOT_COMPAT_LIBS`/`_prepare_boot_compat()` copying
  byte-exact stock `libc++.so` (1,083,168 B, SHA-256
  `794eb8fafd7be35da3725e9ec0b15189c6f4f2544f5b78afd8a647dde5b69195`) and
  `libbase.so` (235,304 B, SHA-256
  `404b929eb577c19d8b072be4fa1073ad99d7fd2fbf43ea6ef977e694b8c0c584`) into
  protected prepared `system/lib64/boot-compat/` after `_merge_overlay` and
  before deferred directory metadata, failing closed with `PrepareError`
  before creating the directory on invalid stock libs. Run-16 added the stock
  SPRD wrapper binary `system/bin/vendor.sprd.hardware.boot@1.2-service`
  (byte-exact, 0755, 26,080 B), updated the rc to launch it with
  `/system/lib64/hw` in `LD_LIBRARY_PATH`, and added the one-line
  `vendor/etc/selinux/vendor_hwservice_contexts` label. The compat libraries
  themselves are not committed under `recovery/root`; no global libc++
  replacement or sepolicy is added. Run-17 adds the one-line `install_keyring`
  in `init.recovery.common.rc`, the new `init.recovery.usb.rc` service and
  `system/bin/rmx3834-usb-fastboot-bind.sh` helper, and applies the 720x1600
  theme patch and `gui/pages.cpp` guard in CI via `tools/patch_fox_theme.py`.
  Run-13's stock-value
  `STOCK_AUTHORITATIVE_PROPS` allowlist is superseded history.
- Build-config audit found no makefile defect.

## Run-7 diagnostic build

Run-7 added the first diagnostic payload to the recovery ramdisk for hardware
bring-up; build `52072117086` (commit `4afbb04`) completed
`2026-12-27T07:58:10Z`, was locally verified, and was later tested on RMX3834
hardware. See [Run-7 build result](#run-7-build-result-52072117086),
[Run-7 hardware findings](#run-7-hardware-findings) and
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
- `ci/build_orangefox.sh` (GitLab CI) runs `tools/verify_diag_image.py`
  against the built `vendor_boot.img` and writes `DIAG_PAYLOAD_VERIFIED.txt`
  (the historical run-7 build used the former GitHub Actions step; its
  verifier path bug and local fix are recorded below).

### Run-7 build result (52072117086)

- Historical GitHub Actions build `52072117086` (commit `4afbb04`) completed
  `2026-12-27T07:58:10Z`.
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
- Former GitHub Actions CI job step `Verify run-7 diagnostic payload in
  vendor_boot.img` failed only
  because `tools/verify_diag_image.py` wrongly expected `sbin/recovery` instead
  of `system/bin/recovery` (verifier path bug, not a build/payload failure).
  Fixed in `tools/verify_diag_image.py` and
  `tests/test_verify_diag_image.py`; the local fixed verifier passes 9/9 with
  summary at
  `/opt/rmx3834/rmx3834-artifacts/run-7/extracted/DIAG_PAYLOAD_VERIFIED.txt`.
- Run-7 hardware findings (details above): userspace alive; DRM fails with
  `-22` (`-EINVAL`) because `sprd-drm` lacks `mode_properties` and rejects
  immutable `zpos`; `adbd` keeps restarting while configfs gadget `g1` is
  bound to `musb-hdrc.1.auto`; `pstore` is empty.

Whole built `vendor_boot` images remain **diagnostic-only**; do not flash them
whole and do not issue flashing commands.

## Run-8 graphics DRM patch and diagnostics

Run-8 responds to the run-7 hardware findings. Run-10 hardware testing
confirmed the run-8 DRM startup fixes (single-LM fallback and immutable
`zpos` skip), but exposed the blanked-fastboot `-22` failure and
normal-recovery VINTF/SELinux/init/ueventd failures addressed by run-11.

- `tools/patch_graphics_drm.py` patches upstream
  `bootable/recovery/minuitwrp/graphics_drm.cpp` in place in CI (not a
  device-tree override; `issue_atomic/` stays empty and legacy
  `issue_atomic/graphics_drm.cpp` is never copied/applied). It adds
  `plane_prop_takes()` using `DRM_MODE_PROP_IMMUTABLE`/range flags, skips
  immutable `zpos` writes, tracks `has_mode_properties` and sets
  `number_of_lms = 1` when `sprd-drm` exposes no `mode_properties`, moves the
  plane-count check after connector discovery, and logs the selected LM count
  and first plane id.
- GitLab CI build step `Apply audited RMX3834 run-8 graphics_drm.cpp patch`
  (in `ci/build_orangefox.sh`) resolves the tool from the repository root
  (`tools/patch_graphics_drm.py`) or the copied device tree, requires upstream
  existence, logs SHA-256 before/after, runs
  `python3 "$patch_tool" "$upstream"`, requires markers `plane_prop_takes`,
  `DRM_MODE_PROP_IMMUTABLE`, `has_mode_properties`, `number_of_lms = 1`,
  rejects the old unconditional zpos-add pattern, writes
  `artifacts/GRAPHICS_DRM_PATCHED.txt`, and warns if legacy
  `issue_atomic/graphics_drm.cpp` exists without copying it.
- `recovery/root/system/bin/rmx3834-diag.sh` keeps `0x20000` (boot) and
  `0x40000`/`0x60000` (heartbeat ring), and adds `0x80000` (`kind=klog` early
  full dmesg), `0xA0000` (`kind=adbd` early snapshot), `0xC0000`
  (`kind=adbd-late seq=0`, ~20 s) and `0xE0000` (`kind=adbd-late seq=1`,
  ~90 s). Each slot is bounded to 131072 bytes, block-aligned, and never
  touches stock `misc` at `0x800`/`0x8000`.
- Diagnostics capture full `getprop` plus targeted getprop without the stale
  `^[^=]*$` regex, adbd process state, `logcat -d`, targeted dmesg, and
  `/sys/class/udc` state without nonexistent
  `/config/usb_gadget/g1/state`.
- GitLab CI build step `Verify run-8 diagnostic payload in vendor_boot.img`
  (in `ci/build_orangefox.sh`) runs `tools/verify_diag_image.py` and writes
  `DIAG_PAYLOAD_VERIFIED.txt`. The payload is diagnostic-only; do not claim
  run-8 tested on hardware until actual logs/display/USB are observed.

## Run-11 VINTF, SELinux/init, ueventd and DRM guard

Run-11 responds to the run-10 normal-recovery failures in
`recovery/OVERLAY_AUDIT.md` section 14 and the fastboot blanked DRM failure in
`recovery/DRM_UI_AUDIT.md`. Run-11 was built on GitLab CI and tested on
RMX3834 normal-recovery hardware; run-12 builds on these overlay checks and
fixes the failures observed in that run-11 test.

- **Build/hardware results:** commits `bd4dbce`, `7ea9263`, `34c65fd` were
  pushed to GitLab `origin/orangefox`; pipeline `3258401560` / build job
  `19376042905` succeeded on `saas-linux-xlarge-amd64` at commit `34c65fd`,
  and artifact `OrangeFox-RMX3834-fox_12.1-run-11-1-artifacts.zip` was
  downloaded/verified under `/opt/rmx3834/rmx3834-artifacts/run-11/`
  (build summary: commit `34c65fd`, `run_number: 11`, job `19376042905`,
  pipeline `3258401560`). Normal-recovery hardware test live logs are under
  `/opt/rmx3834/rmx3834-artifacts/run-11/live/`; `recovery.log` header says
  built Tue Dec 29 04:51:35 2026, pid 290. Run-11 reached the OrangeFox
  splash/UI with DRM rendering, then stalled at decryption with `Using
  additional fstab for decryption /etc/additional.fstab`; logcat shows the
  keymint loader failure (`__buffer_bound_check` + rootfs
  `/system/etc/ld.config.txt` `getattr` denial), gatekeeper Trusty `err=110`
  and boot AIDL `__libcpp_verbose_abort` crash-loop. Run-12 addressed these
  startup failures and was then hardware-tested (see
  [Run-12](#run-12-linker-config-service-environmentselinux-and-boot-aidl-repair)).
  Run-11's fastboot blank-state-guard path has no hardware confirmation: the
  existing fastboot-path log (built Mon Dec 28 10:09:15 2026, with
  `update_plane_fb -22` and janky touch/theme/vibrator) is from the run-10
  build, which tested the run-8 DRM startup fixes; fastboot-path
  DRM/touch/torch/vibrator retests remain deferred.
- **VINTF:** `vendor/etc/vintf/manifest.xml` (`version="1.0"`,
  `type="device"`) declares AIDL `android.hardware.boot.IBootControl/default`
  and `vendor.sprd.hardware.boot.IUniBootControl/default`; legacy
  `system/manifest.xml` (`version="1.0"`, `type="framework"`) declares
  `android.system.keystore2.IKeystoreService/default` via `<interface>` tags;
  empty `android.hardware.boot@1.1.xml` overrides the built fragment. All
  overlay manifests stay within built libvintf meta-version <= 4.0; no
  duplicate/conflicting boot fragments are introduced.
- **SELinux/init:** `vendor_file_contexts` has the four exact run-11 labels
  (`tee_rpc` -> `tee_exec`; `.trusty` Gatekeeper/KeyMint ->
  `hal_*_default_exec`; `/dev/trusty-ipc-dev0` -> `tee_device`);
  `vendor_service_contexts` maps the Trusty AIDL provider and both boot AIDL
  services to `recovery_service`; `init.recovery.common.rc` uses
  `seclabel u:r:recovery:s0` on `create_splloader_dual_slot_byname_path` and
  `rmx3834-diag` and runs the targeted restorecon block in `on post-fs-data`
  (no `restorecon_recursive` over `/system/bin`, `/system/bin/hw` or
  `/vendor/bin/hw`). The Trusty rc and two boot AIDL rc overrides under
  `system/etc/init/` use `seclabel u:r:recovery:s0` and the expected
  `interface aidl` lines; no stock sepolicy replacement/merge is overlaid.
- **ueventd:** `vendor/etc/ueventd.rc` comments out both `Operator_Bin` lines
  and rewrites the five `/sys/class/modem/*` entries into valid 5-token form.
- **DRM:** `tools/patch_graphics_drm.py` keeps run-8 markers and adds
  `if (current_blank_state) return;` at the top of `update_plane_fb()`;
  `tests/test_patch_graphics_drm.py` covers the guard and drift/refusal;
  `recovery/DRM_UI_AUDIT.md` records rationale and limits.
- **Validator/CI:** `ci/validate_static.py` enforces the run-11 checks
  fail-closed; `ci/build_orangefox.sh` also requires `if (current_blank_state)`
  in patched `graphics_drm.cpp` and records `drm_blank_state_guard` and
  `run11_vintf_selinux_ueventd_overlay` in build summary/artifact markers.

Hardware validation status:

- Normal recovery (`adb reboot recovery`): run-11 reached the OrangeFox UI
  with DRM rendering, then stalled at decryption (`Using additional fstab for
  decryption /etc/additional.fstab`); keymint loader failure (`__buffer_bound_check`
  + rootfs `/system/etc/ld.config.txt` `getattr` denial), gatekeeper Trusty
  `err=110` and boot AIDL `__libcpp_verbose_abort` crash-loop were observed.
  `/data` decryption and a working `keystore2`/KeyMint 2.0/Gatekeeper/Trusty
  stack were not achieved in run-11; run-12 then started VINTF/`keystore2`/
  KeyMint 2.0 and reached the UI, but `/data` decryption failed with KeyMint
  `ErrorCode(-33)` `INVALID_KEY_BLOB` (stale/empty recovery patchlevels vs
  stock `2026-05-01`), and gatekeeper Trusty `err=110` remains unresolved.
  Run-13 was built and hardware-tested: UI reached, patchlevel-format warning
  gone and KeyMint started (`KmVersion 200`), but `/data` metadata decrypt
  still failed `-33` because the installed Android 17 keyblob requires OS
  `202611`/vendor `20260701`; run-14 applied those exact properties and was
  built and hardware-tested: KeyMint keyblob upgrade succeeded with zero `-33`
  errors, but `/data` mount waited in `cp_needsCheckpoint()` on `IBootControl`
  while `boot-hal-1-2` crash-looped on `__libcpp_verbose_abort`; run-15 was
  built and hardware-tested (boot-compat libs loaded, but the AOSP wrapper
  rejected the stock SPRD descriptor and the live hwservice label was empty,
  so `/data` stayed unmounted); run-16 was built and hardware-tested (the
  stock SPRD wrapper registers both `IBootControl` interfaces,
  `/metadata`/`/odm` and metadata-encrypted `/data` mount as
  `/dev/block/dm-14`, the patchlevel props are active and the full OrangeFox
  UI loads, while FBE user storage is not decrypted, fastbootd is not detected
  on the PC and minor 720x1600 UI layouts clip), and run-17 targets those
  three remaining issues; run-17 is built (commit `d8a6ae6`, GitHub Actions
  run `52727507808`) with artifact/inner ZIP payload verified, pending
  hardware testing.
- Fastboot path: still needs hardware confirmation on a run-11 through run-17
  build; fastboot-path DRM/touch/torch/vibrator retests remain
  deferred. The existing fastboot-path log built Mon Dec 28 10:09:15 2026 with
  `update_plane_fb -22` and janky touch/theme/vibrator is from the run-10
  build (run-10 tested the run-8 DRM startup fixes). UI must render without
  repeated `update_plane_fb` / `Atomic commit failed ret=-22` during blanked
  redraws.
- ueventd: no `Operator_Bin` or `/sys/class/modem/*` parse errors still need
  confirmation.

Known limits:

- `indeterminate033` load error is benign (sequential OrangeFox animation
  probe; theme supplies 001-032).
- Vibrator requires an OrangeFox `events.cpp`/FF-input fix (no timed_output
  sysfs node).
- Torch path is unproven (OCP8137 exposes no LED-class sysfs); do not guess.
- Touch jank: the run-10 fastboot-path log (built Mon Dec 28 10:09:15 2026)
  showed janky touch/theme/vibrator; the touch driver initializes cleanly and
  the cause is unproven; reassess after a hardware test of the run-11
  blank-state guard's fastboot path.
- Run-11 normal-recovery hardware evidence showed UI/DRM rendering worked but
  decryption was blocked by the keymint loader/ld.config failure, gatekeeper
  Trusty `err=110` and boot AIDL crash-loop; run-12 then reached the UI and
  started VINTF/`keystore2`/KeyMint 2.0, but `/data` decryption failed with
  KeyMint `ErrorCode(-33)` `INVALID_KEY_BLOB` (patchlevels targeted by run-13;
  run-13 hardware still failed `-33` against the newer installed Android 17
  keyblob; run-14 hardware confirmed KeyMint keyblob upgrade succeeded with
  zero `-33` errors and exposed the `boot-hal-1-2`/`IBootControl` pre-UI
  blocker; run-15 hardware then showed the compat libs load, but the AOSP
  wrapper rejected the stock SPRD descriptor and `/data` stayed unmounted;
  run-16 hardware then confirmed the stock SPRD wrapper registers both
  `IBootControl` interfaces, `/metadata`/`/odm` and metadata-encrypted
  `/data` mount as `/dev/block/dm-14`, and the full OrangeFox UI loads, while
  FBE user storage, fastbootd detection and minor 720x1600 UI layouts
  remained for run-17)
  and gatekeeper `err=110` remains unresolved
  (separate missing userspace TAM loader: `/odm` mounts at 19.032 and
  `gatekeeper.elf` is present, but `vendor.tsupplicant`/
  `com.android.trusty.tamanager` is absent; the HAL still registers
  `IGatekeeper/default`, and gatekeeper did not block run-14 metadata key
  retrieval/keyblob upgrade/call to mount metadata-encrypted `/data`; run-17
  leaves gatekeeper/TAM unchanged, to revisit only if CE/credential unlock
  still fails after the DE keyring fix). Do not claim FBE user-storage
  decryption, gatekeeper or
  the fastboot blank-state guard fixed; AIDL
  boot services remain disabled while the HIDL `boot-hal-1-2` service uses
  the stock SPRD wrapper, per-service stock boot-compat libraries and the
  minimal hwservice label.

GitLab CI usage/capacity: the automatic `validate` job is untagged (small free
GitLab.com hosted runner) and runs unit tests, `py_compile`, `bash -n` and the
135-check validator; `build-orangefox` is manual-only (`RUN_NUMBER=17`,
`RUN_ATTEMPT=1`, artifacts 14 days) and tagged `saas-linux-xlarge-amd64`
(GitLab.com hosted xlarge: 16 vCPU, 64 GB RAM, 200 GB storage). That tag
requires GitLab Premium/Ultimate or a trial; on the free plan the build job
stays pending. It clears the fail-closed 45 GiB free-disk floor (which remains
enforced before sync) but is below the 300 GB recommended full build
environment; RAM is above 32 GB. For a self-managed runner, adjust `tags:` and
provide ~300 GB disk, sufficient RAM, 6h timeout and one build at a time.

## Run-12 linker config, service environment/SELinux and boot AIDL repair

Run-12 responds to the run-11 normal-recovery failures in
`recovery/OVERLAY_AUDIT.md` section 15. Run-11 was built (GitLab pipeline
`3258401560` / job `19376042905`, commit `34c65fd`) and hardware-tested on
normal recovery: it reached the OrangeFox splash/UI with DRM rendering, then
stalled at decryption with the keymint loader failure
(`__buffer_bound_check` plus rootfs `/system/etc/ld.config.txt` `getattr`
denial), gatekeeper Trusty `err=110`, and boot AIDL `__libcpp_verbose_abort`
crash-loop. Run-12 was **built on GitLab CI and hardware-tested on RMX3834
normal recovery**; startup fixes were confirmed, while `/data` decryption
failed with KeyMint `ErrorCode(-33)` `INVALID_KEY_BLOB` (addressed by
run-13 and aligned for the installed Android 17 keyblob in run-14) and
gatekeeper Trusty `err=110` remains unresolved (missing userspace TAM loader
`vendor.tsupplicant`/`com.android.trusty.tamanager`; `/odm` mounts at 19.032
before the first TA request at 23.740, and the HAL still registers
`IGatekeeper/default`; gatekeeper did not block run-14 metadata key
retrieval/keyblob upgrade/call to mount metadata-encrypted `/data`).

- **Build/hardware results:** commit `0bb2f2b` ("Run #12: linker config,
  keymint/gatekeeper env and boot AIDL fixes") built in GitLab pipeline
  `3258875360` / job `19378803758` on `saas-linux-xlarge-amd64`; artifact
  `OrangeFox-RMX3834-fox_12.1-run-12-1` was verified under
  `/opt/rmx3834/rmx3834-artifacts/run-12/` (build summary: commit
  `0bb2f2b`, `run_number: 12`, job `19378803758`, pipeline `3258875360`).
  Normal-recovery hardware testing (live logs under `.../run-12/live/`)
  verified VINTF processing, `keystore2`/KeyMint 2.0 init/startup and the
  OrangeFox UI, but `/data` decryption failed with KeyMint `ErrorCode(-33)`
  `INVALID_KEY_BLOB` because the generated recovery `prop.default` carried
  stale/empty `ro.build.version.security_patch` (`2022-04-05`) and
  `ro.vendor.build.security_patch` (empty) while the stock vendor ramdisk has
  `2026-05-01` for both. Run-13 targeted that mismatch and was hardware-tested:
  its stock `2026-05-01` override removed the patchlevel-format warning and
  started KeyMint (`KmVersion 200`), but `/data` metadata decrypt still failed
  `-33` because the installed Android 17 keyblob tags OS `202611`/vendor
  `20260701`; run-14 applied those exact values and hardware testing
  confirmed the KeyMint keyblob upgrade succeeds with zero `-33` errors,
  then exposed the `boot-hal-1-2`/`IBootControl` pre-UI blocker; run-15
  hardware showed the compat libs load, but the AOSP wrapper rejected the
  stock SPRD implementation descriptor and the live hwservice label was
  empty, leaving `/data` unmounted; run-16 used the stock SPRD wrapper and
  one-line hwservice label and was built and hardware-tested (boot HAL
  registered, metadata-encrypted `/data` mounted, full UI loaded), while
  FBE user storage, fastbootd detection and minor 720x1600 UI layouts
  remained for run-17. Gatekeeper Trusty TA
  `err=110` remains unresolved and separate (missing userspace TAM loader
  `vendor.tsupplicant`/`com.android.trusty.tamanager`; `/odm` mounts at 19.032
  before the first TA request at 23.740, and the HAL still registers
  `IGatekeeper/default`; gatekeeper did not block run-14 metadata key
  retrieval/keyblob upgrade/call to mount metadata-encrypted `/data`);
  fastboot-path DRM/touch/torch/vibrator retests remain deferred.

- **Linker config:** `recovery/root/init.recovery.ldconfig.rc` exports
  `LD_CONFIG_FILE /linkerconfig/ld.config.txt` in `on fs` (run-11 logcat
  observed the `hal_keymint_default` `avc: denied { getattr }` on rootfs
  `/system/etc/ld.config.txt`; `/linkerconfig/ld.config.txt` is
  `linkerconfig_file`). The `/system/etc/ld.config.txt` content/hash is
  unchanged; `[recovery]` stays system-only and `[vendor]` stays vendor-first.
- **Keymint/gatekeeper environment and SELinux:** both rc files set
  `seclabel u:r:recovery:s0` and
  `setenv LD_LIBRARY_PATH /vendor/lib64:/vendor/lib64/hw:/system/lib64`.
  `tee_rpc.rc` (`u:r:tee:s0`) and `trusty-default.rc` were audited and left
  unchanged.
- **Boot AIDL services disabled:** both boot AIDL rc overrides add `disabled`
  (keeping service/class/user/group/seclabel/interface lines) to stop the
  ~5 s crash-loop from missing `__libcpp_verbose_abort` in the built
  `/system/lib64/libc++.so`; boot control is not required by
  recovery/decryption.
- **No sepolicy/libc++ replacement:** no policy or `/system/lib64/libc++.so`
  replacement is made; the validator rejects new sepolicy/CIL/libc++
  artifacts in the overlay or build script.
- **Validator/CI/tests:** `ci/validate_static.py` requires the linker export,
  keymint/gatekeeper seclabel plus vendor-first setenv, both boot AIDL
  services disabled, audit section 15, and no sepolicy/libc++ replacement
  (now 135 checks total including run-14, run-15, run-16 and run-17);
  `tests/test_validate_static.py` adds run-12, run-14, run-15, run-16 and
  run-17 mutation fixtures; `ci/build_orangefox.sh` requires the run-12 overlay
  files/contract and records `run12_linkerconfig_env_selinux_boot_overlay` in
  `BUILD_SUMMARY.txt`; `.gitlab-ci.yml` now defaults `RUN_NUMBER` to `"17"`.
  Run-14 validator checks cover the exact `KEYMINT_PATCHLEVEL_OVERRIDES`
  mapping/values and its use by merge logic, `_merge_prop_data` signature,
  test coverage, audit section 17 terms, summary field names and build-script
  `verify_run14_stage` verification. Run-15 validator checks cover the
  prepare boot-compat contract/order/fail-closed/protection/report fields,
  test coverage, boot rc service/interfaces/seclabel/single service-block
  setenv ordering, AIDL services still disabled, audit section 18 terms and
  build-script `verify_run15_stage`/default-15 verification. Run-16 validator
  checks cover the stock SPRD wrapper mode/size/SHA-256/ELF, exact rc and
  `/system/lib64/hw` LD path, one-line hwservice label, audit section 19,
  build-script `verify_run16_stage`/default-16 and GitHub workflow payload
  checks. Run-17 validator checks cover the FBE `install_keyring` line,
  fastboot helper/rc/trigger and helper host tests, theme patcher/tests and
  markers, audit section 20, build-script `patch_fox_theme`/
  `verify_run17_stage`/default-17 and GitHub workflow payload checks.

Manual candidate keymint diagnostics with the new environment logged the four
service instances; run-12 normal-recovery hardware logs then confirmed
init-managed `keystore2`/KeyMint 2.0 startup, but `/data` decryption failed
with KeyMint `ErrorCode(-33)` `INVALID_KEY_BLOB` (patchlevels targeted by
run-13 and aligned for the installed Android 17 keyblob in run-14). Gatekeeper
Trusty `err=110` remains unresolved and separate: `/odm` mounts at 19.032 (dm-4,
before the first TA request at 23.740), and the missing userspace TAM loader
(`vendor.tsupplicant`/`com.android.trusty.tamanager`) that uploads
`com.android.trusty.gatekeeper` from `/odm/firmware/gatekeeper.elf` causes it;
the HAL still registers `IGatekeeper/default`. Gatekeeper did not block run-14
metadata key retrieval/keyblob upgrade/call to mount metadata-encrypted
`/data`; run-17 leaves gatekeeper/TAM unchanged. Run-12's
fastboot-path DRM/touch/torch/vibrator retests remain deferred.

## Run-13 KeyMint patchlevel property override

Run-13 responded to the run-12 normal-recovery `/data` decryption failure
(KeyMint `ErrorCode(-33)` `INVALID_KEY_BLOB`, evidence in
`recovery/OVERLAY_AUDIT.md` section 16). The generated recovery `prop.default`
had `ro.build.version.security_patch=2022-04-05` and empty
`ro.vendor.build.security_patch`; stock vendor ramdisk has `2026-05-01` for
both, and KeyMint `CheckVersionInfo`/`CheckPatchLevel` rejects a key blob
newer than the configured patchlevel. Run-13 commit `123b7b2` ("Run #13:
override stock KeyMint security patch props") was **built on GitLab CI
(pipeline `3260181594` / build job `19387572599`) and hardware-tested on
RMX3834 normal recovery (device `YOUR_DEVICE_SERIAL`, active slot `_b`)**.

- **Property merge (history):** `tools/prepare_recovery.py` defined the exact
  two-key `STOCK_AUTHORITATIVE_PROPS` allowlist
  (`ro.build.version.security_patch`, `ro.vendor.build.security_patch`). When
  merging stock properties into an existing generated `prop.default`, the
  first non-empty stock value for each allowlisted key overrode existing
  generated values in place (including stale/empty values); all other stock
  keys kept append-only behavior and generated values still won. Line endings
  and a missing final newline were preserved, a second run was
  byte-idempotent, and the report recorded `props_overridden`/
  `overridden=<count>`. Run-14 removes this allowlist and supersedes it with
  `KEYMINT_PATCHLEVEL_OVERRIDES`; no `recovery/root/**`, `system.prop`,
  sepolicy or libc++ file is changed.
- **Hardware result:** the OrangeFox UI was reached, the KeyMint
  patchlevel-format warning disappeared and KeyMint started (`KmVersion 200`),
  but `/data` metadata decrypt still failed with KeyMint `ErrorCode(-33)`
  `INVALID_KEY_BLOB`. Trusty log `/tmp/rmx3834/trusty_log_run13.txt` lines
  711-714 show the TA had OS patchlevel `202605` and vendor `20260501`, while
  the installed Android 17 keyblob
  `/metadata/vold/metadata_encryption/key/keymaster_key_blob` (218 bytes,
  mtime 2026-12-24, OS version `170000`) carries tags OS `202611`, vendor
  `20260701` and boot `20260701`. Active-slot `_b` live `vbmeta_b`
  (`/tmp/rmx3834/live_vbmeta_b.img`) has
  `com.android.build.boot.security_patch=2026-07-01`, so the boot patchlevel
  already matched; only recovery's OS/vendor properties were too low.
- **Tests/validator/build wiring (history):** `tests/test_ramdisk_tools.py`,
  `ci/validate_static.py`, `tests/test_validate_static.py` and
  `ci/build_orangefox.sh` validated the run-13 allowlist and recorded
  `run13_patchlevel_prop_override`/`run13_patchlevel_prop_override_verify`.
  Run-14 replaces these with the exact override mapping, summary fields and
  `verify_run14_stage`.
- **Limits:** gatekeeper Trusty TA `err=110` remained unresolved and separate;
  boot AIDL services remained disabled; fastboot-path DRM/touch/torch/vibrator
  retests remained deferred.

## Run-14 KeyMint patchlevel alignment with installed Android 17 keyblob

Run-14 addresses the remaining KeyMint `-33` failure after run-13. Run-13's
hardware test proved the stock ramdisk values `2026-05-01` remove the
patchlevel-format warning but do not match the installed Android 17 keyblob
that owns `/data`. `recovery/OVERLAY_AUDIT.md` section 17 records the full
evidence and change. Run-14 was **built on GitLab CI (commit `db3f801`,
pipeline `3260481295`, build job `19389705762`) and hardware-tested on RMX3834
normal recovery**. The KeyMint keyblob upgrade succeeded
(`Upgrading key: /metadata/vold/metadata_encryption/key/keymaster_key_blob`)
with zero `ErrorCode(-33)` `INVALID_KEY_BLOB` errors, confirming the
patchlevel fix; `/data` mount then waited in `cp_needsCheckpoint()` on HIDL
`android.hardware.boot@1.0::IBootControl/default` while lazy service
`boot-hal-1-2` crash-looped on `__libcpp_verbose_abort` (UI stalled at the
splash). Run-15 was built and hardware-tested (boot-compat libs loaded, but
the AOSP wrapper rejected the stock SPRD descriptor and the live hwservice
label was empty, so `/data` stayed unmounted); run-16 was built and
hardware-tested (boot HAL registered, metadata-encrypted `/data` mounted as
`/dev/block/dm-14`, full OrangeFox UI loaded and patchlevel props active,
while FBE user storage, fastbootd detection and minor 720x1600 UI layouts
remained), and run-17 targets those three issues; run-17 is built
(commit `d8a6ae6`, GitHub Actions run `52727507808`) with artifact/inner ZIP
payload verified, pending hardware testing. Full `/data/media` decryption has not yet been achieved.

- **Evidence:** Trusty log `/tmp/rmx3834/trusty_log_run13.txt` lines 711-714
  show run-13's TA current OS patchlevel `202605` and vendor `20260501`; the
  live keyblob `/metadata/vold/metadata_encryption/key/keymaster_key_blob`
  (218 bytes, mtime 2026-12-24, Android 17 OS version `170000`) stores tags
  OS `202611`, vendor `20260701` and boot `20260701`. Active slot `_b` live
  `vbmeta_b` (`/tmp/rmx3834/live_vbmeta_b.img`) carries
  `com.android.build.boot.security_patch=2026-07-01`; only recovery's
  OS/vendor props were too low.
- **Property merge:** `tools/prepare_recovery.py` replaces
  `STOCK_AUTHORITATIVE_PROPS` with
  `KEYMINT_PATCHLEVEL_OVERRIDES = {b"ro.build.version.security_patch":
  b"2026-11-01", b"ro.vendor.build.security_patch": b"2026-07-01"}`. Those
  two keys always end up at the exact override values regardless of generated
  or stock values (existing lines replaced in place, missing keys appended),
  while ordinary stock keys remain append-only. `_merge_prop_data(existing,
  stock_data)` keeps its signature and the merge is byte-idempotent. No
  `recovery/root/**`, `system.prop`, sepolicy or libc++ file is changed.
- **Tests/validator/build script:** `tests/test_ramdisk_tools.py` covers the
  target values, stale/empty/older-stock replacement, missing-key append and
  idempotency. `ci/validate_static.py` replaces the run-13 check with
  `check_run14_prop_override`, validating the exact
  `KEYMINT_PATCHLEVEL_OVERRIDES` mapping/values, merge use, `_merge_prop_data`
  signature, test coverage, audit section 17 terms, summary field names and
  build script verification (now 135 checks total with
  run-11/run-12/run-15/run-16/run-17). `tests/test_validate_static.py` has
  run-14 class/contract/mapping/audit/build-wiring mutation fixtures and the
  `RUN_NUMBER=17` check (rejecting 16; run-16 raised the default from 15 to
  16 and run-17 raised it to 17).
  `ci/build_orangefox.sh` added default `RUN_NUMBER` 14 for run-14 (now 17),
  renamed the verification stage to
  `verify_run14_stage` (`RUN14_STATUS`/`RUN14_RESULT`), imports
  `prepare_recovery.KEYMINT_PATCHLEVEL_OVERRIDES`, verifies prepared
  `$OUT_DIR/recovery/root/prop.default` has
  `ro.build.version.security_patch=2026-11-01` and
  `ro.vendor.build.security_patch=2026-07-01` (override check, not a stock
  match), and records `run14_patchlevel_prop_override` and
  `run14_patchlevel_prop_override_verify` in `BUILD_SUMMARY.txt`.
  `.gitlab-ci.yml` set `RUN_NUMBER` to `"14"` with `RUN_ATTEMPT: "1"` for
  run-14 (now `"17"`).
- **Hardware result and limits:** run-14 hardware testing confirmed the
  KeyMint keyblob upgrade succeeds with zero `-33` errors, then exposed the
  `boot-hal-1-2`/`IBootControl` pre-UI blocker; run-15 was built and
  hardware-tested (boot-compat libs loaded, but the AOSP wrapper rejected the
  stock SPRD descriptor and the live hwservice label was empty, so `/data`
  stayed unmounted); run-16 was built and hardware-tested (boot HAL
  registered, metadata-encrypted `/data` mounted, full UI loaded, while FBE
  user storage, fastbootd detection and minor 720x1600 UI layouts remained),
  and run-17 targets those three issues; run-17 is built with artifact/inner
  ZIP payload verified pending hardware testing. Full `/data/media` decryption
  has not been achieved. Gatekeeper remains a separate unresolved
  issue: `/odm` mounts at 19.032 (dm-4, before the first TA request at
  23.740), and the missing userspace TAM loader (stock
  `vendor.tsupplicant`/`com.android.trusty.tamanager`) that uploads dynamic TA
  `com.android.trusty.gatekeeper` from `/odm/firmware/gatekeeper.elf` causes
  `err=110`; the HAL ignores the failed Trusty session constructor and still
  registers `IGatekeeper/default`. Gatekeeper did not block run-14 metadata
  key retrieval/keyblob upgrade/call to mount metadata-encrypted `/data`;
  run-17 leaves gatekeeper/TAM unchanged. `err=110` is not addressed by the
  patchlevel overrides. AIDL boot services remain
  disabled; fastboot-path DRM/touch/torch/vibrator retests remain deferred.
  Do not claim decryption fixed until observed.

## Run-15 boot HAL compatibility libraries

> **Superseded by run 16:** run-15 hardware testing confirmed the per-service
> stock `libc++.so`/`libbase.so` load, but the AOSP 1.2 wrapper rejected the
> stock SPRD implementation descriptor (`LegacySupport: ... actually
> vendor.sprd.hardware.boot@1.2::IBootControl`) and exited with status 1,
> while the live `vendor_hwservice_contexts` was 0 B. See the run-16 section
> below for the stock SPRD wrapper, updated rc and minimal hwservice label.

Run-15 addressed the run-14 normal-recovery pre-UI blocker recorded in
`recovery/OVERLAY_AUDIT.md` section 18: `/data` mount in
`cp_needsCheckpoint()` waited for HIDL `IBootControl`, but lazy service
`boot-hal-1-2` crash-looped with
`dlopen failed: cannot locate symbol "_ZNSt3__122__libcpp_verbose_abortEPKcz"`
because the built AOSP `libc++.so`/`libbase.so` are older than the stock
Android 15 boot HAL impl. Run-15 was built and hardware-tested; the compat
libraries loaded, but `/data` stayed unmounted due to the descriptor mismatch
and empty hwservice label.

- **Evidence:** run-14 logcat showed `cp_needsCheckpoint()` waiting on
  `android.hardware.boot@1.0::IBootControl` and the `boot-hal-1-2` dlopen
  failure. Static ELF audit of the HIDL boot chain with stock `libc++.so` +
  `libbase.so` reports zero strong unresolved symbols. Stock sources are
  `prebuilt/vendor_ramdisk00.lz4` entries: `libc++.so` 1,083,168 B SHA-256
  `794eb8fafd7be35da3725e9ec0b15189c6f4f2544f5b78afd8a647dde5b69195`;
  `libbase.so` 235,304 B SHA-256
  `404b929eb577c19d8b072be4fa1073ad99d7fd2fbf43ea6ef977e694b8c0c584`.
  Global `/system/lib64` replacement was rejected because stock global
  `libbase.so` breaks built `init`/`ueventd`.
- **Prepare contract:** `tools/prepare_recovery.py` adds
  `BOOT_COMPAT_REL = "system/lib64/boot-compat"`,
  `BOOT_COMPAT_LIBS = ("libc++.so", "libbase.so")`, `_is_boot_compat_path`
  protection in `stock_is_protected`/`overlay_is_protected`, and
  `_prepare_boot_compat(root_fd, stock_dir, report)` called from `prepare()`
  after `_merge_overlay` and before `_apply_deferred_dirs`. It validates both
  stock sources first and raises `PrepareError` before creating the compat
  directory if missing/non-regular/unreadable/empty; copies byte-exact with
  mode `0644`/stock mtime, atomic replace, `O_NOFOLLOW`, and skip-unchanged
  idempotency; reports `boot_compat_files_written`/
  `boot_compat_files_unchanged` and prints
  `boot-compat (system/lib64/boot-compat): written=N unchanged=M`. No binary
  libs are committed under `recovery/root`.
- **Overlay rc (run-15, superseded by run-16):** text-only
  `recovery/root/system/etc/init/android.hardware.boot@1.2-service.rc` defined
  service `boot-hal-1-2 /system/bin/android.hardware.boot@1.2-service` with
  the three `IBootControl` interfaces, `user root`, `group root`, `disabled`,
  `seclabel u:r:recovery:s0`, and the run-15 boot-compat-first
  `LD_LIBRARY_PATH`. Run-16 updates the binary and adds
  `/system/lib64/hw` (current rc hash and details in the run-16 section).
  Both AIDL boot rc services remain `disabled`; no sepolicy/global libc++
  replacement is made.
- **Tests/validator/build wiring:** `tests/test_ramdisk_tools.py` covers exact
  copies/modes, fail-closed `PrepareError`, overlay/stock protection, report
  fields/print line and idempotency. `ci/validate_static.py` adds
  `check_run15_boot_hal` for the prepare contract/order/protection/fail-closed
  messages, tests, exact boot rc service/interfaces/seclabel/single
  service-block setenv ordering, AIDL disabled, audit section 18 terms/hashes
  and build wiring. `tests/test_validate_static.py` adds
  `ValidateStaticRun15BootHalTests` mutation fixtures and updates RUN_NUMBER
- **Tests/validator/build wiring:** `tests/test_ramdisk_tools.py` covers
  exact copies/modes, fail-closed `PrepareError`, overlay/stock protection,
  report fields/print line and idempotency. `ci/validate_static.py` adds
  `check_run15_boot_hal` for the prepare contract/order/protection/fail-closed
  messages, tests, exact boot rc service/interfaces/seclabel/single
  service-block setenv ordering, AIDL disabled, audit section 18 terms/hashes
  and build wiring. `tests/test_validate_static.py` adds
  `ValidateStaticRun15BootHalTests` mutation fixtures. `ci/build_orangefox.sh`
  adds `verify_run15_stage` (`RUN15_STATUS`/`RUN15_RESULT`) checking the
  prepared compat libs are regular non-empty ELF files matching stock
  SHA-256 and the rc has exact boot-compat-first `LD_LIBRARY_PATH`, and writes
  `run15_boot_hal_overlay`/`run15_boot_hal_compat_verify` in
  `BUILD_SUMMARY.txt`. Run-16 raised `RUN_NUMBER` default to 16; run-17
  raises it to 17.
- **Hardware result and limits:** run-15 was built and hardware-tested; the
  compat libs loaded, but the AOSP wrapper rejected the stock SPRD descriptor
  and the live hwservice label was empty, so `/data` stayed unmounted. Run-16
  was built and hardware-tested: the stock SPRD wrapper registers both
  `IBootControl` interfaces, `/metadata`/`/odm` and metadata-encrypted
  `/data` mount as `/dev/block/dm-14`, the patchlevel props are active and the
  full OrangeFox UI loads, while FBE user storage, fastbootd detection and
  minor 720x1600 UI layouts remained for run-17. Gatekeeper `err=110`
  remains separate and unresolved: `/odm` mounts at 19.032 (dm-4, before the
  first TA request at 23.740), and the missing userspace TAM loader
  (`vendor.tsupplicant`/`com.android.trusty.tamanager`) that uploads
  `com.android.trusty.gatekeeper` from `/odm/firmware/gatekeeper.elf` causes
  it; the HAL still registers `IGatekeeper/default`. Gatekeeper did not block
  run-14 metadata key retrieval/keyblob upgrade/call to mount
  metadata-encrypted `/data`; run-17 leaves gatekeeper/TAM unchanged, to
  revisit only if CE/credential unlock still fails after the DE keyring fix.
  Do not claim FBE user-storage decryption fixed.

## Run-16 stock SPRD HIDL boot wrapper

Run-16 addresses the run-15 normal-recovery failure recorded in
`recovery/OVERLAY_AUDIT.md` section 19: the per-service stock boot-compat
`libc++.so`/`libbase.so` loaded, but the AOSP 1.2 wrapper rejected the stock
SPRD implementation descriptor (`LegacySupport: Implementation of
android.hardware.boot@1.0::IBootControl/default is actually
vendor.sprd.hardware.boot@1.2::IBootControl, not a
android.hardware.boot@1.2::IBootControl!`; `boot-hal-1-2` exited with status
1), and the built/live `/vendor/etc/selinux/vendor_hwservice_contexts` was
0 B so `hwservicemanager` `AccessControl::canAdd`'s `selabel_lookup(fqName)`
returned `No match for interface`. Run-16 was built (commit `daef8ef`, GitHub
Actions run `52696709749`) and hardware-tested on RMX3834 normal recovery:
the stock wrapper registers both
`vendor.sprd.hardware.boot@1.2::IBootControl/default` and
`android.hardware.boot@1.0::IBootControl/default`, `/metadata`, `/odm` and
metadata-encrypted `/data` (`/dev/block/dm-14`) mount, the patchlevel props
`2026-11-01`/`2026-07-01` are active and the full OrangeFox UI loads; FBE
user storage, fastbootd detection and minor 720x1600 UI layouts remained.

- **Stock wrapper:** new
  `recovery/root/system/bin/vendor.sprd.hardware.boot@1.2-service`, a
  byte-exact copy of the stock SPRD HIDL wrapper (26,080 B, mode `0755`, ELF,
  SHA-256
  `691e74eea0e34065e81650b0ca2bf12862a2310b1ba0d0c6daa126b11ec7e368`; binary
  unmodified). It registers with the stock SPRD descriptor under the parent
  1.0/1.1/1.2 `IBootControl` interfaces; closure audit with the stock impl,
  stock boot-compat libs, `/system/lib64/hw` and built system libs reports 24
  libraries, **0 unresolved** strong symbols and 0 symbol version mismatches.
- **Updated rc:** `recovery/root/system/etc/init/android.hardware.boot@1.2-service.rc`
  (16 lines, 952 B, mode `0644`, SHA-256
  `e472826b966c8e8b1dcb1d03ab2d9bb1f9d1423258c87c1f3ba8f0aef9c1716d`) launches
  `/system/bin/vendor.sprd.hardware.boot@1.2-service` with all three
  interfaces, `user root`, `group root`, `disabled`, `seclabel
  u:r:recovery:s0`, and
  `setenv LD_LIBRARY_PATH /system/lib64/boot-compat:/vendor/lib64:/vendor/lib:/system/lib64:/system/lib64/hw:/system/lib:/sbin`.
  Both AIDL boot rc files remain `disabled`.
- **Minimal hwservice label:** new
  `recovery/root/vendor/etc/selinux/vendor_hwservice_contexts` (78 B, mode
  `0644`, one newline-terminated active line, no comments) maps
  `vendor.sprd.hardware.boot::IBootControl` to
  `u:object_r:hal_bootctl_hwservice:s0`. The built `/sepolicy` defines that
  type but not most types in the 26-line stock file, so only this line is
  overlaid; no `restorecon` or sepolicy replacement is added. The prepared
  overlay atomically replaces the stock 0-byte target.
- **Manifest unchanged:** `android.hardware.boot@1.2.xml` (HIDL 1.2) and the
  empty run-11 `android.hardware.boot@1.1.xml` overlay are unchanged; the
  leaf vendor fqName is absent from the manifest, so `hwservicemanager` skips
  the parent-manifest check after the ACL lookup and the client
  (`kEnforceVintfManifest=false`) retries `sm->get`.
- **Tests/validator/build wiring:** `tests/test_ramdisk_tools.py` covers
  overlay replacement of the empty `vendor_hwservice_contexts` target;
  `ci/validate_static.py` adds `check_run16_boot_hal_provider` covering the
  wrapper mode/size/SHA-256/ELF, exact rc, one-line label, audit section 19,
  build wiring and GitHub workflow checks; `tests/test_validate_static.py`
  adds `ValidateStaticRun16BootHalTests` mutation fixtures and updated
  RUN_NUMBER checks to 16 in run-16 (now 17, rejecting 16).
  `ci/build_orangefox.sh` defaulted `RUN_NUMBER` to 16 in run-16 (now 17) and
  added `verify_run16_stage` (`RUN16_STATUS`/`RUN16_RESULT`) checking the
  prepared wrapper, rc, hwservice label, stock boot impl and disabled AIDL
  services, recording `run16_boot_hal_provider`/`run16_boot_hal_verify` in
  `BUILD_SUMMARY.txt`; `.gitlab-ci.yml` and the retained GitHub workflow
  defaulted `RUN_NUMBER` to `"16"` in run-16 (now `"17"`).
- **Hardware result (confirmed):** `boot-hal-1-2` stays up, the descriptor
  mismatch/`exited with status 1` loop is gone, the hwservice registers
  without `No match for interface`, `cp_needsCheckpoint()` returns,
  `/metadata` and metadata-encrypted `/data` mount and the OrangeFox UI loads.
  Gatekeeper `err=110` (missing TAM loader) is unchanged and unresolved; FBE
  user storage, fastbootd detection and minor 720x1600 UI layouts remained for
  run-17.

## Run-17 FBE keyring, fastboot UDC retry and 720x1600 UI patch

Run-17 addresses the three remaining run-16 hardware issues recorded in
`recovery/OVERLAY_AUDIT.md` section 20: FBE user-storage decryption,
fastbootd detection on the PC and over-1600 OrangeFox theme layouts on the
720x1600 panel. Run-17 is built (commit `d8a6ae6`, GitHub Actions run
`52727507808`) and its artifact and inner ZIP payload are verified; it has
**not** been hardware-tested yet.

- **Run-16 hardware baseline:** the stock SPRD HIDL wrapper registered
  `vendor.sprd.hardware.boot@1.2::IBootControl/default` and
  `android.hardware.boot@1.0::IBootControl/default`; `/metadata`, `/odm`
  and metadata-encrypted `/data` (`/dev/block/dm-14`) mounted; the full
  OrangeFox UI loaded with `ro.build.version.security_patch=2026-11-01` and
  `ro.vendor.build.security_patch=2026-07-01` active. Live logs showed vold
  reaching metadata keyblob cmds 4/8/12 and the raw DE-key ioctl
  `0xC0506617` succeeding, then `keyctl_search(-3, "keyring", "fscrypt", 0)`
  returning `ENOKEY` (`Unable to find device keyring`) so `installKey`
  failed and vold retried wrappedkey (KeyMint cmd24 `-33` was secondary);
  fastbootd did not enumerate on the PC; and the stock theme clipped
  over-1600 elements on Settings -> About, time zone/language, Theme
  workshop and the flash-image confirm listbox.
- **FBE keyring fix (one init line):** `recovery/root/init.recovery.common.rc`
  (177 lines, 7,101 B, mode `0644`, SHA-256
  `4652c451134687ce9946ff671989ab44f85a9c4dbf1edaf5a253c43648458285`) adds
  exactly one active bare `install_keyring` as the first command under
  `on init`. The built `init` already supports the builtin and links
  `libkeyutils.so`; there is no init rebuild, linker config, fstab, KeyMint,
  SELinux or gatekeeper/TAM change. Expected logs are `Keyring created with
  id ...` / `Command 'install_keyring' succeeded` and `Added
  fscrypt-provisioning key`; no `Unable to find device keyring`, no
  wrappedkey fallback, no KeyMint cmd24 `-33` and no `SIGABRT`.
- **Fastboot-only bounded configfs UDC bind retry:** new
  `recovery/root/system/bin/rmx3834-usb-fastboot-bind.sh` (111 lines,
  3,926 B, mode `0755`, SHA-256
  `6cec6749fb14d33ac98c828700aa215c17083bf1e3a1804f0aa1971dc851db10`) is a
  POSIX `/system/bin/sh` helper that reads the runtime `sys.usb.controller`
  via `getprop` and retries only the final write to
  `/config/usb_gadget/g1/UDC` with `MAX_ATTEMPTS=50` and `INTERVAL=0.2`
  (~10 s). It exits when the mode is no longer fastboot, the UDC is already
  bound, or the controller appears in `/sys/class/udc`; each attempt is
  logged with tag `rmx3834-usb-fastboot`. It has exactly one UDC write, never
  touches `f1`, `idProduct`, `idVendor`, configuration, symlink or state
  attributes, never unbinds and never hardcodes the controller.
  `recovery/root/init.recovery.usb.rc` (66 lines, 3,388 B, mode `0644`,
  SHA-256 `99fc23c6675c9a1904735cefbe8dfa948c26d79785416cf69043b10c1a66428f`)
  adds the disabled oneshot service `rmx3834-usb-fastboot-bind`
  (`/system/bin/sh /system/bin/rmx3834-usb-fastboot-bind.sh`, `user root`,
  `group root system`, `seclabel u:r:recovery:s0`) triggered by `on
  property:sys.usb.state=fastboot && property:sys.usb.config=fastboot &&
  property:sys.usb.ffs.ready=1 && property:sys.usb.configfs=1`. The upstream
  combined-ADB `idProduct`/UDC actions stay the sole binders of
  product/configuration/symlink/state; `system.prop` is unchanged.
  `tests/test_fastboot_bind_helper.py` (12 tests) covers delayed success,
  already bound, mode change before/during retry, late controller, missing
  `/sys/class/udc` entry, bounded timeout, missing gadget, untouched
  pre-existing links/attributes, logger failure and the rc service/trigger
  contract.
- **OrangeFox 720x1600 theme layout patch:** `tools/patch_fox_theme.py`
  (31,968 B, mode `0755`, SHA-256
  `2f6684441052ffa77aa10a14bcd54ac5ee6edfc890bdd717a30fc0a3a041671f`) is a
  deterministic, exact-match anchored, atomic (same-directory temp files +
  `os.replace`), idempotent CI patcher applied to the synced upstream
  `bootable/recovery` tree after `patch_graphics_drm`, with `--check` and
  `--dry-run`. It edits only upstream
  `gui/theme/portrait_hdpi/{resources/vars.xml,pages/settings.xml,pages/customization.xml,pages/install.xml,splash.xml}`
  and `gui/pages.cpp`; shared variables and `OF_SCREEN_W/H` (720/1600) are
  untouched and no global `resizing="1"` is added:
  - Settings -> About (`vars.xml`): workshop/card rows moved to
    `ws_cards_y1..ws_cards_y5` 430/690/940/1160/1380; About cards
    `card1_y..card4_y` 516/744/972/1200 (`card4_y` previously began at
    `1440+%cutout_w%` and clipped even with its 224 px scaled height),
    `card4_btn_y` 1432, images 564/792/1020/1248 and card text
    624/676/852/904/1080/1132/1308 — all above the 1552..1600 gesture strip.
  - Settings -> Time zone/language (`pages/settings.xml`): timezone list
    height `h="540"`, options caption y=916 and list y=966
    (`%lb_group_l2%`), offset caption/value y=1246/1296 and language
    caption/value y=1390/1440.
  - Customization -> Theme workshop (`pages/customization.xml`): rows moved
    to 430/690/940/1160/1380 with captions at y=286/560/816.
  - Install -> flash-image confirm (`pages/install.xml`): partition list
    `h="360"`, conditional VAB caption y=950 and listbox y=995
    (`%lb_l1%`) in the free area above the advanced button.
  - `splash.xml`: fixes malformed `h="1920"` to
    `<resolution width="1080" height="1920"/>` without adding `resizing`.
  - `gui/pages.cpp`: adds the defensive missing-height guard
    `if (height_res_attr) {` under `if (resize_attr)` so a missing height
    attribute falls back to `screen_original_h` instead of dereferencing
    null; valid height attributes behave unchanged.
  `tests/test_patch_fox_theme.py` (16 tests) covers deterministic apply,
  idempotence, dry-run, check drift, atomic missing-anchor failure, partial/
  mixed tree refusal, XML validity, layout coordinates, splash/pages.cpp
  guard and a real upstream `origin/fox_12.1` temp-copy test.
- **Tests/validator/build/CI wiring:** `ci/validate_static.py` adds
  `check_run17_recovery_fixes` validating the FBE rc line, fastboot helper/
  service/trigger and host-test contract, theme tool/tests/markers, audit
  section 20, build script (`patch_fox_theme`, `verify_run17_stage`,
  `RUN17_STATUS`/`RUN17_RESULT`, `FOX_THEME_PATCHED.txt`, summary fields) and
  retained GitHub workflow; `tests/test_validate_static.py` adds
  `ValidateStaticRun17RecoveryFixesTests` mutation coverage and updates
  RUN_NUMBER checks to 17 (rejecting 16). `ci/build_orangefox.sh` defaults
  `RUN_NUMBER` to 17, applies `tools/patch_fox_theme.py` with `--check` and
  writes `FOX_THEME_PATCHED.txt` with before/after SHA-256 and markers, and
  adds `verify_run17_stage` checking the prepared `install_keyring`, fastboot
  helper/rc and prepared `twres` theme payload plus workspace `gui/pages.cpp`
  guard, recording `fox_theme_patch`, `run17_fbe_fastboot_ui_overlay` and
  `run17_verify` in `BUILD_SUMMARY.txt`. `.gitlab-ci.yml` and the retained
  GitHub workflow default `RUN_NUMBER` to `"17"`, and the workflow mirrors
  the theme patch step and run-17 payload verification.
- **Build and artifact verification:** run-17 was committed and pushed to
  GitHub `orangefox` as `d8a6ae6`; GitHub Actions `Validate Device Tree` run
  `52727441514` passed and manual `Build OrangeFox Recovery (RMX3834)` run
  `52727507808` succeeded on `ubuntu-latest` (artifact
  `OrangeFox-RMX3834-fox_12.1-run-17-1`, id `18235440614`, 154,183,162 bytes,
  SHA-256
  `f0d23e4c772d5fdb98ea366018f35b607a87bc4d3f843023545ea840503f95a9`,
  stored under `/opt/rmx3834/rmx3834-artifacts/run-17/`). The workflow
  payload verifier passed `run-17-1 recovery payload verified` (FBE
  `install_keyring`, fastboot helper/service and patched `twres` theme);
  `FOX_THEME_PATCHED.txt` records first-run before/after SHA-256 and all
  patched/old markers plus an idempotent second-run `CHECK PASS`. Independent
  inner-ZIP verification confirmed `recovery.img` matches the artifact images
  (`2f57e78f09c78ac6e85b47fca6fccc4ed46555a7b9536179be89cfa9e6ccf74e`),
  decoded `vendor_ramdisk_recovery.cpio` (sha256
  `b5ee78bd967de5f394401c21dce865401592c2e81756b23a8cb82ead09ba9b5e`)
  to 992 files, and verified the ramdisk `init.recovery.common.rc`,
  `init.recovery.usb.rc` and 0755 `system/bin/rmx3834-usb-fastboot-bind.sh`
  are byte-identical to the repo, `install_keyring` is the single bare line
  under `on init`, and the five patched `twres` XML files parse with all
  markers present (old `h="1920"` and `resizing` absent).
- **Pending hardware:** must confirm init logs `Keyring created with id ...` /
  `Command 'install_keyring' succeeded`, recovery logs `Added
  fscrypt-provisioning key`, no `Unable to find device keyring`/wrappedkey
  fallback/KeyMint cmd24 `-33`/`SIGABRT`, and `/data/media` is readable;
  capture a fastbootd-mode USB/configfs trace showing the helper's retry
  attempts and `fastboot devices` detection without modifying `f1`/product/
  state; and visually verify the four patched OrangeFox pages on the
  720x1600 panel. Gatekeeper `err=110` / missing userspace TAM loader is
  unchanged and to revisit only if CE/credential unlock still fails after the
  DE keyring fix.

## Validation and tooling state

- Static validator:
  `PYTHONDONTWRITEBYTECODE=1 python3 ci/validate_static.py`
  **PASS: 135 passed, 0 failed, 1 expected warning** (absent optional
  `issue_atomic/graphics_drm.cpp`), including the run-11 VINTF,
  SELinux/init/restorecon, ueventd and DRM-guard checks, the run-12
  linker-config, keymint/gatekeeper env/SELinux, disabled boot AIDL, audit
  section 15 and sepolicy/libc++ replacement guards, the run-14 KeyMint
  `KEYMINT_PATCHLEVEL_OVERRIDES` contract/mapping/test/audit/build guards, the
  run-15 boot-HAL boot-compat prepare/rc/test/audit/build guards, the run-16
  stock SPRD wrapper, exact rc, one-line hwservice label, audit section 19,
  build and CI wiring guards, and the run-17 FBE keyring/fastboot helper/
  theme patcher/tests/audit section 20/build and CI wiring guards.
- Unit tests including the run-8 diagnostic verifier, graphics DRM patcher,
  run-17 fastboot helper/theme patcher host tests and
  run-11/run-12/run-14/run-15/run-16/run-17 static-validator mutation checks:
  `tests/test_validate_static.py` **50 tests OK**,
  `tests/test_fastboot_bind_helper.py` **12 tests OK**,
  `tests/test_patch_fox_theme.py` **16 tests OK** and
  `tests/test_ramdisk_tools.py` **27 tests OK (2 skipped)**. Full
  `discover` reports **143 tests OK (23 skipped)** — the skips are tests
  requiring the unavailable `lz4` binary. The
  `tests/test_verify_diag_image.py` synthetic stock fixture supplies synthetic
  stock `libc++.so`/`libbase.so` for run-15 prepare. The recorded run-7 local
  verifier fix passed 9/9.
- CI helper validation: `bash -n ci/build_orangefox.sh`; YAML syntax check
  `yq eval '.' .gitlab-ci.yml >/dev/null` when `yq` is available.
  `bash ci/build_orangefox.sh` rejects invalid `RUN_NUMBER`/`RUN_ATTEMPT`, the
  former GitHub artifact variables and non-HTTPS URLs before touching the work
  dirs, and fails closed on the 45 GiB capacity check.
- Run-7 artifact ready at
  `/opt/rmx3834/rmx3834-artifacts/run-7/extracted/`; build commit is
  `4afbb04`. Run-11 artifact ready at
  `/opt/rmx3834/rmx3834-artifacts/run-11/` (zip verified; extracted under
  `extracted/`; live normal-recovery logs under `live/`); build commit is
  `34c65fd` (GitLab pipeline `3258401560` / job `19376042905`); run-12
  artifact ready at `/opt/rmx3834/rmx3834-artifacts/run-12/` (live
  normal-recovery logs under `live/`); build commit is `0bb2f2b` (GitLab
  pipeline `3258875360` / job `19378803758`); run-13 build commit is
  `123b7b2` (GitLab pipeline `3260181594` / job `19387572599`) and it was
  hardware-tested on device `YOUR_DEVICE_SERIAL` (active slot `_b`, Trusty log
  `/tmp/rmx3834/trusty_log_run13.txt`, live `vbmeta_b` at
  `/tmp/rmx3834/live_vbmeta_b.img`); run-14 and run-16 artifacts/live logs
  are under `/opt/rmx3834/rmx3834-artifacts/run-14/` and `run-16/`
  (run-16 build commit `daef8ef`, GitHub Actions run `52696709749`). Clean up any new
  cache/scratch before commits; do not leave unrelated files modified.

## Next steps

1. Commit and start the manual `build-orangefox` GitHub Actions workflow for
   run-17 (`workflow_dispatch`, `RUN_NUMBER=17`, `RUN_ATTEMPT=1`) or GitLab
   `build-orangefox` job if available, then hardware-test the resulting
   artifact on RMX3834 normal recovery and fastbootd:
   - **FBE keyring:** confirm init logs `Keyring created with id ...` /
     `Command 'install_keyring' succeeded`, recovery logs `Added
     fscrypt-provisioning key`, there is no `Unable to find device keyring`,
     no wrappedkey fallback, no KeyMint cmd24 `-33` and no `SIGABRT`, and
     `/data/media` is readable. Gatekeeper/TAM `err=110` stays unchanged and
     is to revisit only if CE/credential unlock still fails after the DE
     keyring fix.
   - **Fastbootd:** capture a fastbootd-mode `sys.usb.state`/configfs trace
     showing the run-17 helper's bounded UDC retry attempts and `fastboot
     devices` detection on the PC without touching `f1`, product/config/state
     or unbinding; fastboot-path DRM/touch/torch/vibrator retests remain
     deferred.
   - **720x1600 UI theme patch:** visually verify Settings -> About (cards,
     maintainer text, credits button), Settings -> Time zone/language rows,
     Customization -> Theme workshop accent rows, the flash-image confirm
     listbox and the splash logo on the 720x1600 panel with no overlap or
     hidden bottom gesture strip.
   - **Build payload:** confirm artifact/inner ZIP contains `install_keyring`
     in `init.recovery.common.rc`, the fastboot helper (0755) and service in
     `init.recovery.usb.rc`, patched `twres` XML markers,
     `FOX_THEME_PATCHED.txt` ending `theme patch applied and verified`, and
     `BUILD_SUMMARY.txt` fields `fox_theme_patch`,
     `run17_fbe_fastboot_ui_overlay` and `run17_verify`. Also check DRM
     display, stable USB enumeration (`18d1:d001` ADB/sideload or
     `18d1:4ee0` fastboot) and extract `misc` diagnostic slots `0x80000`,
     `0xA0000`/`0xC0000`/`0xE0000` plus `0x20000`/`0x40000`/`0x60000`.
   Historical hardware status: run-11/run-12/run-13/run-14/run-15 results are
   recorded above; run-16 was built and hardware-tested (boot HAL registered,
   `/metadata` and metadata-encrypted `/data` mounted as `/dev/block/dm-14`,
   full OrangeFox UI loaded and patchlevel props active; FBE user storage,
   fastbootd detection and minor 720x1600 UI layouts remained). Run-17 is
   built (commit `d8a6ae6`, GitHub Actions run `52727507808`) with
   artifact/inner ZIP payload verified, but not yet tested on device; do not
   claim the three fixes on hardware until verified.
2. Follow-up LK/kernel framing audit is **complete** (evidence above): run-6's
   PLATFORM(4) + RECOVERY layout is not a boot blocker by itself. Do not revisit
   repack unless new evidence proves a blocker.
3. After on-device verification, refresh `README.md` and docs, including the
   stale `docs/HARDWARE_KEYS_UBOOT.md` module-mismatch claim.
