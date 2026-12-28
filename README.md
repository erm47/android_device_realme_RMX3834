# Realme Note 50 (RMX3834) — OrangeFox Recovery device tree

OrangeFox Recovery `fox_12.1` (R12.0) device tree for the **Realme Note 50**
(`RMX3834` / model `RE5C9F` / board `ums9230_hulk`, Unisoc UMS9230 / Tiger
T612).

- Repository: <https://github.com/erm47/android_device_realme_RMX3834>
- Branch/status: `orangefox` is the repository default branch (initial push
  `bda1959`; the CI build ran on commit `d8112cf`); the `wip` snapshot remains.
- Build/validation status: **Run-8 is prepared but has not been built or
  tested on RMX3834 hardware yet.** The next manual `build-orangefox.yml`
  dispatch applies the audited run-8 `minuitwrp/graphics_drm.cpp` patch
  (`tools/patch_graphics_drm.py`) in CI and ships the expanded diagnostic
  payload (misc slots `0x80000`–`0xE0000`); see
  [Run-8 graphics DRM patch and diagnostics](#run-8-graphics-drm-patch-and-diagnostics).
  Run-7 build `52072117086` (commit `4afbb04`) completed
  2026-12-27T07:58:10Z and its artifact `OrangeFox-RMX3834-fox_12.1-run-7-1`
  was uploaded; run-7 was then tested on hardware and reached userspace, but
  recovery display failed with DRM `-EINVAL` (`-22`) and `adbd` kept
  restarting (see [Run-7 hardware findings](#run-7-hardware-findings)).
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
│   └── root/                  # curated 35-file recovery overlay (merged into ramdisk)
├── tests/
│   └── test_ramdisk_tools.py  # unit tests for the Python ramdisk tools
├── tools/
│   ├── extract_ramdisk.py     # safe newc CPIO parser/extractor
│   ├── lz4_legacy.py          # LZ4 legacy-frame decoder (ctypes + pure Python fallback)
│   ├── prepare_recovery.py    # stock vendor ramdisk merge + overlay application
│   └── prepare_recovery.sh    # BOARD_RECOVERY_IMAGE_PREPARE wrapper
└── .github/
    ├── scripts/validate_static.py
    └── workflows/
        ├── validate.yml
        └── build-orangefox.yml
```

`recovery/OVERLAY_AUDIT.md` is intentionally outside `recovery/root/` so it
is never merged into the recovery ramdisk. `issue_atomic/` is intentionally
empty; see [Graphics DRM decision](#graphics-drm-decision).

## Stock-derived prebuilts and overlay provenance

All stock-derived files were extracted locally from the read-only stock
Android 15 dump. No files were downloaded, and no complete system, vendor or
super partition image is committed here. Sizes and SHA-256 hashes (verified by
`.github/scripts/validate_static.py`):

| File | Size | SHA-256 | Source / role |
| --- | ---: | --- | --- |
| `prebuilt/kernel` | 49,789,440 B | `4b5ada58b94859957b53ef27f26954aca4fd3d2d4f27127ee7a9d69778685382` | Raw stock `boot_a` ARM64 PE kernel; retained for future full-ROM kernel provisioning |
| `prebuilt/dtb/ums9230_hulk.dtb` | 134,558 B | `44903d3728064d3953a8c41e1ad93202b28ad61896a5270b5fb1bbf6a28268bb` | Stock `vendor_boot_a` DTB; `BOARD_PREBUILT_DTBIMAGE_DIR` builds the DTB image |
| `prebuilt/dtbo.img` | 2,397,623 B | `890089e188e141477e9e2b077b70c8428ef9ee97b6447d2722f477c5f10ff0cb` | First 2,397,623 bytes of stock `dtbo_a` (VBMeta footer/padding stripped) |
| `prebuilt/vendor_ramdisk00.lz4` | 36,105,869 B | `2f87cd4f82742386470f790d9f2b9a4d74c2b7221ad421d5286be9e9af58053c` | Unmodified stock `vendor_boot` PLATFORM ramdisk; merge input for `tools/prepare_recovery.py` |

The recovery overlay is curated and audited in
[`recovery/OVERLAY_AUDIT.md`](recovery/OVERLAY_AUDIT.md):

- `recovery/root/` contains **35 files, 2,552,284 bytes**:
  - 13 curated configuration/rc/VINTF/fstab/flags files (30,804 bytes), and
  - 22 byte-identical stock vendor-partition closure binaries/libraries
    (2,521,480 bytes) for KeyMint, Gatekeeper and Trusty.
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

- `init.recovery.common.rc` (curated from the 218-line stock file to 128 lines;
  4,631 bytes): removes nonexistent services/paths (`healthd`, `mlogservice`,
  `bt_stack.conf`), removes the stock Unisoc configfs USB gadget setup that
  conflicts with OrangeFox (`sys.usb.configfs 0`, OrangeFox USB init), removes
  the stock `recovery` service class start, and keeps stock
  `create_splloader_dual_slot_byname_path` and other benign operations.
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
- `vendor/etc/ueventd.rc` (15,960 bytes): byte-identical copy of stock
  `vendor_a/etc/ueventd.rc` supplying device-node rules such as
  `/dev/trusty-ipc-dev0` (`0660 system system`), `/dev/input/event*`
  (`0660 system input`) and backlight/panel sysfs attributes.
- Four stock vendor services with exact stock binaries/rc/VINTF:
  `vendor.gatekeeper-1-0`, `vendor.keymint-unisoc-2.0` (AIDL KeyMint 2.0),
  the trusty service (`vendor.sprd.hardware.trusty-service`) and
  `vendor.tee_rpc` (`seclabel u:r:tee:s0`). The stock KeyMint VINTF manifest is
  AIDL `android.hardware.security.keymint` v2 with `secureclock` and
  `sharedsecret`; there is **no** `android.hardware.keymaster` manifest in the
  stock vendor tree.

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
3. **Merge properties specially.** Stock `prop.default` never overwrites the
   generated target `prop.default`:
   - if the target `prop.default` exists as a regular file, only stock
     `key=value` lines whose key is not already present (and not already seen
     from stock) are appended, skipping blanks/comments/`import` lines; a
     second run appends nothing;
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

### Protection policy

Stock merge **never overwrites or introduces**:

- `system/bin/recovery` (OrangeFox/TWRP-generated binary);
- `res` and everything under `res/` (recovery resources);
- `prop.default` and `default.prop` (handled specially as described above);
- `system/etc/recovery.fstab` and `system/etc/recovery.wipe`;
- top-level `init.rc` and any top-level `init*.rc` that is not
  `init.recovery.*.rc`;
- top-level `init` unless it is the standard `/system/bin/init` symlink and
  the target lacks one;
- staging/generated root artifacts: `ramdisk-files.txt`,
  `ramdisk-files.sha256sum`, `ramdisk-files.*`, root `*.sha256sum`,
  `vendor-bootconfig.img`, `bootconfig`.

The **device overlay is still blocked from replacing**:

- `system/bin/recovery` (the generated recovery binary always wins);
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
  `recovery.fstab`, and decryption remains unverified.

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
   `FOX_VANILLA_BUILD=1`. The workflow additionally exports
   `ALLOW_MISSING_DEPENDENCIES=true`, `LC_ALL=C`, `LANG=C`; it exports
   `OF_DEFAULT_KEYMASTER_VERSION` and `FOX_REFERENCE_VENDOR_BOOT_IMAGE` only
   when provided non-empty.
3. The recovery build target is `vendorbootimage`, **not** `recoveryimage`.
   Expected outputs under `out/target/product/RMX3834/` include
   `vendor_boot.img`; if OrangeFox tooling produces them, the workflow also
   collects `OrangeFox*.img`, `OrangeFox*.zip` and `OrangeFox*.md5`.

OrangeFox v4 ZIP installer behavior (documented upstream defaults, not yet
verified on RMX3834): `FOX_INSTALLER_VENDOR_BOOT_RAMDISK_INSTALL` defaults to 1
for header v4, so a v4 ZIP replaces only the vendor_boot recovery ramdisk;
`FOX_RECOVERY_VENDOR_BOOT_PARTITION` defaults to
`/dev/block/by-name/vendor_boot`. Setting the installer variable to 0 forces
whole-image flashing and is unsafe here. See
[Critical flashing warning](#critical-flashing-warning).

Full AOSP builds are heavy: OrangeFox documents at least 45 GB free disk for a
sync and recommends a 300 GB / 32 GB RAM build environment (the workflow
enforces a 45 GiB free-disk floor). The local maintainer host has no `make`,
`gcc`, `mkbootfs` or `mkfs.erofs`, so no local AOSP build was run; the manual
CI workflow build did succeed on `ubuntu-latest` (see
[GitHub Actions workflows](#github-actions-workflows)).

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
- The completed CI run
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
   repack silently does nothing for a PLATFORM-only stock reference. The CI
   workflow therefore fails closed when PLATFORM is still empty and writes
   `DO_NOT_FLASH_WHOLE.txt`. The current OrangeFox repack cannot preserve the
   stock PLATFORM from these stock images.

Before any flashing:

- Verify stock `vendor_boot_a` **and** `vendor_boot_b` backups and their
  checksums first (do not assume the slots are identical).
- Inspect any built image with `unpack_bootimg` and `avbtool`.
- Review workflow artifact markers:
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
- CI runs `tools/verify_diag_image.py` against the built image and writes
  `DIAG_PAYLOAD_VERIFIED.txt`; see the run-7 build result below.

### Run-7 build result (52072117086)

Run-7 build `52072117086` (commit `4afbb04`) completed
`2026-12-27T07:58:10Z`. The build step succeeded and artifact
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
- CI step `Verify run-7 diagnostic payload in vendor_boot.img` failed only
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
to DRM display (`-EINVAL`) and restarting `adbd`; run-8 targets those findings
and remains diagnostic-only and untested on device.

## Run-8 graphics DRM patch and diagnostics

Run-8 responds to the run-7 hardware findings. It has **not been built or
tested on RMX3834 hardware yet**.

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
- The workflow step `Apply audited RMX3834 run-8 graphics_drm.cpp patch`
  resolves `tools/patch_graphics_drm.py` from the checked-out device tree,
  records SHA-256 before/after, runs `python3 "$patch_tool" "$upstream"`,
  requires the patched markers (`plane_prop_takes`, `DRM_MODE_PROP_IMMUTABLE`,
  `has_mode_properties`, `number_of_lms = 1`), rejects the old unconditional
  zpos-add pattern, and writes `artifacts/GRAPHICS_DRM_PATCHED.txt`. It still
  warns if a legacy `issue_atomic/graphics_drm.cpp` exists, without copying it.
- The patch tool supports `--check` and is covered by the static validator;
  the patched display path remains unverified until run-8 boots on hardware.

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
- CI step `Verify run-8 diagnostic payload in vendor_boot.img` runs
  `tools/verify_diag_image.py` against the built image and writes
  `DIAG_PAYLOAD_VERIFIED.txt`. The payload is diagnostic-only and untested on
  device.

These whole `vendor_boot.img` images remain **diagnostic-only**. Do not flash
them whole; no flashing commands are provided.

## GitHub Actions workflows

Both workflow files are present and have run on GitHub Actions.
`validate.yml` succeeded on the `orangefox` push (run
[51718033505](https://github.com/erm47/android_device_realme_RMX3834/actions/runs/51718033505))
and again on commit `d8112cf` (run #6), completing all steps (unit tests,
`py_compile`, `bash -n`, `validate_static.py`). The manual-dispatch
`build-orangefox.yml` workflow succeeded in run
[51742999219](https://github.com/erm47/android_device_realme_RMX3834/actions/runs/51742999219)
on commit `d8112cf` (`ubuntu-latest`); that run-5 build was not separately
tested on hardware. Run-7 build `52072117086` (commit `4afbb04`) completed
`2026-12-27T07:58:10Z` with the build step succeeding and its artifact
uploaded; its verifier step failed only on the verifier path bug fixed
locally, and the run-7 artifact was later tested on hardware (see
[Run-7 diagnostic build](#run-7-diagnostic-build)). Run-8 changes (audited
graphics DRM patch and expanded diagnostics) are prepared in the workflow and
device tree but have not been built or tested on device yet.

### `.github/workflows/validate.yml`

Lightweight static validation only — no AOSP sync, build, or stock-image
downloads. Heavy OrangeFox builds are never triggered by pull requests or
branch pushes.

- Triggers: `push` to `main` and `orangefox`; all `pull_request` events;
  `workflow_dispatch`.
- Permissions: `contents: read`. Concurrency group
  `validate-${{ github.ref }}`, `cancel-in-progress: true`.
- Job `static-validation` on `ubuntu-latest`, timeout 30 minutes, Python 3.11:
  1. Unit tests:
     `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test*.py' -v`
     (tests requiring the 75 MB stock CPIO fixture or `/opt/rmx3834` skip
     automatically on CI; synthetic and checked-in prebuilt tests run).
  2. Byte-compile every `*.py` (excluding `.git`):
     ```bash
     find . -path ./.git -prune -o -name '*.py' -print0 \
       | xargs -0 -r python3 -m py_compile
     ```
  3. Shell syntax check every `*.sh` (excluding `.git`):
     ```bash
     find . -path ./.git -prune -o -name '*.sh' -print0 \
       | xargs -0 -r -n 1 bash -n
     ```
  4. Static validation:
     `PYTHONDONTWRITEBYTECODE=1 python3 .github/scripts/validate_static.py`.

### `.github/workflows/build-orangefox.yml`

Heavy OrangeFox `fox_12.1` build; manual `workflow_dispatch` only and
intentionally not triggered by pull requests or branch pushes (including
`orangefox`). Run 5 succeeded on `ubuntu-latest`, but the workflow enforces a
45 GiB free-disk floor and OrangeFox recommends a 300 GB disk / 32 GB RAM
build environment; choose a runner with sufficient free disk (a larger
GitHub-hosted label or a self-hosted runner when available).

- Triggers: `workflow_dispatch` only, with the inputs below.
- Permissions: `contents: read`, `actions: read` (needed to download a
  reference artifact from a prior run). Concurrency group
  `build-orangefox-${{ github.ref }}`, `cancel-in-progress: false`.
- `validate.yml` still runs on push to `orangefox`/`main`, `pull_request` and
  `workflow_dispatch`.

#### Dispatch inputs

| Input | Default | Validation / behavior |
| --- | --- | --- |
| `runner` | `ubuntu-latest` | Must match `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`; selects the build runner label |
| `reference_vendor_boot_artifact` | empty | 1–255 chars of letters/digits/`._-`; requires `reference_vendor_boot_run_id`; mutually exclusive with `reference_vendor_boot_url`; downloaded with `actions/download-artifact@v4` |
| `reference_vendor_boot_run_id` | empty | Required when artifact is set; positive numeric workflow run ID (`^[0-9]{1,20}$` containing a non-zero digit) |
| `reference_vendor_boot_url` | empty | HTTPS only, max 2048 chars, no whitespace/control characters; downloaded with `curl --proto '=https' --proto-redir '=https' --globoff`, max 256 MiB, timeout 1800 s; URL contents are not logged |
| `of_default_keymaster_version` | empty | Max 16 chars, `^[0-9]+(\.[0-9]+)?$`; exported as `OF_DEFAULT_KEYMASTER_VERSION` only when non-empty. Not present in makefiles; leave empty unless verified (stock uses KeyMint 2.0) |

#### Jobs and steps

1. `prepare` (ubuntu-latest, timeout 5 min) validates all dispatch inputs
   before a build runner is selected.
2. `build-orangefox` (`needs: prepare`, timeout 360 min, runs on the selected
   runner label):
   - Show runner environment.
   - Free disk space and install build dependencies **only** when
     `runner.environment == 'github-hosted' && runner.os == 'Linux'`;
     self-hosted runners must pre-provision dependencies and files are not
     deleted on them.
   - Ensure `python` resolves to Python 3.
   - Check required host commands are present.
   - Check free disk capacity: at least 45 GiB (45 * 1024 * 1024 KiB) free in
     the workspace filesystem, failing fast otherwise (300 GB recommended for
     a full build environment).
   - Install the `repo` launcher from `storage.googleapis.com`.
   - Sync OrangeFox sources: remove generated `OrangeFox_sync` / `workspace`
     directories, clone `https://gitlab.com/OrangeFox/sync.git`, run
     `bash ./orangefox_sync.sh --branch 12.1 --path "$GITHUB_WORKSPACE/workspace"`,
     verify `build/envsetup.sh`,
     `bootable/recovery/minuitwrp/graphics_drm.cpp`,
     `vendor/recovery/OrangeFox_A12.sh`, `vendor/twrp` and executable
     `vendor/recovery/tools/magiskboot`.
   - Checkout this device tree to `workspace/device/realme/RMX3834` and
     verify required makefiles exist.
   - Download and resolve the optional reference stock `vendor_boot`
     (artifact or HTTPS URL), validate it is a regular non-empty file of
     4 KiB–256 MiB with `VNDRBOOT` magic and header version 4, log its
     SHA-256, and export `FOX_REFERENCE_VENDOR_BOOT_IMAGE` only when present.
   - Apply the audited RMX3834 run-8 `minuitwrp/graphics_drm.cpp` patch with
     `tools/patch_graphics_drm.py`: resolve the tool from the workspace or
     checked-out device tree, log SHA-256 before/after, require
     `plane_prop_takes`, `DRM_MODE_PROP_IMMUTABLE`, `has_mode_properties` and
     `number_of_lms = 1`, reject the old unconditional zpos-add pattern, write
     `artifacts/GRAPHICS_DRM_PATCHED.txt`, and warn only if legacy
     `issue_atomic/graphics_drm.cpp` exists (never copy or apply it).
   - Prepare build stubs and locate `magiskboot`: create empty
     `vendor/twrp/build/envsetup.sh` if missing; create a non-empty stub
     `frameworks/base/services/core/xsd/vts/Android.mk` if missing/empty
     (OrangeFox envsetup checks it); find executable `magiskboot` under
     `vendor/recovery/tools/magiskboot` or `vendor/twrp/tools/magiskboot`
     (fallback search under `vendor`). Error if a reference was requested and
     no `magiskboot` exists; otherwise warn.
   - Build:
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
     code is logged for diagnostics only, and the step verifies that the
     `lunch` shell function is defined before continuing.
   - Verify reference repack (when a reference was requested): parse
     `out/target/product/RMX3834/vendor_boot.img` header v4 and fragment table.
     - Missing/unreadable/bad-geometry image or fragments ->
       `REFERENCE_MERGE_UNVERIFIED.txt` and failure.
     - No PLATFORM fragment, PLATFORM size <= 4 bytes, or no non-empty
       RECOVERY fragment -> writes `DO_NOT_FLASH_WHOLE.txt` and fails.
     - Non-empty PLATFORM and RECOVERY -> writes
       `REFERENCE_MERGE_VERIFIED.txt`.
     - Stock PLATFORM-only references leave PLATFORM at 4 bytes and therefore
       fail closed with `DO_NOT_FLASH_WHOLE.txt`.
   - Verify the run-8 diagnostic payload in the built `vendor_boot.img` with
     `tools/verify_diag_image.py` (workspace or checked-out tree fallback) and
     write `DIAG_PAYLOAD_VERIFIED.txt`.
   - Inspect built `vendor_boot.img` and `OrangeFox*.img` with `unpack_bootimg`
     and `avbtool info_image` when available; list ZIP contents if present.
   - Write `vendor_boot_header_summary.txt` with parsed header/fragment info
     (PLATFORM/RECOVERY/DLKM types, sizes, offsets, names).
   - Collect `vendor_boot.img`, `OrangeFox*.img`, `OrangeFox*.zip`,
     `OrangeFox*.md5` if produced; write `SHA256SUMS.txt` and
     `DEPLOYMENT-CAUTION.txt` (repeating the flashing, AVB, reference-repack
     and graphics-DRM cautions).
   - Upload artifacts as
     `OrangeFox-RMX3834-fox_12.1-run-${{ github.run_number }}-${{ github.run_attempt }}`
     with 14-day retention.

#### Completed build run (run 51742999219)

`build-orangefox.yml` run 5 (run id
[51742999219](https://github.com/erm47/android_device_realme_RMX3834/actions/runs/51742999219))
succeeded on commit `d8112cf` (`RMX3834: pass header v4 and load offsets to
mkbootimg`), manually dispatched on `ubuntu-latest`; `Validate Device Tree`
also succeeded on the same commit (run #6).

- Job `159958159717` steps 17-22 all succeeded; step 18 reference repack was
  skipped because no reference vendor_boot was supplied. The build step took
  43m43s and the whole job ran 51m23s (06:54:10–07:45:12 UTC).
- Artifact `OrangeFox-RMX3834-fox_12.1-run-5-1` (artifact id `17834535835`,
  153,354,337 bytes) was uploaded 2026-12-25 07:45:12 UTC and expires
  2027-01-08 07:45:05 UTC (14 days). Its 9 files are `vendor_boot.img`,
  `OrangeFox-R12.0-Unofficial-RMX3834.img`,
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

### Graphics DRM decision

`issue_atomic/` is intentionally empty and **no `issue_atomic/graphics_drm.cpp`
is present or supported**. Since the run-7 hardware findings, the workflow no
longer keeps upstream `bootable/recovery/minuitwrp/graphics_drm.cpp` unpatched:
it applies the audited run-8 fix with `tools/patch_graphics_drm.py` against
the synced upstream file (see
[Run-8 graphics DRM patch and diagnostics](#run-8-graphics-drm-patch-and-diagnostics)).
The patch targets the RMX3834 `sprd-drm` findings: no `mode_properties`
connector property (set `number_of_lms = 1` when absent), immutable `zpos`
rejected with `-EINVAL` (skip immutable plane properties via
`plane_prop_takes()`), plus a later plane-count check and first-plane logging.
`issue_atomic/graphics_drm.cpp` is still rejected and not copied; the workflow
only warns if one exists.

The RMX3760 reference file is an older non-atomic DRM implementation (444
lines, 15,592 bytes, SHA-256
`74cc2e2a5e78d38965557bde0fece0ba16b7b6eb648d1b034a708d8a07a01be6`)
with audited error-path defects (NULL dereference in
`disable_non_main_crtcs`, `res` double-free paths, stale `drm_fd`,
`drmModePageFlip` failure returning without timeout handling, leaked draw
buffer in `drm_exit`, surface mismatch in `drm_blank`) and no RMX3834
validation. It is not resurrected. See
[`recovery/OVERLAY_AUDIT.md`](recovery/OVERLAY_AUDIT.md) section 6 for the
original audit. Hardware confirmation of the run-8 DRM patch is still
pending.

## Local verification commands

Run from the device tree root. On the maintainer host (without the `lz4` CLI
or `g++`) the unit tests report **55 tests OK (22 skipped)** and
`validate_static.py` reports **78 passed, 0 failed, 1 warning** (the warning
is the intentionally optional absent `issue_atomic/graphics_drm.cpp`). The
recorded run-7 local verifier fix passed 9/9.

```bash
# Unit tests (55 tests; LZ4-image, compiler-stub and stock-fixture tests
# skip automatically where unavailable/off the maintainer workstation)
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test*.py' -v

# Byte-compile all Python files
python3 -m py_compile .github/scripts/validate_static.py tools/*.py tests/*.py

# Shell syntax checks
find . -path ./.git -prune -o -name '*.sh' -print0 \
  | xargs -0 -r -n 1 bash -n

# Static validation (sizes/hashes, makefile contracts, fstab/flags, XML,
# init rc, banned/stale tokens in build/overlay files)
PYTHONDONTWRITEBYTECODE=1 python3 .github/scripts/validate_static.py

# Optional workflow YAML syntax check when yq is available
yq eval '.' .github/workflows/validate.yml >/dev/null
yq eval '.' .github/workflows/build-orangefox.yml >/dev/null
```

The unit tests cover LZ4-legacy decoding (both ctypes and pure-Python paths,
caps, malformed frames), safe CPIO extraction (path traversal, absolute paths,
symlink escapes, pre-existing destination symlinks, duplicates, CRC/raw
formats, modes/mtimes/hardlinks), property merging, protected-file and
repeated-run idempotency behavior of `prepare_recovery.py`, the shell wrapper,
the run-8 `graphics_drm.cpp` patcher and its atomic/refusal behavior, the
run-8 diagnostic verifier contract, and stock-fixture checks when the fixture
is available.

No local AOSP build was run on the maintainer host. On GitHub Actions,
`validate.yml` succeeded (run 51718033505 and run #6 on commit `d8112cf`) and
the manual-dispatch `build-orangefox.yml` succeeded in run 51742999219 on
commit `d8112cf`. Run-7 was later tested on physical RMX3834 hardware (see
[Run-7 hardware findings](#run-7-hardware-findings)); the run-8 build and its
DRM patch/diagnostic payload have not been built or tested on device. Local
tools available during preparation included `python3`, `unpack_bootimg`,
`mkbootimg`, `avbtool`, `bash`, `jq`, `perl` and `yq`; `make`, `gcc`,
`mkbootfs`, `mkfs.erofs` and the `lz4` CLI were not on `PATH`. No files were
downloaded.

## Device-pending verification

Run-7 was booted on physical RMX3834 hardware and reached userspace, but
display DRM failed with `-EINVAL` (`-22`) and `adbd` kept restarting (see
[Run-7 hardware findings](#run-7-hardware-findings)). The run-8 build with the
audited DRM patch and expanded diagnostic payload has **not** been built or
tested on hardware yet. The following remain unverified and must be checked on
first boot/debug before treating images as working:

- **Display geometry/density:** expected 720x1600 panel, `portrait_hdpi`
  theme, stock density 320 (`TARGET_SCREEN_DENSITY := 320`); `OF_SCREEN_W/H`,
  status bar, indent, clock, notch/navbar values are consistent with stock
  panel/DTBO data but unconfirmed on hardware.
- **Display/DRM:** run-7 hardware logs showed the DRM atomic path failing with
  `-22` (`-EINVAL`) because `sprd-drm` has no `mode_properties` connector
  property and rejects immutable `zpos` writes. Run-8 applies the audited
  `graphics_drm.cpp` patch; actual recovery display output, brightness, touch
  and fallback behavior remain unverified on hardware.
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
  `TW_INPUT_BLACKLIST := "hbtp_vm"` behavior need hardware verification.
- **USB/OTG:** stock USB properties in `system.prop` list controller
  `musb-hdrc.0.auto`, VID `18D1`, adb PID `D001`, fastboot PID `4EE0`, but
  run-7 hardware showed the configfs gadget `g1` bound to
  `musb-hdrc.1.auto` while `adbd` kept restarting (correcting the earlier
  controller assumption; gopartner's `.1.auto` matches the actual UDC). The
  configfs gadget setup in `init.recovery.common.rc` is active; actual
  adb/sideload/fastbootd/OTG stability and enumeration remain unverified and
  are targeted by the run-8 adbd/klog diagnostic slots.
- **KeyMint 2.0 / Gatekeeper / Trusty / `tee_rpc`:** the 4 services, libraries,
  rc files and VINTF manifests are overlaid and boot classes are started, but
  HAL startup is unverified. Stock uses AIDL KeyMint 2.0
  (`android.hardware.security.keymint@2.0-unisoc.service.trusty`) with
  `secureclock`/`sharedsecret`; there is no `android.hardware.keymaster`
  manifest. OrangeFox `partitionmanager.cpp` probes for
  `android.hardware.keymaster`, then `keymaster_ver`, then the ramdisk
  manifest, and defaults to `"4.x"` when none is found; this overlay does not
  set `keymaster_ver`. `OF_DEFAULT_KEYMASTER_VERSION` is an optional workflow
  input (not in makefiles) and is left unset by default; do not force `4.1`
  blindly without hardware evidence.
- **SELinux labels and Trusty IPC:** `u:r:tee:s0` (`tee_rpc`),
  `u:r:create_spl_link_recovery:s0` (splloader script service),
  `/dev/trusty-ipc-dev0` (`0660 system system` via vendor `ueventd.rc`) and
  service domain transitions/SELinux denials are unverified; check
  `dmesg`/logcat/recovery log.
- **FBE/metadata decryption:** crypto/FBE/metadata flags and the overlay are
  configured, but actual `/data` decryption and metadata-encryption behavior
  are unverified on hardware.
- **`ueventd` imports:** stock `system/etc/ueventd.rc` imports
  `/vendor/etc/ueventd.rc` (supplied byte-identical by the overlay) and
  `/odm/etc/ueventd.rc` (no stock source exists; remains unresolved and is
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
- No crDroid build workflow or SUSFS kernel workflow is provided here; the
  current CI scope is static validation and OrangeFox recovery build only.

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
