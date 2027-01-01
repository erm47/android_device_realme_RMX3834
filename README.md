# Realme Note 50 (RMX3834) — OrangeFox Recovery device tree

OrangeFox Recovery `fox_12.1` (R12.0) device tree for the **Realme Note 50**
(`RMX3834` / model `RE5C9F` / board `ums9230_hulk`, Unisoc UMS9230 / Tiger
T612).

- Repository: <https://gitlab.com/erm471/android_device_realme_RMX3834>
  (formerly <https://github.com/erm47/android_device_realme_RMX3834>; CI
  migrated to GitLab CI in `.gitlab-ci.yml`).
- Branch/status: `orangefox` is the repository default branch (initial push
  `bda1959`; the historical GitHub Actions build ran on commit `d8112cf`);
  the `wip` snapshot remains. `test/next-fbe` is a local integration branch
  based on `test/next-build` (which is based on run-16 `daef8ef`; not pushed).
  It keeps the five `test/next-build` non-FBE fixes (fastboot-only health@2.0
  HAL start fixing the proven fastbootd getService block behind
  `sys.usb.ffs.ready=0`, fastboot configfs UDC bind retry helper, 720x1600
  `fox_12.1` theme patch, battery legacy sysfs reporting and raw SPRD torch
  patch), the deferred FBE keyring trigger
  (`on property:ro.crypto.state=encrypted && property:ro.crypto.type=file`
  running `install_keyring`) at the end of
  `recovery/root/init.recovery.common.rc`, the Stage 1 stock
  `tsupplicant`/Gatekeeper TA closure (see
  [Stage 1 Gatekeeper/TAM closure](#stage-1-stock-tsupplicant-tam-loader-and-gatekeeper-ta-closure)),
  and the Stage 2 prodNV storage proxy (see
  [Stage 2 prodNV storage proxy](#stage-2-prodnv-storage-proxy-and-fail-closed-mount-gate)).
  The proven run-17/fbe-only root
  cause is the early `on init install_keyring`, whose init wrapper pre-filled
  `ro.crypto.state=encrypted` and `ro.crypto.type=file` before `post-fs-data`;
  init then tried to enforce an fscrypt policy on `/data/misc` while `/data`
  was unmounted, failed to read `/data/unencrypted/ref` and rebooted into
  recovery before `service recovery` started. The deferred fix is statically
  validated and unit-tested only; it is **not hardware-tested** and does not
  claim that FBE decryption is fixed. `RUN_NUMBER` remains `16` and
  `RUN_ATTEMPT` remains `1`; the retained GitHub workflow uploads the
  `-next-fbe` artifact suffix while `.gitlab-ci.yml` keeps its unsuffixed
  `OrangeFox-RMX3834-fox_12.1-run-${RUN_NUMBER}-${RUN_ATTEMPT}` name.
- Build/validation status: **Run-15 is built and hardware-tested on RMX3834
  normal recovery; run-16 is prepared locally and statically validated, but
  has not been built or tested on RMX3834 hardware yet.** Run-17 and the
  isolated fbe-only build exposed the FBE keyring timing failure described
  above; `test/next-fbe` carries the deferred trigger fix, statically
  validated only (no build or hardware test yet; FBE decryption remains
  unverified). Run-14 confirmed the
  KeyMint patchlevel fix (zero `-33` keyblob errors) and exposed the
  boot HAL pre-UI blocker (`boot-hal-1-2` dlopen `__libcpp_verbose_abort`).
  Run-15 confirmed the per-service stock `libc++.so`/`libbase.so` load and
  the patchlevel props, but the AOSP 1.2 wrapper rejected the stock SPRD
  implementation descriptor and `hwservicemanager` lacked a label for
  `vendor.sprd.hardware.boot::IBootControl`, so `/data` stayed unmounted.
  Run-16 uses the stock SPRD HIDL wrapper, adds `/system/lib64/hw` to the
  service `LD_LIBRARY_PATH`, and overlays a one-line
  `vendor_hwservice_contexts` label.
  Run-11 commits `bd4dbce`, `7ea9263` and `34c65fd` were pushed to GitLab
  `origin/orangefox`; GitLab pipeline `3258401560` / build job `19376042905`
  succeeded on `saas-linux-xlarge-amd64`, and artifact
  `OrangeFox-RMX3834-fox_12.1-run-11-1-artifacts.zip` was downloaded and
  verified under `/opt/rmx3834/rmx3834-artifacts/run-11/` (build summary:
  commit `34c65fd`, `run_number: 11`, job `19376042905`, pipeline
  `3258401560`). Run-11 was hardware-tested on normal recovery (live logs in
  that directory's `live/`; `recovery.log` header says built Tue Dec 29
  04:51:35 2026, pid 290): it reached the OrangeFox splash/UI with DRM
  rendering, then stalled at decryption with `Using additional fstab for
  decryption /etc/additional.fstab`. Logcat showed the keymint loader failure
  (`__buffer_bound_check` plus rootfs `/system/etc/ld.config.txt` `getattr`
  denial), gatekeeper Trusty `err=110`, and the boot AIDL
  `__libcpp_verbose_abort` crash-loop.
  Run-12 commit `0bb2f2b` ("Run #12: linker config, keymint/gatekeeper env
  and boot AIDL fixes") built in GitLab pipeline `3258875360` / build job
  `19378803758` on `saas-linux-xlarge-amd64`, and its artifact
  (`OrangeFox-RMX3834-fox_12.1-run-12-1`) was downloaded and verified under
  `/opt/rmx3834/rmx3834-artifacts/run-12/` (build summary: commit `0bb2f2b`,
  `run_number: 12`, job `19378803758`, pipeline `3258875360`). Run-12 was
  hardware-tested on normal recovery (live logs under
  `/opt/rmx3834/rmx3834-artifacts/run-12/live/`): VINTF processing,
  `keystore2` and KeyMint 2.0 started and the OrangeFox UI was reached, but
  `/data` decryption failed with KeyMint `ErrorCode(-33)` `INVALID_KEY_BLOB`
  because the generated recovery `prop.default` carried stale/empty
  `ro.build.version.security_patch` (`2022-04-05`) and
  `ro.vendor.build.security_patch` (empty) while the stock vendor ramdisk
  carries `2026-05-01` for both. The gatekeeper Trusty TA TIPC timeout
  `err=110` remains unresolved and separate. Run-13 commit `123b7b2` ("Run
  #13: override stock KeyMint security patch props") built in GitLab pipeline
  `3260181594` / build job `19387572599` on `saas-linux-xlarge-amd64`, and
  its artifact was hardware-tested on RMX3834 normal recovery (active slot
  `_b`): the OrangeFox UI was reached, the KeyMint patchlevel-format warning
  disappeared and KeyMint started (KmVersion 200), but `/data` metadata
  decrypt still failed with KeyMint `ErrorCode(-33)` `INVALID_KEY_BLOB`.
  Trusty log `/tmp/rmx3834/trusty_log_run13.txt` lines 711-714 show the TA
  had the stock `2026-05-01` values (OS `202605`, vendor `20260501`), while
  the installed Android 17 keyblob
  (`/metadata/vold/metadata_encryption/key/keymaster_key_blob`, 218 bytes,
  mtime 2026-12-24, OS version `170000`) carries tags OS `202611`, vendor
  `20260701` and boot `20260701`. Active-slot `_b` live `vbmeta_b` has
  `com.android.build.boot.security_patch=2026-07-01`, so the KeyMint boot
  patchlevel already matched; only the OS/vendor recovery props were too low.
  Run-14 replaces the run-13 allowlist with `KEYMINT_PATCHLEVEL_OVERRIDES` in
  `tools/prepare_recovery.py`, always forcing
  `ro.build.version.security_patch=2026-11-01` and
  `ro.vendor.build.security_patch=2026-07-01`; it was built (commit
  `db3f801`, GitLab pipeline `3260481295`, build job `19389705762`) and
  hardware-tested on normal recovery. The KeyMint keyblob upgrade succeeded
  with zero `-33` errors, but `/data` mount then waited in
  `cp_needsCheckpoint()` on HIDL `android.hardware.boot@1.0::IBootControl/default`;
  the lazy `boot-hal-1-2` service crash-looped because stock
  `/system/lib64/hw/android.hardware.boot@1.0-impl-1.2.so` needs
  `__libcpp_verbose_abort`, missing from the built `libc++`. Run-15 added a
  per-service `system/lib64/boot-compat` directory populated at prepare time
  from byte-exact stock `libc++.so`/`libbase.so` plus
  `android.hardware.boot@1.2-service.rc` for `boot-hal-1-2` with
  boot-compat-first `LD_LIBRARY_PATH`; the compat libraries are not committed
  under `recovery/root`, and no global libc++ replacement or sepolicy is
  added. Run-15 was built and hardware-tested: the boot-compat libraries
  loaded, but the AOSP 1.2 wrapper exited with status 1 on the stock SPRD
  descriptor mismatch and the live `vendor_hwservice_contexts` was empty.
  Run-16 replaces the wrapper with the stock SPRD HIDL binary (committed
  byte-exact under `recovery/root/system/bin/`), adds `/system/lib64/hw` to
  the boot-compat-first `LD_LIBRARY_PATH`, overlays the minimal one-line
  `vendor_hwservice_contexts` mapping and awaits build and hardware testing. See
  [Run-16 stock SPRD HIDL boot wrapper](#run-16-stock-sprd-hidl-boot-wrapper),
  [Run-15 boot HAL compatibility libraries](#run-15-boot-hal-compatibility-libraries),
  [Run-14 KeyMint patchlevel alignment with installed Android 17 keyblob](#run-14-keymint-patchlevel-alignment-with-installed-android-17-keyblob),
  [Run-13 KeyMint patchlevel property override](#run-13-keymint-patchlevel-property-override),
  [Run-12 linker config, service environment/SELinux and boot AIDL repair](#run-12-linker-config-service-environmentselinux-and-boot-aidl-repair),
  [Run-11 VINTF, SELinux/init, ueventd and DRM guard](#run-11-vintf-selinuxinit-ueventd-and-drm-guard)
  and
  [Run-8 graphics DRM patch and diagnostics](#run-8-graphics-drm-patch-and-diagnostics).
  The next manual `build-orangefox` GitLab CI job (`ci/build_orangefox.sh`)
  defaults `RUN_NUMBER` to `16`, applies the audited run-8
  `minuitwrp/graphics_drm.cpp` patch (`tools/patch_graphics_drm.py`, with the
  run-11 `update_plane_fb()` blank-state guard), the RMX3834 720x1600
  `fox_12.1` theme patch (`tools/patch_fox_theme.py`) and the RMX3834 raw SPRD
  flashlight `gui/action.cpp` patch (`tools/patch_flashlight.py`) in that
  order, ships the expanded diagnostic payload (misc slots `0x80000`–`0xE0000`)
  and includes
  the run-11 VINTF/SELinux/init/ueventd, run-12
  linker-config/service-env/SELinux/boot-AIDL, run-14 patchlevel override
  run-15 boot HAL compatibility overlay and run-16 stock SPRD boot wrapper,
  rc and hwservice label. The battery legacy flag and the
  `init.recovery.usb.rc` fastboot-only health@2.0 HAL start plus fastboot
  helper service/trigger are also integrated on `test/next-build`. The
  flashlight raw node protocol was user-tested via recovery ADB; the
  integrated OrangeFox UI toggle, the battery UI display, the theme patch, the
  fastboot health HAL start and the fastboot UDC bind retry helper are **not
  yet hardware-tested**. Live fastboot-only logs prove fastbootd blocked in
  `IHealth::getService("default", false)` before opening ep0 and setting
  `sys.usb.ffs.ready=1`; starting the shipped health service in fastboot mode
  is intended to let fastbootd reach ep0, after which the existing UDC retry
  helper becomes reachable (its trigger still requires `sys.usb.ffs.ready=1`).
  Run-14 is built and hardware-tested (KeyMint `-33`
  resolved; the UI stalled at the OrangeFox splash waiting on
  `IBootControl`); run-15 was built and hardware-tested (boot-compat libs
  loaded, but the AOSP wrapper rejected the stock SPRD descriptor and the
  hwservice label was missing), and run-16 awaits **build and hardware
  testing**. The gatekeeper Trusty `err=110` remains a separate unresolved
  limitation: `/odm` mounts at 19.032 (dm-4, before the first TA request at
  23.740), and the error comes from the missing userspace TAM loader (stock
  `vendor.tsupplicant`/`com.android.trusty.tamanager`) that uploads dynamic TA
  `com.android.trusty.gatekeeper` from `/odm/firmware/gatekeeper.elf`; the HAL
  ignores the failed Trusty session constructor and still registers
  `IGatekeeper/default`. Gatekeeper did not block run-14 metadata key
  retrieval, keyblob upgrade or the call to mount metadata-encrypted `/data`;
  run-16 leaves gatekeeper unchanged. `test/next-fbe` Stage 1 adds the
  stock `tsupplicant` TAM loader and whole ASTO `gatekeeper.elf`; Stage 1
  adds no storage proxies. Stage 2 adds only the stock prodNV storage proxy
  with a fail-closed real-prodNV mount gate. Both stages are statically
  validated and unit-tested only and await build/hardware testing. The boot
  AIDL services remain disabled while the HIDL `boot-hal-1-2` service uses
  the stock SPRD wrapper, per-service stock boot-compat libraries and the
  minimal vendor hwservice label. Fastboot-path DRM/touch/torch/vibrator retests remain
  deferred (the existing fastboot-path log, built Mon Dec 28 10:09:15 2026
  with `update_plane_fb -22` and janky touch/theme/vibrator, is from the
  run-10 build; run-10 tested the run-8 DRM startup fixes). No sepolicy or
  `/system/lib64/libc++.so` replacement is made.
  Historical GitHub Actions run-7 build `52072117086` (commit `4afbb04`)
  completed 2026-12-27T07:58:10Z and its artifact
  `OrangeFox-RMX3834-fox_12.1-run-7-1` was uploaded; run-7 was then tested on
  hardware and reached userspace, but recovery display failed with DRM
  `-EINVAL` (`-22`) and `adbd` kept restarting (see
  [Run-7 hardware findings](#run-7-hardware-findings)).
  (A repacked stock `vendor_boot` booted recovery on 2026-12-27.) Whole built
  `vendor_boot` images remain diagnostic-only; AVB uses the AOSP test key and
  bootloader acceptance is unverified.

This tree targets OrangeFox Recovery first and is structured so a future
crDroid Android 17 full-ROM product can reuse it. Full-ROM work and SUSFS
kernel work are deferred (see [Deferred work](#deferred-work-crdroid-android-17-full-rom-and-susfs-kernel)).

## Device identity and stock baseline

| Item | Value |
| --- | --- |
| Device | Realme Note 50 (`RMX3834`) |
| Model | `RE5C9F` |
| Board / platform | `ums9230_hulk` / `ums9230` (Unisoc UMS9230 / Tiger T612) |
| Stock OS | Android 15, SDK 35, build `RMX3834export_15.H.05` |
| Stock fingerprint | `realme/RMX3834/RE5C9F:15/AP3A.240905.015.A2/T.R4T2.1777915073:user/release-keys` |
| Target recovery | OrangeFox Recovery `fox_12.1` (R12.0) |
| Recovery product / lunch combo | `twrp_RMX3834` / `twrp_RMX3834-eng` |

Stock baseline facts (from the local read-only Android 15 dump; no files were
downloaded):

- Stock `vendor_boot_a`/`vendor_boot_b` are each 104,857,600 bytes, magic
  `VNDRBOOT`, header version 4, with a **single PLATFORM vendor ramdisk
  fragment** (`vendor_ramdisk00`, type `0x1`, ~36 MB) and **no RECOVERY
  fragment**. The two slots differ in SHA-256; do not assume they are
  byte-identical.
- Stock `vendor_boot_a` header values: page size 4096; base `0x00000000`;
  kernel offset `0x00008000`; ramdisk offset `0x05400000`; tags offset
  `0x00000100`; DTB offset `0x01f00000`; DTB size 134,558 bytes; PLATFORM
  ramdisk size 36,105,869 bytes. Vendor cmdline header bytes are
  `console=ttyS1,115200n8 bootconfig bootconfig` (see
  [Device-pending verification](#device-pending-verification)).
- Stock bootconfig (57 bytes):
  ```text
  androidboot.hardware=ums9230_hulk
  androidboot.dtbo_idx=0
  ```
- Stock `boot_a`: header v4, raw uncompressed ARM64 PE kernel of 49,789,440
  bytes, ramdisk size 0, empty cmdline, no OS version/patch fields.
- Stock `init_boot_a`: header v4, kernel size 0, 2,606,251-byte LZ4-legacy
  ramdisk.
- Stock `super`: **8,388,608,000 bytes**, metadata v10.2, virtual A/B with two
  slots. Stock logical partitions: `system`, `system_ext`, `vendor`, `odm`,
  `product`, `vendor_dlkm`, `system_dlkm`.
- Stock partition sizes: `boot` 64 MiB, `init_boot` 8 MiB, `dtbo` 8 MiB,
  `vendor_boot` 100 MiB.
- Stock `dtbo_a`: 8,388,608-byte padded partition; original image size
  2,397,623 bytes, VBMeta offset 2,400,256, digest
  `ae5b7e13d090540a576b9189b7bb32f5246aa0ad7d5ac9fa69a27305457cda13`.
- Stock AVB signing keys are **unavailable** (top-level key SHA-1
  `30f6c776274159f5725419b959f8ff18897e1135`; stock chains include boot@1,
  dtbo@6, init_boot@8, vendor_boot@18 plus vbmeta_system/vendor/product/odm/
  system_ext).

## Tree layout

Place the tree at `device/realme/RMX3834` inside an OrangeFox `fox_12.1`
source tree. Allowed/expected layout:

```text
device/realme/RMX3834/
├── Android.bp                 # soong_namespace
├── Android.mk                 # includes subdir makefiles when TARGET_DEVICE=RMX3834
├── AndroidProducts.mk         # PRODUCT_MAKEFILES + COMMON_LUNCH_CHOICES
├── BoardConfig.mk             # locked build shape, header v4, partitions, AVB, TW/OF flags
├── NOTICE                     # licensing, provenance, signing and flashing notices
├── README.md                  # this file
├── device.mk                  # virtual A/B, dynamic partitions, recovery packages
├── extract-files.sh           # extract-utils wrapper for proprietary-files.txt
├── fox_RMX3834.mk             # OrangeFox product settings (does not change PRODUCT_NAME)
├── proprietary-files.txt      # audited vendor closure manifest (no blobs)
├── setup-makefiles.sh         # extract-utils makefile generator wrapper
├── system.prop                # recovery system properties
├── twrp_RMX3834.mk            # product makefile (PRODUCT_NAME := twrp_RMX3834)
├── vendorsetup.sh             # exports FOX_* build environment variables
├── issue_atomic/              # intentionally empty (see graphics DRM audit)
├── prebuilt/
│   ├── dtb/ums9230_hulk.dtb
│   ├── dtbo.img
│   ├── kernel
│   └── vendor_ramdisk00.lz4
├── recovery/
│   ├── OVERLAY_AUDIT.md       # provenance, hashes, rationale, verification
│   └── root/                  # curated 45-file recovery overlay (merged into ramdisk)
├── .gitlab-ci.yml             # GitLab CI: validate + manual OrangeFox build
├── AGENTS.md                  # agent/working notes
├── ci/
│   ├── build_orangefox.sh     # manual OrangeFox fox_12.1 build script
│   ├── summarize_vendor_boot.py # vendor_boot header/fragment summary
│   ├── validate_static.py     # static device-tree validator
│   └── verify_reference_merge.py # reference-repack marker verifier
├── tests/
│   ├── test_patch_graphics_drm.py # graphics DRM patch tests
│   ├── test_ramdisk_tools.py  # unit tests for the Python ramdisk tools
│   ├── test_fbe_keyring_trigger.py # deferred FBE install_keyring trigger tests
│   ├── test_validate_static.py # run-11/run-12/run-14/run-15/run-16/FBE static validator tests
│   └── test_verify_diag_image.py # run-8 diag verifier tests
├── tools/
│   ├── extract_ramdisk.py     # safe newc CPIO parser/extractor
│   ├── lz4_legacy.py          # LZ4 legacy-frame decoder (ctypes + pure Python fallback)
│   ├── patch_graphics_drm.py  # audited run-8 patch + run-11 blank-state guard
│   ├── prepare_recovery.py    # stock vendor ramdisk merge + overlay application
│   ├── prepare_recovery.sh    # BOARD_RECOVERY_IMAGE_PREPARE wrapper
│   └── verify_diag_image.py   # run-8 diagnostic payload verifier
```

`recovery/OVERLAY_AUDIT.md` is intentionally outside `recovery/root/` so it
is never merged into the recovery ramdisk. `issue_atomic/` is intentionally
empty; see [Graphics DRM decision](#graphics-drm-decision).

## Stock-derived prebuilts and overlay provenance

All stock-derived files were extracted locally from the read-only stock
Android 15 dump. No files were downloaded, and no complete system, vendor or
super partition image is committed here. Sizes and SHA-256 hashes (verified by
`ci/validate_static.py`):

| File | Size | SHA-256 | Source / role |
| --- | ---: | --- | --- |
| `prebuilt/kernel` | 49,789,440 B | `4b5ada58b94859957b53ef27f26954aca4fd3d2d4f27127ee7a9d69778685382` | Raw stock `boot_a` ARM64 PE kernel; retained for future full-ROM kernel provisioning |
| `prebuilt/dtb/ums9230_hulk.dtb` | 134,558 B | `44903d3728064d3953a8c41e1ad93202b28ad61896a5270b5fb1bbf6a28268bb` | Stock `vendor_boot_a` DTB; `BOARD_PREBUILT_DTBIMAGE_DIR` builds the DTB image |
| `prebuilt/dtbo.img` | 2,397,623 B | `890089e188e141477e9e2b077b70c8428ef9ee97b6447d2722f477c5f10ff0cb` | First 2,397,623 bytes of stock `dtbo_a` (VBMeta footer/padding stripped) |
| `prebuilt/vendor_ramdisk00.lz4` | 36,105,869 B | `2f87cd4f82742386470f790d9f2b9a4d74c2b7221ad421d5286be9e9af58053c` | Unmodified stock `vendor_boot` PLATFORM ramdisk; merge input for `tools/prepare_recovery.py` |

The recovery overlay is curated and audited in
[`recovery/OVERLAY_AUDIT.md`](recovery/OVERLAY_AUDIT.md):

- `recovery/root/` contains **56 files, 3,079,946 bytes**:
  - 29 curated configuration/rc/VINTF/SELinux/ueventd/fstab/flags/diagnostic
    text files (82,778 bytes), including the run-15/run-16 boot HAL rc, the
    one-line run-16 `vendor_hwservice_contexts` label and the Stage 2
    authored prodNV helper/rc, and
  - 27 byte-identical stock binary/library/TA files (2,997,168 bytes): 26
    stock ELF binaries/libraries for KeyMint, Gatekeeper, Trusty, `tee_rpc`,
    the run-16 SPRD HIDL boot wrapper, the Stage 2 `sprdstorageproxyd` and
    per-service VNDK33 `libbase.so`, plus the stock ASTO Gatekeeper TA
    container `gatekeeper.elf` (90,448 bytes).
- The full stock closure is 36 files / 8,823,648 bytes. The 14 shared
  libraries already present in the stock recovery ramdisk `system/lib64/`
  (`libc.so`, `libm.so`, `libbase.so`, `libc++.so`, `libbinder.so`,
  `libbinder_ndk.so`, `libcutils.so`, `libdl.so`, `libhardware.so`,
  `libhidlbase.so`, `liblog.so`, `libutils.so`, `libcrypto.so`,
  `ld-android.so`) are deliberately **not** duplicated; the stock merge keeps
  the ramdisk copies.
- Per-file modes, sizes, source paths, SHA-256 hashes and rationale are in
  `recovery/OVERLAY_AUDIT.md`.
- `proprietary-files.txt` lists only that audited recovery-decryption closure
  as an extraction manifest for future vendor generation; no blobs are stored
  in this tree and it does not claim a complete full-ROM proprietary set.
- Stock `lib/modules/` (28 MB, 171 files) and the stock Android 15 recovery
  `system/lib64/` set come from the stock ramdisk merge and are not duplicated
  in this tree.

### Overlay contents summary

- `init.recovery.common.rc` (175 lines, 6,992 bytes): curated from the 218-line
  stock file to remove nonexistent services/paths (`healthd`, `mlogservice`,
  `bt_stack.conf`), remove the stock Unisoc configfs USB gadget setup that
  conflicts with OrangeFox (`sys.usb.configfs 0`, OrangeFox USB init), remove
  the stock `recovery` service class start, and keep stock
  `create_splloader_dual_slot_byname_path` and other benign operations. Run-11
  adds `seclabel u:r:recovery:s0` on the splloader and `rmx3834-diag` services
  and a targeted `on post-fs-data` restorecon block (see
  [Run-11 VINTF, SELinux/init, ueventd and DRM guard](#run-11-vintf-selinuxinit-ueventd-and-drm-guard)).
- `init.recovery.ums9230_hulk.rc` (14 lines): imports
  `/init.recovery.common.rc` and starts `core`, `hal` and `early_hal` on boot
  (OrangeFox's `init.rc` starts only `default`).
- `system/etc/ld.config.txt` (1,915 bytes): adds `dir.vendor` mappings and a
  `[vendor]` namespace for the overlaid `/vendor/bin` and `/vendor/bin/hw`
  binaries/libraries.
- `system/etc/recovery.fstab` (3,605 bytes, 45 lines): stock 44-line AOSP
  fstab plus
  `/dev/block/by-name/vendor_boot /vendor_boot emmc defaults slotselect`
  inserted at line 27; all seven logical partitions and the trailing
  `/dev/block/mmcblk1p1 /storage/sdcard0` entry remain.
- `system/etc/twrp.flags` (2,335 bytes): logical entries for `/system`,
  `/system_ext`, `/vendor`, `/odm`, `/product`, `/vendor_dlkm`,
  `/system_dlkm`; slot-selected image entries for `/boot`, `/vendor_boot`,
  `/dtbo`, `/vbmeta`, `/vbmeta_system`, `/vbmeta_vendor`; removable
  `/external_sd` and `/usb_otg`. No TWRP `partition.cpp` /
  `partitionmanager.cpp` patch is claimed or needed; OrangeFox's built-in
  `Prepare_Super_Volume` / logical partition handling is relied upon.
- `vendor/etc/ueventd.rc` (16,104 bytes, 266 lines): based on stock
  `vendor_a/etc/ueventd.rc` with run-11 parse fixes — both `Operator_Bin` lines
  commented out and the five `/sys/class/modem/*` entries rewritten to valid
  5-token form — while supplying device-node rules such as
  `/dev/trusty-ipc-dev0` (`0660 system system`), `/dev/input/event*`
  (`0660 system input`) and backlight/panel sysfs attributes.
- Four stock vendor services with exact stock binaries/rc/VINTF:
  `vendor.gatekeeper-1-0`, `vendor.keymint-unisoc-2.0` (AIDL KeyMint 2.0),
  the trusty service (`vendor.sprd.hardware.trusty-service`, run-11
  `seclabel u:r:recovery:s0`) and `vendor.tee_rpc` (`seclabel u:r:tee:s0`).
  Run-12 gives the keymint and gatekeeper service blocks
  `seclabel u:r:recovery:s0` and vendor-first
  `setenv LD_LIBRARY_PATH /vendor/lib64:/vendor/lib64/hw:/system/lib64`.
  The stock KeyMint VINTF manifest is AIDL
  `android.hardware.security.keymint` v2 with `secureclock` and
  `sharedsecret`; there is **no** `android.hardware.keymaster` manifest in the
  stock vendor tree.
- Run-11 overlay additions: `vendor/etc/vintf/manifest.xml`,
  `vendor/etc/vintf/manifest/android.hardware.boot@1.1.xml` (empty override),
  `system/manifest.xml`, `vendor_file_contexts`, `vendor_service_contexts`,
  the two boot AIDL rc overrides under `system/etc/init/`, and the
  `seclabel`/restorecon updates described in
  [Run-11 VINTF, SELinux/init, ueventd and DRM guard](#run-11-vintf-selinuxinit-ueventd-and-drm-guard).
- Run-12 overlay additions/updates: `init.recovery.ldconfig.rc` (exports
  `LD_CONFIG_FILE /linkerconfig/ld.config.txt` on `fs`), the keymint and
  gatekeeper rc environment/SELinux additions, and `disabled` on both boot
  AIDL services (interface lines retained) because only the HIDL
  `IBootControl` service is needed; see
  [Run-12 linker config, service environment/SELinux and boot AIDL repair](#run-12-linker-config-service-environmentselinux-and-boot-aidl-repair).
- Run-14 KeyMint patchlevel alignment (in `tools/prepare_recovery.py`; no new
  `recovery/root` files): `KEYMINT_PATCHLEVEL_OVERRIDES` always forces
  `ro.build.version.security_patch=2026-11-01` and
  `ro.vendor.build.security_patch=2026-07-01` over generated and stock values
  (existing lines replaced in place, missing keys appended, idempotent);
  ordinary stock keys remain append-only. See
  [Run-14 KeyMint patchlevel alignment with installed Android 17 keyblob](#run-14-keymint-patchlevel-alignment-with-installed-android-17-keyblob).
- Run-15/run-16 boot HAL compatibility and stock SPRD wrapper:
  `tools/prepare_recovery.py`
  populates `system/lib64/boot-compat/libc++.so` and `libbase.so` byte-exact
  from the extracted stock `system/lib64/` after `_merge_overlay`, fails
  closed on missing/non-regular/empty stock libs, protects the boot-compat
  subtree from stock and overlay, and reports
  `boot_compat_files_written`/`boot_compat_files_unchanged`. The
  `boot-hal-1-2` service is `disabled`, runs with recovery seclabel, exposes
  HIDL interfaces 1.0/1.1/1.2 and sets
  `LD_LIBRARY_PATH=/system/lib64/boot-compat:/vendor/lib64:/vendor/lib:/system/lib64:/system/lib:/sbin`
  inside its service block. Run 16 overlays the stock SPRD wrapper
  `recovery/root/system/bin/vendor.sprd.hardware.boot@1.2-service` (0755,
  26,080 B, SHA-256
  `691e74eea0e34065e81650b0ca2bf12862a2310b1ba0d0c6daa126b11ec7e368`),
  updates the rc to launch that wrapper with
  `/system/lib64/boot-compat:/vendor/lib64:/vendor/lib:/system/lib64:/system/lib64/hw:/system/lib:/sbin`,
  and adds the single-line
  `recovery/root/vendor/etc/selinux/vendor_hwservice_contexts` mapping
  `vendor.sprd.hardware.boot::IBootControl` to
  `u:object_r:hal_bootctl_hwservice:s0`. The AIDL boot rc files stay
  disabled. See
  [Run-16 stock SPRD HIDL boot wrapper](#run-16-stock-sprd-hidl-boot-wrapper)
  and
  [Run-15 boot HAL compatibility libraries](#run-15-boot-hal-compatibility-libraries).
- Run-13 history (superseded by run-14): the earlier
  `STOCK_AUTHORITATIVE_PROPS` allowlist used the stock ramdisk `2026-05-01`
  values and was built and hardware-tested as run-13; see
  [Run-13 KeyMint patchlevel property override](#run-13-keymint-patchlevel-property-override).

## Recovery ramdisk merge and protected files

`BoardConfig.mk` drives the merge in AOSP recovery preparation:

```make
# Recursive assignment: TARGET_RECOVERY_ROOT_OUT is defined later in envsetup.mk,
# so it must expand when the recipe runs; ':=' would expand it to empty.
BOARD_RECOVERY_IMAGE_PREPARE = $(DEVICE_PATH)/tools/prepare_recovery.sh $(TARGET_RECOVERY_ROOT_OUT)
```

`tools/prepare_recovery.sh` validates its first argument and execs
`python3 tools/prepare_recovery.py --root "$ROOT" "$@"`.
`tools/prepare_recovery.py` performs the following (defaults: stock ramdisk
`prebuilt/vendor_ramdisk00.lz4`, overlay `recovery/root`):

1. **Decode and safely extract stock ramdisk.** Decodes the LZ4-legacy stock
   ramdisk with `lz4_legacy.py` (ctypes `liblz4` preferred, pure-Python
   fallback; default 256 MiB output cap) into temporary staging under a
   staging base (`$TMPDIR` or system temp; always removed on success and
   error). The decoded newc CPIO (`070701`/`070702`, CRC verified when
   present) is parsed and extracted with `extract_ramdisk.py`:
   - supports regular files, directories, symlinks and newc hardlink groups;
     device nodes, FIFOs and sockets are skipped and reported, never created;
   - rejects absolute paths and `..` components; normalizes `./` and redundant
     `/`; validates symlink targets lexically so nothing escapes the extraction
     root; uses `O_NOFOLLOW` directory-fd traversal so existing symlinks are
     never followed; duplicate entries are last-wins and reported; setuid/setgid
     bits are stripped; file/directory modes and mtimes are preserved; size,
     entry-count and path limits are enforced.
2. **Merge stock entries with no-clobber.** Existing target directories and
   files are reused untouched; only missing entries are created with stock safe
   mode/mtime. Stock `init` is accepted only as the standard
   `/system/bin/init` symlink and only if the target lacks one. If a stock
   directory conflicts with an existing non-directory, that stock subtree is
   skipped and reported. Target parent components are opened with `O_NOFOLLOW`.
3. **Merge properties specially.** Stock `prop.default` values are merged
   into the generated target `prop.default` (never replacing it wholesale):
   - if the target `prop.default` exists as a regular file, stock
     `key=value` lines whose key is not already present (and not already seen
     from stock) are appended, skipping blanks/comments/`import` lines; a
     second run appends nothing. In addition, the two KeyMint patchlevel keys
     in `KEYMINT_PATCHLEVEL_OVERRIDES` (`ro.build.version.security_patch`
     -> `2026-11-01`, `ro.vendor.build.security_patch` -> `2026-07-01`)
     always replace existing generated or stale/empty values in place
     (missing keys are appended), regardless of stock values. Line endings
     and a missing final newline are preserved, a second run is
     byte-idempotent, and the report records `props_overridden` plus the
     `overrode N ...` note;
   - if the target `prop.default` is absent, stock `prop.default` is copied;
   - an existing `default.prop` is preserved; if absent and target
     `prop.default` is a regular generated file, `default.prop -> prop.default`
     is created.
4. **Apply the curated device overlay.** `recovery/root` is applied after the
   stock merge. Overlay files intentionally replace same-path normal
   stock/AOSP files, including the device-owned `system/etc/recovery.fstab`,
   `system/etc/twrp.flags` and top-level `init.recovery.*.rc` files. Overlay
   writes are atomic per file and skip rewriting when content/type/mode/mtime
   already match, so repeated runs leave the tree identical including mtimes.
5. **Populate boot HAL compatibility libraries (run 15).** After
   `_merge_overlay` and before deferred directory metadata,
   `_prepare_boot_compat()` copies byte-exact stock `system/lib64/libc++.so`
   and `system/lib64/libbase.so` into prepared
   `system/lib64/boot-compat/` (stock mode `0644`, stock mtime, atomic
   replace, `O_NOFOLLOW`). Both stock sources are validated first; a missing,
   non-regular, unreadable or empty library raises `PrepareError` before
   creating the compat directory. Repeated runs skip unchanged files (no
   inode/mode/mtime churn) and report `boot-compat
   (system/lib64/boot-compat): written=N unchanged=M`. No binary compat
   libraries are stored in `recovery/root/` (run 16 commits only the
   byte-exact stock SPRD boot wrapper binary under `system/bin/`).

### Protection policy

Stock merge **never overwrites or introduces**:

- `system/bin/recovery` (OrangeFox/TWRP-generated binary);
- `res` and everything under `res/` (recovery resources);
- `prop.default` and `default.prop` (handled specially as described above);
- `system/etc/recovery.fstab` and `system/etc/recovery.wipe`;
- `system/lib64/boot-compat` and its whole subtree (generated at prepare time
  from stock `libc++.so`/`libbase.so`);
- top-level `init.rc` and any top-level `init*.rc` that is not
  `init.recovery.*.rc`;
- top-level `init` unless it is the standard `/system/bin/init` symlink and
  the target lacks one;
- staging/generated root artifacts: `ramdisk-files.txt`,
  `ramdisk-files.sha256sum`, `ramdisk-files.*`, root `*.sha256sum`,
  `vendor-bootconfig.img`, `bootconfig`.

The **device overlay is still blocked from replacing**:

- `system/bin/recovery` (the generated recovery binary always wins);
- `system/lib64/boot-compat` and its whole subtree (future overlay cannot
  swap the stock compat libraries);
- `res` / `res/`;
- `prop.default` / `default.prop`;
- top-level `init` (AOSP-created symlink);
- top-level `init.rc` / non-recovery `init*.rc`;
- the staging/generated root artifacts listed above.

Normal no-clobber also means any stock path already present in the target
(for example AOSP-generated `init.recovery.*.rc` or pre-copied overlay files)
is skipped.

Prep-order notes: AOSP 12.1 creates `sdcard`/`tmp`, the `init` symlink,
`init.recovery.*.rc` copies, resets `res/`, copies `recovery_fstab`, symlinks
`default.prop`, then runs `BOARD_RECOVERY_IMAGE_PREPARE`. TWRP 12.1 also
auto-copies `recovery/root` into `TARGET_RECOVERY_ROOT_OUT` and writes
`ramdisk-files.txt` / `.sha256sum` before prepare; the merge script handles
both that order and AOSP 15/crDroid trees where `recovery/root` is not
auto-copied.

## Locked build configuration

### Product makefiles

- `AndroidProducts.mk` exposes `twrp_RMX3834.mk` and lunch choice
  `twrp_RMX3834-eng`.
- `twrp_RMX3834.mk` inherits `core_64_bit.mk`, `base.mk`, `gsi_keys.mk`,
  `emulated_storage.mk`, `virtual_ab_ota.mk`, the device tree's `device.mk`,
  `fox_RMX3834.mk` (`inherit-product-if-exists`) and
  `vendor/twrp/config/common.mk`. It sets:
  - `PRODUCT_DEVICE := RMX3834`
  - `PRODUCT_NAME := twrp_RMX3834` (must remain this so OrangeFox derives
    `FOX_DEVICE=RMX3834` from `TARGET_PRODUCT`)
  - `PRODUCT_BUILD_VENDOR_BOOT_IMAGE := true` (product variable; AOSP marks
    product variables readonly before `BoardConfig.mk` is evaluated, so this
    must live here rather than in `BoardConfig.mk`)
  - `PRODUCT_BRAND := realme`, `PRODUCT_MODEL := RMX3834`,
    `PRODUCT_MANUFACTURER := realme`, `PRODUCT_GMS_CLIENTID_BASE := android-oppo`
  - `PRODUCT_BUILD_PROP_OVERRIDES` for `TARGET_DEVICE="RMX3834"` and
    `PRODUCT_MODEL="RMX3834"`
  - `BUILD_FINGERPRINT` set to the stock fingerprint above.
- `device.mk`: `ENABLE_VIRTUAL_AB := true`,
  `PRODUCT_USE_DYNAMIC_PARTITIONS := true`; packages
  `android.hardware.health@2.1-impl`, `android.hardware.health@2.1-service`,
  `libion.recovery`, `android.hardware.fastboot@1.0-impl-mock`,
  `android.hardware.fastboot@1.0-impl-mock.recovery`, `fastbootd`.
- `fox_RMX3834.mk` (included by `twrp_RMX3834.mk` and `BoardConfig.mk`) does
  not alter `PRODUCT_NAME`. It sets OrangeFox UI/behavior:
  `OF_SCREEN_W := 720`, `OF_SCREEN_H := 1600`, `OF_STATUS_H := 72`,
  `OF_STATUS_INDENT_LEFT := 48`, `OF_STATUS_INDENT_RIGHT := 48`,
  `OF_CLOCK_POS := 2`, `OF_ALLOW_DISABLE_NAVBAR := 0`, `OF_HIDE_NOTCH := 1`,
  `OF_DONT_PATCH_ENCRYPTED_DEVICE := 1`,
  `OF_NO_TREBLE_COMPATIBILITY_CHECK := 1`,
  `OF_QUICK_BACKUP_LIST := /boot;/data;/vendor_boot;`,
  `OF_OPTIONS_LIST_NUM := 8`.
- `vendorsetup.sh` exports:
  ```bash
  export FOX_BUILD_DEVICE=RMX3834
  export FOX_AB_DEVICE=1
  export FOX_VIRTUAL_AB_DEVICE=1
  export FOX_VENDOR_BOOT_RECOVERY=1
  export FOX_VANILLA_BUILD=1
  ```
- `system.prop` carries platform identity (`ro.board.platform=ums9230`,
  `ro.hardware=ums9230_hulk`, `ro.vndk.version=33`,
  `ro.product.first_api_level=33`), display (`ro.sf.lcd_density=320`,
  `ro.minui.pixel_format=RGBX_8888`, recovery UI margins/dropscreen), stock USB
  recovery properties (`sys.usb.controller=musb-hdrc.0.auto`,
  `ro.recovery.usb.vid=18D1`, adb PID `D001`, fastboot PID `4EE0`), and
  dynamic-partition/virtual-A/B flags. Stock `prop.default` has no
  `ro.crypto.*` keys; FBE/metadata parameters come from the stock
  `recovery.fstab`. Run-11 normal-recovery hardware testing reached the
  OrangeFox UI with DRM rendering but stalled at decryption; run-12
  normal-recovery hardware testing reached the UI and started
  VINTF/`keystore2`/KeyMint 2.0, but `/data` decryption failed with KeyMint
  `ErrorCode(-33)` `INVALID_KEY_BLOB` (stale/empty recovery patchlevel
  properties versus stock `2026-05-01`), and gatekeeper Trusty `err=110`
  remains unresolved. Run-13 was built and hardware-tested: UI reached,
  patchlevel-format warning gone and KeyMint started, but `/data` metadata
  decrypt still failed with `ErrorCode(-33)` `INVALID_KEY_BLOB` because the
  installed Android 17 keyblob requires higher OS/vendor patchlevels. Run-14
  overrides `ro.build.version.security_patch=2026-11-01` and
  `ro.vendor.build.security_patch=2026-07-01` during the ramdisk property
  merge and was built and hardware-tested: the KeyMint keyblob upgrade
  succeeded with zero `-33` errors, but `/data` mount then waited in
  `cp_needsCheckpoint()` on HIDL `IBootControl` while the lazy `boot-hal-1-2`
  service crash-looped on missing `__libcpp_verbose_abort`. Run-15 added the
  per-service stock boot-compat library directory and the `boot-hal-1-2` rc;
  run-15 hardware showed those compat libs load, but the AOSP wrapper
  rejected the stock SPRD descriptor and the live hwservice label was empty.
  Run-16 adds the stock SPRD HIDL wrapper, `/system/lib64/hw` to the service
  `LD_LIBRARY_PATH` and the one-line `vendor_hwservice_contexts` label, and
  awaits build/hardware testing. `/data` decryption has not yet been
  achieved; gatekeeper `err=110` is a separate unresolved issue caused by the
  missing userspace TAM loader (stock `vendor.tsupplicant`/
  `com.android.trusty.tamanager`) uploading dynamic TA
  `com.android.trusty.gatekeeper` from `/odm/firmware/gatekeeper.elf` despite
  `/odm` mounting at 19.032 (dm-4, before the first TA request at 23.740);
  the HAL ignores the failed constructor and still registers
  `IGatekeeper/default`. Gatekeeper did not block run-14 metadata key
  retrieval/keyblob upgrade/call to mount metadata-encrypted `/data`; run-16
  leaves gatekeeper unchanged.

### Recovery build shape (`BoardConfig.mk`)

`BoardConfig.mk` branches on `TARGET_PRODUCT`:

```make
ifeq ($(TARGET_PRODUCT),twrp_RMX3834)
    TARGET_NO_KERNEL := true
else
    # Future crDroid Android 17 full-ROM product: kernel-backed build.
    TARGET_NO_KERNEL := false
endif
```

`PRODUCT_BUILD_VENDOR_BOOT_IMAGE := true` is set in `twrp_RMX3834.mk`
(product makefile), not in `BoardConfig.mk`: AOSP marks product variables
readonly before `BoardConfig.mk` runs, so assigning it there fails at lunch.
`BoardConfig.mk` keeps the `TARGET_PRODUCT` branch for `TARGET_NO_KERNEL` and
the vendor_boot image/header variables.

- Recovery product `twrp_RMX3834`: `TARGET_NO_KERNEL := true` from the
  `BoardConfig.mk` branch and `PRODUCT_BUILD_VENDOR_BOOT_IMAGE := true` from
  `twrp_RMX3834.mk`; **no** `BOARD_RECOVERYIMAGE_PARTITION_SIZE`, build target
  `vendorbootimage` (not `recoveryimage`). Also
  `TARGET_NO_RECOVERY := true`, `TW_HAS_NO_RECOVERY_PARTITION := true`,
  `TW_EXCLUDE_NANO := true`.
- `BOARD_VENDOR_BOOTIMAGE_PARTITION_SIZE := 104857600`.
- Common build flags: `BUILD_BROKEN_DUP_RULES := true`,
  `ALLOW_MISSING_DEPENDENCIES := true`.
- Architecture: arm64 primary (`armv8-a`, runtime `cortex-a75`) plus arm
  secondary (`armv7-a-neon`, runtime `cortex-a55`), 64-bit binder/apps.
- Platform identity: `TARGET_BOOTLOADER_BOARD_NAME := ums9230_hulk`,
  `TARGET_BOARD_PLATFORM := ums9230`, `TARGET_OTA_ASSERT_DEVICE := RMX3834`,
  `TARGET_NO_BOOTLOADER := true`.
- `AB_OTA_UPDATER := true` with A/B partitions `boot`, `dtbo`, `init_boot`,
  `odm`, `product`, `system`, `system_ext`, `vbmeta`, `vbmeta_odm`,
  `vbmeta_product`, `vbmeta_system`, `vbmeta_system_ext`, `vbmeta_vendor`,
  `vendor`, `vendor_boot`, `vendor_dlkm`.
- Boot header v4 configuration:

  | Variable | Value |
  | --- | --- |
  | `BOARD_BOOT_HEADER_VERSION` | `4` |
  | `BOARD_KERNEL_PAGESIZE` | `4096` |
  | `BOARD_USES_GENERIC_KERNEL_IMAGE` | `true` |
  | `BOARD_EXCLUDE_KERNEL_FROM_RECOVERY_IMAGE` | `true` |
  | `BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT` | `true` |
  | `BOARD_INCLUDE_RECOVERY_RAMDISK_IN_VENDOR_BOOT` | `true` |
  | `BOARD_RAMDISK_USE_LZ4` | `true` |
  | `BOARD_INCLUDE_DTB_IN_BOOTIMG` | `true` |
  | `BOARD_KERNEL_BASE` | `0x00000000` |
  | `BOARD_KERNEL_OFFSET` | `0x00008000` |
  | `BOARD_RAMDISK_OFFSET` | `0x05400000` |
  | `BOARD_TAGS_OFFSET` | `0x00000100` |
  | `BOARD_DTB_OFFSET` | `0x01f00000` |
  | `BOARD_KERNEL_CMDLINE` | `console=ttyS1,115200n8` |
  | `BOARD_BOOTCONFIG` | `androidboot.hardware=ums9230_hulk androidboot.dtbo_idx=0` |
  | `BOARD_PREBUILT_DTBIMAGE_DIR` | `$(DEVICE_PATH)/prebuilt/dtb` |

  `BOARD_MKBOOTIMG_ARGS` has no manual `--dtb`, `--vendor_cmdline` or
  `--pagesize`; AOSP adds those from the variables above. It does pass
  `--header_version $(BOARD_BOOT_HEADER_VERSION)` and the four load offsets
  (`--kernel_offset`, `--ramdisk_offset`, `--tags_offset`, `--dtb_offset`),
  because AOSP 12.1's vendor_boot rule does not forward them; without
  `--header_version 4`, `mkbootimg` rejects the RECOVERY fragment arguments.
  Do not manually append `bootconfig` to the cmdline; AOSP appends it when
  `BOARD_BOOTCONFIG` is non-empty. See
  [Device-pending verification](#device-pending-verification) for the stock
  duplicate `bootconfig` observation.

- With MOVE+INCLUDE, the header-v4 image has a **4-byte empty PLATFORM
  `vendor_ramdisk00` fragment** plus a separate **RECOVERY fragment**
  (`vendor_ramdisk01`, fragment name `recovery`, type `0x2`) carrying the
  merged stock ramdisk and OrangeFox overlay.
- Dynamic super configuration (AOSP 12.1 variable names):
  - `BOARD_SUPER_PARTITION_SIZE := 8388608000` (matches stock super size)
  - `BOARD_SUPER_PARTITION_GROUPS := group_unisoc_a`
  - `BOARD_GROUP_UNISOC_A_PARTITION_LIST := system system_ext vendor odm product vendor_dlkm`
    (six partitions)
  - `BOARD_GROUP_UNISOC_A_SIZE := 8384413696` (matches stock super metadata
    and leaves 4,194,304 bytes = 4 MiB metadata margin)
  - `system_dlkm` is deliberately excluded from the `fox_12.1` super group
    because AOSP 12.1 rejects it in the valid super partition list. It remains
    in the stock recovery fstab/flags; future AOSP 15/crDroid work can include
    it.
- Partition sizes reserved for future full-ROM reuse (from stock
  `partition.xml`):

  | Variable | Value |
  | --- | ---: |
  | `BOARD_BOOTIMAGE_PARTITION_SIZE` | `67108864` (64 MiB) |
  | `BOARD_INIT_BOOT_IMAGE_PARTITION_SIZE` | `8388608` (8 MiB) |
  | `BOARD_VENDOR_BOOTIMAGE_PARTITION_SIZE` | `104857600` (100 MiB) |
  | `BOARD_DTBOIMG_PARTITION_SIZE` | `8388608` (8 MiB) |

- Filesystems/copy-out: `BOARD_HAS_LARGE_FILESYSTEM := true`,
  `BOARD_FLASH_BLOCK_SIZE := 262144`,
  `BOARD_USES_METADATA_PARTITION := true`,
  `TARGET_USERIMAGES_USE_EXT4 := true`, `TARGET_USERIMAGES_USE_F2FS := true`,
  `TARGET_USES_MKE2FS := true`, userdata `f2fs`, every logical image type
  `erofs`, `BOARD_USES_VENDOR_DLKM := true`, and
  `TARGET_COPY_OUT_SYSTEM/SYSTEM_EXT/VENDOR/PRODUCT/ODM/VENDOR_DLKM/SYSTEM_DLKM`
  set to the matching partition names.
- Recovery/TWRP configuration:
  - `TARGET_RECOVERY_FSTAB := $(DEVICE_PATH)/recovery/root/system/etc/recovery.fstab`
  - `TARGET_RECOVERY_FLAGS := $(DEVICE_PATH)/recovery/root/system/etc/twrp.flags`
  - `TARGET_RECOVERY_PIXEL_FORMAT := "RGBX_8888"`,
    `TARGET_SCREEN_DENSITY := 320`, `TW_THEME := portrait_hdpi`
  - `TW_USE_TOOLBOX := true`, `TW_INCLUDE_REPACKTOOLS := true`,
    `TW_INCLUDE_RESETPROP := true`, `TW_INCLUDE_LIBRESETPROP := true`,
    `TW_EXCLUDE_TWRPAPP := true`, `TW_EXCLUDE_APEX := true`,
    `TW_EXCLUDE_NANO := true`
  - `TW_INCLUDE_CRYPTO := true`, `TW_INCLUDE_CRYPTO_FBE := true`,
    `TW_USE_FSCRYPT_POLICY := 2`, `TW_INCLUDE_FBE_METADATA_DECRYPT := true`
  - `TW_BRIGHTNESS_PATH := "/sys/class/backlight/sprd_backlight/brightness"`,
    `TW_MAX_BRIGHTNESS := 4095`, `TW_DEFAULT_BRIGHTNESS := 1024`,
    `TW_INPUT_BLACKLIST := "hbtp_vm"`
  - `TWRP_INCLUDE_LOGCAT := true`, `TARGET_USES_LOGD := true`
  - `TW_USE_LEGACY_BATTERY_SERVICES := true` (see battery reporting below)

**Battery reporting:** Recovery lacks a registered
`android.hardware.health@2.0::IHealth` service (logcat shows clients waiting
for the unregistered health HAL), so `GetBatteryInfo()` cannot report capacity.
`BoardConfig.mk` enables `TW_USE_LEGACY_BATTERY_SERVICES := true`, which makes
the monitor read `/sys/class/power_supply/battery/capacity` and `status`
directly. Observed on-device sysfs: `battery/capacity=9`,
`battery/status=Charging`, `battery/health=Good`; the legacy read path handles
values through `100` (three digits fit the 4-byte buffer). Do not set
`TW_CUSTOM_BATTERY_PATH`: `sc27xx-fgu/capacity` reports tenths of a percent
(`93` = 9.3%), not percent. Recovery UI battery display after this
configuration change is **not yet hardware-tested**.

### AVB and signing

Stock signing private keys are unavailable. `BoardConfig.mk` enables AVB with
the AOSP **test key** as a transparent build-time placeholder only:

```make
BOARD_AVB_ENABLE := true
BOARD_AVB_ALGORITHM := SHA256_RSA4096
BOARD_AVB_KEY_PATH := external/avb/test/data/testkey_rsa4096.pem
BOARD_AVB_VENDOR_BOOT_ALGORITHM := SHA256_RSA4096
BOARD_AVB_VENDOR_BOOT_KEY_PATH := external/avb/test/data/testkey_rsa4096.pem
BOARD_AVB_VENDOR_BOOTIMAGE_KEY_PATH := external/avb/test/data/testkey_rsa4096.pem
BOARD_AVB_ROLLBACK_INDEX := 0
BOARD_AVB_VENDOR_BOOT_ROLLBACK_INDEX := 0
BOARD_AVB_VENDOR_BOOT_ROLLBACK_INDEX_LOCATION := 0
```

- Both `BOARD_AVB_VENDOR_BOOT_KEY_PATH` (chained args) and
  `BOARD_AVB_VENDOR_BOOTIMAGE_KEY_PATH` (image dependency) are set
  consistently because AOSP 12.1 references both.
- The test key is **not** a stock key; no fake stock keys are generated or
  claimed. Resulting images are not signed with stock keys.
- Alternative unsigned/hash-only footer behavior (for example enabling AVB
  without per-partition key paths) is an AOSP-version-dependent option and has
  not been verified for AOSP 12.1/15 or this device; it is not claimed here.
- Bootloader acceptance, vbmeta chain verification, AVB/verity behavior and
  flashing safety on RMX3834 are **unverified on physical hardware**.
- Stock AVB baseline for future work: top-level key SHA-1
  `30f6c776274159f5725419b959f8ff18897e1135` (private key unavailable); stock
  chains include boot@1, dtbo@6, init_boot@8, vendor_boot@18 plus
  vbmeta_system/vendor/product/odm/system_ext.

## Building OrangeFox

### Local / AOSP source tree

1. Sync OrangeFox `fox_12.1` (R12.0) sources and place this tree at
   `device/realme/RMX3834`.
2. Build from the source root:
   ```bash
   source build/envsetup.sh
   lunch twrp_RMX3834-eng
   mka adbd vendorbootimage -j"$(nproc)"
   ```
   Sourcing `build/envsetup.sh` picks up `vendorsetup.sh`, which exports
   `FOX_BUILD_DEVICE=RMX3834`, `FOX_AB_DEVICE=1`,
   `FOX_VIRTUAL_AB_DEVICE=1`, `FOX_VENDOR_BOOT_RECOVERY=1` and
   `FOX_VANILLA_BUILD=1`. The CI build script (`ci/build_orangefox.sh`)
additionally exports
   `ALLOW_MISSING_DEPENDENCIES=true`, `LC_ALL=C`, `LANG=C`; it exports
   `OF_DEFAULT_KEYMASTER_VERSION` and `FOX_REFERENCE_VENDOR_BOOT_IMAGE` only
   when provided non-empty.
3. The recovery build target is `vendorbootimage`, **not** `recoveryimage`.
   Expected outputs under `out/target/product/RMX3834/` include
   `vendor_boot.img`; if OrangeFox tooling produces them, the CI build also
   collects `OrangeFox*.img`, `OrangeFox*.zip` and `OrangeFox*.md5`.

OrangeFox v4 ZIP installer behavior (documented upstream defaults, not yet
verified on RMX3834): `FOX_INSTALLER_VENDOR_BOOT_RAMDISK_INSTALL` defaults to 1
for header v4, so a v4 ZIP replaces only the vendor_boot recovery ramdisk;
`FOX_RECOVERY_VENDOR_BOOT_PARTITION` defaults to
`/dev/block/by-name/vendor_boot`. Setting the installer variable to 0 forces
whole-image flashing and is unsafe here. See
[Critical flashing warning](#critical-flashing-warning).

Full AOSP builds are heavy: OrangeFox documents at least 45 GB free disk for a
sync and recommends a 300 GB / 32 GB RAM build environment (the GitLab CI
build enforces a 45 GiB free-disk floor and fails closed; the manual
`build-orangefox` job targets the Premium/Ultimate
`saas-linux-xlarge-amd64` hosted runner with 200 GB storage). The local maintainer
host has no `make`, `gcc`, `mkbootfs` or `mkfs.erofs`, so no local AOSP build
was run; the historical manual GitHub Actions build did succeed on
`ubuntu-latest` (see [GitLab CI](#gitlab-ci)).

## Critical flashing warning

**Do not flash the whole built `vendor_boot.img` (or any `OrangeFox*.img`
containing it) as-is.**

- Stock `vendor_boot_a` and `vendor_boot_b` each contain a single ~36 MB
  **PLATFORM** vendor ramdisk fragment holding the stock vendor/recovery
  resources and kernel modules (slot a `vendor_ramdisk00`: 36,105,869 bytes;
  they have no RECOVERY fragment and the two slots differ).
- A `fox_12.1` header-v4 build with
  `BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT=true` and
  `BOARD_INCLUDE_RECOVERY_RAMDISK_IN_VENDOR_BOOT=true` produces a **4-byte
  empty PLATFORM fragment** plus a separate RECOVERY fragment
  (`vendor_ramdisk01`, name `recovery`, type `0x2`).
- The completed historical GitHub Actions CI run
  [51742999219](https://github.com/erm47/android_device_realme_RMX3834/actions/runs/51742999219)
  confirms this: its `vendor_boot.img` and
  `OrangeFox-R12.0-Unofficial-RMX3834.img` (both 104,857,600 bytes, SHA-256
  `fec7b0e80eade0dd3fb15ed2f39790fd2619cc6a4481b293a4dfbb4905b1fb84`) contain
  a 4-byte empty PLATFORM fragment at offset 0 and a 38,017,250-byte RECOVERY
  fragment at offset 4 (`recovery`). Because reference repack was skipped
  (no reference vendor_boot was supplied), the artifact contains neither
  `DO_NOT_FLASH_WHOLE.txt` nor `REFERENCE_MERGE_VERIFIED.txt`; the absence of
  `DO_NOT_FLASH_WHOLE.txt` does **not** make whole-image flashing safe.
  `DEPLOYMENT-CAUTION.txt` is present in the artifact.
- Flashing the whole built image overwrites the stock PLATFORM fragment and
  may remove the vendor resources/modules needed for normal boot and
  rollback.

Safe deployment options (none validated on physical RMX3834):

1. **OrangeFox v4 ZIP ramdisk-only install.** Because
   `FOX_INSTALLER_VENDOR_BOOT_RAMDISK_INSTALL` defaults to 1 for header v4,
   the ZIP installer is intended to replace only the vendor_boot recovery
   ramdisk rather than flashing the whole image. The CI run's
   `OrangeFox-R12.0-Unofficial-RMX3834.zip` (84 MB, containing `recovery.img`
   104,857,600 bytes, `vendor_ramdisk_recovery.cpio` 38,017,250 bytes,
   `magiskboot`, installer scripts, and supporting ZIPs) is built for this
   route, but it has **not** been flashed or tested on an RMX3834 device.
2. **`FOX_REFERENCE_VENDOR_BOOT_IMAGE` pointed at a stock `vendor_boot`.**
   The intended behavior is to repack only the built recovery ramdisk into a
   reference stock `vendor_boot`, preserving the stock PLATFORM fragment, with
   a partition-size check. **Caveat:** `OrangeFox_A12.sh
   process_reference_vendor_boot_image()` only replaces a recovery fragment
   that already exists in the reference image. Stock RMX3834 `vendor_boot_a/b`
   unpack to a single PLATFORM file and have no recovery fragment, so the
   repack silently does nothing for a PLATFORM-only stock reference. The
   GitLab CI build (`ci/build_orangefox.sh`) therefore fails closed when
   PLATFORM is still empty and writes `DO_NOT_FLASH_WHOLE.txt`. The current
   OrangeFox repack cannot preserve the stock PLATFORM from these stock
   images.

Before any flashing:

- Verify stock `vendor_boot_a` **and** `vendor_boot_b` backups and their
  checksums first (do not assume the slots are identical).
- Inspect any built image with `unpack_bootimg` and `avbtool`.
- Review CI artifact markers:
  - `DO_NOT_FLASH_WHOLE.txt` present -> do not whole-flash any image;
  - `REFERENCE_MERGE_UNVERIFIED.txt` present -> reference merge could not be
    verified;
  - `REFERENCE_MERGE_VERIFIED.txt` is only written when the built image has a
    non-empty PLATFORM (>4 bytes) **and** a non-empty RECOVERY (>4 bytes)
    fragment; do not expect stock PLATFORM-only references to produce it;
  - `DEPLOYMENT-CAUTION.txt` repeats these cautions in the uploaded artifact.
- AVB signing uses the AOSP test key as a placeholder (or unsigned/hash-only
  in other configurations), not stock keys. The built image has an AVB hash
  footer with `SHA256_RSA4096`, test public key SHA-1
  `2597c218aae470a130f61162feaae70afd97f011`, and rollback index 0; stock
  private keys are unavailable and bootloader acceptance on RMX3834 is
  unverified.

## Run-7 diagnostic build

Run-7 adds a diagnostic payload to the recovery ramdisk for hardware bring-up:

- `BOARD_KERNEL_CMDLINE` includes `ignore_loglevel` (LK key-dedup merge appends
  it; the DTB `loglevel=1` remains), enabling verbose console/pstore logging.
- The early `rmx3834-diag` service (`seclabel u:r:recovery:s0`) runs
  `recovery/root/system/bin/rmx3834-diag.sh` and snapshots boot state to raw
  `misc` slot `0x20000`, plus a heartbeat ring at `0x40000`/`0x60000`. Each
  region is at most 128 KiB and is framed by `RMX3834_DIAG_BEGIN` /
  `RMX3834_DIAG_END`; stock `misc` data at `0x800`/`0x8000` is untouched.
- GitLab CI (`ci/build_orangefox.sh`) runs `tools/verify_diag_image.py`
  against the built image and writes
  `DIAG_PAYLOAD_VERIFIED.txt`; see the run-7 build result below.

### Run-7 build result (52072117086)

Historical GitHub Actions run-7 build `52072117086` (commit `4afbb04`)
completed `2026-12-27T07:58:10Z`. The build step succeeded and artifact
`OrangeFox-RMX3834-fox_12.1-run-7-1` was uploaded (ZIP SHA-256
`b9f37c3d5e8dd262f057376abbea38ee8cc5876fadac289695737ba9df3e9167`; extracted
artifact ready at `/opt/rmx3834/rmx3834-artifacts/run-7/extracted/`).

- `vendor_boot.img` and `OrangeFox-R12.0-Unofficial-RMX3834.img` SHA-256
  `e8de50f1a01ff20b42f35218b46b304680f7bae6c8181932f4e9d098da98b40f`;
  `OrangeFox-R12.0-Unofficial-RMX3834.zip` SHA-256
  `ecc87b1eee21c45d3ddba6a5b7fbfa097c4c7e1adf92394c365d02b89fe82837`.
- Header: vendor_boot v4, page 4096, header_size 2128, cmdline
  `console=ttyS1,115200n8 ignore_loglevel bootconfig`; fragments PLATFORM(1)
  4 B + RECOVERY(2) 38,027,363 B named `recovery`. Decompressed CPIO:
  93,882,880 B; `system/bin/rmx3834-diag.sh` mode 0755, size 8478 B. The ZIP
  inner `vendor_ramdisk_recovery.cpio` SHA-256
  `fc1b63cfe080b7217755d09448f23b7fb50a5fad1fe2a28a041d615d0db4d42f`
  matches the RECOVERY fragment.
- Former GitHub Actions CI step `Verify run-7 diagnostic payload in
  vendor_boot.img` failed only
  because `tools/verify_diag_image.py` wrongly expected `sbin/recovery`
  instead of `system/bin/recovery` (a verifier path bug, not a build/payload
  failure). The bug is fixed in `tools/verify_diag_image.py` and
  `tests/test_verify_diag_image.py`; the local fixed verifier passes 9/9 with
  summary at
  `/opt/rmx3834/rmx3834-artifacts/run-7/extracted/DIAG_PAYLOAD_VERIFIED.txt`.
- Run-7 build succeeded and was later tested on RMX3834 hardware; see the
  findings below.

### Run-7 hardware findings

Run-7 was booted on physical RMX3834 hardware after the stock-repack
confirmation. Observed results:

- **Userspace is alive.** The OrangeFox-built run-7 image progresses into
  recovery userspace rather than freezing before init.
- **Display/DRM fails with `-22` (`-EINVAL`).** `sprd-drm` exposes no
  `mode_properties` connector property, so upstream `graphics_drm.cpp` keeps
  the multi-LM default instead of learning a single-LM topology, and its
  immutable `zpos` plane property rejects the unconditional zpos write with
  `-EINVAL`. This is the audited basis for the run-8 DRM patch.
- **USB configfs gadget is bound, but `adbd` keeps restarting.** The configfs
  gadget `g1` is bound to `musb-hdrc.1.auto`, and `adbd` restarts repeatedly
  rather than staying up for ADB/sideload. This corrects the earlier
  assumption that RMX3834 used `musb-hdrc.0.auto`: the stock
  `sys.usb.controller` property still says `.0.auto`, but the actual UDC seen
  on run-7 hardware is `.1.auto`, matching gopartner's controller. The rest of
  gopartner's board rc is still not copied blindly.
- **`pstore` is empty.** No persistent kernel last-kmsg/ramoops log was
  available after the run; run-8 adds independent `misc` klog/adbd slots so
  early dmesg and adbd state are captured without pstore.

**Hardware confirmation (2026-12-27):** Repacked stock `vendor_boot` boots
recovery on RMX3834. Locally, `unpack_bootimg` -> `mkbootimg` with the
preserved stock VBMeta/footer reproduced stock `vendor_boot_b` and
`vendor_boot_a` byte-for-byte (SHA-256
`dda9db71cd20ce3379571a741611806243f3bcba6270ac1f2345a90597880fb6` for b,
`b8fc5aa9c2d6fccc610c8ccd777154471a32f4ade3255860b6ab24ac785b13c2` for a).
The local stock repack is byte-identical to stock and the repack tooling is
cleared; this does **not** prove the freeze root cause. Run-7 was subsequently
tested on hardware and reached userspace, with the remaining failures isolated
to DRM display (`-EINVAL`) and restarting `adbd`; run-8 targeted those findings
and run-10 confirmed the DRM startup fix while exposing the failures addressed
by run-11. Built images remain diagnostic-only.

## Run-8 graphics DRM patch and diagnostics

Run-8 responds to the run-7 hardware findings. Run-10 hardware testing
confirmed the run-8 DRM startup fixes (single-LM fallback and immutable
`zpos` skip), but exposed the blanked-fastboot `-22` failure and
normal-recovery VINTF/SELinux/init/ueventd failures addressed by run-11
(see
[Run-11 VINTF, SELinux/init, ueventd and DRM guard](#run-11-vintf-selinuxinit-ueventd-and-drm-guard)).

### Audited `graphics_drm.cpp` patch

- `tools/patch_graphics_drm.py` patches upstream OrangeFox `fox_12.1`
  `bootable/recovery/minuitwrp/graphics_drm.cpp` in place in CI; it is not a
  device-tree override, `issue_atomic/` remains empty, and the legacy RMX3760
  `issue_atomic/graphics_drm.cpp` is not copied or applied.
- The patch adds `plane_prop_takes()` using `DRM_MODE_PROP_IMMUTABLE`/range
  flags, skips the `zpos` atomic write when the property is immutable, tracks
  `has_mode_properties` and sets `number_of_lms = 1` when `sprd-drm` exposes no
  `mode_properties` connector property, moves the plane-count check after
  connector discovery, and logs the selected LM count and first plane id.
- The GitLab CI build step `Apply audited RMX3834 run-8 graphics_drm.cpp
  patch` (in `ci/build_orangefox.sh`) resolves `tools/patch_graphics_drm.py`
  from the repository or checked-out device tree,
  records SHA-256 before/after, runs `python3 "$patch_tool" "$upstream"`,
  requires the patched markers (`plane_prop_takes`, `DRM_MODE_PROP_IMMUTABLE`,
  `has_mode_properties`, `number_of_lms = 1`), rejects the old unconditional
  zpos-add pattern, and writes `artifacts/GRAPHICS_DRM_PATCHED.txt`. It still
  warns if a legacy `issue_atomic/graphics_drm.cpp` exists, without copying it.
- The patch tool supports `--check` and is covered by the static validator;
  run-10 confirmed the run-8 startup path. Run-11 normal-recovery hardware
  testing reached the OrangeFox splash/UI with DRM rendering, but the run-11
  blank-state guard's fastboot path still has no hardware confirmation: the
  existing fastboot-path log (built Mon Dec 28 10:09:15 2026, with
  `update_plane_fb -22` and janky touch/theme/vibrator) is from the run-10
  build. Run-10 tested the run-8 DRM startup fixes, not the run-11 guard.

### Expanded diagnostic payload

- `recovery/root/system/bin/rmx3834-diag.sh` keeps slots `0x20000` (boot) and
  `0x40000`/`0x60000` (heartbeat ring), and adds:
  - `0x80000` — `kind=klog` early full dmesg;
  - `0xA0000` — `kind=adbd` early adbd snapshot (`logcat -d`, adbd process,
    full/targeted getprop, USB/UDC state);
  - `0xC0000` — `kind=adbd-late seq=0` (~20 s adbd snapshot);
  - `0xE0000` — `kind=adbd-late seq=1` (~90 s adbd snapshot).
- Each slot is bounded to 131072 bytes (128 KiB) and written block-aligned via
  `dd conv=notrunc,fsync`; stock `misc` data at `0x800`/`0x8000` is untouched.
- Diagnostics fixes: full `getprop` plus a targeted regex without the stale
  `^[^=]*$` pattern, adbd process capture, `logcat -d`, targeted dmesg, and
  `/sys/class/udc` state without the nonexistent
  `/config/usb_gadget/g1/state` path.
- GitLab CI build step `Verify run-8 diagnostic payload in vendor_boot.img`
  (in `ci/build_orangefox.sh`) runs `tools/verify_diag_image.py` against the
  built image and writes
  `DIAG_PAYLOAD_VERIFIED.txt`. The payload is diagnostic-only; the recorded
  run-11 hardware test used live logs under
  `/opt/rmx3834/rmx3834-artifacts/run-11/live`, so `misc` slot capture
  remains unverified.

These whole `vendor_boot.img` images remain **diagnostic-only**. Do not flash
them whole; no flashing commands are provided.

## Run-11 VINTF, SELinux/init, ueventd and DRM guard

Run-11 targets the run-10 normal-recovery failures recorded in
`recovery/OVERLAY_AUDIT.md` section 14 and the fastboot-path DRM failure in
`recovery/DRM_UI_AUDIT.md`. Run-11 was built on GitLab CI and tested on
RMX3834 normal-recovery hardware; run-12 built on these overlay checks and
addressed the failures observed in that run-11 test; run-13 fixed the
patchlevel-format warning but exposed the newer installed-Android-17 keyblob
mismatch; run-14 aligned the recovery props with that keyblob and was built
and hardware-tested (KeyMint `-33` resolved, exposing the boot HAL
`__libcpp_verbose_abort` pre-UI blocker); run-15 was built and hardware-tested
(boot-compat libs loaded, but the AOSP wrapper rejected the stock SPRD
descriptor and the hwservice label was missing), and run-16 targets those
two failures.

### Run-11 build and hardware results

- **Pushed commits / GitLab CI:** `bd4dbce`, `7ea9263` and `34c65fd` were
  pushed to GitLab `origin/orangefox`. Pipeline `3258401560` / build job
  `19376042905` succeeded on `saas-linux-xlarge-amd64` at commit `34c65fd`.
  Artifact `OrangeFox-RMX3834-fox_12.1-run-11-1-artifacts.zip` was downloaded
  and verified under `/opt/rmx3834/rmx3834-artifacts/run-11/`; its
  `BUILD_SUMMARY.txt` records commit `34c65fd`, `run_number: 11`, job
  `19376042905` and pipeline `3258401560`.
- **Normal-recovery hardware test:** live logs are under
  `/opt/rmx3834/rmx3834-artifacts/run-11/live/`; the `recovery.log` header
  says built Tue Dec 29 04:51:35 2026, pid 290. Run-11 reached the OrangeFox
  splash/UI with DRM rendering, then stalled at decryption with `Using
  additional fstab for decryption /etc/additional.fstab`. Logcat shows the
  failures run-12 then addressed: the keymint loader failure (`__buffer_bound_check`
  plus rootfs `/system/etc/ld.config.txt` `getattr` denial), the gatekeeper
  Trusty timeout (`com.android.trusty.gatekeeper`, `err=110`, though the HAL
  still registers `IGatekeeper/default`), and the boot AIDL services
  crash-looping on missing
  `__libcpp_verbose_abort`. Run-12 targeted these failures and was then
  hardware-tested (see [Run-12](#run-12-linker-config-service-environmentselinux-and-boot-aidl-repair)).
- **Fastboot path:** the run-11 blank-state guard's fastboot path still has
  no hardware confirmation. The existing fastboot-path log (built Mon Dec 28
  10:09:15 2026, with `update_plane_fb -22` and janky touch/theme/vibrator)
  is from the run-10 build; run-10 tested the run-8 DRM startup fixes.

### What changed

- **VINTF:** adds `vendor/etc/vintf/manifest.xml` (`version="1.0"`,
  `type="device"`) declaring AIDL `android.hardware.boot.IBootControl/default`
  and `vendor.sprd.hardware.boot.IUniBootControl/default`; adds legacy
  `system/manifest.xml` (`version="1.0"`, `type="framework"`) declaring
  `android.system.keystore2.IKeystoreService/default` via `<interface>` tags;
  adds an empty `vendor/etc/vintf/manifest/android.hardware.boot@1.1.xml`
  override. All overlay manifests stay within built libvintf meta-version
  <= 4.0; no duplicate/conflicting boot fragments or 8.0 manifests are
  introduced.
- **SELinux/init:** `vendor_file_contexts` labels `tee_rpc` (`tee_exec`),
  `.trusty` Gatekeeper/KeyMint (`hal_*_default_exec`) and
  `/dev/trusty-ipc-dev0` (`tee_device`); `vendor_service_contexts` maps the
  Trusty AIDL provider and both boot AIDL services to `recovery_service`.
  `init.recovery.common.rc` sets `seclabel u:r:recovery:s0` on
  `create_splloader_dual_slot_byname_path`/`rmx3834-diag` and adds the targeted
  restorecon block in `on post-fs-data`; no `restorecon_recursive` covers
  `/system/bin`, `/system/bin/hw` or `/vendor/bin/hw`. The Trusty rc and both
  boot AIDL rc overrides under `system/etc/init/` use
  `seclabel u:r:recovery:s0` and the expected `interface aidl` lines. No stock
  sepolicy replacement/merge is overlaid.
- **ueventd:** `vendor/etc/ueventd.rc` comments out both `Operator_Bin` lines
  and rewrites the five `/sys/class/modem/*` entries into valid 5-token form.
- **DRM:** `tools/patch_graphics_drm.py` keeps all run-8 transforms and adds
  the audited `update_plane_fb()` blank-state guard
  (`if (current_blank_state) return;`), covered in
  `tests/test_patch_graphics_drm.py`; rationale is in
  `recovery/DRM_UI_AUDIT.md`.
- **Flashlight:** `fox_RMX3834.mk` sets `OF_FLASHLIGHT_ENABLE := 1` and
  `OF_FL_PATH1 := /sys/devices/virtual/misc/sprd_flash/test`;
  `tools/patch_flashlight.py` patches upstream `gui/action.cpp` so the marker
  path writes the user-verified raw SPRD node protocol (`"0x0012\n"` on,
  `"0x0013\n"` off) using `of_flash_on` (see
  [RMX3834 flashlight raw SPRD node patch](#rmx3834-flashlight-raw-sprd-node-patch)).
- **Validation/CI:** `ci/validate_static.py` enforces all of the above
  fail-closed (the validator now has 144 checks total including run-12,
  run-14, run-15, run-16, battery, flashlight, fastboot health service,
  fastboot UDC retry and theme patch wiring);
  `ci/build_orangefox.sh` also requires the `if (current_blank_state)` marker
  in patched `graphics_drm.cpp` and records `drm_blank_state_guard`,
  `run11_vintf_selinux_ueventd_overlay`,
  `run12_linkerconfig_env_selinux_boot_overlay`,
  `run14_patchlevel_prop_override`,
  `run14_patchlevel_prop_override_verify`, `run15_boot_hal_overlay`,
  `run15_boot_hal_compat_verify`, `run16_boot_hal_provider`,
  `run16_boot_hal_verify` and `torch_flashlight_patch` in
  `artifacts/BUILD_SUMMARY.txt`, plus the guard marker in
  `GRAPHICS_DRM_PATCHED.txt` and flashlight markers in
  `FLASHLIGHT_PATCHED.txt`.

### Hardware validation status

- **Normal recovery (`adb reboot recovery`):** run-11 reached the OrangeFox
  splash/UI with DRM rendering (see
  [Run-11 build and hardware results](#run-11-build-and-hardware-results)),
  then stalled at decryption with `Using additional fstab for decryption
  /etc/additional.fstab`. It did not reach `/data` decryption or a working
  `keystore2`/KeyMint 2.0/Gatekeeper/Trusty stack; logcat shows the keymint
  loader failure (`__buffer_bound_check` plus rootfs
  `/system/etc/ld.config.txt` `getattr` denial), gatekeeper Trusty `err=110`,
  and the boot AIDL `__libcpp_verbose_abort` crash-loop. Run-12 addressed
  those startup failures and was hardware-tested: VINTF processing,
  `keystore2` and KeyMint 2.0 started and the UI was reached, but `/data`
  decryption failed with KeyMint `ErrorCode(-33)` `INVALID_KEY_BLOB`
  (stale/empty recovery patchlevels vs stock `2026-05-01`) and gatekeeper
  Trusty `err=110` remains unresolved. Run-13 was built and hardware-tested
  (UI reached, patchlevel-format warning gone, KeyMint started) but `/data`
  metadata decrypt still failed `-33` because the installed Android 17
  keyblob requires `202611`/`20260701`; run-14 applied those exact props and
  was built and hardware-tested (KeyMint keyblob upgrade succeeded with zero
  `-33` errors, but `/data` mount stalled in `cp_needsCheckpoint()` waiting
  on `IBootControl` while `boot-hal-1-2` crash-looped on
  `__libcpp_verbose_abort`); run-15 was built and hardware-tested (the
  per-service compat libs loaded, but the AOSP wrapper rejected the stock SPRD
  descriptor and the live hwservice label was empty), and run-16 targets
  those failures and awaits build/hardware testing.
- **Fastboot path:** still requires hardware confirmation on a run-11,
  run-12, run-13, run-14, run-15 or run-16 build; fastboot-path DRM/touch/torch/vibrator retests
  remain deferred. The existing fastboot-path log (built Mon Dec 28 10:09:15
  2026, with `update_plane_fb -22` and janky touch/theme/vibrator) is from
  the run-10 build. UI must render normally without repeated
  `update_plane_fb` / `Atomic commit failed ret=-22` (`-EINVAL`) during blanked
  redraws; check `recovery.log` and misc diagnostic slots.
- **ueventd:** check for no `Operator_Bin` or `/sys/class/modem/*` parse errors.

### Known limits

- `indeterminate033` load failure is benign (OrangeFox probes sequential
  animation frames 001-032 and stops at 033; no asset is missing).
- Vibrator: `/sys/class/timed_output/vibrator/enable` is absent and
  `sc27xx-vibra` registers input FF; the fix belongs in OrangeFox
  `events.cpp`, outside this device tree.
- Torch: the OCP8137 flash driver exposes no LED-class torch node. The raw
  SPRD flash test node `/sys/devices/virtual/misc/sprd_flash/test`
  (`"0x0012\n"` on, `"0x0013\n"` off) was user-tested via recovery ADB;
  `tools/patch_flashlight.py` integrates it into OrangeFox `flashlightImpl`
  via `OF_FL_PATH1`/`of_flash_on`. The integrated OrangeFox UI torch toggle on
  RMX3834 is **not yet hardware-tested**, and `"0x0817"` showed no observable
  change so brightness is not implemented. Do not guess other sysfs paths.
- Touch "jank": the run-10 fastboot-path log (built Mon Dec 28 10:09:15 2026)
  showed janky touch/theme/vibrator; the touch driver initializes cleanly and
  the cause is unproven; reassess after a hardware test of the run-11
  blank-state guard's fastboot path.
- Run-11 normal-recovery hardware evidence showed UI/DRM rendering worked
  but decryption was blocked by the keymint loader/ld.config failure,
  gatekeeper Trusty `err=110` and boot AIDL crash-loop; run-12 then started
  VINTF/keystore2/KeyMint 2.0 and reached the UI, but `/data` decryption
  failed with KeyMint `ErrorCode(-33)` `INVALID_KEY_BLOB` (patchlevels
  addressed by run-13/run-14; run-13 hardware showed the stock `2026-05-01`
  values remove the format warning but still fail `-33` against the newer
  installed keyblob; run-14 hardware removed `-33` and exposed the
  `boot-hal-1-2`/`IBootControl` pre-UI blocker; run-15 hardware then showed
  the compat libs load but the AOSP wrapper rejects the stock SPRD descriptor
  and `/data` stays unmounted, so run-16 targets those failures with the stock
  SPRD wrapper and minimal hwservice label) and gatekeeper `err=110` remains
  unresolved (separate missing TAM loader:
  `/odm` mounts at 19.032 and `gatekeeper.elf` is present, but stock
  `vendor.tsupplicant`/`com.android.trusty.tamanager` is absent; the HAL still
  registers `IGatekeeper/default`, and gatekeeper did not block run-14
  metadata key retrieval/keyblob upgrade/call to mount metadata-encrypted
  `/data`; run-16 leaves gatekeeper unchanged). Do not claim `/data`
  decryption, gatekeeper or
  the fastboot blank-state guard fixed; AIDL boot services remain disabled
  while the HIDL `boot-hal-1-2` service uses the stock SPRD wrapper,
  per-service stock boot-compat libraries and the minimal hwservice label.

### GitLab CI usage and capacity

The automatic `validate` job is untagged and runs on the small free GitLab.com
runner with the fail-closed unit, compile, shell and static checks (now 144
validator checks). The `build-orangefox` job remains manual-only
(`RUN_NUMBER=16`, `RUN_ATTEMPT=1` by default), publishes `artifacts/` for 14
days, and is tagged `saas-linux-xlarge-amd64`: the GitLab.com hosted Linux
xlarge runner (16 vCPU, 64 GB RAM, 200 GB storage) requires GitLab
Premium/Ultimate or a trial, and on the free plan the job stays pending. It
clears the fail-closed 45 GiB free-disk floor (the capacity check remains) but
is below OrangeFox's 300 GB recommended full build environment; RAM is above
the 32 GB recommendation. For a self-managed runner, adjust the job `tags:`
and provide ~300 GB disk, sufficient RAM and a 6h timeout, with no concurrent
builds on the same runner.

## Run-12 linker config, service environment/SELinux and boot AIDL repair

Run-12 targets the run-11 normal-recovery failures recorded in
`recovery/OVERLAY_AUDIT.md` section 15. Run-11 was built and hardware-tested
on normal recovery (reached OrangeFox splash/UI with DRM rendering, then
stalled at decryption due to the keymint loader/rootfs `ld.config.txt`
denial, gatekeeper Trusty `err=110`, and boot AIDL `__libcpp_verbose_abort`
crash-loop; see [Run-11 build and hardware results](#run-11-build-and-hardware-results)).
Run-12 was **built on GitLab CI and hardware-tested on RMX3834 normal
recovery**; its startup fixes were confirmed on hardware, while `/data`
decryption failed with KeyMint `ErrorCode(-33)` `INVALID_KEY_BLOB` (addressed
by run-13 and aligned for the installed Android 17 keyblob in run-14) and
gatekeeper Trusty `err=110` remains unresolved.

### Run-12 build and hardware results

- **GitLab CI build:** commit `0bb2f2b` ("Run #12: linker config,
  keymint/gatekeeper env and boot AIDL fixes") built in GitLab pipeline
  `3258875360` / build job `19378803758` on `saas-linux-xlarge-amd64`;
  artifact `OrangeFox-RMX3834-fox_12.1-run-12-1` was verified under
  `/opt/rmx3834/rmx3834-artifacts/run-12/` (build summary: commit
  `0bb2f2b`, `run_number: 12`, job `19378803758`, pipeline `3258875360`).
- **Normal-recovery hardware test:** live logs are under
  `/opt/rmx3834/rmx3834-artifacts/run-12/live/`. VINTF processing,
  `keystore2` and KeyMint 2.0 started and the OrangeFox UI was reached.
  `/data` decryption failed with KeyMint `ErrorCode(-33)` `INVALID_KEY_BLOB`
  (logcat shows the patchlevel warning, `TrustyKeymaster ... -33` and
  `keystore2 ... Error::Km(ErrorCode(-33))`). The generated recovery
  `prop.default` had `ro.build.version.security_patch=2022-04-05` and empty
  `ro.vendor.build.security_patch`, while the stock vendor ramdisk has
  `2026-05-01` for both; KeyMint `CheckVersionInfo`/`CheckPatchLevel` rejects
  a key blob newer than the configured patchlevel. Run-13 targeted this
  mismatch; its hardware test removed the patchlevel warning but revealed the
  installed keyblob needs OS `202611`/vendor `20260701`, which run-14
  applies.
- **Still unresolved / deferred:** the gatekeeper Trusty `err=110` is separate
  and unresolved: `/odm` mounts at 19.032 (dm-4, before the first TA request
  at 23.740), and the missing userspace TAM loader (`vendor.tsupplicant`/
  `com.android.trusty.tamanager`) that uploads `com.android.trusty.gatekeeper`
  from `/odm/firmware/gatekeeper.elf` causes it; the HAL ignores the failed
  Trusty session constructor and still registers `IGatekeeper/default`.
  Gatekeeper did not block run-14 metadata key retrieval/keyblob upgrade/call
  to mount metadata-encrypted `/data`; run-16 leaves gatekeeper unchanged.
  Fastboot-path DRM/touch/torch/vibrator retests remain deferred (the
  existing fastboot-path log is from the run-10 build).

### What changed

- **Linker config:** adds `recovery/root/init.recovery.ldconfig.rc`, which on
  `fs` runs `export LD_CONFIG_FILE /linkerconfig/ld.config.txt` instead of
  the generated `/system/etc/ld.config.txt` path (the rootfs copy is denied
  to enforcing `hal_*` domains; `/linkerconfig/ld.config.txt` is labeled
  `linkerconfig_file`). `/system/etc/ld.config.txt` itself is unchanged;
  `[recovery]` keeps its system-only path and `[vendor]` keeps vendor-first
  order.
- **Keymint/gatekeeper environment and SELinux domain:** both rc files set
  `seclabel u:r:recovery:s0` and
  `setenv LD_LIBRARY_PATH /vendor/lib64:/vendor/lib64/hw:/system/lib64`, so
  vendor duplicates/vendor-only libraries win over the differing system
  copies. `tee_rpc.rc` and `trusty-default.rc` were audited and left
  unchanged.
- **Boot AIDL services:** both
  `system/etc/init/android.hardware.boot-service.default_recovery.rc` and
  `system/etc/init/vendor.sprd.hardware.boot-service.default_recovery.rc`
  add `disabled` (keeping service/class/user/group/seclabel/interface lines)
  to stop the ~5 s crash-loop caused by the missing `__libcpp_verbose_abort`
  ABI in the built `/system/lib64/libc++.so`; boot control is not required by
  recovery or decryption.
- **No policy/libc++ replacement:** no sepolicy or
  `/system/lib64/libc++.so` replacement is overlaid or installed by the
  build script; `ci/validate_static.py` rejects new sepolicy/CIL/libc++
  replacement artifacts.

### Verification and unresolved limitations

- Static validator: `ci/validate_static.py` requires the run-12 linker export,
  keymint/gatekeeper `seclabel` plus vendor-first `setenv`, both boot AIDL
  service blocks `disabled`, audit section 15, and no sepolicy/libc++
  replacement (now 144 checks total including run-14, run-15, run-16,
  battery, flashlight, fastboot health service, fastboot UDC retry and theme
  patch wiring, 0 failed, 1 expected warning locally).
- `ci/build_orangefox.sh` requires the run-12 overlay files/content while
  collecting artifacts and records
  `run12_linkerconfig_env_selinux_boot_overlay` in
  `artifacts/BUILD_SUMMARY.txt`; `.gitlab-ci.yml` now defaults `RUN_NUMBER`
  to `"16"` (artifact `OrangeFox-RMX3834-fox_12.1-run-16-1` for attempt 1).
- **Gatekeeper Trusty `err=110` is unresolved:** run-11 and run-12 hardware
  logs show repeated `libtrusty: tipc_connect: can't connect to tipc service
  "com.android.trusty.gatekeeper" (err=110)`. Audited cause: `/odm` mounts at
  19.032 (dm-4, before the first TA request at 23.740), but the missing
  userspace TAM loader (stock `vendor.tsupplicant`/
  `com.android.trusty.tamanager`) is required to upload dynamic TA
  `com.android.trusty.gatekeeper` from `/odm/firmware/gatekeeper.elf`; the HAL
  ignores the failed Trusty session constructor and still registers
  `IGatekeeper/default`. Gatekeeper did not block run-14 metadata key
  retrieval/keyblob upgrade/call to mount metadata-encrypted `/data`; run-16
  leaves gatekeeper unchanged (adding `tsupplicant` plus possible storage
  proxy checks is a separate future hardware-tested change).
- A manual candidate keymint run with the new environment logged the four
  service instances (`IKeyMintDevice/default`, `ISecureClock/default`,
  `ISharedSecret/default`, `IRemotelyProvisionedComponent/default`); run-12
  normal-recovery hardware logs confirmed init-managed `keystore2`/KeyMint
  2.0 startup, but `/data` decryption failed with KeyMint `ErrorCode(-33)`
  `INVALID_KEY_BLOB` (patchlevels targeted by run-13; run-13 hardware still
  failed `-33` because the installed keyblob is newer, addressed by run-14).
- **Run-12 hardware result:** normal recovery reached the OrangeFox UI and
  started VINTF/`keystore2`/KeyMint 2.0; `/data` decryption did not succeed
  (KeyMint `-33`), gatekeeper Trusty `err=110` remains unresolved, and
  fastboot-path DRM/touch/torch/vibrator retests remain deferred.

### Run-13 KeyMint patchlevel property override

Run-13 targeted the run-12 normal-recovery `/data` decryption failure
(KeyMint `ErrorCode(-33)` `INVALID_KEY_BLOB`, recorded in
`recovery/OVERLAY_AUDIT.md` section 16). The generated recovery
`prop.default` carried `ro.build.version.security_patch=2022-04-05` and an
empty `ro.vendor.build.security_patch`, while the stock vendor ramdisk has
`2026-05-01` for both; KeyMint rejects a blob newer than the configured
patchlevel. Run-13 was **built on GitLab CI (commit `123b7b2`, pipeline
`3260181594`, build job `19387572599`) and hardware-tested on RMX3834 normal
recovery (active slot `_b`)**. The hardware test reached the OrangeFox UI,
removed the KeyMint patchlevel-format warning and started KeyMint
(`KmVersion 200`), but `/data` metadata decrypt still failed with
`ErrorCode(-33)` `INVALID_KEY_BLOB` because the stock `2026-05-01` values are
older than the installed Android 17 keyblob tags (OS `202611`, vendor/boot
`20260701`). Run-14 replaces the run-13 stock-value override with the exact
installed-ROM override values.

- **Property merge (run-13 history):** `tools/prepare_recovery.py` defined an
  exact two-key `STOCK_AUTHORITATIVE_PROPS` allowlist
  (`ro.build.version.security_patch`, `ro.vendor.build.security_patch`) and
  used the first non-empty stock value for each key to replace existing
  generated values in place; all other stock keys kept append-only behavior.
  Line endings and a missing final newline were preserved, a second run was
  byte-idempotent, and the report recorded `props_overridden`/`overridden=`.
  Run-14 removes this allowlist and replaces it with
  `KEYMINT_PATCHLEVEL_OVERRIDES` (see below).
- **Tests (run-13 history):** `tests/test_ramdisk_tools.py` covered the
  patchlevel overrides, empty/missing generated values, duplicate stock keys,
  missing trailing newline and byte-idempotency; it is updated for run-14's
  target values and appended-missing-key behavior.
- **Validator/build wiring (run-13 history):** `ci/validate_static.py`
  originally checked the allowlist, test coverage, audit section 16 and
  build-script default/verification; `ci/build_orangefox.sh` defaulted
  `RUN_NUMBER` to 13 and recorded
  `run13_patchlevel_prop_override`/`run13_patchlevel_prop_override_verify`.
  Run-14 replaces these with `check_run14_prop_override`, `RUN_NUMBER`
  default 14, `verify_run14_stage` and the run-14 summary fields.
- **Hardware result and limits:** run-13 built and ran on device
  `YOUR_DEVICE_SERIAL` (active slot `_b`); the patchlevel-format warning
  disappeared and KeyMint started, but `/data` metadata decryption still
  failed at `ErrorCode(-33)` `INVALID_KEY_BLOB` (Trusty log lines 711-714:
  TA current OS patchlevel `202605`, vendor `20260501`; keyblob tags OS
  `202611`, vendor `20260701`, boot `20260701`). Gatekeeper `err=110`
  remained unresolved and separate. Boot AIDL services remained disabled and
  fastboot-path DRM/touch/torch/vibrator retests remained deferred.

### Run-14 KeyMint patchlevel alignment with installed Android 17 keyblob

Run-14 addresses the remaining KeyMint `-33` failure after run-13. Run-13's
hardware test proved the stock ramdisk values `2026-05-01` remove the
patchlevel-format warning but do not match the installed Android 17 keyblob
that owns `/data`. `recovery/OVERLAY_AUDIT.md` section 17 records the full
evidence and change.

- **Evidence:** Trusty log `/tmp/rmx3834/trusty_log_run13.txt` lines 711-714
  show run-13's TA current OS patchlevel `202605` and vendor `20260501`; the
  live keyblob `/metadata/vold/metadata_encryption/key/keymaster_key_blob`
  (218 bytes, mtime 2026-12-24, Android 17 OS version `170000`) stores tags
  OS `202611`, vendor `20260701` and boot `20260701`. Active slot `_b` live
  `vbmeta_b` (`/tmp/rmx3834/live_vbmeta_b.img`) carries
  `com.android.build.boot.security_patch=2026-07-01`, so the bootloader
  KeyMint boot patchlevel already matches the keyblob; only recovery's
  OS/vendor props were too low.
- **Property merge:** `tools/prepare_recovery.py` replaces
  `STOCK_AUTHORITATIVE_PROPS` with
  `KEYMINT_PATCHLEVEL_OVERRIDES = {b"ro.build.version.security_patch":
  b"2026-11-01", b"ro.vendor.build.security_patch": b"2026-07-01"}`. Those
  two keys always end up at the override values regardless of generated or
  stock values (stale/empty/older stock values are replaced in place; missing
  keys are appended), while ordinary stock keys remain append-only.
  `_merge_prop_data(existing, stock_data)` keeps its signature and the merge
  is byte-idempotent. No `recovery/root/**`, sepolicy, libc++ or `system.prop`
  file is changed.
- **Tests/validator/build wiring:** `tests/test_ramdisk_tools.py` covers the
  new target values, stale/empty/older-stock replacement, missing-key append
  and idempotency. `ci/validate_static.py` replaces the run-13 check with
  `check_run14_prop_override` validating the exact
  `KEYMINT_PATCHLEVEL_OVERRIDES` mapping/values, merge use, `_merge_prop_data`
  signature, test coverage, audit section 17 terms, summary field names and
  build script verification. `ci/build_orangefox.sh` added default
  `RUN_NUMBER` 14 for run-14 (now defaults to 16), renamed the verification
  stage to `verify_run14_stage` (`RUN14_STATUS`/`RUN14_RESULT`), verifies
  prepared
  `$OUT_DIR/recovery/root/prop.default` has
  `ro.build.version.security_patch=2026-11-01` and
  `ro.vendor.build.security_patch=2026-07-01` (override check, not a stock
  match), and records `run14_patchlevel_prop_override` and
  `run14_patchlevel_prop_override_verify` in `BUILD_SUMMARY.txt`.
  `.gitlab-ci.yml` set `RUN_NUMBER` to `"14"` with `RUN_ATTEMPT: "1"` for
  run-14 (now `"16"`).
- **Status and hardware result:** run-14 was built on GitLab CI (commit
  `db3f801`, pipeline `3260481295`, build job `19389705762`) and
  hardware-tested on normal recovery. The KeyMint keyblob upgrade succeeded
  (`Upgrading key: /metadata/vold/metadata_encryption/key/keymaster_key_blob`)
  with zero `ErrorCode(-33)` `INVALID_KEY_BLOB` errors, confirming the
  patchlevel fix. `/data` mount then waited in `cp_needsCheckpoint()` on
  HIDL `android.hardware.boot@1.0::IBootControl/default`, while lazy service
  `boot-hal-1-2` crash-looped because stock
  `/system/lib64/hw/android.hardware.boot@1.0-impl-1.2.so` requires
  `__libcpp_verbose_abort`, missing from built `libc++`; the OrangeFox UI
  stalled at the splash. Run-15 targeted this pre-UI blocker; run-15 hardware
  showed the boot-compat libs load, but the AOSP wrapper rejected the stock
  SPRD implementation descriptor and the live `vendor_hwservice_contexts` was
  empty, so `/data` stayed unmounted. Run-16 targets those two failures.
  `/data` decryption has still not been achieved. Gatekeeper remains a separate
  unresolved issue: `/odm` mounts at 19.032 (dm-4, before the first TA request
  at 23.740), and the missing userspace TAM loader (stock
  `vendor.tsupplicant`/`com.android.trusty.tamanager`) that uploads dynamic TA
  `com.android.trusty.gatekeeper` from `/odm/firmware/gatekeeper.elf` causes
  `err=110`; the HAL ignores the failed Trusty session constructor and still
  registers `IGatekeeper/default`. Gatekeeper did not block run-14 metadata
  key retrieval/keyblob upgrade/call to mount metadata-encrypted `/data`, and
  run-16 leaves gatekeeper unchanged.

### Run-15 boot HAL compatibility libraries

Run-15 addressed the run-14 normal-recovery pre-UI blocker recorded in
`recovery/OVERLAY_AUDIT.md` section 18: `/data` mount in
`cp_needsCheckpoint()` waited for HIDL `IBootControl`, but the lazy
`boot-hal-1-2` service crash-looped on `__libcpp_verbose_abort` because the
built AOSP `libc++.so`/`libbase.so` are older than the stock Android 15 boot
HAL impl. Run-15 was built and hardware-tested: the per-service stock
`libc++.so`/`libbase.so` loaded and the patchlevel props remained correct,
but the AOSP 1.2 wrapper rejected the stock SPRD implementation descriptor
(`LegacySupport: ... actually vendor.sprd.hardware.boot@1.2::IBootControl`)
and exited with status 1, while the built/live
`vendor_hwservice_contexts` was 0 B; `/data` stayed unmounted. Run-16
supersedes the service binary, rc `LD_LIBRARY_PATH` and hwservice label.

- **Evidence:** run-14 logcat showed `cp_needsCheckpoint()` waiting on
  `android.hardware.boot@1.0::IBootControl` and `boot-hal-1-2` failing with
  `dlopen failed: cannot locate symbol
  "_ZNSt3__122__libcpp_verbose_abortEPKcz" referenced by
  "/system/lib64/hw/android.hardware.boot@1.0-impl-1.2.so"`. A static ELF
  symbol audit of the HIDL boot service chain with stock `libc++.so` +
  `libbase.so` reports zero strong unresolved symbols.
- **Stock compatibility libraries (prepare time only):**
  `tools/prepare_recovery.py` defines `BOOT_COMPAT_REL =
  "system/lib64/boot-compat"` and `BOOT_COMPAT_LIBS = ("libc++.so",
  "libbase.so")`. After `_merge_overlay` and before deferred directory
  metadata, `_prepare_boot_compat(root_fd, stock_dir, report)` copies
  byte-exact stock `system/lib64/libc++.so` (1,083,168 B, SHA-256
  `794eb8fafd7be35da3725e9ec0b15189c6f4f2544f5b78afd8a647dde5b69195`) and
  `libbase.so` (235,304 B, SHA-256
  `404b929eb577c19d8b072be4fa1073ad99d7fd2fbf43ea6ef977e694b8c0c584`) from
  `prebuilt/vendor_ramdisk00.lz4` into the prepared root. Missing,
  non-regular, unreadable or empty stock libraries raise `PrepareError`
  before creating the compat directory. The `system/lib64/boot-compat`
  subtree is protected from stock and overlay replacement; report fields
  `boot_compat_files_written`/`boot_compat_files_unchanged` and the line
  `boot-compat (system/lib64/boot-compat): written=N unchanged=M` record the
  result. Repeated runs skip unchanged files. No binary compat libraries are
  committed under `recovery/root` (run 16 commits only the byte-exact stock
  SPRD boot wrapper binary under `system/bin/`), and global `/system/lib64`
  replacement is rejected because stock global `libbase.so` breaks built
  `init`/`ueventd`.
- **Boot HAL service rc:** `recovery/root/system/etc/init/android.hardware.boot@1.2-service.rc`
  defines the lazy `boot-hal-1-2` service, all three HIDL interfaces
  (`android.hardware.boot@1.0/1.1/1.2::IBootControl default`), `user root`,
  `group root`, `disabled`, `seclabel u:r:recovery:s0`, and one service-block
  `setenv`. Run 15 launched `/system/bin/android.hardware.boot@1.2-service`;
  run 16 launches `/system/bin/vendor.sprd.hardware.boot@1.2-service` with
  `/system/lib64/boot-compat:/vendor/lib64:/vendor/lib:/system/lib64:/system/lib64/hw:/system/lib:/sbin`.
  Bionic's `[recovery]` ld.config leaves `ld_library_paths` intact in the
  process environment, so the prepended compat directory applies only to
  this service. Both AIDL boot rc files remain `disabled`; no sepolicy or
  global libc++ replacement is added.
- **Tests/validator/build wiring:** `tests/test_ramdisk_tools.py` covers
  boot-compat exact copies/modes, fail-closed `PrepareError`, overlay/stock
  protection, report fields/print line and idempotency.
  `ci/validate_static.py` adds `check_run15_boot_hal` validating the prepare
  contract/order/fail-closed/protection/report fields, test coverage, exact
  boot rc service/interfaces/seclabel/single service-block setenv ordering,
  AIDL services still disabled, audit section 18 terms/hashes and build
  wiring; `tests/test_validate_static.py` adds
  `ValidateStaticRun15BootHalTests` mutation fixtures and updates
  `RUN_NUMBER` checks to 15 (rejecting 14). `ci/build_orangefox.sh` defaults
  `RUN_NUMBER` to 15 (now 16), adds `verify_run15_stage` (`RUN15_STATUS`/
  `RUN15_RESULT`) checking the prepared compat libraries are regular non-empty
  ELF files matching the stock SHA-256 values and the overlay rc sets the
  exact boot-compat-first `LD_LIBRARY_PATH`, and records
  `run15_boot_hal_overlay`/`run15_boot_hal_compat_verify` in
  `BUILD_SUMMARY.txt`; `.gitlab-ci.yml` defaults `RUN_NUMBER` to `"16"`.
- **Status and hardware limits:** run-15 was built and hardware-tested; the
  compat libs loaded, but the AOSP wrapper rejected the stock SPRD descriptor
  and `/data` stayed unmounted. Run-16 targets those two failures. The
  separate gatekeeper Trusty `err=110` limitation remains unresolved: `/odm`
  mounts at 19.032 (before the first TA request at 23.740), and the missing
  userspace TAM loader (`vendor.tsupplicant`/`com.android.trusty.tamanager`)
  that uploads `com.android.trusty.gatekeeper` from
  `/odm/firmware/gatekeeper.elf` causes it; the HAL still registers
  `IGatekeeper/default`. Gatekeeper did not block run-14 metadata key
  retrieval/keyblob upgrade/call to mount metadata-encrypted `/data`; run-16
  leaves gatekeeper unchanged, and adding `tsupplicant` (plus possible
  storage proxy checks) is a separate future hardware-tested change.

### Run-16 stock SPRD HIDL boot wrapper

Run-16 addresses the run-15 normal-recovery failure recorded in
`recovery/OVERLAY_AUDIT.md` section 19: the per-service stock boot-compat
`libc++.so`/`libbase.so` loaded, but the AOSP 1.2 wrapper rejected the stock
SPRD implementation descriptor
(`LegacySupport: Implementation of android.hardware.boot@1.0::IBootControl/default
is actually vendor.sprd.hardware.boot@1.2::IBootControl, not a
android.hardware.boot@1.2::IBootControl!`; `boot-hal-1-2` exited with status
1), and the built/live `/vendor/etc/selinux/vendor_hwservice_contexts` was
0 B so `hwservicemanager` `AccessControl::canAdd`'s `selabel_lookup(fqName)`
returned `No match for interface`. Run-16 is prepared locally and statically
validated; it has **not** been built or hardware-tested.

- **Stock wrapper:** `recovery/root/system/bin/vendor.sprd.hardware.boot@1.2-service`
  is a byte-exact copy of the stock SPRD HIDL wrapper (26,080 B, mode `0755`,
  ELF, SHA-256
  `691e74eea0e34065e81650b0ca2bf12862a2310b1ba0d0c6daa126b11ec7e368`). It
  registers the service with the stock SPRD descriptor under the parent
  1.0/1.1/1.2 `IBootControl` interfaces; the closure audit with the stock
  impl, stock boot-compat libs, `/system/lib64/hw` and built system libs
  reports 24 libraries, **0 unresolved** strong symbols and 0 symbol version
  mismatches.
- **Service rc and LD path:** the text-only `android.hardware.boot@1.2-service.rc`
  launches `/system/bin/vendor.sprd.hardware.boot@1.2-service` with all three
  interfaces, `user root`, `group root`, `disabled`, `seclabel
  u:r:recovery:s0`, and `setenv LD_LIBRARY_PATH
  /system/lib64/boot-compat:/vendor/lib64:/vendor/lib:/system/lib64:/system/lib64/hw:/system/lib:/sbin`.
  Both AIDL boot rc files remain `disabled`.
- **Minimal hwservice label:** new
  `recovery/root/vendor/etc/selinux/vendor_hwservice_contexts` (78 B, mode
  `0644`, exactly one newline-terminated active line, no comments) maps
  `vendor.sprd.hardware.boot::IBootControl` to
  `u:object_r:hal_bootctl_hwservice:s0`. The built `/sepolicy` defines that
  type but not most types in the 26-line stock file, so only this line is
  overlaid. No `restorecon` or sepolicy replacement is added. The prepared
  merge replaces the stock 0-byte target atomically.
- **Manifest unchanged:** the live `android.hardware.boot@1.2.xml` HIDL 1.2
  manifest and empty run-11 `android.hardware.boot@1.1.xml` overlay stay
  unchanged; the leaf `vendor.sprd.hardware.boot@1.2::IBootControl` fqName is
  absent from the manifest, so `hwservicemanager` skips the parent-manifest
  check after the ACL lookup and the client (`kEnforceVintfManifest=false`)
  retries `sm->get`.
- **Tests/validator/build wiring:** `tests/test_ramdisk_tools.py` covers the
  overlay replacement of an empty `vendor_hwservice_contexts` target;
  `ci/validate_static.py` adds `check_run16_boot_hal_provider` covering the
  wrapper mode/size/SHA-256/ELF, exact rc, one-line label, audit section 19,
  build wiring and GitHub workflow payload checks; `tests/test_validate_static.py`
  adds `ValidateStaticRun16BootHalTests` mutation fixtures and updates
  RUN_NUMBER checks to 16 (rejecting 15). `ci/build_orangefox.sh` defaults
  `RUN_NUMBER` to 16 and adds `verify_run16_stage` (`RUN16_STATUS`/
  `RUN16_RESULT`) checking the prepared wrapper, rc, hwservice label, stock
  boot impl and disabled AIDL services, recording `run16_boot_hal_provider`/
  `run16_boot_hal_verify` in `BUILD_SUMMARY.txt`; `.gitlab-ci.yml` and the
  retained GitHub workflow default `RUN_NUMBER` to `"16"`.
- **Pending hardware:** must confirm `boot-hal-1-2` stays up, the descriptor
  mismatch/`exited with status 1` loop disappears, the
  `vendor.sprd.hardware.boot::IBootControl` hwservice registers without
  `No match for interface`, `cp_needsCheckpoint()` returns, `/data` mounts
  and the OrangeFox UI loads; gatekeeper `err=110` (missing TAM loader) is
  unchanged and unresolved.

## Stage 1: stock tsupplicant TAM loader and Gatekeeper TA closure

Stage 1 on `test/next-fbe` targets the recovery Gatekeeper Trusty TIPC/TAM
failure (`tipc_connect ... (err=110)` / `Error initializing trusty session:
-110` and repeated Trusty `tam_load_request ... failed (-2) to send
response`). The missing userspace piece is the stock TAM loader
`vendor.tsupplicant`; without it the dynamic gatekeeper TA cannot be uploaded
from `gatekeeper.elf`. This stage adds exactly three files under
`recovery/root/` and nothing else:

| Overlay file | Provenance | Size | Mode | SHA-256 |
| --- | --- | ---: | --- | --- |
| `vendor/bin/tsupplicant` | stock `vendor_a/bin/tsupplicant`, byte-exact | 11,232 B | `0755` | `2b9fd66cf8d3e45ac51690ac0d80042c3d79408c9b07e36fd721b063e1c7e343` |
| `vendor/firmware/gatekeeper.elf` | stock `odm_a/firmware/gatekeeper.elf`, whole ASTO container | 90,448 B | `0644` | `6132b71ff6764901e8e18996ca343202589714f5325164a561263b0e49dd6e0d` |
| `vendor/etc/init/tsupplicant.rc` | authored minimal recovery service | 420 B | `0644` | `97bd2ba828755142189bd4c97ac554ba5ebbddbeb08193b4d991196adc4dfae4` |

The TA must be the **whole 90,448 B ASTO container** (magic `ASTO`, embedded
ELF at offset `0x30`), not the 90,400 B bare ELF extraction: `tsupplicant`
uploads the raw file bytes and TAM expects the container. `tsupplicant.rc`
contains the exact stock arguments and recovery options:

```rc
service vendor.tsupplicant /vendor/bin/tsupplicant odm/firmware odm/firmware/fingerprint vendor/firmware
    class core
    user system
    group system
    seclabel u:r:recovery:s0
```

It has a concise comment explaining the class-core recovery start and no
`disabled`, `oneshot`, `on factorytest`, `ro.bootmode=cali` or property
triggers, no `vendor.tsupplicant-cali`, and no storage proxies. The existing
board rc already runs `class_start core` before `class_start hal`, the
gatekeeper rc remains `class hal`, and the deferred `install_keyring` block in
`init.recovery.common.rc` is byte-for-byte unchanged. No fstab, SELinux
policy, linker/`ld.config.txt`, VINTF manifest, keymint, gatekeeper rc, UI or
board file is changed by Stage 1; **Stage 1 adds no storage proxies**. The
follow-up Stage 2 prodNV storage proxy is documented below and adds only the
prodNV proxy; `ns`/`rpmb`/`teens` proxies remain out of scope.

Expected evidence on the next hardware boot:

- `tsupplicant` logs `fopen (/vendor/firmware/gatekeeper.elf) success!` and
  `fize_sizse is 90448` after the gatekeeper HAL's TAM load request.
- Gatekeeper HAL registers `android.hardware.gatekeeper@1.0::IGatekeeper/default`
  without the prior six-attempt `tipc_connect ... (err=110)` loop and without
  `Error initializing trusty session: -110`; registration alone is not proof
  of a live Trusty session.
- Trusty no longer repeats `tam_load_request ... failed (-2) to send response`
  for `com.android.trusty.gatekeeper`; keymint remains responsive.

Before any PIN entry attempt, run this exact command on the recovery boot
(`adb -s YOUR_DEVICE_SERIAL` only; do not flash or loop PIN attempts), wait a
few seconds, and run it again:

```bash
adb -s YOUR_DEVICE_SERIAL shell "ps -A | grep -iE 'tsupp|storageproxy|gatekeeper|hwservicemanager'"
```

Require `hwservicemanager`, the gatekeeper HAL
(`android.hardware.gatekeeper@1.0-service.trusty`) and `tsupplicant` to be
present in both outputs with identical PIDs. If any expected process is
missing, restarting, or its PID changes, do not attempt the PIN: capture
`dmesg` and `/tmp/recovery.log` (plus logcat/Trusty log if available) and
stop. Only after two stable checks may one PIN attempt be made; if it fails,
capture logs and classify TIPC/TAM, auth-token or storage/v2 errors rather
than retrying blindly.

Validation and pending work: `tests/test_tsupplicant_closure.py`,
`ValidateStaticStage1TsupplicantTests` in `tests/test_validate_static.py`,
`check_stage1_tsupplicant_closure` in `ci/validate_static.py`,
`verify_stage1_tsupplicant_closure` in `ci/build_orangefox.sh` and the
`Verify Stage 1 tsupplicant and ASTO Gatekeeper TA payload` workflow step
verify the exact artifacts, service/options, unique services, only the exact
Stage 2 prodNV artifacts allowed with unrelated storage proxies absent,
unchanged gatekeeper/board/keyring state, build wiring and prepared payload. **Hardware status: statically validated and unit-tested only; not
built or hardware-tested.** TAM acceptance of the stock ASTO bytes in
recovery and the recovery Verify request version (v0/v1 vs v2) remain
unproven until hardware evidence. Stage 1 adds no storage proxies; the
separate Stage 2 prodNV storage proxy below adds only the prodNV proxy.

## Stage 2: prodNV storage proxy and fail-closed mount gate

Stage 2 adds the minimal stock Trusty storage proxy for **prodNV only**. On
the recovered hardware, recovery Verify reached the Gatekeeper TA and parsed
its v2 `GetSecureFailureRecord` path, but `com.android.trusty.storage.client.tn`
was absent because no `sprdstorageproxyd -f prodnv` process was running. The
failed TN open timed out with `-13`, the TA reported Verify status `3`, and
the HAL emitted `fail:3`. Real prodNV (`/dev/block/by-name/prodnv`, which
resolves to `/dev/block/mmcblk0p1`, ext4) must be mounted at `/mnt/vendor`
and `/mnt/vendor/productinfo/sprd_ss` must exist on that mount before the
proxy can serve `client.tn`. Stage 2 adds exactly four overlay files and
edits two existing rc files:

| Overlay file | Provenance | Size | Mode | SHA-256 |
| --- | --- | ---: | --- | --- |
| `vendor/bin/sprdstorageproxyd` | stock `vendor_a/bin/sprdstorageproxyd`, byte-exact | 96,776 B | `0755` | `1dc7403462f9ba422b21440cbe4ad825774a76e67b3727ec1d80a7cc3388b473` |
| `system/lib64/prodproxy/libbase.so` | stock VNDK33 `lib64/libbase.so`, byte-exact | 251,152 B | `0644` | `0504e8d6b8c362e2b3d5ee4f14e8ce719176109e01a3ac2a277af6fabbc82ed9` |
| `vendor/etc/init/storageproxyd_recovery.rc` | authored recovery-only prodNV helper/proxy services | 1,022 B | `0644` | `88ed310782e9e4424952e66a435f853e05c238af4ca895aa1bfc5a33548bb5c7` |
| `system/bin/rmx3834-prodnv-setup.sh` | authored fail-closed root setup helper | 4,174 B | `0755` | `51bfba52df64be34136b7b8620fba7bd1576c3b868189f35475d3bd82b220d08` |

The first GitHub Actions Stage 2 build (run `53059989073`) succeeded, but the
hardware pre-PIN gate failed at executable startup: OrangeFox recovery
`/system/lib64/libbase.so` does not export `android::base::Tokenize`, so
logcat showed `F linker : CANNOT LINK EXECUTABLE "/vendor/bin/sprdstorageproxyd"`
and `vendor.prodproxy` exited. A full linkage-closure audit of the eight
`DT_NEEDED` libraries and their transitive dependencies found that stock
VNDK33 `libbase.so` is the only audited candidate with
**zero strong unresolved** symbols (the recovery/other `libbase.so` candidates also miss
`_ZNSt3__122__libcpp_verbose_abortEPKcz`, and the recovery one additionally
misses `Tokenize`). The stock VNDK33 library exports `Tokenize`, has
`DT_NEEDED` `liblog.so`, `libc++.so`, `libc.so`, `libm.so`, `libdl.so`,
SONAME `libbase.so`, and `BIND_NOW`. The initial Stage 2 revision placed it
at `/vendor/lib64/prodproxy/libbase.so`, but dm-2 mounts `/vendor` over the
recovery vendor tree and hides that file, so the proxy resolved the
incompatible `/system/lib64/libbase.so` and failed with `CANNOT LINK`. It is
therefore installed only at the rootfs path
`/system/lib64/prodproxy/libbase.so`, which dm-2 `/vendor` mounts cannot
hide. The legacy `vendor/lib64/prodproxy` directory and
`vendor/lib64/prodproxy/libbase.so` are removed and rejected by tests,
`tools/prepare_recovery.py`, the static validator, build verification and
the workflow. There is **no global** `/system/lib64/libbase.so` replacement
and `/system/lib64/libbase.so` stays unchanged.

The authored `storageproxyd_recovery.rc` sets a proxy-only environment line
`setenv LD_LIBRARY_PATH /system/lib64/prodproxy:/vendor/lib64:/vendor/lib64/hw:/system/lib64`
on `vendor.prodproxy`; Bionic gives `LD_LIBRARY_PATH` highest search
priority, so the proxy resolves its private VNDK33 `libbase.so` while every
other service keeps the unchanged recovery library paths. Recovery
`ld.config.txt` (`dir.vendor = /vendor/bin`, non-isolated `[vendor]` namespace)
is unchanged. Recovery runs permissive SELinux; the existing
`restorecon_recursive /vendor/lib64` in `init.recovery.common.rc` is kept
unchanged, does not cover the new rootfs subdirectory, and no policy/context
change is needed. Stock `storageproxyd_android.rc` is not copied:
its `post-fs-data` mkdirs run too early, its `factorytest` trigger never fires
in recovery, `late_start` is not started by recovery, and its
`ro.vendor.tee.gpapi.support=true` trigger would start unrelated `teensproxy`.
The authored `storageproxyd_recovery.rc` has no `on` triggers, no mkdir, no
stock trigger/property lines, and defines only two disabled oneshot services:

```rc
service vendor.sprdstorage-setup /system/bin/rmx3834-prodnv-setup.sh
    user root
    group root system
    disabled
    oneshot
    seclabel u:r:recovery:s0

service vendor.prodproxy /vendor/bin/sprdstorageproxyd -f prodnv -d /dev/trusty-ipc-dev0 -p /mnt/vendor/productinfo/sprd_ss
    disabled
    oneshot
    group system
    seclabel u:r:recovery:s0
    setenv LD_LIBRARY_PATH /system/lib64/prodproxy:/vendor/lib64:/vendor/lib64/hw:/system/lib64
```

`vendor.prodproxy` deliberately omits `user`: the stock binary drops to
uid/gid 1000 itself. Both services use `seclabel u:r:recovery:s0`; stock
`u:r:tee:s0` is not a recovery drop-in. The board rc `on boot` starts
`class_start core`, `class_start hal`, `class_start early_hal`, then
`start vendor.sprdstorage-setup`; it never starts `vendor.prodproxy` directly.
The helper waits for `/dev/block/by-name/prodnv`, requires `realpath` to be
`/dev/block/mmcblk0p1`, creates only the `/mnt/vendor` mount point, and if
not already mounted mounts it with
`mount -t ext4 -o noatime,nosuid,nodev,nomblk_io_submit,noauto_da_alloc`
(bounded retries). It then verifies `/proc/mounts` source `/dev/block/mmcblk0p1`,
fstype `ext4`, and `mountpoint -q /mnt/vendor`. It requires the existing
`/mnt/vendor/productinfo/sprd_ss` directory on that real mount and **never
creates** `/mnt/vendor/productinfo` or `sprd_ss` (no empty-directory
fallback); missing prodNV content fails closed without starting the proxy.
Finally it waits for `/dev/trusty-ipc-dev0` and runs only
`start vendor.prodproxy`. It never starts/stops/restarts `tsupplicant` or
Gatekeeper. The old `mkdir /mnt/vendor/productinfo 0771 system root` line is
removed from `init.recovery.common.rc`; the deferred `install_keyring` block
remains byte-for-byte unchanged as the final action. No UI, fstab, SELinux
policy/context, `ld.config.txt`, rpmb/ns/teens proxy, global libbase or
Gatekeeper/tsupplicant file is changed.

Hardware test and pre-PIN gate (use `adb -s YOUR_DEVICE_SERIAL` only; never
flash, never create empty directories, never loop PIN attempts):

1. Boot the recovery image and wait for init. Capture `dmesg`,
   `/tmp/recovery.log`, logcat and Trusty log if available. Helper logs use
   tag `rmx3834-prodnv-setup`; expect the real prodNV mount log and
   `started only vendor.prodproxy`. If the helper logs missing
   `/mnt/vendor/productinfo/sprd_ss`, stop: **do not create an empty
   `/mnt/vendor/productinfo` or `sprd_ss` directory**; capture logs and
   report the real prodNV content.
2. Run the process gate twice a few seconds apart
   (`STAGE2_PRE_PIN_COMMAND`):
   `adb -s YOUR_DEVICE_SERIAL shell "ps -A | grep -iE 'tsupp|storageproxy|gatekeeper|hwservicemanager'"`
   Require **two stable reads with unchanged PIDs** for `hwservicemanager`,
   `tsupplicant`, the gatekeeper HAL
   (`android.hardware.gatekeeper@1.0-service.trusty`) and
   **stable running `vendor.prodproxy`** (`sprdstorageproxyd`). If
   `vendor.prodproxy` is missing or restarting, do not attempt the PIN.
3. Run the linker/logcat gate (`STAGE2_LINKER_CHECK_COMMAND`):
   `adb -s YOUR_DEVICE_SERIAL shell "logcat -d -v brief | grep -E 'CANNOT LINK|sprdstorageproxyd'; ps -A | grep -i sprdstorageproxyd"`
   Require **no `CANNOT LINK`** line (and no linker failure for
   `sprdstorageproxyd`), plus a stable running `vendor.prodproxy` PID. Any
   `CANNOT LINK` or `cannot locate symbol` output means stop before PIN.
4. Run the rootfs mapping gate (`STAGE2_LIBBASE_MAPS_COMMAND`):
   `adb -s YOUR_DEVICE_SERIAL shell "grep -H -e /system/lib64/prodproxy/libbase.so -e /vendor/lib64/prodproxy/libbase.so /proc/[0-9]*/maps 2>/dev/null; ps -A | grep -i sprdstorageproxyd"`
   Using the stable `vendor.prodproxy` (`sprdstorageproxyd`) PID, require its
   `/proc/<pid>/maps` to map rootfs `/system/lib64/prodproxy/libbase.so` and
   contain no legacy `/vendor/lib64/prodproxy/libbase.so`. A missing rootfs
   mapping or any legacy vendor mapping means stop before PIN.
5. Run the mount/content gate (`STAGE2_MOUNT_CHECK_COMMAND`):
   `adb -s YOUR_DEVICE_SERIAL shell "grep /mnt/vendor /proc/mounts; ls -ld /mnt/vendor/productinfo/sprd_ss"`
   Require real prodNV (`/dev/block/mmcblk0p1` or a source resolving to it,
   `ext4`) mounted at `/mnt/vendor` and an existing
   `/mnt/vendor/productinfo/sprd_ss` directory. If missing, do not create
   anything and do not attempt the PIN.
6. Check Trusty/logcat for `com.android.trusty.storage.client.tn` creation
   (`client.tn` created) or at least no TA line 330 `-13` (TN open timeout)
   error. Only after steps 2-5 are stable **and** Trusty shows `client.tn`
   or no line 330 `-13` may you type **one PIN** attempt. If the PIN fails,
   capture logs and classify TIPC/TAM vs auth-token vs storage/v2 vs `-13`
   errors rather than retrying blindly.

Validation and pending work: `tests/test_prodnv_stage2.py`,
`ValidateStaticStage2ProdnvProxyTests` in `tests/test_validate_static.py`,
`check_stage2_prodnv_proxy` in `ci/validate_static.py`,
`verify_stage2_prodnv_proxy` in `ci/build_orangefox.sh` (summary fields
`stage2_prodnv_storage_proxy`/`stage2_prodnv_storage_proxy_verify`) and the
`Verify Stage 2 prodNV storage proxy payload` workflow step (writing
`STAGE2_PRODNV_PROXY_PAYLOAD_VERIFIED.txt`) verify the exact stock binary and
VNDK33 libbase size/hash/mode/Tokenize export, sole rootfs
`system/lib64/prodproxy/libbase.so` with no legacy `vendor/lib64/prodproxy`
file/directory, proxy-only `LD_LIBRARY_PATH`, unchanged
`ld.config.txt`/global libraries, services/options, fail-closed helper,
removed rootfs fallback, board ordering, rootfs maps gate, docs/audit and
build payload. **Hardware status:** run `53059989073` built successfully and
the hardware pre-PIN gate failed on `CANNOT LINK` (`Tokenize`) because dm-2
`/vendor` mounts hid the old vendor-side closure path. The relocated rootfs
per-service VNDK33 libbase closure is statically validated and unit-tested,
and the next hardware boot must prove no `CANNOT LINK`, stable running
`vendor.prodproxy`, rootfs `/system/lib64/prodproxy/libbase.so` mapped with
no legacy vendor mapping, `client.tn` creation, Verify success and real-PIN
unlock.

## test/next-fbe integration branch

`test/next-fbe` is the current local integration branch based on
`test/next-build` (pushed as `test/next-fbe` on GitHub). It carries the same
five non-FBE fixes listed below, the deferred FBE keyring trigger in
`recovery/root/init.recovery.common.rc`, the Stage 1 Gatekeeper/TAM closure
and the Stage 2 prodNV storage proxy. The deferred FBE trigger is:

```rc
on property:ro.crypto.state=encrypted && property:ro.crypto.type=file
    install_keyring
```

The root cause of the run-17 and isolated fbe-only bootloop is proven: an
early `on init` `install_keyring` made the init wrapper pre-fill
`ro.crypto.state=encrypted` and `ro.crypto.type=file`; during `post-fs-data`
init's `/data/misc` mkdir then saw `fscrypt_is_native()` true, failed to read
`/data/unencrypted/ref` because `/data` was not mounted, and called
`reboot_into_recovery("--prompt_and_wipe_data",
"--reason=set_policy_failed:/data/misc")` before `service recovery` started.
The deferred trigger fires only after recovery itself writes both crypto
properties, so the wrapper creates the shared `"fscrypt"` session keyring
without filling either property. There is no other `install_keyring`, no
`setprop ro.crypto.state`/`ro.crypto.type`, and no init, recovery, library,
fstab, SELinux, theme, fastboot, battery or torch change. `RUN_NUMBER` remains
`16` and `RUN_ATTEMPT` remains `1`; `.github/workflows/build-orangefox.yml`
uploads the `-next-fbe` artifact suffix (`.gitlab-ci.yml` keeps its unsuffixed
artifact name). `tests/test_fbe_keyring_trigger.py` covers the single deferred
trigger, its position and trailing newline, absence from `on init`/other
actions and absence of early crypto `setprop`; `ci/validate_static.py`
(`check_fbe_keyring_trigger`) and `ValidateStaticFbeKeyringTriggerTests` in
`tests/test_validate_static.py` enforce fail-closed trigger/test coverage with
mutation cases. **Hardware status: statically validated and unit-tested only;
not built or hardware-tested. Do not claim FBE decryption is fixed until a
hardware test proves it.** The five non-FBE fixes on this branch likewise
remain hardware-unverified.

## test/next-build integration branch

`test/next-build` is a local integration branch based on run-16 `daef8ef`
(not pushed). It combines the five non-FBE RMX3834 fixes on top of run-16:

- fastboot-only health@2.0 HAL start (unique `rmx3834-health-hal-2-0`
  service started on `sys.usb.config=fastboot` in
  `recovery/root/init.recovery.usb.rc`, fixing the fastbootd
  `IHealth::getService` block that left `sys.usb.ffs.ready=0`);
- fastboot configfs UDC bind retry helper
  (`recovery/root/system/bin/rmx3834-usb-fastboot-bind.sh` and the
  `rmx3834-usb-fastboot-bind` service/trigger in
  `recovery/root/init.recovery.usb.rc`, reachable only once the health HAL
  start lets fastbootd set `sys.usb.ffs.ready=1`);
- 720x1600 `fox_12.1` theme patch (`tools/patch_fox_theme.py`, wired into
  `ci/build_orangefox.sh` and `.github/workflows/build-orangefox.yml`);
- battery legacy sysfs reporting (`TW_USE_LEGACY_BATTERY_SERVICES := true`
  in `BoardConfig.mk`, with `TW_CUSTOM_BATTERY_PATH` unset);
- raw SPRD torch node patch (`tools/patch_flashlight.py` and the
  `OF_FLASHLIGHT_ENABLE`/`OF_FL_PATH1` settings in `fox_RMX3834.mk`).

FBE-related files remain at their `daef8ef`/run-16 state; no FBE fix is
included. `RUN_NUMBER` remains `16` and `RUN_ATTEMPT` remains `1`. The
retained GitHub workflow uploads
`OrangeFox-RMX3834-fox_12.1-run-${{ env.RUN_NUMBER }}-${{ env.RUN_ATTEMPT }}-next`.
The GitHub workflow and `ci/build_orangefox.sh` apply `graphics_drm`,
`fox_theme` and `flashlight` patches in that order before the build, fail
closed on missing files, tool errors, marker drift or `--check` failure, and
record `GRAPHICS_DRM_PATCHED.txt`, `FOX_THEME_PATCHED.txt` and
`FLASHLIGHT_PATCHED.txt`; `BUILD_SUMMARY.txt` records `fox_theme_patch` and
`torch_flashlight_patch`. The branch is statically validated and unit-tested
only; it has not been built in CI or tested on hardware. Battery and torch UI
behavior remain pending hardware confirmation, and the fastboot health HAL
start, fastboot UDC retry helper, theme layout and fastboot-path
DRM/touch/vibrator behavior are hardware-unverified.

## RMX3834 fastbootd health HAL start and configfs UDC bind retry

### Fastboot-only health@2.0 HAL start (proven root cause of ffs.ready=0)

Live fastboot-only logs show fastbootd looping once per second in libhidlbase
`getRawServiceInternal` for `android.hardware.health@2.0::IHealth/default`
(217 retries). Disassembly shows `FastbootDevice`'s constructor calls
`IHealth::getService("default", false)` before `ClientUsbTransport` opens
`/dev/usb-ffs/fastboot/ep0` and sets `sys.usb.ffs.ready=1`; generated
`IHealth::getService(name, false)` hardcodes `retry=true`, so it blocks
forever while the health HAL is absent. Recovery already ships
`/system/bin/android.hardware.health@2.0-service` and its `/system/lib64`
libraries, but the platform `health-hal-2-0` rc is disabled and never
started, and hwservicemanager lazy `ctl.interface_start` fails ("Could not
find ..."). As a result `sys.usb.ffs.ready` stays 0, init's configfs fastboot
bind action (gated on `sys.usb.ffs.ready=1`) never runs, and UDC stays empty.
The existing `rmx3834-usb-fastboot-bind` helper trigger also requires
`sys.usb.ffs.ready=1`, so the UDC retry helper only becomes reachable once
the health HAL start lets fastbootd finish transport setup and set
`sys.usb.ffs.ready=1`.

`recovery/root/init.recovery.usb.rc` defines the disabled service
`rmx3834-health-hal-2-0` running
`/system/bin/android.hardware.health@2.0-service` (`user root`, `group root`,
`capabilities WAKE_ALARM`, `file /dev/kmsg w`, `seclabel u:r:recovery:s0`)
and starts it only on `on property:sys.usb.config=fastboot`. The unique
service name avoids colliding with the platform `health-hal-2-0` definition;
it is not started on boot, ADB or sideload. Hardware confirmation is pending.

### Bounded configfs UDC bind retry helper

`recovery/root/system/bin/rmx3834-usb-fastboot-bind.sh` (mode `0755`) is a
bounded retry helper for the configfs fastboot UDC bind. Upstream OrangeFox
`init.rc` performs the single fastboot configfs bind and sets
`sys.usb.state=fastboot` even when the UDC write fails with `-19` during musb
bring-up. The helper retries only the UDC write to
`/config/usb_gadget/g1/UDC` for up to 50 attempts at 0.2 s (~10 s), reads
`sys.usb.controller` at runtime (no hardcoded controller), never writes
product/config/function links, never unbinds, and exits when the gadget is
bound, the UDC already contains the controller, or the USB mode changes.

`recovery/root/init.recovery.usb.rc` defines the
`disabled`, `oneshot` service `rmx3834-usb-fastboot-bind` (`user root`,
`group root system`, `seclabel u:r:recovery:s0`) and triggers
`start rmx3834-usb-fastboot-bind` on
`sys.usb.state=fastboot && sys.usb.config=fastboot &&
sys.usb.ffs.ready=1 && sys.usb.configfs=1`. It does not duplicate the
existing configfs bind actions.

- **Tests/validator:** `tests/test_fastboot_bind_helper.py` runs the helper
  against fake gadget/sysfs trees and checks delayed bind, already-bound,
  mode-change abort, late-controller and timeout paths plus the rc
  service/trigger contract; `tests/test_fastboot_health_service.py` checks the
  health service fields, unique service name, single fastboot-only trigger
  scope (not boot/ADB/sideload) and absence of FBE `install_keyring`.
  `ci/validate_static.py` (`check_fastboot_udc_retry`,
  `check_fastboot_health_service`) and
  `ValidateStaticFastbootUdcRetryTests`/`ValidateStaticFastbootHealthServiceTests`
  in `tests/test_validate_static.py` enforce both rc/test contracts.
- **Hardware status:** **not hardware-tested.** The health HAL start is
  intended to let fastbootd leave `getService`, open ep0 and set
  `sys.usb.ffs.ready=1`; only then can init's upstream configfs bind run and
  the UDC retry helper trigger become reachable. The health service start,
  helper retry behavior and fastbootd/DRM/touch interaction remain unverified
  on RMX3834.

## RMX3834 720x1600 fox_12.1 theme patch

`tools/patch_fox_theme.py` patches upstream OrangeFox `fox_12.1`
`bootable/recovery` theme/source files for the RMX3834 720x1600 panel using
the stock width `720/1080` and height `1600/1600` scaling model. It keeps
content above the y=1552..1600 gesture strip and edits `vars.xml`,
`settings.xml`, `customization.xml`, `install.xml`, `splash.xml` and
`gui/pages.cpp` (including the missing-height guard in `LoadDetails`). The
tool is deterministic, supports `--check`/`--dry-run`, preserves modes, writes
atomically and fails closed on missing/ambiguous anchors or partial state.

- **Build wiring:** `ci/build_orangefox.sh` and
  `.github/workflows/build-orangefox.yml` require all theme files and
  `gui/action.cpp`, apply `patch_graphics_drm`, then `patch_fox_theme`, then
  `patch_flashlight`, verify markers and `--check`, and record before/after
  SHA-256 plus markers in `GRAPHICS_DRM_PATCHED.txt`,
  `FOX_THEME_PATCHED.txt` and `FLASHLIGHT_PATCHED.txt`;
  `BUILD_SUMMARY.txt` records `fox_theme_patch` and
  `torch_flashlight_patch`.
- **Tests/validator:** `tests/test_patch_fox_theme.py` covers
  apply/idempotency/`--check`/`--dry-run`, atomic refusal, upstream
  `origin/fox_12.1` anchors and 720x1600 layout invariants;
  `ci/validate_static.py` (`check_fox_theme_patch`) and
  `ValidateStaticFoxThemePatchTests` in `tests/test_validate_static.py`
  enforce tool/build/workflow wiring, marker checks, `gui/action.cpp` and
  theme-file stub checks, patch order and the `-next-fbe` artifact suffix.
- **Hardware status:** the integrated 720x1600 theme patch is **not yet
  built or hardware-tested**; the layout changes are static/unit-verified
  only.

## RMX3834 flashlight raw SPRD node patch

RMX3834 exposes no LED-class torch node, so upstream OrangeFox
`flashlightImpl()` (which expects `<path>/brightness` and
`<path>/max_brightness`) prints `"Flashlight file not found!"` for the
configured path. The SPRD flash test node
`/sys/devices/virtual/misc/sprd_flash/test` (also reachable via
`/sys/class/misc/sprd_flash/test`, mode `0600 root:root`, SELinux
`sysfs:s0`; the upstream recovery sepolicy is permissive) was user-verified
via recovery ADB: writing `"0x0012\n"` turns the torch on and writing
`"0x0013\n"` turns it off. Writing `"0x0817"` produced no observable change,
so brightness control is not implemented.

- **Configuration:** `fox_RMX3834.mk` sets
  `OF_FLASHLIGHT_ENABLE := 1` and
  `OF_FL_PATH1 := /sys/devices/virtual/misc/sprd_flash/test`. Upstream
  `data.cpp` maps these to `of_fl_path_1`, `of_fl_path_2` and `of_flash_on`
  for `flashlightImpl()`.
- **Patch:** `tools/patch_flashlight.py` deterministically patches upstream
  `fox_12.1` `bootable/recovery/gui/action.cpp` at exact anchors. It inserts
  `sprd_flashlight_write()`, which checks `TWFunc::Path_Exists(node)`, writes
  `"0x0012\n"` when `of_flash_on` is `"0"` and `"0x0013\n"` otherwise, and
  logs a warning without crashing if the node is missing or the write fails.
  In `flashlightImpl()`, the exact marker path takes this branch and updates
  `of_flash_on` only after a successful write; the upstream
  `<path>/brightness`+`max_brightness` handling and the `OF_FL_PATH2` generic
  LED path are left unchanged. The tool is idempotent, supports `--check` and
  `--dry-run`, preserves file mode, writes atomically and fails closed on
  missing/ambiguous anchors or partial patch state.
- **Build wiring:** the next manual `build-orangefox` run
  (`ci/build_orangefox.sh` and the retained GitHub workflow) applies the tool
  after source sync and before the build, verifies the patched markers and
  `--check`, fails closed otherwise, and records before/after SHA-256 and
  markers in `artifacts/FLASHLIGHT_PATCHED.txt`. `BUILD_SUMMARY.txt` records
  `torch_flashlight_patch`; `.gitlab-ci.yml` uploads `artifacts/`.
- **Tests/validator:** `tests/test_patch_flashlight.py` covers
  apply/idempotency/`--check`/`--dry-run`, missing/ambiguous anchors,
  malformed source, atomic failure leaving the original untouched, exact
  anchors against upstream `origin/fox_12.1:gui/action.cpp`, the on/off magic
  strings and trailing newline, `of_flash_on` state toggle, missing-node and
  write-failure paths, and unchanged generic LED/`OF_FL_PATH2` behavior.
  `ci/validate_static.py` enforces the tool contract, `fox_RMX3834.mk`
  markers and build/workflow wiring; `tests/test_validate_static.py` adds
  `ValidateStaticTorchFlashlightTests` mutation fixtures.
- **Hardware status:** the raw node protocol was user-tested via recovery ADB
  (`"0x0012\n"` on, `"0x0013\n"` off); the integrated OrangeFox UI torch
  toggle on RMX3834 is **not yet hardware-tested**. `"0x0817"` brightness
  control is not implemented.

## GitLab CI

The repository CI runs on GitLab at
<https://gitlab.com/erm471/android_device_realme_RMX3834> and is defined in
[`.gitlab-ci.yml`](.gitlab-ci.yml). The former GitHub Actions workflow files
were removed; their historical runs are listed under
[Historical GitHub Actions runs](#historical-github-actions-runs-pre-gitlab).
GitLab CI has two stages, `validate` then `build`; pipeline creation is
limited by `workflow:rules` to merge request pipelines, pushes to `orangefox`
or `main`, and web pipelines.

### `validate` job

Lightweight static validation only — no AOSP sync, build, or stock-image
downloads. It runs on `python:3.11-slim` (timeout 30 minutes, `interruptible:
true`) and uses no extra packages.

- Runner: untagged, so it uses the small free GitLab.com hosted runner (or an
  untagged self-managed runner) with the Docker executor (default image
  `python:3.11-slim`).
- Rules: merge request pipelines, pushes to `orangefox`/`main`, and web
  pipelines.
- Variables: `RMX3834_SKIP_STOCK_TESTS=1` (the 75 MB stock CPIO fixture and
  `/opt/rmx3834` exist only on the maintainer workstation, so stock-fixture
  tests skip cleanly on CI; synthetic and checked-in prebuilt checks still
  run) and `PYTHONDONTWRITEBYTECODE=1`.
- Steps:
  1. Unit tests:
     `python3 -m unittest discover -s tests -p 'test*.py' -v`.
  2. Byte-compile every `*.py` (excluding `.git`):
     ```bash
     find . -path ./.git -prune -o -name '*.py' -print0 \
       | xargs -0 -r -n 1 python3 -m py_compile
     ```
  3. Shell syntax check every `*.sh` (excluding `.git`):
     ```bash
     find . -path ./.git -prune -o -name '*.sh' -print0 \
       | xargs -0 -r -n 1 bash -n
     ```
  4. Static validation: `python3 ci/validate_static.py`.

### `build-orangefox` job (manual only)

Heavy OrangeFox `fox_12.1` build, run by
[`ci/build_orangefox.sh`](ci/build_orangefox.sh). It is **manual-only** and
never starts automatically on push or merge request.

- Rules: `when: never` for merge request pipelines; `when: manual` with
  `allow_failure: true` for pushes to `orangefox`/`main` and web pipelines.
  It is in the `build` stage, so `validate` must pass before the manual job
  can be played. A manual job with `allow_failure: true` does not block the
  pipeline status if left unplayed.
- Image/runner: `image: ubuntu:22.04`, tagged `saas-linux-xlarge-amd64`
  (GitLab.com hosted Linux xlarge: 16 vCPU, 64 GB RAM, 200 GB storage). That
  runner requires GitLab Premium/Ultimate or an active trial; on the free plan
  the manual job stays pending. It clears the fail-closed 45 GiB free-disk
  floor but is below the 300 GB recommended full build environment (RAM is
  above the 32 GB recommendation). For self-managed runners, replace the job
  `tags:` and provide sufficient disk/RAM/timeout.
- Timeout/concurrency: `timeout: 6h`, `interruptible: false`,
  `resource_group: build-orangefox-$CI_COMMIT_REF_SLUG` (serializes builds per
  ref and never cancels an in-progress build).
- Artifacts: uploaded `when: always` (including failed builds) as
  `OrangeFox-RMX3834-fox_12.1-run-${RUN_NUMBER}-${RUN_ATTEMPT}`, path
  `artifacts/`, `expire_in: 14 days`. Download them from the pipeline/job page
  or the GitLab job artifacts API before expiry.

#### Variables

| Variable | Default | Validation / behavior |
| --- | --- | --- |
| `RUN_NUMBER` | `"16"` (global in `.gitlab-ci.yml`) | Internal build number, positive integer 1-10 digits. Override per pipeline via **Run pipeline** variables (or a project CI/CD variable) and update the default for the next run. Used in `BUILD_SUMMARY.txt` and the artifact name `OrangeFox-RMX3834-fox_12.1-run-${RUN_NUMBER}-${RUN_ATTEMPT}` (e.g. `OrangeFox-RMX3834-fox_12.1-run-16-1`). |
| `RUN_ATTEMPT` | `"1"` (global) | Internal attempt suffix, positive integer 1-10 digits. |
| `REFERENCE_VENDOR_BOOT_URL` | unset/empty | Optional direct HTTPS URL to a stock `vendor_boot` image. Max 2048 chars, no whitespace/control characters; downloaded with `curl --proto '=https' --proto-redir '=https' --tlsv1.2 --globoff`, max 256 MiB, connect timeout 30 s, max time 1800 s, retries 3; the URL is never echoed/logged because signed URLs may contain credentials. |
| `OF_DEFAULT_KEYMASTER_VERSION` | unset/empty | Optional KeyMint version; max 16 chars, `^[0-9]+(\.[0-9]+)?$`; exported as `OF_DEFAULT_KEYMASTER_VERSION` only when non-empty. Not present in makefiles; leave empty unless verified (stock uses KeyMint 2.0). |
| `RMX3834_SKIP_STOCK_TESTS` | `"1"` in `validate` | Skips tests needing the 75 MB stock CPIO fixture / `/opt/rmx3834`. |
| `PYTHONDONTWRITEBYTECODE` | `"1"` (global) | Avoids Python bytecode caches in the checkout; `py_compile` still checks every `.py`. |

The former GitHub Actions `runner` input and `REFERENCE_VENDOR_BOOT_ARTIFACT` /
`REFERENCE_VENDOR_BOOT_RUN_ID` artifact-download route are **not supported**
on GitLab: the build script rejects the artifact/run-id variables with a
clear error and selects the runner through GitLab tags/runner configuration
instead. Use `REFERENCE_VENDOR_BOOT_URL` (or leave it unset). Lowercase
`reference_vendor_boot_url` / `of_default_keymaster_version` are also rejected
early because GitLab CI variable names are case-sensitive.

#### Build script steps

`bash ci/build_orangefox.sh` validates inputs, then runs the fail-closed build:

1. Validate variables and show GitLab/runner environment (`CI_PROJECT_PATH`,
   pipeline/job IDs, ref, commit, runner description, internal `RUN_NUMBER`).
2. Reset the per-run work directories (`$CI_PROJECT_DIR/.gitlab-build` and
   `$CI_PROJECT_DIR/artifacts`; overridable with `RMX3834_CI_WORK_DIR` /
   `RMX3834_CI_ARTIFACTS_DIR`, which must stay inside the repository root).
3. Free disk space and install build dependencies **only** inside an ephemeral
   container (`/.dockerenv` or `/run/.containerenv`); self-managed shell
   runners skip cleanup and `apt-get` and must pre-provision dependencies.
4. Ensure `python` resolves to Python 3, check required host commands, then
   enforce the **45 GiB free-disk floor** in the workspace filesystem
   (fail-closed; 300 GB recommended for a full build environment).
5. Install the `repo` launcher from `storage.googleapis.com`.
6. Sync OrangeFox sources: remove generated `OrangeFox_sync` / `workspace`,
   clone `https://gitlab.com/OrangeFox/sync.git`, run
   `bash ./orangefox_sync.sh --branch 12.1 --path "$WORK_ROOT/workspace"`,
   verify `build/envsetup.sh`,
   `bootable/recovery/minuitwrp/graphics_drm.cpp`,
   `vendor/recovery/OrangeFox_A12.sh`, `vendor/twrp` and executable
   `vendor/recovery/tools/magiskboot`.
7. Copy this device tree to `workspace/device/realme/RMX3834` (`git archive
   HEAD` when the checkout is a git work tree, otherwise an excluded tar
   snapshot) and verify required makefiles exist.
8. Download and validate the optional reference stock `vendor_boot` URL
   (regular non-empty file 4 KiB–256 MiB, `VNDRBOOT` magic, header version 4),
   log its SHA-256, and export `FOX_REFERENCE_VENDOR_BOOT_IMAGE` only when
   present.
9. Apply the audited RMX3834 run-8 `minuitwrp/graphics_drm.cpp` patch with
   `tools/patch_graphics_drm.py`: resolve the tool from the repo or checked-out
   device tree, log SHA-256 before/after, require `plane_prop_takes`,
   `DRM_MODE_PROP_IMMUTABLE`, `has_mode_properties` and `number_of_lms = 1`,
   reject the old unconditional zpos-add pattern, write
   `artifacts/GRAPHICS_DRM_PATCHED.txt`, and warn only if legacy
   `issue_atomic/graphics_drm.cpp` exists (never copy or apply it).
10. Prepare build stubs and locate `magiskboot`: create empty
    `vendor/twrp/build/envsetup.sh` if missing; create a non-empty stub
    `frameworks/base/services/core/xsd/vts/Android.mk` if missing/empty
    (OrangeFox envsetup checks it); find executable `magiskboot` under
    `vendor/recovery/tools/magiskboot` or `vendor/twrp/tools/magiskboot`
    (fallback search under `vendor`). Error if a reference was requested and
    no `magiskboot` exists; otherwise warn.
11. Build with the same environment as the former workflow:
    ```bash
    export FOX_BUILD_DEVICE=RMX3834
    export FOX_AB_DEVICE=1
    export FOX_VIRTUAL_AB_DEVICE=1
    export FOX_VANILLA_BUILD=1
    export FOX_VENDOR_BOOT_RECOVERY=1
    export ALLOW_MISSING_DEPENDENCIES=true
    export LC_ALL=C LANG=C
    # optionally export OF_DEFAULT_KEYMASTER_VERSION / FOX_REFERENCE_VENDOR_BOOT_IMAGE
    source build/envsetup.sh
    lunch twrp_RMX3834-eng
    mka adbd vendorbootimage -j"$(nproc)"
    ```
    The build output is tee'd to `artifacts/build.log`; the envsetup return
    code is logged for diagnostics only, and the script verifies that the
    `lunch` shell function is defined before continuing.
12. Verify reference repack (when a reference was requested) by parsing
    `out/target/product/RMX3834/vendor_boot.img` header v4 and fragment table
    (`ci/verify_reference_merge.py`):
    - Missing/unreadable/bad-geometry image or fragments ->
      `REFERENCE_MERGE_UNVERIFIED.txt` and failure.
    - No PLATFORM fragment, PLATFORM size <= 4 bytes, or no non-empty
      RECOVERY fragment -> writes `DO_NOT_FLASH_WHOLE.txt` and fails.
    - Non-empty PLATFORM and RECOVERY -> writes
      `REFERENCE_MERGE_VERIFIED.txt`.
    - Stock PLATFORM-only references leave PLATFORM at 4 bytes and therefore
      fail closed with `DO_NOT_FLASH_WHOLE.txt`.
    - If the build failed and produced no image, a warning plus
      `DO_NOT_FLASH_WHOLE.txt` is recorded; if the build succeeded without an
      image, the job fails.
13. Verify the run-8 diagnostic payload in the built `vendor_boot.img` with
    `tools/verify_diag_image.py` (repo or checked-out tree fallback) and write
    `DIAG_PAYLOAD_VERIFIED.txt`.
14. Verify the run-14 KeyMint patchlevel override properties in
    `$OUT_DIR/recovery/root/prop.default`: fail closed unless
    `ro.build.version.security_patch=2026-11-01` and
    `ro.vendor.build.security_patch=2026-07-01` (the exact
    `KEYMINT_PATCHLEVEL_OVERRIDES` values, an override check rather than a
    stock-value match), and verify `tools/prepare_recovery.py` defines the
    same mapping.
15. Verify the run-15 boot HAL compatibility overlay: `verify_run15_stage`
    fails closed unless prepared
    `$OUT_DIR/recovery/root/system/lib64/boot-compat/libc++.so` and
    `libbase.so` are regular non-empty ELF files matching the stock SHA-256
    hashes and the overlay `android.hardware.boot@1.2-service.rc` contains
    the exact `boot-hal-1-2` lines and single service-block
    boot-compat-first `LD_LIBRARY_PATH`.
15a. Verify the run-16 stock SPRD boot wrapper, rc, hwservice label and boot
    impl: `verify_run16_stage` checks the prepared wrapper is a regular 0755
    ELF of 26,080 B with the stock SHA-256, the rc launches that wrapper with
    all three interfaces and `/system/lib64/hw` in the `LD_LIBRARY_PATH`, the
    prepared `vendor_hwservice_contexts` has only the
    `vendor.sprd.hardware.boot::IBootControl` ->
    `u:object_r:hal_bootctl_hwservice:s0` line, the stock boot impl is ELF,
    and both AIDL boot services remain disabled.
16. Inspect built `vendor_boot.img` and `OrangeFox*.img` with `unpack_bootimg`
    and `avbtool info_image` when available; list ZIP contents if present;
    write `vendor_boot_header_summary.txt` with parsed header/fragment info
    (PLATFORM/RECOVERY/DLKM types, sizes, offsets, names).
17. Collect `vendor_boot.img`, `OrangeFox*.img`, `OrangeFox*.zip`,
    `OrangeFox*.md5` if produced; write `SHA256SUMS.txt`,
    `DEPLOYMENT-CAUTION.txt` (repeating flashing, AVB, reference-repack,
    graphics-DRM, run-12/run-13 KeyMint `-33` results, run-14 and run-15
    hardware results, run-16 pending build/hardware cautions, gatekeeper
    `err=110` missing
    userspace TAM loader limitation) and `BUILD_SUMMARY.txt` (run number, result, markers including
    `run11_vintf_selinux_ueventd_overlay`,
    `run12_linkerconfig_env_selinux_boot_overlay`,
    `run14_patchlevel_prop_override`,
    `run14_patchlevel_prop_override_verify`, `run15_boot_hal_overlay`,
    `run15_boot_hal_compat_verify`, `run16_boot_hal_provider` and
    `run16_boot_hal_verify`, GitLab pipeline/job IDs).
    An `EXIT` trap performs marker verification where applicable and artifact
    collection even on early setup failures.

#### Runner requirements and hosted xlarge caveats

The `validate` job is untagged and uses the small free GitLab.com runner. The
manual `build-orangefox` job is tagged `saas-linux-xlarge-amd64`, the
GitLab.com hosted Linux xlarge runner (16 vCPU, 64 GB RAM, 200 GB storage),
which requires GitLab Premium/Ultimate or a trial; on the free plan the job
stays pending instead of running. That runner clears the fail-closed 45 GiB
free-disk floor checked by `ci/build_orangefox.sh` before sync, but its
200 GB storage is below OrangeFox's 300 GB recommended full build environment
(its 64 GB RAM is above the 32 GB recommendation).

A full `fox_12.1` sync/build also needs a multi-hour job timeout; the job sets
`timeout: 6h`, and the project/runner maximum timeout must allow it. To use a
self-managed runner instead, replace the job's `tags:` in `.gitlab-ci.yml`
with matching tags and provide sufficient disk and RAM (300 GB / 32 GB
recommended). Containerized runners install the apt dependency list inside the
job; shell runners skip disk cleanup/apt and must pre-provision dependencies.
Do not cancel an in-progress build (`interruptible: false`) and do not run two
builds concurrently on the same runner.

#### GitLab CI build runs

- **Run-11 built and hardware-tested:** commits `bd4dbce`, `7ea9263` and
  `34c65fd` were pushed to GitLab `origin/orangefox`. Pipeline `3258401560` /
  build job `19376042905` succeeded on `saas-linux-xlarge-amd64` at commit
  `34c65fd`; artifact `OrangeFox-RMX3834-fox_12.1-run-11-1-artifacts.zip` was
  downloaded and verified under `/opt/rmx3834/rmx3834-artifacts/run-11/`
  (build summary: commit `34c65fd`, `run_number: 11`, job `19376042905`,
  pipeline `3258401560`). Run-11 was hardware-tested on normal recovery
  (live logs under `/opt/rmx3834/rmx3834-artifacts/run-11/live/`;
  `recovery.log` header built Tue Dec 29 04:51:35 2026, pid 290): it reached
  the OrangeFox splash/UI with DRM rendering, then stalled at decryption with
  `Using additional fstab for decryption /etc/additional.fstab`. Logcat shows
  the keymint loader failure (`__buffer_bound_check` plus rootfs
  `/system/etc/ld.config.txt` `getattr` denial), gatekeeper Trusty `err=110`,
  and the boot AIDL `__libcpp_verbose_abort` crash-loop. Run-12 addressed
  those startup failures and was then hardware-tested; see
  [Run-11 build and hardware results](#run-11-build-and-hardware-results) and
  [Run-12 linker config, service environment/SELinux and boot AIDL repair](#run-12-linker-config-service-environmentselinux-and-boot-aidl-repair).
- **Run-11 fastboot path unconfirmed:** the existing fastboot-path log (built
  Mon Dec 28 10:09:15 2026, with `update_plane_fb -22` and janky
  touch/theme/vibrator) is from the run-10 build, so run-11's
  `update_plane_fb()` blank-state guard has no hardware confirmation on the
  fastboot path yet. Run-10 tested the run-8 DRM startup fixes. Fastboot-path
  DRM/touch/torch/vibrator retests remain deferred.
- **Run-12 built and hardware-tested:** commit `0bb2f2b` ("Run #12: linker
  config, keymint/gatekeeper env and boot AIDL fixes") built in GitLab
  pipeline `3258875360` / build job `19378803758` on
  `saas-linux-xlarge-amd64`; artifact `OrangeFox-RMX3834-fox_12.1-run-12-1`
  was verified under `/opt/rmx3834/rmx3834-artifacts/run-12/` (build
  summary: commit `0bb2f2b`, `run_number: 12`, job `19378803758`, pipeline
  `3258875360`). Run-12 normal-recovery hardware testing reached the OrangeFox
  UI and started VINTF/`keystore2`/KeyMint 2.0, but `/data` decryption failed
  with KeyMint `ErrorCode(-33)` `INVALID_KEY_BLOB` (stale/empty recovery
  security_patch properties versus stock `2026-05-01`); gatekeeper Trusty
  `err=110` remains unresolved. See
  [Run-12 build and hardware results](#run-12-build-and-hardware-results) and
  [Run-13 KeyMint patchlevel property override](#run-13-keymint-patchlevel-property-override).
- **Run-13 built and hardware-tested:** commit `123b7b2` ("Run #13: override
  stock KeyMint security patch props") built in GitLab pipeline `3260181594` /
  build job `19387572599` on `saas-linux-xlarge-amd64` and was hardware-tested
  on RMX3834 normal recovery (active slot `_b`): OrangeFox UI reached, the
  KeyMint patchlevel-format warning disappeared and KeyMint started
  (`KmVersion 200`), but `/data` metadata decrypt still failed with KeyMint
  `ErrorCode(-33)` `INVALID_KEY_BLOB` because the installed Android 17 keyblob
  tags OS `202611`, vendor `20260701`, boot `20260701` while run-13 props were
  OS `202605`, vendor `20260501`. Active `vbmeta_b` already has
  `com.android.build.boot.security_patch=2026-07-01`. See
  [Run-13 KeyMint patchlevel property override](#run-13-keymint-patchlevel-property-override).
- **Run-14 built and hardware-tested:** commit `db3f801` ("Run #14: align
  KeyMint patchlevel properties") built in GitLab pipeline `3260481295` / build
  job `19389705762` on `saas-linux-xlarge-amd64` and was hardware-tested on
  normal recovery. The KeyMint keyblob upgrade succeeded with zero
  `ErrorCode(-33)` errors, confirming the patchlevel fix; `/data` mount then
  waited in `cp_needsCheckpoint()` on HIDL `IBootControl` while `boot-hal-1-2`
  crash-looped on `__libcpp_verbose_abort`, stalling the UI at the splash.
  See
  [Run-14 KeyMint patchlevel alignment with installed Android 17 keyblob](#run-14-keymint-patchlevel-alignment-with-installed-android-17-keyblob).
- **Run-15 built and hardware-tested; run-16 pending:** run-15 added the
  per-service `system/lib64/boot-compat` directory populated at prepare time
  from stock `libc++.so`/`libbase.so` plus the `boot-hal-1-2` rc and
  `verify_run15_stage`. Hardware testing confirmed the compat libs load and
  the patchlevel props work, but the AOSP 1.2 wrapper rejected the stock SPRD
  implementation descriptor and the built/live `vendor_hwservice_contexts`
  was 0 B, so `boot-hal-1-2` exited with status 1 and `/data` stayed
  unmounted. Run-16 overlays the stock SPRD HIDL wrapper, updates the rc
  `LD_LIBRARY_PATH` with `/system/lib64/hw`, adds the one-line
  `vendor_hwservice_contexts` label, sets `RUN_NUMBER` default 16 with
  `verify_run16_stage`, and is prepared locally and statically validated but
  not yet built on GitLab CI or tested on hardware. Gatekeeper `err=110`
  remains a separate unresolved issue (missing userspace TAM loader
  `vendor.tsupplicant`/`com.android.trusty.tamanager`; `/odm` mounts at 19.032
  before the first TA request at 23.740, and `gatekeeper.elf` is present; the
  HAL still registers `IGatekeeper/default`, and gatekeeper did not block
  run-14 metadata key retrieval/keyblob upgrade/call to mount
  metadata-encrypted `/data`; run-16 leaves gatekeeper unchanged). See
  [Run-16 stock SPRD HIDL boot wrapper](#run-16-stock-sprd-hidl-boot-wrapper)
  and
  [Run-15 boot HAL compatibility libraries](#run-15-boot-hal-compatibility-libraries).

#### Historical GitHub Actions runs (pre-GitLab)

These runs are retained for history only; the `.github/workflows/` files are no
longer in the tree. They were executed by GitHub Actions before the migration
to `.gitlab-ci.yml`/`ci/build_orangefox.sh`:

- Historical `validate.yml` succeeded on the `orangefox` push (run
  [51718033505](https://github.com/erm47/android_device_realme_RMX3834/actions/runs/51718033505))
  and again on commit `d8112cf` (run #6), completing unit tests, `py_compile`,
  `bash -n` and `validate_static.py` (then at `.github/scripts/validate_static.py`).
- Historical manual-dispatch run
  [51742999219](https://github.com/erm47/android_device_realme_RMX3834/actions/runs/51742999219)
  (run 5) succeeded on commit `d8112cf` on `ubuntu-latest`; see [Completed
  historical GitHub Actions build run (run 51742999219)](#completed-historical-github-actions-build-run-run-51742999219).
- Historical run-7 build `52072117086` (commit `4afbb04`) completed
  `2026-12-27T07:58:10Z` with the build step succeeding and its artifact
  uploaded; its verifier step failed only on the verifier path bug fixed
  locally, and the run-7 artifact was later tested on hardware (see
  [Run-7 diagnostic build](#run-7-diagnostic-build)).
- Run-8, run-11, run-12, run-13, run-14, run-15 and run-16 were developed
  after the GitLab CI migration; run-11, run-12, run-13, run-14 and run-15
  were built and normal-recovery-tested via GitLab CI while run-16 awaits
  build and hardware testing (see [GitLab CI build runs](#gitlab-ci-build-runs) above).

#### Completed historical GitHub Actions build run (run 51742999219)

Historical GitHub Actions `build-orangefox.yml` run 5 (run id
[51742999219](https://github.com/erm47/android_device_realme_RMX3834/actions/runs/51742999219))
succeeded on commit `d8112cf` (`RMX3834: pass header v4 and load offsets to
mkbootimg`), manually dispatched on `ubuntu-latest`; `Validate Device Tree`
also succeeded on the same commit (run #6).

- Historical GitHub Actions job `159958159717` steps 17-22 all succeeded;
  step 18 reference repack was skipped because no reference vendor_boot was
  supplied. The build step took 43m43s and the whole job ran 51m23s
  (06:54:10–07:45:12 UTC).
- GitHub Actions artifact `OrangeFox-RMX3834-fox_12.1-run-5-1` (artifact id
  `17834535835`, 153,354,337 bytes) was uploaded 2026-12-25 07:45:12 UTC and
  expires 2027-01-08 07:45:05 UTC (14 days). Its 9 files are
  `vendor_boot.img`, `OrangeFox-R12.0-Unofficial-RMX3834.img`,
  `OrangeFox-R12.0-Unofficial-RMX3834.zip` (84 MB update ZIP),
  image/ZIP MD5 checksum files, `SHA256SUMS.txt`,
  `vendor_boot_header_summary.txt`, `build.log`, and
  `DEPLOYMENT-CAUTION.txt`. Neither `DO_NOT_FLASH_WHOLE.txt` nor
  `REFERENCE_MERGE_VERIFIED.txt` is present because reference repack was
  skipped.
- `vendor_boot.img` and `OrangeFox-R12.0-Unofficial-RMX3834.img` are both
  104,857,600 bytes with identical SHA-256
  `fec7b0e80eade0dd3fb15ed2f39790fd2619cc6a4481b293a4dfbb4905b1fb84`.
  The ZIP contains `recovery.img` (104,857,600 bytes),
  `vendor_ramdisk_recovery.cpio` (38,017,250 bytes), `magiskboot`,
  `flash-ramdisk.sh/.bat`, `flash-whole-image.sh/.bat`, `update-binary`,
  `Magisk.zip`, `uninstall.zip`, `AromaFM.zip`, and related installer files.
- Verified `vendor_boot.img` header: `VNDRBOOT` v4, page size 4096, kernel
  load `0x00008000`, ramdisk load `0x05400000`, tags `0x00000100`, DTB
  address `0x01f00000`, DTB size 134,558 bytes, header size 2128 bytes,
  vendor ramdisk total 38,017,254 bytes, vendor cmdline
  `console=ttyS1,115200n8 bootconfig` (single `bootconfig`), bootconfig size
  57 bytes. Fragment table has 2 entries: PLATFORM (type 1) 4 bytes at offset
  0 (empty) and RECOVERY (type 2) 38,017,250 bytes at offset 4, name
  `recovery`.
- AVB hash footer present: AOSP test key (`SHA256_RSA4096`, public key SHA-1
  `2597c218aae470a130f61162feaae70afd97f011`, rollback index 0), not stock
  keys; fingerprint property
  `realme/RMX3834/RE5C9F:15/AP3A.240905.015.A2/T.R4T2.1777915073:user/release-keys`.
- Prepare log: stock ramdisk merge saw 1,136 entries (264 created), the
  overlay applied 35 files, and 587 missing stock property keys were merged
  into `prop.default`.

The built image and ZIP are **not device-verified**; see
[Critical flashing warning](#critical-flashing-warning) before using the
artifact.

## Graphics DRM decision

`issue_atomic/` is intentionally empty and **no `issue_atomic/graphics_drm.cpp`
is present or supported**. Since the run-7 hardware findings, GitLab CI
(`ci/build_orangefox.sh`) no longer keeps upstream
`bootable/recovery/minuitwrp/graphics_drm.cpp` unpatched: it applies the
audited run-8 fix with `tools/patch_graphics_drm.py` against the synced
upstream file (see
[Run-8 graphics DRM patch and diagnostics](#run-8-graphics-drm-patch-and-diagnostics)).
The patch targets the RMX3834 `sprd-drm` findings: no `mode_properties`
connector property (set `number_of_lms = 1` when absent), immutable `zpos`
rejected with `-EINVAL` (skip immutable plane properties via
`plane_prop_takes()`), plus a later plane-count check and first-plane logging.
`issue_atomic/graphics_drm.cpp` is still rejected and not copied; the CI
build script only warns if one exists.

The RMX3760 reference file is an older non-atomic DRM implementation (444
lines, 15,592 bytes, SHA-256
`74cc2e2a5e78d38965557bde0fece0ba16b7b6eb648d1b034a708d8a07a01be6`)
with audited error-path defects (NULL dereference in
`disable_non_main_crtcs`, `res` double-free paths, stale `drm_fd`,
`drmModePageFlip` failure returning without timeout handling, leaked draw
buffer in `drm_exit`, surface mismatch in `drm_blank`) and no RMX3834
validation. It is not resurrected. See
[`recovery/OVERLAY_AUDIT.md`](recovery/OVERLAY_AUDIT.md) section 6 for the
original audit. Run-10 hardware testing confirmed the run-8 startup fixes.
Run-11 normal-recovery hardware testing reached the OrangeFox splash/UI with
DRM rendering; the run-11 blank-state guard's fastboot path still has no
hardware confirmation because the existing fastboot-path log (built Mon Dec
28 10:09:15 2026, with `update_plane_fb -22` and janky touch/theme/vibrator)
is from the run-10 build. Run-12 reached the OrangeFox UI on normal recovery,
but its fastboot-path DRM/touch/torch/vibrator retests remain deferred;
run-13 was built and hardware-tested on normal recovery (UI reached,
patchlevel warning gone, KeyMint started, `/data` still `-33` because of the
newer installed keyblob); run-14 was built and hardware-tested (KeyMint
keyblob upgrade succeeded with zero `-33` errors, then `/data` mount waited on
`IBootControl` while `boot-hal-1-2` crash-looped on
`__libcpp_verbose_abort`); run-15 was built and hardware-tested (compat libs
loaded, but the AOSP wrapper rejected the stock SPRD descriptor and the live
hwservice label was empty), and run-16 targets those failures and awaits
build/hardware testing.

## Local verification commands

Run from the device tree root. On the maintainer host (without the `lz4` CLI
or `g++`), `ci/validate_static.py` reports **146 passed, 0 failed, 1 warning**
(the warning is the intentionally optional absent
`issue_atomic/graphics_drm.cpp`); `tests/test_validate_static.py` reports
**65 tests OK**, `tests/test_patch_flashlight.py` reports **12 tests OK (1
skipped: g++ stub unavailable)**, `tests/test_patch_fox_theme.py` reports
**16 tests OK**, `tests/test_fastboot_bind_helper.py` reports **12 tests OK**,
`tests/test_fastboot_health_service.py` reports **3 tests OK**,
`tests/test_fbe_keyring_trigger.py` reports **5 tests OK** and
`tests/test_ramdisk_tools.py` reports **27 tests OK (2 skipped)**. Full
`discover` (with `RMX3834_SKIP_STOCK_TESTS=1`) reports **178 tests OK (26
skipped)** — the skips require the unavailable `lz4`/stock fixture or `g++`
compiler. The
`tests/test_verify_diag_image.py` synthetic stock fixture supplies synthetic
stock `libc++.so`/`libbase.so` for run-15 prepare. The recorded run-7 local
verifier fix passed 9/9.

```bash
# Unit tests (static-validator and ramdisk-tool suites; stock-fixture tests
# skip with RMX3834_SKIP_STOCK_TESTS=1; LZ4-image and compiler-stub tests skip
# automatically where lz4/g++ are unavailable)
RMX3834_SKIP_STOCK_TESTS=1 PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test*.py' -v

# Byte-compile all Python files
python3 -m py_compile ci/*.py tools/*.py tests/*.py

# Shell syntax checks
find . -path ./.git -prune -o -name '*.sh' -print0 \
  | xargs -0 -r -n 1 bash -n

# Static validation (sizes/hashes, makefile contracts, fstab/flags, XML,
# init rc, banned/stale tokens, run-11 VINTF/SELinux/ueventd/DRM guards,
# run-12 linker-config/service-env/SELinux/boot-AIDL/audit/replacement guards,
# run-14 KeyMint KEYMINT_PATCHLEVEL_OVERRIDES/contract/test/audit/build guards
# run-15 boot-HAL boot-compat prepare/rc/test/audit/build guards and
# run-16 stock SPRD wrapper/rc/hwservice label/audit/build/CI guards)
PYTHONDONTWRITEBYTECODE=1 python3 ci/validate_static.py

# Optional GitLab CI YAML syntax check when yq is available
yq eval '.' .gitlab-ci.yml >/dev/null
```

The unit tests cover LZ4-legacy decoding (both ctypes and pure-Python paths,
caps, malformed frames), safe CPIO extraction (path traversal, absolute paths,
symlink escapes, pre-existing destination symlinks, duplicates, CRC/raw
formats, modes/mtimes/hardlinks), property merging, protected-file and
repeated-run idempotency behavior of `prepare_recovery.py`, the shell wrapper,
the run-8/run-11 `graphics_drm.cpp` patcher (including blank-state guard
drift/refusal coverage) and its atomic/refusal behavior, the flashlight and
720x1600 theme patchers, the fastboot UDC retry helper/rc contract and the
fastboot health service/trigger/scoping contract, the run-8 diagnostic
verifier contract, the run-11, run-12, run-14, run-15, run-16, battery, torch,
fastboot and theme static-validator checks (VINTF,
SELinux/init, ueventd, DRM guard/build wiring, linker config, service
env/SELinux, disabled boot AIDL, audit section 15, sepolicy/libc++
replacement rejection, KeyMint `KEYMINT_PATCHLEVEL_OVERRIDES`
contract/test/audit/build guards, boot-compat prepare/rc/test/audit/build
guards, audit section 18, run-16 stock wrapper, exact rc, one-line hwservice
label, audit section 19, battery legacy flag, flashlight makefile/tool/CI,
fastboot health service/trigger, fastboot helper/trigger, theme
tool/build/CI and mutation rejection), and stock-fixture checks when the
fixture is available.

No local AOSP build was run on the maintainer host. The GitLab CI
configuration in `.gitlab-ci.yml` and the local checks above are validated
statically. Run-11 was built on GitLab CI (pipeline `3258401560` / job
`19376042905`, commit `34c65fd`) and hardware-tested on normal recovery; see
[GitLab CI build runs](#gitlab-ci-build-runs). Run-12 was built on GitLab CI
(pipeline `3258875360` / job `19378803758`, commit `0bb2f2b`) and
hardware-tested on normal recovery: it reached the OrangeFox UI and started
VINTF/`keystore2`/KeyMint 2.0, but `/data` decryption failed with KeyMint
`ErrorCode(-33)` `INVALID_KEY_BLOB` (stale/empty recovery patchlevels vs
stock `2026-05-01`) and gatekeeper Trusty `err=110` remains unresolved.
Run-13 was built on GitLab CI (pipeline `3260181594` / job `19387572599`,
commit `123b7b2`) and hardware-tested on normal recovery: UI reached,
patchlevel-format warning gone, KeyMint started, but `/data` metadata decrypt
still failed `-33` against the newer installed keyblob; run-14 applied the
exact props and hardware testing confirmed KeyMint keyblob upgrade succeeded
with zero `-33` errors, exposing the boot HAL `IBootControl` pre-UI blocker.
Run-15 was built and hardware-tested: the boot-compat libs loaded, but the
AOSP 1.2 wrapper rejected the stock SPRD implementation descriptor and the
live hwservice label was empty, so `/data` stayed unmounted; run-16 targets
those two failures. Historically on GitHub Actions,
`validate.yml` succeeded
(run 51718033505 and run #6 on commit `d8112cf`) and the manual-dispatch
`build-orangefox.yml` succeeded in run 51742999219 on commit `d8112cf` (see
[Historical GitHub Actions runs](#historical-github-actions-runs-pre-gitlab)).
Run-7 was later tested on physical RMX3834 hardware (see
[Run-7 hardware findings](#run-7-hardware-findings)); run-10 tested the run-8
DRM startup path on hardware and exposed the blanked-fastboot `-22` and
normal-recovery overlay failures. Run-11 was built and normal-recovery-tested:
it reached the OrangeFox UI with DRM rendering, then stalled at decryption
with the keymint loader/rootfs `ld.config.txt` failure, gatekeeper Trusty
`err=110` and boot AIDL crash-loop; its fastboot blank-state-guard path
remains unconfirmed (the existing fastboot-path log is from the run-10
build). Fastboot-path DRM/touch/torch/vibrator retests remain deferred.
Local tools available during preparation included `python3`,
`unpack_bootimg`, `mkbootimg`, `avbtool`, `bash`, `jq`, `perl` and `yq`;
`make`, `gcc`, `mkbootfs`, `mkfs.erofs` and the `lz4` CLI were not on `PATH`.
No files were downloaded.

## Device-pending verification

Run-7 was booted on physical RMX3834 hardware and reached userspace, but
display DRM failed with `-EINVAL` (`-22`) and `adbd` kept restarting (see
[Run-7 hardware findings](#run-7-hardware-findings)). Run-10 hardware testing
confirmed the run-8 DRM startup fixes (single-LM fallback and immutable `zpos`
skip) and identified the fastboot-path blanked atomic commit failure
(`ret=-22`) plus normal-recovery VINTF/SELinux/init/ueventd failures
documented in `recovery/DRM_UI_AUDIT.md` and `recovery/OVERLAY_AUDIT.md`
section 14. Run-11 was built on GitLab CI (pipeline `3258401560` / job
`19376042905`, commit `34c65fd`) and hardware-tested on normal recovery
(live logs in `/opt/rmx3834/rmx3834-artifacts/run-11/live/`; `recovery.log`
header built Tue Dec 29 04:51:35 2026, pid 290): it reached the OrangeFox
splash/UI with DRM rendering, then stalled at decryption with `Using
additional fstab for decryption /etc/additional.fstab`. Logcat showed the
keymint loader failure (`__buffer_bound_check` plus rootfs
`/system/etc/ld.config.txt` `getattr` denial), gatekeeper Trusty `err=110`
and the boot AIDL `__libcpp_verbose_abort` crash-loop. Run-12 was built on
GitLab CI (pipeline `3258875360` / job `19378803758`, commit `0bb2f2b`) and
hardware-tested on normal recovery (live logs under
`/opt/rmx3834/rmx3834-artifacts/run-12/live/`): VINTF processing,
`keystore2` and KeyMint 2.0 started and the OrangeFox UI was reached, but
`/data` decryption failed with KeyMint `ErrorCode(-33)` `INVALID_KEY_BLOB`
because the generated recovery `prop.default` had stale/empty
`ro.build.version.security_patch`/`ro.vendor.build.security_patch` values
versus stock `2026-05-01`. Run-13 was built on GitLab CI (pipeline
`3260181594` / job `19387572599`) and hardware-tested (active slot `_b`): UI
reached, patchlevel-format warning gone, KeyMint started (`KmVersion 200`),
but `/data` metadata decrypt still failed `-33` because the installed Android
17 keyblob tags OS `202611`, vendor/boot `20260701` while run-13 props were
`202605`/`20260501`. Active `vbmeta_b` has boot patchlevel `2026-07-01`.
Run-14 set `ro.build.version.security_patch=2026-11-01` and
`ro.vendor.build.security_patch=2026-07-01` via
`KEYMINT_PATCHLEVEL_OVERRIDES`; it was built and hardware-tested, where
KeyMint keyblob upgrade succeeded with zero `-33` errors, but `/data` mount
waited in `cp_needsCheckpoint()` on `IBootControl` while `boot-hal-1-2`
crash-looped on `__libcpp_verbose_abort`. Run-15 was built and
hardware-tested: the per-service stock boot-compat libraries loaded, but the
AOSP wrapper rejected the stock SPRD descriptor and the live hwservice label
was empty, so `/data` stayed unmounted; run-16 adds the stock SPRD wrapper,
updated rc `LD_LIBRARY_PATH` and minimal hwservice label and is **not yet
built or tested on hardware**. The gatekeeper Trusty `err=110` remains
unresolved and separate: `/odm` mounts at 19.032 (dm-4, before the first TA request at
23.740), and the missing userspace TAM loader
(`vendor.tsupplicant`/`com.android.trusty.tamanager`) that uploads dynamic TA
`com.android.trusty.gatekeeper` from `/odm/firmware/gatekeeper.elf` causes it;
the HAL ignores the failed Trusty session constructor and still registers
`IGatekeeper/default`. Gatekeeper did not block run-14 metadata key
retrieval/keyblob upgrade/call to mount metadata-encrypted `/data`; run-16
leaves gatekeeper unchanged (adding `tsupplicant` plus possible storage proxy
checks is a separate future hardware-tested change). Run-11/run-12/run-13/run-14/run-15/run-16 fastboot-path DRM/touch/torch/vibrator retests
remain deferred (the existing fastboot-path log, built Mon Dec 28 10:09:15
2026 with `update_plane_fb -22` and janky touch/theme/vibrator, is from the
run-10 build). The following remain unverified and must be checked on first
boot/debug before treating images as working:

- **Display geometry/density:** expected 720x1600 panel, `portrait_hdpi`
  theme, stock density 320 (`TARGET_SCREEN_DENSITY := 320`); `OF_SCREEN_W/H`,
  status bar, indent, clock, notch/navbar values are consistent with stock
  panel/DTBO data but unconfirmed on hardware. The `test/next-build`
  720x1600 theme patch (`tools/patch_fox_theme.py`) is integrated and
  statically tested but not yet built or hardware-tested.
- **Display/DRM:** run-7 hardware logs showed the DRM atomic path failing with
  `-22` (`-EINVAL`) because `sprd-drm` has no `mode_properties` connector
  property and rejects immutable `zpos` writes. Run-8 applies the audited
  `graphics_drm.cpp` patch and run-10 confirmed the run-8 DRM startup fixes
  on hardware; run-11 and run-12 normal recovery reached the OrangeFox UI with
  DRM rendering. Run-11 also adds the `update_plane_fb()` `current_blank_state`
  guard for blanked fastboot redraws, but fastboot UI rendering without
  `ret=-22` still has no hardware confirmation: fastboot-path DRM/touch/torch/
  vibrator retests remain deferred and the existing fastboot-path log (built
  Mon Dec 28 10:09:15 2026, with `update_plane_fb -22` and janky
  touch/theme/vibrator) is from the run-10 build. Brightness, touch and
  fallback behavior remain hardware-pending.
- **Battery:** legacy sysfs mode is configured (`TW_USE_LEGACY_BATTERY_SERVICES
  := true`) because the health HAL is absent in recovery; on-device sysfs
  showed `battery/capacity=9`, `status=Charging`. `sc27xx-fgu` is not used
  because it reports tenths of a percent. Recovery UI battery display after
  this config change is still pending hardware verification.
- **Torch (flashlight):** the raw SPRD node protocol (`"0x0012\n"` on,
  `"0x0013\n"` off) was user-tested via recovery ADB; the integrated
  OrangeFox UI toggle after `tools/patch_flashlight.py` is still pending
  hardware verification.
- **Brightness:** candidate path
  `/sys/class/backlight/sprd_backlight/brightness`, max 4095, default 1024.
  Stock DTBO index 0 has `oled-backlight` nodes with `sprd,max-level = <0xfff>`
  (4095) and the base DTB has `dsi@31100000` and `pwm_backlight`
  (`sprd_backlight`), but the exact runtime sysfs path needs on-device
  verification. A same-platform RMX3760 recovery log used
  `/sys/devices/platform/soc/soc:ap-ahb/31100000.dsi/31100000.dsi.0/display/panel0/sprd_backlight/brightness`;
  that path is a candidate only, not confirmed for RMX3834.
- **Touch/input/display:** stock DTBO touch node lists `omnivision_tcm`,
  `chipone-tddi`, `himax_mmi`, `focaltech,fts` and `jadard,jdcommon`; actual
  touch controller, `/dev/input/event*` enumeration/permissions and
  `TW_INPUT_BLACKLIST := "hbtp_vm"` behavior still need hardware verification.
  Run-11/run-12 normal-recovery UI was reached, but fastboot-path touch/torch/
  vibrator retests remain deferred and touch "jank" remains unproven.
- **USB/OTG:** stock USB properties in `system.prop` list controller
  `musb-hdrc.0.auto`, VID `18D1`, adb PID `D001`, fastboot PID `4EE0`, but
  run-7 hardware showed the configfs gadget `g1` bound to
  `musb-hdrc.1.auto` while `adbd` kept restarting (correcting the earlier
  controller assumption; gopartner's `.1.auto` matches the actual UDC). The
  configfs gadget setup in `init.recovery.common.rc` is active; actual
  adb/sideload/fastbootd/OTG stability and enumeration remain unverified and
  are targeted by the run-8 adbd/klog diagnostic slots. The `test/next-build`
  fastboot-only health@2.0 HAL start (`rmx3834-health-hal-2-0`) and fastboot
  UDC retry helper/`rmx3834-usb-fastboot-bind` trigger are integrated but not
  hardware-tested. Existing fastboot-path logs report `sys.usb.ffs.ready=0`
  while fastbootd blocks in health `getService` before opening ep0; the
  health service start is intended to let fastbootd set `sys.usb.ffs.ready=1`,
  which is required both by the upstream configfs bind and by the UDC retry
  helper trigger.
- **KeyMint 2.0 / Gatekeeper / Trusty / `tee_rpc`:** the 4 services, libraries,
  rc files and VINTF manifests are overlaid. Run-11 normal-recovery hardware
  logs showed the HALs did not complete startup: keymint failed to load with
  `__buffer_bound_check` plus a rootfs `/system/etc/ld.config.txt` `getattr`
  denial, gatekeeper Trusty failed with `err=110`, and the boot AIDL services
  crash-looped on missing `__libcpp_verbose_abort`. Run-12 addressed the
  loader/ld.config, env/SELinux and boot AIDL failures: it gives keymint and
  gatekeeper `seclabel u:r:recovery:s0` and vendor-first
  `setenv LD_LIBRARY_PATH /vendor/lib64:/vendor/lib64/hw:/system/lib64`, and
  disables both boot AIDL services pending a compatible `libc++`. Run-12
  normal-recovery hardware testing verified VINTF/`keystore2`/KeyMint 2.0
  startup and reached the UI, but `/data` decryption failed with KeyMint
  `ErrorCode(-33)` `INVALID_KEY_BLOB` (stale/empty recovery patchlevels vs
  stock `2026-05-01`). Run-13's stock `2026-05-01` override was hardware-tested
  and removed the patchlevel warning/started KeyMint (`KmVersion 200`), but
  `/data` metadata decrypt still failed `-33`: the installed Android 17
  keyblob requires OS `202611`/vendor `20260701`. Run-14 applies
  `2026-11-01`/`2026-07-01` via `KEYMINT_PATCHLEVEL_OVERRIDES`; run-14
  hardware testing confirmed KeyMint keyblob upgrade succeeded with zero
  `-33` errors, then exposed the `boot-hal-1-2`/`IBootControl` pre-UI blocker;
  run-15 was built and hardware-tested (compat libs loaded, but the AOSP
  wrapper rejected the stock SPRD descriptor and the live hwservice label was
  empty, so `/data` stayed unmounted), and run-16 targets those failures
  pending build/hardware. Stock uses AIDL KeyMint 2.0
  (`android.hardware.security.keymint@2.0-unisoc.service.trusty`) with
  `secureclock`/`sharedsecret`; there is no `android.hardware.keymaster`
  manifest. OrangeFox `partitionmanager.cpp` probes for
  `android.hardware.keymaster`, then `keymaster_ver`, then the ramdisk
  manifest, and defaults to `"4.x"` when none is found; this overlay does not
  set `keymaster_ver`. `OF_DEFAULT_KEYMASTER_VERSION` is an optional GitLab CI
  pipeline variable passed to `ci/build_orangefox.sh` (not in makefiles) and
  is left unset by default; do not force `4.1` blindly without hardware
  evidence. The gatekeeper Trusty `err=110` remains unresolved and separate
  (missing userspace TAM loader `vendor.tsupplicant`/
  `com.android.trusty.tamanager`; `/odm` mounts at 19.032 before the first TA
  request at 23.740, and the HAL still registers `IGatekeeper/default`), but
  gatekeeper did not block run-14 metadata key retrieval/keyblob upgrade/call
  to mount metadata-encrypted `/data`; run-16 leaves gatekeeper unchanged.
- **Linker config and vendor-first environment:** run-11 logcat observed the
  `hal_keymint_default` `avc: denied { getattr }` on rootfs
  `/system/etc/ld.config.txt`; run-12 exports
  `LD_CONFIG_FILE /linkerconfig/ld.config.txt` from
  `init.recovery.ldconfig.rc` and sets vendor-first `LD_LIBRARY_PATH` in the
  keymint/gatekeeper rc files. Run-12 normal-recovery hardware logs verified
  VINTF/`keystore2`/KeyMint 2.0 startup; inspect the run-12 logs for any
  remaining loader/SELinux denial detail.
- **SELinux labels and Trusty IPC:** `tee_rpc.rc` keeps `u:r:tee:s0`; run-11
  sets `seclabel u:r:recovery:s0` for the splloader, `rmx3834-diag`, Trusty and
  boot AIDL services, adds file labels/restorecon for `tee_rpc`,
  Gatekeeper/KeyMint `.trusty` executables and `/dev/trusty-ipc-dev0`
  (`0660 system system` via vendor `ueventd.rc`), and maps service contexts to
  `recovery_service`. Run-12 also sets `seclabel u:r:recovery:s0` on the
  keymint/gatekeeper rc files; no sepolicy or libc++ replacement is made.
  Run-12 started `keystore2`/KeyMint 2.0 and reached the UI on hardware; check
  `dmesg`/logcat/recovery log for any remaining denial detail.
- **FBE/metadata decryption:** crypto/FBE/metadata flags and the overlay are
  configured. Run-11 hardware testing stalled at decryption because keymint
  failed to load and gatekeeper/boot AIDL failed. Run-12 hardware testing
  reached decryption with VINTF/`keystore2`/KeyMint 2.0 started, but `/data`
  decryption failed with KeyMint `ErrorCode(-33)` `INVALID_KEY_BLOB` because
  the generated recovery `prop.default` carried stale/empty patchlevels
  (`2022-04-05`/empty) versus stock `2026-05-01`. Run-13 overrode both
  properties to `2026-05-01` and was hardware-tested: the patchlevel warning
  disappeared and KeyMint started, but `/data` metadata decrypt still failed
  `-33` against the installed Android 17 keyblob tags (OS `202611`, vendor
  `20260701`, boot `20260701`; active `vbmeta_b` already has boot patchlevel
  `2026-07-01`). Run-14 overrode both properties to `2026-11-01`/`2026-07-01`
  via `KEYMINT_PATCHLEVEL_OVERRIDES` and was hardware-tested: KeyMint keyblob
  upgrade succeeded with zero `-33` errors, but `/data` mount waited in
  `cp_needsCheckpoint()` on `IBootControl` while `boot-hal-1-2` crash-looped
  on `__libcpp_verbose_abort`; run-15 was built and hardware-tested (compat
  libs loaded, but the AOSP wrapper rejected the stock SPRD descriptor and
  the live hwservice label was empty, so `/data` stayed unmounted), and
  run-16 targets those failures pending build/hardware testing. `/data`
  decryption has not been achieved. The
  separate gatekeeper Trusty `err=110` is caused by the missing userspace TAM
  loader (`vendor.tsupplicant`/`com.android.trusty.tamanager`) uploading
  `com.android.trusty.gatekeeper` from `/odm/firmware/gatekeeper.elf` (`/odm`
  mounts at 19.032, before the first TA request at 23.740); the HAL ignores
  the failed Trusty session constructor and still registers
  `IGatekeeper/default`. Gatekeeper did not block run-14 metadata key
  retrieval/keyblob upgrade/call to mount metadata-encrypted `/data`; run-16
  leaves gatekeeper unchanged (adding `tsupplicant` plus possible storage
  proxy checks is a separate future hardware-tested change).
- **`ueventd` imports:** stock `system/etc/ueventd.rc` imports
  `/vendor/etc/ueventd.rc` (supplied by the overlay with run-11 parse fixes:
  `Operator_Bin` commented and `/sys/class/modem/*` entries in 5-token form)
  and `/odm/etc/ueventd.rc` (no stock source exists; remains unresolved and is
  tolerated/documented as an existing stock condition). Check ueventd logs and
  device-node permissions on device.
- **`/vendor_boot` and dynamic partitions:** recovery.fstab adds
  `/dev/block/by-name/vendor_boot` and twrp.flags includes logical partitions,
  `/vendor_boot`, backup/restore and flashimg entries; actual backup/restore,
  wipe, mount and logical dynamic-partition operations remain device-pending.
- **AVB/bootloader/footer:** test-key signing; bootloader acceptance, vbmeta
  chain verification and AVB footer behavior are unverified (stock keys
  unavailable).
- **Header bootconfig/cmdline parity:** stock vendor cmdline header bytes show
  `console=ttyS1,115200n8 bootconfig bootconfig` while the locked
  `BOARD_BOOTCONFIG` plan emits bootconfig once; compare the built header
  against stock during CI/hardware bring-up. Stock has no OS
  version/patch fields; do not add `--os_version`/`--os_patch_level` blindly.
- **Stock-retained init operations:** writes/chmods to `/proc/mdbg/*`,
  `/proc/cpwcn/wdtirq`, battery `charger.0` sysfs and
  `/sys/fs/selinux/checkreqprot` were retained verbatim from stock and may
  fail benignly on kernels that do not expose them.

## Deferred work: crDroid Android 17 full-ROM and SUSFS kernel

Not started or enabled by this tree:

- **crDroid Android 17 full-ROM:** the device tree keeps a `TARGET_PRODUCT`
  branch for a future full-ROM product (`else` branch in `BoardConfig.mk` sets
  `TARGET_NO_KERNEL := false`; the product makefile sets
  `PRODUCT_BUILD_VENDOR_BOOT_IMAGE := true`),
  reserves stock partition sizes (`boot` 64 MiB, `init_boot` 8 MiB, `dtbo`
  8 MiB, `vendor_boot` 100 MiB) and keeps the stock super/group layout
  (8,388,608,000 bytes; group `group_unisoc_a` size 8,384,413,696 with 4 MiB
  metadata margin). `system_dlkm` is excluded only for the AOSP 12.1 recovery
  group and can be included in future AOSP 15/crDroid work. Provisioning
  `$(PRODUCT_OUT)/kernel` from `prebuilt/kernel` is still deferred, and no
  full-ROM product makefile or complete vendor blob set exists.
- **SUSFS kernel:** blocked; no verified UMS9230 kernel source/defconfig or
  SUSFS port has been located. `prebuilt/kernel` is retained for the future
  full-ROM kernel work, and `prebuilt/dtbo.img` / the DTB are available from
  the stock dump.
- No crDroid build job or SUSFS kernel job is provided in `.gitlab-ci.yml`;
  the current CI scope is static validation and the manual OrangeFox recovery
  build only.

## Licensing and notices

See [`NOTICE`](NOTICE) for the full notice. In summary:

- The device-tree makefiles, shell scripts, Python tools and documentation in
  this repository are provided under the **Apache License, Version 2.0**
  unless a file states otherwise.
- OrangeFox Recovery is distributed under the **GNU General Public License,
  version 3 or later**. TWRP and Android/AOSP components retain their
  respective licenses (Apache-2.0, GPL-2.0/GPL-3.0 and others); this
  repository does not relicense upstream components.
- Stock vendor files remain the property of their respective copyright holders
  (Realme, Unisoc and other licensors) and are included only for
  interoperability with the user's own device backup.
- Stock-derived artifacts were extracted locally from the read-only stock
  Android 15 dump; no files were downloaded and no complete system/vendor/
  super image is stored in this tree.
