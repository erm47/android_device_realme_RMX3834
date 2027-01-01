# RMX3834 OrangeFox recovery overlay audit

Target: Realme Note 50 (`RMX3834` / board `ums9230_hulk`), OrangeFox `fox_12.1` (R12.0).

This document records the provenance and rationale for every file under
`recovery/root/`, the decision for `issue_atomic/graphics_drm.cpp`, and the
verification actually performed. It is intentionally outside `recovery/root/`
so it is not merged into the recovery ramdisk.

**Post-run-6 hardware status:** run 6 was tested on RMX3834 and hard-freezes
at the static Realme logo with no USB/ADB/fastboot, identically to run 5. No
run-6 serial console, `pstore`/last-kmsg, `logcat` or `dmesg` capture is
available. The post-run-6 static audit found **no proven overlay defect**;
no file under `recovery/root/` was changed. The root cause remains unproven;
sections 9-11 record the hardware outcome, follow-up LK/kernel/component
audit, ranked hypotheses, and discriminating tests.

## 1. Scope and constraints observed

- Owned paths only: `recovery/**` and `issue_atomic/**`.
- No makefiles, README, `prebuilt/`, `tests/`, `tools/`, or `.github/` files
  were modified. No git repository was created.
- The stock dump was treated as read-only. No files were downloaded.
- Scratch work for the initial overlay revision lived under
  `/tmp/rmx3834/rmx3834-usb-work/` and was removed after the merge smoke
  test. The `/opt/rmx3834` external disk was used for the run-6 decode and
  stock comparisons under `/opt/rmx3834/rmx3834-work/run6-audit/` and
  `/opt/rmx3834/rmx3834-work/audit-run6-resume/`; those scratch directories
  and `/tmp/rmx3834/rmx3834-test-tmp` were removed before handoff.
- Only `recovery/OVERLAY_AUDIT.md` was edited by the post-run-6 continuation;
  `recovery/root/**` and `issue_atomic/` remain untouched (the latter empty).
  The follow-up LK/kernel/component audit scratch (`/opt/rmx3834/rmx3834-work/
  followup-audit/{k_slice1.bin,k_slice2.bin,slice.elf}`,
  `/tmp/rmx3834/rmx3834-followup-slice/`, `/tmp/rmx3834/run6_paths.txt` and
  generated caches/test temp data) was removed after verification; no scratch
  or `__pycache__` was left in the device tree.

## 2. Provenance and stock baseline

Stock recovery ramdisk reference: stock `vendor_boot_a` PLATFORM fragment /
`prebuilt/vendor_ramdisk00.lz4` decoded to raw newc CPIO (table below); this
revision extracted its stock root under
`/tmp/rmx3834/rmx3834-usb-work/stock_root/` for comparison. Stock vendor
reference: stock dump `rootfs/vendor_a/` and `rootfs/vndk33/` (earlier audit
copy under `/opt/rmx3834/rmx3834-work/`).

| Artifact | Size | SHA-256 |
| --- | ---: | --- |
| Stock `system/etc/recovery.fstab` (44 lines) | 3,536 B | `8b5389a9aa4ad4a83bf5c76fab76270b210ba226d95bf9de38c2bed2693407be` |
| Stock `init.recovery.common.rc` (218 lines) | 8,767 B | `4d4dd74faa91d14fa838f9ae111cccc0b054a6a21895e2b2ff3347cd756015cf` |
| Stock `system/etc/ld.config.txt` (8 lines) | 356 B | `850e6c29e68eec2ca97850084052fe8b379f23406b96dec8187edef7dd595421` |
| Stock `system/etc/ueventd.rc` | 3,330 B | `9e857b38faaa3df9c7b93dd34ca8db828406f909b260b194257c90c8c2f6d751` |
| Stock `vendor/etc/ueventd.rc` | 15,960 B | `2b350dff1c9ed8ec833ab6336806e0959932333278ea1c2258d4b1a0e6685223` |
| Stock raw newc CPIO used for the merge test | — | `63cab3c4c268e9040468d7d448326c45c3c58b46369622593feb6b1817664ce4` |
| Upstream OrangeFox `origin/fox_12.1:minuitwrp/graphics_drm.cpp` (931 lines) | 30,094 B | `41aba0485d2ac547bc136e756017dcddcd47b5741340d592120dd0d7b5baabd3` |
| RMX3760 reference `issue_atomic/graphics_drm.cpp` (444 lines) | 15,592 B | `74cc2e2a5e78d38965557bde0fece0ba16b7b6eb648d1b034a708d8a07a01be6` |
| Run-6 built `vendor_boot.img` | 104,857,600 B | `c0113a160e4cf56ba36261e22541e1f629ec932fe003decf07cdb049e0754614` |
| Run-6 decoded inner recovery CPIO (`recovery.cpio`) | 93,873,664 B | `57873f4a47fe7d0672608be8354906ca798cc81b9d5aca6744c43d2f505aeb9f` |

Run-6 header version is 4 with 4096-byte pages; fragment entry 0 is a 4-byte
empty PLATFORM fragment and entry 1 is the 38,019,868 B `recovery` RECOVERY
fragment. Its 57 B bootconfig is exactly the stock pair above, and its DTB is
134,558 B. `build.log` records stock newc 1,136 entries: created=264
(files=232, symlinks=21, dirs=11), skipped_existing=298,
skipped_protected=540; props target_existed=True appended=587; overlay
applied=36. The build log warns that without a reference stock vendor_boot
its whole `vendor_boot.img` keeps the empty PLATFORM fragment and is not safe
to flash whole. The run-6 recovery CPIO parses to 1,329 entries: 985 regular
files, 228 symlinks, 116 directories, 0 special files; all 36 overlay source
files are present byte-identically.

Stock `vendor_boot_a` bootconfig (57 B) contains exactly:

```text
androidboot.hardware=ums9230_hulk
androidboot.dtbo_idx=0
```

Therefore OrangeFox `init.rc`'s `import /init.recovery.${ro.hardware}.rc`
resolves to `/init.recovery.ums9230_hulk.rc` on this stock bootconfig.

## 3. Overlay inventory

This section records the initial run-6 baseline inventory. The current
overlay (after runs 7-16 and Stage 1/Stage 2) is **56 files, 3,079,946
bytes** (29 curated text files 82,778 B; 26 stock ELF binaries/libraries
2,906,720 B; 1 stock ASTO Gatekeeper TA container 90,448 B); later sections
document every addition and the Stage 2 section 21 is authoritative for the
prodNV storage-proxy closure.

At the run-6 baseline `recovery/root/` contained **36 files, 2,555,949
bytes**:

- 14 curated configuration/rc/VINTF files (34,469 B)
- 22 stock closure binaries (2,521,480 B)
  (22 binaries + 34,469 = 2,555,949 bytes total)

No other files were overlaid at that baseline. In particular, the 14 stock closure files already
present in the stock recovery ramdisk `system/lib64/` are **not** duplicated:
`ld-android.so`, `libbase.so`, `libbinder.so`, `libbinder_ndk.so`,
`libc++.so`, `libc.so`, `libcrypto.so`, `libcutils.so`, `libdl.so`,
`libhardware.so`, `libhidlbase.so`, `liblog.so`, `libm.so`, `libutils.so`.

### 3.1 Curated files

| Mode | Bytes | Path in `recovery/root/` | SHA-256 |
| ---: | ---: | --- | --- |
| 644 | 5,843 | `init.recovery.common.rc` | `2f44b37f7212bd7722c3b9f21bf1ba4c17f18ef11112c937d40c07a30579d453` |
| 644 | 549 | `init.recovery.ums9230_hulk.rc` | `002b7738a857bf9cb4e65c3d51ae8268f7ed4abc94ce9f9fedf5d80a4567489a` |
| 644 | 2,453 | `init.recovery.usb.rc` | `b99628ed3daeb0358ad15dc4c8223066ce204fafc0fa9326f4e780dd7cda60c0` |
| 644 | 1,915 | `system/etc/ld.config.txt` | `7bfbfea5b72869f089206a467515f38e5fbdc63d118749479d0d42be5ecaba18` |
| 644 | 3,605 | `system/etc/recovery.fstab` | `61513bc576bcb18d6becf175543932b202d185fcc9f5a9ee09b5f642a5d2f1a6` |
| 644 | 2,335 | `system/etc/twrp.flags` | `4c81a02a6563cae94a64456df477ca59ad839a27b2cd2a36764148cca6dc5bde` |
| 644 | 15,960 | `vendor/etc/ueventd.rc` | `2b350dff1c9ed8ec833ab6336806e0959932333278ea1c2258d4b1a0e6685223` |
| 644 | 139 | `vendor/etc/init/android.hardware.gatekeeper@1.0-service.trusty.rc` | `87c963796a1069ef0379752bf6b87db63a3c0c8a261e3962493e4d02c464d79a` |
| 644 | 220 | `vendor/etc/init/android.hardware.security.keymint@2.0-unisoc.service.trusty.rc` | `cd502d257c8ef7ae296522e606b8eec1c327f25cddd444d22d7703a544fee015` |
| 644 | 115 | `vendor/etc/init/tee_rpc.rc` | `934182f7a90b155219b0ea199993de57a7633e4e6c85caf5e45576e69b534810` |
| 644 | 142 | `vendor/etc/init/trusty-default.rc` | `27cef5ee2a544c7ddf1c0812222abe7e3765dd53a0a521fdd2e240ce97ec5599` |
| 644 | 321 | `vendor/etc/vintf/manifest/android.hardware.gatekeeper@1.0-service.trusty.xml` | `4326b6362ef46b4cf87aea7d70c1e65d4c1cfd4f6aa94d1759a6fd424464768c` |
| 644 | 682 | `vendor/etc/vintf/manifest/android.hardware.security.keymint@2.0-unisoc.service.trusty.xml` | `34c88499df702b10a2777e7586b0058c7a4151b533d35d45e4baf7d528217595` |
| 644 | 190 | `vendor/etc/vintf/manifest/trusty-default.xml` | `5a19caa5e6699be0957b511820e98578ab4cce8b8aad01103ee918ab79e75b58` |

Modes in the table are source modes. In the run-6 built `recovery.cpio` all
seven `init.recovery.*.rc` entries (including the three overlay-owned rc
files) are recorded as `0750 root:root`, whereas the remaining 33 overlay
files retain their source modes. The merge smoke root in section 8 retains
source `0644` for the rc files; the final image packaging records `0750`,
which root-run init can read and which matches the stock recovery ramdisk
mode for `init.recovery.common.rc`. Every one of the 36 overlay file contents
in run-6 is byte-identical to `recovery/root/`, so this mode difference is not
an overlay content defect.

### 3.2 Stock closure binaries (22 files)

All 22 files are byte-identical copies of stock files, with executable mode
755 for binaries and 644 for shared libraries. Their combined size is
2,521,480 bytes. The 36-file closure is 8,823,648 bytes including the 14
non-duplicated stock ramdisk `system/lib64/` files.

| Mode | Bytes | Path in `recovery/root/` | Stock source | SHA-256 |
| ---: | ---: | --- | --- | --- |
| 644 | 15,080 | `vendor/lib64/android.hardware.common-V2-ndk.so` | `rootfs/vndk33/lib64/` | `bf2bc564465e711783e2f9aac5a10aeeb277fa39dac7f4531c7c765a66b2ecf2` |
| 644 | 119,928 | `vendor/lib64/android.hardware.security.keymint-V2-ndk.so` | `rootfs/vndk33/lib64/` | `a7d3bbeb2bd2ed8f5c037a6bc55774e423c33ef2ad46a0ffb1625ca850705018` |
| 644 | 33,424 | `vendor/lib64/android.hardware.security.secureclock-V1-ndk.so` | `rootfs/vndk33/lib64/` | `e0f03fd1dc8ef9be21cce05b1464b5ee73e1eeb138c8285232770af8bf9b7f0a` |
| 644 | 37,568 | `vendor/lib64/android.hardware.security.sharedsecret-V1-ndk.so` | `rootfs/vndk33/lib64/` | `e80bbc3809084955e8c26ab698dfb1210e3d1f507f0c60e2d87400656cf816bb` |
| 644 | 891,928 | `vendor/lib64/libclang_rt.ubsan_standalone-aarch64-android.so` | `rootfs/vndk33/lib64/` | `dbc73633ed875c6a111aa06f1129427ce97fb03a9700509a3f967682dc01f325` |
| 644 | 19,744 | `vendor/lib64/libgatekeeper.so` | `rootfs/vndk33/lib64/` | `704c8b72a0b11311164e944fcd6a882192f76d79dd74ce5093603d44b8a39c60` |
| 644 | 88,648 | `vendor/lib64/android.hardware.gatekeeper@1.0.so` | `rootfs/vendor_a/lib64/` | `b92ec78202928e34b82a18bcd03a5674e2b5ce820ccd5396088c3d5ed82c3959` |
| 644 | 24,960 | `vendor/lib64/lib_android_keymaster_keymint_utils.so` | `rootfs/vendor_a/lib64/` | `ad743c146d34206b2312abb1c819a6760d173fad35f65061f4b163b50ece1ae0` |
| 644 | 65,808 | `vendor/lib64/libcppbor_external.so` | `rootfs/vendor_a/lib64/` | `515ff46427175936ec416d756d15d844ca59da22597902dc0228b78ed38d4839` |
| 644 | 79,624 | `vendor/lib64/libcppcose_rkp.so` | `rootfs/vendor_a/lib64/` | `2ffe70922b2f789c41f99bb5eca49c82123e3744747e8102c0c07875e8d2e96c` |
| 644 | 109,552 | `vendor/lib64/libkeymaster_messages.so` | `rootfs/vendor_a/lib64/` | `136cca8ed00b3416637a9897ef0d3c6ebdf3b76b72d0a0cf9b43fd400469f59a` |
| 644 | 529,136 | `vendor/lib64/libkeymaster_portable.so` | `rootfs/vendor_a/lib64/` | `330f8de97feedc83b83b2ea321012ccdd8051979bf79e5823ac4bb8ba1f5286b` |
| 644 | 131,080 | `vendor/lib64/libkeymint.so` | `rootfs/vendor_a/lib64/` | `da1b9b453c1ce4750a00a1837945e247920178a842830fc4497493b84e1d0216` |
| 644 | 98,304 | `vendor/lib64/libpuresoftkeymasterdevice.so` | `rootfs/vendor_a/lib64/` | `1c495c8c41681d1f14b1c7c41c1cc183249885b8a4c98ef3239fcdfcefbdcc5b` |
| 644 | 19,288 | `vendor/lib64/libsoft_attestation_cert.so` | `rootfs/vendor_a/lib64/` | `fe0acefa8e32e15a1b326691dad23abab4e89af43e750f58d8ee340c1e900159` |
| 644 | 10,552 | `vendor/lib64/libtrusty.so` | `rootfs/vendor_a/lib64/` | `aaf45572b0c73182c208e09e2609732fdd6e632f3fdb49ca89f1eb73ca21f42d` |
| 644 | 63,904 | `vendor/lib64/vendor.sprd.hardware.trusty-V1-ndk.so` | `rootfs/vendor_a/lib64/` | `ae0a2274cab0fce587ca7cf825be418f58dbbbe2a69ded1e5c400ba69471cc8e` |
| 644 | 33,848 | `vendor/lib64/hw/vendor.sprd.hardware.trusty-impl.so` | `rootfs/vendor_a/lib64/hw/` | `9dd75ab49fe5f6a9803cf4959ea394ea17f50d5f213640474a1bfbd26f68b43d` |
| 755 | 11,168 | `vendor/bin/tee_rpc` | `rootfs/vendor_a/bin/` | `79f957b317f841491ad49d5a5b9c3dbc93c29c84c65746c9a76e226e669a447b` |
| 755 | 29,040 | `vendor/bin/hw/android.hardware.gatekeeper@1.0-service.trusty` | `rootfs/vendor_a/bin/hw/` | `05e3deffac91734a9762c719c21285f79650c94e8041f5e600cb003b1f10dbc4` |
| 755 | 88,264 | `vendor/bin/hw/android.hardware.security.keymint@2.0-unisoc.service.trusty` | `rootfs/vendor_a/bin/hw/` | `8c676c154021c7587d231e5450b5630fb54744aa724b27ac50a800243a79f249` |
| 755 | 20,632 | `vendor/bin/hw/vendor.sprd.hardware.trusty-service` | `rootfs/vendor_a/bin/hw/` | `51a3ab45611af3dbedb2dd4cff99d29b6ef43bbf0baf42f5c96e8f687f437abd` |

## 4. Curated configuration changes

### 4.1 `system/etc/recovery.fstab`

- Starts from the stock 44-line fstab (3,536 B).
- Inserts exactly one line after `/dev/block/by-name/boot /boot emmc defaults slotselect`:

```text
/dev/block/by-name/vendor_boot /vendor_boot emmc defaults slotselect
```

- Result is 45 lines / 3,605 B. The new line is at line 27.
- All other 44 stock lines, including the 7 logical super partitions and the
  trailing `/dev/block/mmcblk1p1 /storage/sdcard0 vfat defaults defaults`, are
  unchanged.

### 4.2 `system/etc/twrp.flags`

New file using the TWRP v1 flags syntax parsed by OrangeFox `fox_12.1`
`partition.cpp` (`<mount point> <fstype> <primary device> [alternate device]
flags=<semicolon flags>`). The `logical` flag is a real TWRP flag
(`TWFLAG_LOGICAL`) and all flags used here are in the upstream parser's flag
table (`display`, `backup`, `flashimg`, `logical`, `slotselect`, `storage`,
`wipeingui`, `removable`, `fsflags`).

- Logical entries (each has `logical`): `/system`, `/system_ext`, `/vendor`,
  `/odm`, `/product`, `/vendor_dlkm`, `/system_dlkm` using `/dev/block/mapper/`
  device names, `erofs`, `backup=1`, `flashimg=1`.
- Image entries with `slotselect;backup=1;flashimg=1`: `/boot`,
  `/vendor_boot`, `/dtbo`, `/vbmeta`, `/vbmeta_system`, `/vbmeta_vendor`.
- Removable entries: `/external_sd` (`/dev/block/mmcblk1p1`, alternate
  `/dev/block/mmcblk1`) and `/usb_otg` (`/dev/block/sda1`, alternate
  `/dev/block/sda`), both with `storage;wipeingui;removable;fsflags="utf8"`.
- No `partition.cpp` / `partitionmanager.cpp` patch is claimed or needed:
  OrangeFox's built-in `Prepare_Super_Volume` / `fs_mgr_update_logical_partition`
  path handles `logical` entries. The comment in the file documents this.
- The RMX3834 TWRP reference `twrp.flags` was consulted for format only; it
  was not copied because its entries lack `logical` and it uses `/usb-otg`
  rather than `/usb_otg`.

### 4.3 `init.recovery.common.rc`

Curated from the stock 218-line file to 151 lines / 5,843 B (from 8,767 B).
Every diff:

1. Added header comment documenting the curation and this audit.
2. Removed `service healthd /system/bin/healthd -r` and `start healthd`.
   `/system/bin/healthd` does not exist in the stock recovery ramdisk.
3. Removed `service vendor.mlogservice /vendor/bin/mlogservice`.
   `/vendor/bin/mlogservice` does not exist in the stock recovery ramdisk or
   verified closure.
4. Removed the `on post-fs-data` `copy /system/etc/bluetooth/bt_stack.conf`
   plus its `chown`/`chmod`. `/system/etc/bluetooth/bt_stack.conf` is absent
   from the stock recovery ramdisk.
5. Restored the stock-style `on init` configfs USB gadget setup using
   OrangeFox recovery identities; run-5 had mistakenly removed it:
   `mount configfs none /config` and `/config/usb_gadget/g1` with
   `idVendor 0x18D1`, initial `idProduct 0xD001`, strings
   `serialnumber ${ro.serialno}`, `manufacturer ${ro.product.manufacturer}`,
   `product ${ro.product.model}`, `configs/b.1` with
   `strings/0x409/configuration "Conf 1"` and `MaxPower 120`.
   Functions `ffs.adb` and `ffs.fastboot` are created, plus functionfs
   mounts `/dev/usb-ffs/adb uid=2000,gid=2000` and
   `/dev/usb-ffs/fastboot rmode=0770,fmode=0660,uid=1000,gid=1000`.
   The other stock Unisoc functions (`mtp.gs0`, `ptp.gs1`, `rndis.gs4`,
   `vser.gs7`, `accessory.gs2`, `audio_source.gs3`, `midi.gs5`,
   `sprdgser.gs0`..`gs7`) are intentionally omitted: OrangeFox recovery uses
   only `ffs.adb`/`ffs.fastboot`, and gopartner logs showed this kernel
   rejects those configfs function directories with `No such file or
   directory`. Stock Unisoc IDs/strings (`0x1782`/`0x4d00`/`Unisoc Phone`) are
   not used. The RMX3834 stock controller `sys.usb.controller=musb-hdrc.0.auto`
   is left in `system.prop`/`prop.default`; gopartner's `musb-hdrc.1.auto` is not
   copied.
6. Restored `setprop sys.usb.configfs 1` in `on boot`. Retained the stock
   `write /sys/block/mmcblk0boot0/force_ro 0`,
   `write /sys/block/mmcblk0boot1/force_ro 0` and battery sysfs `chmod`
   lines. This fixes the run-5 freeze suspect: removing this line left
   OrangeFox `early-init`'s `sys.usb.configfs 0` in effect for the whole
   boot. OrangeFox `init.rc` only creates `g1` in
   `on fs && property:sys.usb.configfs=1` (which cannot fire because `fs`
   precedes `boot`), and its property-only configfs bind triggers require
   `sys.usb.configfs=1`. The removed upstream `init.recovery.usb.rc` wrote
   only legacy `/sys/class/android_usb/android0` and cannot create a configfs
   gadget. The prior claim that OrangeFox owned configfs gadget setup was
   therefore false. Creating `g1` in `on init` removes reliance on the
   combined `on fs` action, and setting `sys.usb.configfs 1` on boot enables
   OrangeFox's property-only configfs triggers once `sys.usb.ffs.ready=1`.
7. Removed the stock Unisoc USB configfs property triggers
   (`sys.usb.configfs=1 && sys.usb.ffs.ready=1 && sys.usb.config=adb,vser,gser`,
   `sys.usb.configfs=1 && sys.usb.config=vser`, and
   `ro.bootmode=factorytest && ro.debuggable=0` which set
   `sys.usb.config vser`). Those use stock IDs and vendor serial functions;
   OrangeFox's property-only triggers handle adb/sideload/fastboot instead.
8. Removed `on property:ro.bootmode=recovery` / `class_start recovery`.
   OrangeFox has no `recovery` service class: its `recovery` service has no
   class (so it is in `default`) and is started by OrangeFox `init.rc`'s
   `on boot` / `class_start default`; `init.recovery.service.rc` provides the
   `on boot` action and the service definition.
9. Kept the stock `create_splloader_dual_slot_byname_path` service and its
   `on init` start. The script exists in the stock ramdisk at
   `/system/bin/create_splloader_dual_slot_byname_path.sh` (1,359 B, mode
   755). Also kept the stock exports (`PATH`, `SECONDARY_STORAGE`), storage
   dirs/symlinks, `loglevel 7`, `/proc/mdbg/*` and `/proc/cpwcn/wdtirq`
   permission operations, `/data` and `/data/vendor/*` mkdirs, Wi-Fi/DHCP
   setup, `ro.debuggable` debug write, and the `ro.odm.build.fingerprint` /
   product vendor property copies.

Stock-unverified operations retained as-is (expected to fail benignly if a
node is absent, not confirmed on hardware): `/sys/fs/selinux/checkreqprot`,
`/proc/mdbg/*`, `/proc/cpwcn/wdtirq`, and the
`/sys/class/power_supply/battery/charger.0/*` chmod paths.

`README.md` still summarizes the superseded run-5 removal of stock configfs
setup. It is outside this overlay's owned paths and was not edited; it should
be updated separately after hardware verification.

### 4.4 `init.recovery.usb.rc`

New 48-line / 2,453 B configfs-only replacement for upstream OrangeFox
`init.recovery.usb.rc`. The upstream file wrote only the legacy
`/sys/class/android_usb/android0` interface (`on fs` ID/function setup and
`on property:sys.usb.config=adb|mtp,adb|mass_storage,adb|none` enable/function
writes), which cannot create a configfs gadget on this recovery. The overlay
file contains **no** `/sys/class/android_usb/android0` operations.

OrangeFox `system/etc/init/hw/init.rc` (imported `/init.recovery.usb.rc`)
already provides the configfs bind/unbind property triggers for
`sys.usb.config=adb`, `sideload`, `fastboot` (requiring
`sys.usb.ffs.ready=1 && sys.usb.configfs=1`) and `none`: they write
`idProduct` `0xD001`/`0x4EE0`, configuration string `adb`/`fastboot`, symlink
`configs/b.1/f1` to `ffs.adb`/`ffs.fastboot`, write
`UDC ${sys.usb.controller}` and set `sys.usb.state`. The overlay file
**deliberately does not duplicate those trigger conditions**, because
Android init runs every matching action: a second copy would retry the
`f1` symlink (`EEXIST`) and rewrite UDC after bind (`EBUSY`). The effective
bind path for `adb`/`sideload`/`fastboot` is therefore OrangeFox `init.rc`
(reachable now that `g1` exists and `sys.usb.configfs=1` on boot), with
`${sys.usb.controller}` resolving to stock `musb-hdrc.0.auto` from
`system.prop`.

What this file adds without overlapping those triggers:

- `on property:sys.usb.config=sideload`: stop `fastbootd`, start `adbd`.
  OrangeFox `init.rc` only starts `adbd` for `sys.usb.config=adb`; `adbd`
  opens `/dev/usb-ffs/adb` and sets `sys.usb.ffs.ready=1`, enabling the
  upstream configfs sideload trigger.
- `on property:sys.usb.config=mtp,adb` and `mass_storage,adb` (combined modes
  from the legacy file): stop `fastbootd`, start `adbd`; once `ffs.ready=1`
  and `configfs=1`, bind `g1` as ADB over configfs (`idProduct 0xD001`,
  configuration `adb`, `ffs.adb` -> `f1`, UDC `${sys.usb.controller}`,
  `sys.usb.state` updated). The gadget exposes only `ffs.adb`/`ffs.fastboot`,
  so ADB is kept available instead of performing legacy `android_usb` writes.

Expected flow after this fix: `early-init` sets `sys.usb.configfs 0` ->
`init` creates `g1` and mounts functionfs -> `fs` OrangeFox sets
`sys.usb.config adb` (`ro.debuggable=1`) and starts `adbd` -> `adbd` sets
`sys.usb.ffs.ready=1` -> `boot` sets `sys.usb.configfs=1` -> OrangeFox
property trigger writes `idProduct 0xD001`, links `ffs.adb` and binds UDC
`musb-hdrc.0.auto`.

### 4.5 `init.recovery.ums9230_hulk.rc`

New 14-line board file:

- `import /init.recovery.common.rc` (resolves to the overlay file above).
- `on boot` runs `class_start core`, `class_start hal`, `class_start early_hal`.
  OrangeFox `etc/init.rc` only runs `class_start default` on boot, while the
  verified stock vendor rc files place `vendor.tee_rpc` in `core`,
  `vendor.gatekeeper-1-0` and `vendor.sprd.hardware.trusty-service` in `hal`,
  and `vendor.keymint-unisoc-2.0` in `early_hal`.
- No duplicate service definitions or imports.

### 4.6 `system/etc/ld.config.txt`

Stock file (356 B) only defined `dir.recovery = /system/bin` and a `[recovery]`
namespace searching `/system/${LIB}`. The overlay replaces it with a 1,915 B
configuration that keeps the stock `[recovery]` search/asan/hwasan paths and
adds:

- `dir.recovery = /system/bin`, `dir.vendor = /vendor/bin`, and
  `dir.vendor = /vendor/bin/hw` (bionic's `dir.<section>` naming, mapped
  explicitly for both the vendor top-level binary directory and the `hw`
  subdirectory).
- A `[vendor]` namespace with search/permitted paths `/vendor/${LIB}`,
  `/vendor/${LIB}/hw`, `/system/${LIB}` (and matching asan/hwasan paths) so
  the overlaid `/vendor/bin/*` and `/vendor/bin/hw/*` binaries can load their
  vendor and system libraries.

OrangeFox `etc/init.rc` copies `/system/etc/ld.config.txt` to
`/linkerconfig/ld.config.txt` in `early-init`, and
`init.recovery.ldconfig.rc` exports `LD_CONFIG_FILE=/system/etc/ld.config.txt`
on `fs`.

### 4.7 `vendor/etc/ueventd.rc`

Byte-identical copy of stock `rootfs/vendor_a/etc/ueventd.rc` (15,960 B, no
`import` lines). It is overlaid at `/vendor/etc/ueventd.rc` because the stock
recovery ramdisk's `/system/etc/ueventd.rc` starts with:

```text
import /vendor/etc/ueventd.rc
import /odm/etc/ueventd.rc
```

Without the vendor copy those device-node rules are lost. Verified rules
relevant to the overlaid HALs include:

- `/dev/trusty-ipc-dev0` `0660 system system` (lines 99 and 106)
- `/dev/input/event*` `0660 system input` (line 187)
- `/sys/class/display/panel0` attributes and
  `/sys/class/backlight/sprd_backlight` `brightness`/`max_brightness`
  (lines 209, 214-217, 220)

The `/odm/etc/ueventd.rc` import has no stock source file and remains
unresolved; it is an existing stock condition listed in the validator's known
stock imports and is tolerated/documented here rather than fabricated.

## 5. Vendor rc, VINTF and HAL service closure

Only the four stock vendor services whose binaries and libraries are in the
verified stock closure are included, with their exact stock rc files (no
imports) and stock VINTF manifests (all 3 XML files parse with ElementTree):

| Service | Binary | Class | Notes |
| --- | --- | --- | --- |
| `vendor.gatekeeper-1-0` | `/vendor/bin/hw/android.hardware.gatekeeper@1.0-service.trusty` | `hal` | HIDL `android.hardware.gatekeeper@1.0` manifest |
| `vendor.keymint-unisoc-2.0` | `/vendor/bin/hw/android.hardware.security.keymint@2.0-unisoc.service.trusty` | `early_hal` | `on cali-start` also starts it; AIDL keymint/secureclock/sharedsecret manifest |
| `vendor.sprd.hardware.trusty-service` | `/vendor/bin/hw/vendor.sprd.hardware.trusty-service` | `hal` | AIDL `vendor.sprd.hardware.trusty` manifest |
| `vendor.tee_rpc` | `/vendor/bin/tee_rpc` | `core` | `seclabel u:r:tee:s0` |

Other stock `/vendor/etc/init/*.rc` files (framework/vendor components such as
identity, Wi-Fi, cameras, graphics composer, etc.) are deliberately not
copied: their binaries/libraries are not part of the verified closure. In
particular the stock `identity-default` HAL is excluded because its binary is
not in the verified closure.

## 6. Graphics DRM audit and decision (`issue_atomic/graphics_drm.cpp`)

Decision: **do not create `issue_atomic/graphics_drm.cpp`; leave
`issue_atomic/` empty.** This follows the current repository policy in
`.github/workflows/build-orangefox.yml`:

- lines 33-38 state that upstream OrangeFox `minuitwrp/graphics_drm.cpp` is
  kept as-is and the older RMX3760 `issue_atomic/graphics_drm.cpp` legacy
  non-atomic port is intentionally not copied over it.
- lines 482-495 ("Keep upstream OrangeFox graphics_drm.cpp") verify the
  upstream file exists, log that no device-tree override is applied, and warn
  if `issue_atomic/graphics_drm.cpp` exists.
- lines 907-909 repeat the same policy in the build notes.

Audit findings:

### Upstream OrangeFox `origin/fox_12.1:minuitwrp/graphics_drm.cpp`

- 931 lines, 30,094 B, SHA-256
  `41aba0485d2ac547bc136e756017dcddcd47b5741340d592120dd0d7b5baabd3`.
- Qualcomm SDE-oriented atomic DRM: enables
  `DRM_CLIENT_CAP_UNIVERSAL_PLANES` and `DRM_CLIENT_CAP_ATOMIC`, builds
  atomic property requests (`drmModeAtomicAlloc`/`drmModeAtomicAddProperty`/
  `drmModeAtomicCommit`), expects a `mode_properties` connector property and
  `sde_*` topology values, defaults to `DEFAULT_NUM_LMS = 2`, and creates a
  CRTC mode property blob. This has not been validated against the Unisoc
  `sprd-drm` driver on RMX3834 and may fail its atomic setup.
- Defects found in the upstream code:
  - `res` double-free: `drmModeFreeResources(res)` at line 774 is followed by
    error paths at lines 781, 791 and 803 that free `res` again.
  - Partial-init paths return `NULL` without freeing allocated surfaces or
    closing/resetting `drm_fd` (for example `plane_options`/`crtc_res.props`
    failures around lines 814-824).
  - `disable_non_main_crtcs` looks up the `ACTIVE` property on a non-main
    CRTC (`crtc->crtc_id`) but adds the property to
    `main_monitor_crtc->crtc_id` (lines 655-659), does not null-check `crtc`,
    and returns early without freeing the atomic request on several paths.
  - `current_blank_state` starts `true`; `drm_init` calls
    `drm_blank(nullptr, false)` but ignores a failed enable commit and still
    returns the draw surface, leaving blank state potentially inconsistent.
- OrangeFox `minuitwrp/graphics.cpp` `gr_init()` tries `open_drm()` and logs
  `Using drm graphics.` on success; if DRM init returns NULL it falls back to
  `open_fbdev()` and logs `Using fbdev graphics.`. That fallback limits the
  risk of leaving upstream DRM in place, though it has not been tested on
  RMX3834.

### RMX3760 reference `issue_atomic/graphics_drm.cpp`

- 444 lines, 15,592 B, SHA-256
  `74cc2e2a5e78d38965557bde0fece0ba16b7b6eb648d1b034a708d8a07a01be6`.
- Legacy non-atomic DRM: uses `drmModeSetCrtc` and `drmModePageFlip` with dumb
  buffers, no `UNIVERSAL_PLANES`/`ATOMIC` capability.
- Defects found:
  - `disable_non_main_crtcs` dereferences `crtc->crtc_id` without a NULL
    check (lines 292-300).
  - `res` double-free on partial-init error paths (freed at line 352, freed
    again at lines 356, 362, 371 and 382).
  - Early init failures close `drm_fd` without resetting it to `-1`, leaving
    a stale descriptor number; the final `drm_fd < 0 || res == nullptr`
    check can be reached with a stale positive value.
  - `drm_flip` returns `nullptr` on `drmModePageFlip` failure and its poll
    loop has no timeout.
  - `drm_exit` never frees `draw_buf->data`/`draw_buf`, and `drm_blank(false)`
    uses `drm_surfaces[current_buffer]` while init enabled
    `drm_surfaces[1]` with `current_buffer == 0`.
- There is no RMX3834 validation evidence for this file. Copying it over
  upstream would replace a maintained upstream implementation with an
  unvalidated legacy port and known memory/error-path bugs.

Recommendation: keep `issue_atomic/` empty and let the workflow use upstream
OrangeFox `minuitwrp/graphics_drm.cpp`. On first hardware boot, check whether
the log reports `Using drm graphics.` or falls back to `Using fbdev graphics.`.
If DRM is required on `sprd-drm`, develop a targeted fix against the upstream
file with on-device DRM property/dmesg evidence; do not resurrect the legacy
RMX3760 file.

## 7. Verified versus device-pending facts

Verified from stock artifacts:

- Bootconfig `androidboot.hardware=ums9230_hulk` and
  `androidboot.dtbo_idx=0` (stock `vendor_boot_a/bootconfig`), so
  `/init.recovery.ums9230_hulk.rc` is the board import target.
- Stock fstab has 44 lines and 7 logical partitions; `vendor_boot` was the
  missing by-name entry added after `/boot`.
- Stock vendor closure: 36 files / 8,823,648 B total; 22 new overlay files /
  2,521,480 B; 14 already in stock ramdisk `system/lib64/`.
- Stock keymint VINTF manifest is
  `android.hardware.security.keymint@2.0-unisoc.service.trusty.xml`, declaring
  AIDL `android.hardware.security.keymint` v2, `secureclock` and
  `sharedsecret`. There is no `android.hardware.keymaster` manifest in the
  stock vendor tree.
- OrangeFox `partitionmanager.cpp` probes manifests for
  `android.hardware.keymaster`; when that lookup is empty it falls back to
  the `keymaster_ver` property, then the ramdisk manifest, and finally
  defaults to `"4.x"`. This overlay does not set `keymaster_ver`.
- Stock vendor `ueventd.rc` grants `/dev/trusty-ipc-dev0` to
  `system:system`, `/dev/input/event*` to `system:input`, and backlight/panel
  sysfs attributes (see section 4.7).
- Stock DTBO index 0 (matching `dtbo_idx=0`) contains `oled-backlight` nodes
  with `sprd,max-level = <0xfff>` (4095). The base DTB defines
  `dsi@31100000` under `soc/ap-ahb` and `pwm_backlight: sprd_backlight`.
- Stock DTBO index 0 touch node lists `omnivision_tcm`, `chipone-tddi`,
  `himax_mmi`, `focaltech,fts` and `jadard,jdcommon` compatibles.

Runtime-pending (run 6 was tested on hardware but no serial/ADB/pstore/log
evidence was captured, so these runtime facts remain unverified):

- Actual display path: the candidate brightness sysfs path
  `/sys/devices/platform/soc/soc:ap-ahb/31100000.dsi/31100000.dsi.0/display/panel0/sprd_backlight/brightness`
  with max 4095 is consistent with the DTB/DTBO data, but the exact runtime
  sysfs path should be checked on-device; `/sys/class/backlight/sprd_backlight`
  is the generic ueventd-granted path.
- Touch input: the actual touch controller variant, `/dev/input/event*`
  enumeration, permissions and OrangeFox touch behavior need on-device
  verification.
- Keymint/gatekeeper/trusty/tee_rpc runtime: binaries, libs, rc and manifests
  are present, but HAL startup, SELinux labels (for example
  `u:r:tee:s0`, `u:r:create_spl_link_recovery:s0`), `/dev/trusty-ipc-dev0`
  availability and decryption behavior are unverified on hardware. OrangeFox
  keymaster version fallback to `"4.x"` remains in effect unless a future
  device tree property sets `keymaster_ver`.
- USB: the overlay restores stock-style configfs gadget creation (`g1` with
  `ffs.adb`/`ffs.fastboot`, OrangeFox IDs `18D1:D001`/`18D1:4EE0`) in
  `init.recovery.common.rc` and sets `sys.usb.configfs 1` on boot so
  OrangeFox `init.rc`'s property-only configfs triggers can bind UDC
  `${sys.usb.controller}`. Actual adb/sideload/fastboot/OTG behavior, the
  runtime `/sys/class/udc` name (`musb-hdrc.0.auto` is from stock props) and
  functionfs readiness are device-pending. The upstream legacy android_usb
  rc is replaced by a configfs-only file with no android0 writes.
- SELinux is not the freeze differentiator: contexts and policy match the
  working gopartner reference, whose permissive logs show denials while USB
  still fails for the controller/UDC reason above.
- Boot, flashing, backup and restore behavior of `/vendor_boot`,
  `/vendor_boot` backup/restore and dynamic logical partitions are
  device-pending.
- Stock `on init`/`on boot` operations against `/proc/mdbg/*`,
  `/proc/cpwcn/wdtirq`, battery `charger.0` sysfs and SELinux
  `checkreqprot` were retained verbatim from stock and may fail benignly on a
  kernel that does not expose them.

## 8. Validation and smoke test

### Static validator

Command (from the device tree root):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 .github/scripts/validate_static.py
```

Result (post-run-6 audit re-run): **PASS** —
`Summary: 52 passed, 0 failed, 1 warning(s)`; `RESULT: PASS` (the warning is
the expected absent optional `issue_atomic/graphics_drm.cpp`). Key checks:

- `[PASS] all 22 required files exist`
- `[PASS] 8 overlay init .rc file(s) present`
- `[PASS] init rc sanity: 8 file(s), 5 service line(s), 1 import(s), quotes balanced`
- `[PASS] parsed 3 XML file(s) with ElementTree`
- `[PASS] no banned/stale tokens in 20 scanned build/overlay file(s)`
- `[PASS] recovery.fstab has logical entries for all stock logical partitions`
- `[PASS] recovery.fstab has vendor_boot entry at line 27`
- `[PASS] twrp.flags has logical entries for all stock logical partitions`
- `[PASS] twrp.flags has external_sd entry`
- `[PASS] twrp.flags has usb_otg entry`

The run-5 validator failure recorded in earlier revisions is stale: all
required root files were subsequently populated and the full validator now
passes.

### Ramdisk tool unit tests

```bash
PYTHONDONTWRITEBYTECODE=1 \
RMX3834_TEST_TMPDIR=/tmp/rmx3834/rmx3834-test-tmp \
python3 tests/test_ramdisk_tools.py
```

Result (post-run-6 audit re-run): `Ran 19 tests in 5.289s` — **OK
(skipped=2)**. The two stock-CPIO fixture `PrepareTests` skip because the
stock fixture is not present/disabled in this environment; the stock LZ4
prebuilt test and the other tests passed. Test temp data was overridden to
`/tmp/rmx3834` so no scratch or pycache was written under `/opt/rmx3834`
or the device tree.

### `prepare_recovery.py` merge smoke test

Run twice against a fresh target under `/tmp/rmx3834/rmx3834-usb-work/`
using the raw stock newc CPIO (`75,779,072 B`, SHA-256
`63cab3c4c268e9040468d7d448326c45c3c58b46369622593feb6b1817664ce4`):

```bash
python3 tools/prepare_recovery.py \
  --root /tmp/rmx3834/rmx3834-usb-work/smoke_root \
  --cpio /tmp/rmx3834/rmx3834-usb-work/stock.cpio \
  --overlay "$PWD/recovery/root" \
  --device-dir "$PWD" \
  --staging-base /tmp/rmx3834/rmx3834-usb-work
```

Run 1:

- stock `newc-cpio` 1,136 entries: created=596 (files=329, symlinks=222,
  dirs=45), skipped_existing=0, skipped_protected=540, skipped_special=0
- `props`: `target_existed=False`, `appended=0`,
  `created_from_stock=True`, `default_prop_symlink_created=True`
- overlay: `present=True`, `applied=36`, `unchanged=0`, `dirs_created=8`,
  `skipped_protected=0`, `skipped_special=0`

Run 2 (same target):

- stock: created=0, skipped_existing=596, skipped_protected=540,
  skipped_special=0
- props: `target_existed=True`, `appended=0`,
  `created_from_stock=False`, `default_prop_symlink_created=False`
- overlay: `applied=0`, `unchanged=36`, `dirs_created=0`
- A 640-entry recursive manifest (path/type/mode/size/mtime/symlink target
  plus file SHA-256) was identical between runs (`manifest_equal=True`,
  diff=0); all 36 overlay files in the merged root matched overlay source
  content and mode (`overlay_checked=36`, `overlay_mismatches=0`), including
  `init.recovery.common.rc` (644, 5,843 B), `init.recovery.usb.rc` (644,
  2,453 B), `vendor/etc/ueventd.rc` (644, 15,960 B) and
  `system/etc/recovery.fstab` (644, 3,605 B).
- Stock `/system/etc/ueventd.rc` was present in the merged root and imports
  `/vendor/etc/ueventd.rc`, which resolves to the 15,960 B overlay vendor
  file.

The merge smoke root above preserves the overlay source rc mode (`644`); the
final run-6 built CPIO records all `init.recovery.*.rc` as `0750 root:root`
(see section 3.1). Content remains byte-identical. The smoke root exercised
`prepare_recovery.py` against the raw stock CPIO, not the complete CI
artifact packaging path.

The temporary smoke root, manifests, test temp dir, `/tmp` CPIO/root
extractions and symlink were deleted after verification; no scratch files
remain under `/tmp/rmx3834/rmx3834-usb-work/`, and `/opt/rmx3834` was not
used for writes.

## 9. Run-6 hardware outcome, ranked hypotheses and next-build tests

Run 6 was tested on RMX3834 and **still hard-freezes at the static Realme
logo with no USB/ADB/fastboot**, identically to run 5. Therefore no physical
boot has validated this USB overlay on hardware, and the configfs-only
change is not proven sufficient. No serial console, `pstore`/last-kmsg,
`logcat`, `dmesg` or host USB capture from the failing run-6 boot exists.

Ranked hypotheses (all remain unproven; static audit found no proven overlay
defect):

1. **Failure before USB/configfs setup** — kernel/first-stage init failure or
   early init/userspace stall before the configfs gadget and `adbd`/`fastbootd`
   startup complete (including module/firmware/SELinux/service startup).
   This best fits a static logo with no USB at all. Static closure, rc syntax,
   modules, policy and context checks are clean, but no boot log exists to
   localize the last completed stage.
2. **Init starts but the configfs gadget/UDC bind or functionfs readiness
   fails at runtime** — the static action order is coherent (`on init`
   creates `g1` and mounts functionfs; `on fs` sets `sys.usb.config adb`;
   `adbd` sets `sys.usb.ffs.ready`; `on boot` sets `sys.usb.configfs 1`; the
   property trigger writes `idProduct`/`symbolic f1`/`UDC`), and
   `sys.usb.controller` is the stock `musb-hdrc.0.auto`. Runtime UDC presence,
   `UDC` write success and kernel configfs/functionfs behavior remain
   unverified.
3. **Image/resource framing outside the overlay** — run 6 has an empty 4-byte
   PLATFORM fragment plus a RECOVERY fragment. Prior LK/kernel framing audit
   found the v4 stream parses cleanly and this layout is not a boot blocker
   by itself; run 5's merged stock-PLATFORM + recovery variant also froze.
   Empty PLATFORM is therefore not proven fatal and ranks below (1)/(2), but
   a stock-reference build comparison is still a cheap discriminator.
4. **Recovery UI/minui/DRM crash after init and USB are alive** — least
   consistent with total absence of USB/ADB/fastboot, because an independent
   USB gadget/adbd/fastbootd should enumerate even if the minui display
   crashes. Do not change DRM or `issue_atomic/` before USB is reachable or
   logs prove a display failure.

Discriminating tests for the next build/boot (diagnostic only; do not make
unproven overlay edits):

- **Capture the serial console** (`console=ttyS1,115200n8`) for the complete
  boot and record the last line. If no output appears at all, focus on
  LK/kernel/first-stage init; if output reaches Android init, capture the
  failure point and any `init:` errors (ueventd, module loading, SELinux
  denials, configfs `g1`, `adbd`/`fastbootd`). If serial is unavailable on the
  next boot, retrieve `/sys/fs/pstore` / last-kmsg through the working stock
  recovery path, or compare against a diagnostic kernel build.
- **Observe USB at the bus level on the host** (`lsusb`, host `dmesg`) while
  the phone sits at the logo; this distinguishes no USB enumeration from a
  gadget that enumerates with an unexpected or absent ADB/fastboot interface.
- **USB sysfs/property evidence if any runtime access is obtained**:
  `getprop sys.usb.controller` (`musb-hdrc.0.auto`), `sys.usb.configfs`
  (`1`), `sys.usb.config` (`adb`), `sys.usb.ffs.ready`, `sys.usb.state`;
  `/sys/class/udc` contains the controller; `/config/usb_gadget/g1/UDC`
  equals it; `idVendor` is `0x18d1`, `idProduct` is `0xd001` (ADB/sideload) or
  `0x4ee0` (fastboot); `configs/b.1/f1` symlinks to `ffs.adb`/`ffs.fastboot`;
  `/dev/usb-ffs/adb/ep0` exists. Check logs for `failed to start g1`,
  `Unable to write ... UDC`, repeated configfs triggers, or `File exists` on
  the first bind. Benign expected noise: duplicate functionfs mounts from
  OrangeFox `on fs` (already mounted in `on init`) and OrangeFox's remaining
  legacy `configfs=0` branches before `on boot`.
- **Host tools**: USB enumeration as `18d1:d001` for ADB/sideload (`adb
  devices` shows recovery) and `18d1:4ee0` for fastboot (`fastboot devices`).
- **Build comparison for framing/resources**: compare a diagnostic image
  built with stock PLATFORM preserved (`FOX_REFERENCE_VENDOR_BOOT_IMAGE`
  pointed at stock `vendor_boot_a`, or the OrangeFox v4 ZIP ramdisk-only
  path) against the current two-fragment image. If both freeze identically,
  the empty PLATFORM fragment is not the differentiator; keep the locked
  safety rule against flashing a whole built image permanently. Run-5 merged
  (stock A PLATFORM + run-5 recovery) already exercised this comparison and
  froze identically; see section 11 for the completed follow-up LK/kernel
  analysis that downgrades framing as a standalone blocker.
- **Only after USB/ADB is reachable**: capture DRM/minui logs (`Using drm
  graphics.` vs `Using fbdev graphics.`) before changing
  `graphics_drm.cpp` or display properties; `issue_atomic/` remains empty.

## 10. Run-6 static audit findings (no overlay defect proven)

The post-run-6 audit inspected the extracted run-6 recovery ramdisk
(`1,329` entries; `985` files, `228` symlinks, `116` dirs) and stock/gopartner
references under `/opt/rmx3834/rmx3834-work/`. No overlay change was made.

### 10.1 init rc chain, USB actions, services and imports

- Run-6 `system/etc/init/hw/init.rc` is 7,231 B, 213 lines, SHA-256
  `d6eb97edb36a2af18b9243df3cce976745ad0a35c0e8edd1072fb29ca1eb07a8`.
  It imports `logd`, `ldconfig`, `mksh` (absent, also absent in gopartner; an
  unreadable import is non-fatal), `usb`, `service`, and
  `/init.recovery.${ro.hardware}.rc`; `ro.hardware=ums9230_hulk` resolves to
  the overlay board file. `early-init` copies `ld.config.txt` to
  `/linkerconfig/ld.config.txt` (0444), starts `ueventd`, and sets
  `sys.usb.configfs 0`; `late-init` triggers `fs` before `boot`; `on boot`
  runs `ifup lo`, hostname, and `class_start default`.
- Overlay rc files are byte-identical to source: `init.recovery.common.rc`
  5,843 B / 151 lines SHA-256 `2f44b37f...`; `init.recovery.usb.rc` 2,453 B
  / 48 lines SHA-256 `b99628ed...`; `init.recovery.ums9230_hulk.rc` 549 B /
  14 lines SHA-256 `002b7738...`. All are `0750 root:root` in the final CPIO
  (see section 3.1).
- USB ordering: `on init` in the overlay common rc mounts configfs, creates
  `g1` (`idVendor 0x18D1`, initial `idProduct 0xD001`, strings) and
  `ffs.adb`/`ffs.fastboot`, and mounts both functionfs directories. OrangeFox
  `init.rc` `on fs && ro.debuggable=1` sets `sys.usb.config adb`, which starts
  `adbd`; `adbd` sets `sys.usb.ffs.ready=1`; overlay common rc `on boot` sets
  `sys.usb.configfs 1`; OrangeFox's property-only configfs triggers then
  write `idProduct`, link `configs/b.1/f1` and write `UDC
  ${sys.usb.controller}` (`musb-hdrc.0.auto` from stock property). The overlay
  usb file adds only `sideload`, `mtp,adb`
  and `mass_storage,adb` starts/binds and intentionally does not duplicate the
  upstream `adb`/`sideload`/`fastboot`/`none` configfs triggers. No syntax
  errors or duplicate configfs trigger conditions were found. OrangeFox
  `init.rc` still contains legacy `/sys/class/android_usb/android0` branches
  guarded by `configfs=0`; they run before `on boot` sets configfs 1 and are
  expected to fail benignly rather than create the configfs gadget.
- Other rc findings: 41 rc candidates were scanned; the only unresolved import
  is `/init.recovery.mksh.rc` (absent in gopartner too). Root
  `init.recovery.hlthchrg.rc` exists but is not imported (its absent
  `/charger` binary is therefore unused). `system/etc/init/lpdumpd.rc`
  references absent `/system/bin/lpdumpd`, but its service is disabled and
  not class-started. `servicemanager.rc` and `servicemanager.recovery.rc`
  both define a disabled `servicemanager` service in run-6 and gopartner
  (stock A has only `.recovery.rc`); run-6 `init` contains the string
  `ignored duplicate definition of service`, so this is a logged duplicate,
  not a proven boot blocker. `system/etc/init/lpdumpd.rc` and the import
  noise are outside the overlay.
- Service classes: overlay board rc starts `core`, `hal` and `early_hal` on
  boot; OrangeFox starts `default` on boot; the unclassified `recovery`
  service is therefore in `default`. Vendor HAL service binaries and their
  rc/VINTF files are present in the overlay closure (section 5).

### 10.2 `system/etc/ld.config.txt` grammar and semantics

- Run-6 overlay file is 1,915 B SHA-256
  `7bfbfea5b72869f089206a467515f38e5fbdc63d118749479d0d42be5ecaba18`.
  Bionic `linker_config.cpp` parser behavior was checked directly: top-level
  `dir.<section> = path` lines are parsed before the first `[section]`;
  each path is matched with `file_is_under_dir(binary_realpath, path)` to
  select that section. Duplicate `dir.vendor` lines are both retained
  (`/vendor/bin` prefix also covers nested `/vendor/bin/hw`); nonexistent
  directories are skipped; trailing slashes are stripped; `.paths +=` appends
  colon-separated paths. All keys in `[recovery]` and `[vendor]` are valid,
  with no duplicate section definitions or invalid property names. The file
  keeps the stock `[recovery]` search/asan/hwasan paths and adds `[vendor]`
  vendor/system search and permitted paths for the overlaid vendor binaries.
  No `ld.config.txt` defect was found.
- `early-init` copies this file to `/linkerconfig/ld.config.txt` (0444);
  `init.recovery.ldconfig.rc` exports `LD_CONFIG_FILE=/system/etc/ld.config.txt`
  on `fs`; run-6 has `/linkerconfig`, `/vendor/bin`, `/vendor/bin/hw` and
  `/system/bin/hw` directories.

### 10.3 `prop.default` and property resolution

- Run-6 `prop.default` is 35,644 B, 887 lines, 795 key assignments, 784
  unique keys, SHA-256
  `91056f038b6673e864f29924c52c79c9d2b6b488f5e2864bb30e12f3f2c31998`.
  Duplicate keys have identical values, except `persist.sys.usb.config` which
  appears 5 times (`adb` then `none` four times at lines 176/204/235/265/290,
  same as gopartner); this is stock-derived and not a proven init error.
- Raw `ro.product.model` and `ro.product.manufacturer` are absent, but
  `ro.product.property_source_order=odm,product,vendor,system_ext,system`
  and all five partition-qualified pairs are present and solve to
  `RMX3834` / `realme` (`ro.product.{odm,product,vendor,system_ext,system}.{model,manufacturer}`),
  so init's synthetic product properties resolve to `RMX3834` / `realme`.
  Stock platform and gopartner likewise lack raw `ro.product.model`; this is
  not an overlay defect.
- Key values verified: `ro.hardware=ums9230_hulk`,
  `ro.boot.hardware=ums9230_hulk`, `ro.secure=0`, `ro.debuggable=1`,
  `ro.adb.secure=1`, `sys.usb.controller=musb-hdrc.0.auto`; no raw
  `sys.usb.configfs` default (init sets it dynamically); stock platform has
  760 keys and run-6 has 24 additional keys with no stock keys missing. No
  proven property defect.

### 10.4 Binaries, ELF closure, symlinks, modules, SELinux and stock leftovers

- **Overlay contents/modes**: all 36 overlay source files are byte-identical
  in run-6; only the three overlay `init.recovery.*.rc` files differ in CPIO
  mode (`0750 root:root` vs source `0644`), as documented in section 3.1.
  Run-6 `system/bin/recovery` is 2,855,224 B SHA-256 `de7837cc...`;
  `system/bin/init` is 1,975,480 B SHA-256 `475d4c8b...`; `system/bin/adbd`
  and `fastbootd` are present executable.
- **ELF closure**: 438 ELF files / 71 executables were checked across the
  run-6 root and overlay. The only unresolved `NEEDED` entry is the unused
  `system/bin/openaes -> libopenaes.so`; no RPATH/RUNPATH issues were found.
  The only missing ELF interpreter is `FFiles/ps -> /sbin/linker64`
  (helper payload, not an init/USB startup dependency). `FFiles/ps` is
  47,432 B SHA-256 `778bff949aee04cb15dcdf1a95e77f71225a07c5ea8948387bf6b208394108a4`
  and is referenced by a `/FFiles/ps` string in the recovery binary, but no
  rc/import/service or `NEEDED` entry depends on it.
- **Symlinks**: run-6 contains 228 symlinks; unresolved targets are limited
  to runtime/virtual/absent stock paths (for example `bugreports`,
  `d`, `/vendor/odm/*`, `/odm/odm_dlkm/etc`, `/vendor/vendor_dlkm/etc`);
  no loops or escapes were found, and `sbin/sh`/`sbin/resetprop` resolve to
  `/system/bin/sh`/`/system/bin/resetprop`.
- **Modules**: run-6 has 166 `.ko` files totaling 28,227,256 B;
  `lib/modules/modules.load.recovery` (2,903 B), `modules.load` (1,283 B),
  `modules.dep` (15,406 B), `modules.alias` (20,869 B) and `modules.softdep`
  (55 B) are byte-identical to stock platform (matching SHA-256). Android 13
  `system/bin/init` contains the module-loading implementation and strings
  (`modules.load.recovery`, `modules.dep`, `finit_module`), so no
  module-loader service is missing.
- **SELinux/contexts**: run-6 `sepolicy` is 610,168 B SHA-256
  `e2a881d40df551150e06752e47851794b7644b33a922cdb2c3bbe9974d816290`,
  identical to gopartner. Stock context files are present
  (`vendor_file_contexts` 11,617 B, `vendor_service_contexts` 6,671 B, plus
  platform/product/system_ext files); `/init.recovery.*` maps to rootfs.
  SELinux is not proven as the freeze differentiator; no denials/logs from
  run 6 are available.
- **ueventd**: overlay `vendor/etc/ueventd.rc` is 15,960 B SHA-256
  `2b350dff1c9ed8ec833ab6336806e0959932333278ea1c2258d4b1a0e6685223`,
  byte-identical to stock `rootfs/vendor_a/etc/ueventd.rc` (including 6 stock
  CRLF lines at lines 5-8 and 74-75, no imports). Run-6
  `system/etc/ueventd.rc` is 3,084 B SHA-256
  `f2223150afaa7dcaf20fe47dfe8a0fbf0d377f5f8065fecf373049e316a6d446`,
  differing from stock platform's 3,330 B file (stock-only `subsystem vfio`,
  `/dev/hw_random`, `/dev/vfio/*`, `/dev/hidraw*`; `/dev/kvm` and
  `/dev/vhost-vsock` are 0600 `virtmanager` here vs 0666 `root` in stock);
  it matches the gopartner/our variant and is not overlay-owned. Its imports
  are `/vendor/etc/ueventd.rc` (resolves to overlay) and
  `/odm/etc/ueventd.rc` (stock absent; documented unresolved import).
- **Non-overlay leftovers**: run-6 `FFiles/` contains 32 entries / 18 files
  of OrangeFox helper payloads (`OF_*`, `Tools`, `fox.mkshrc`,
  `fox_fix_date`, `ps`) and no rc/import/service references; `my_custom`,
  `my_preload`, `opporeserve`, `product`, `system_ext`, `bootstrap-apex` and
  `blackbox` are empty directories (run-6 `product`/`system_ext` are real
  directories, gopartner uses symlinks; both are empty and conflict-free).
  `sbin/` contains OrangeFox tools with CPIO mode `0644` (`foxstart.sh`,
  `bash`, `magiskboot`, `zip`, etc.) plus `sh`/`resetprop` symlinks; the
  recovery binary contains `/sbin/foxstart.sh` and `chmod 0755 /sbin/*`
  strings. These are not owned by `recovery/root/**` and are not proven
  startup defects; `system/bin/ueventd` and other stock symlinks resolve
  normally.

### 10.5 Conclusion

No file under `recovery/root/**` was modified after this audit. All overlay
changes remain the run-6 content documented in sections 3-5; the static audit
found no proven overlay defect that explains the hardware freeze. Do not make
speculative overlay edits. The next meaningful step is runtime evidence
(serial/pstore/host USB observation and, if reachable, sysfs/property
capture) plus a stock-PLATFORM reference comparison; only after USB/ADB works
should DRM/minui be touched.

## 11. Follow-up LK/kernel and run-6 component differential audit

This follow-up audited the actual run-6 artifact, the stock A15 kernel/LK and
ramdisk references, and the working gopartner RMX3760 reference. No file
under `recovery/root/**` was changed and `issue_atomic/` remains empty. No
overlay defect that explains the run-6 freeze was proven; static analysis
rules out several framing/module/closure hypotheses and isolates the remaining
unknowns to runtime init/USB behavior.

### 11.1 Corrected provenance and actual run-6 fragment verification

Earlier scratch extraction `/opt/rmx3834/rmx3834-work/lead-inspect/our` and
`/opt/rmx3834/rmx3834-work/inspect2/our.cpio` (93,871,104 B; older 4,631 B
`init.recovery.common.rc`, 1,323 B `init.recovery.usb.rc`) is **not run-6**.
It differs from actual run-6 in eight files (`init.recovery.common.rc`,
`init.recovery.usb.rc`, `prop.default`, `ramdisk-files.sha256sum`,
`system/bin/recovery`, `system/etc/fox.cfg`, `twres/languages/en.xml`,
`twres/ui.xml`). Do not use it for run-6 statistics.

Actual run-6 was decoded independently from
`/opt/rmx3834/rmx3834-artifacts/run-6/OrangeFox-RMX3834-fox_12.1-run-6-1.zip`
-> inner `OrangeFox-R12.0-Unofficial-RMX3834.zip` -> `vendor_ramdisk_recovery.cpio`:
38,019,868 B, starting with legacy LZ4 magic `02214c18`. It contains 12 LZ4
blocks (max compressed block 4,145,413 B), decompressing to 93,873,664 B
(`0x5986600`) newc CPIO, SHA-256
`57873f4a47fe7d0672608be8354906ca798cc81b9d5aca6744c43d2f505aeb9f`, matching
the section 2 `recovery.cpio`. Full CPIO parsing gives **1,329 non-trailer
entries = 985 regular + 228 symlinks + 116 directories, 0 special**, trailer
at `0x59864a4`, and 224 trailing zero bytes. The built `vendor_boot` ramdisk
is 38,019,872 B: the 4-byte empty PLATFORM LZ4 magic followed by this
38,019,868 B recovery fragment.

Actual run-6 key entries (CPIO modes; contents byte-identical to overlay
sources for all 36 files):

| Entry | CPIO mode | Bytes | SHA-256 / link |
| --- | ---: | ---: | --- |
| `init` | `120750` | 16 | symlink -> `/system/bin/init` |
| `system/bin/init` | `100755` | 1,975,480 | `475d4c8b991857702498f1c5cd73d07b5100b1c5009f4a80b00829d49b432935` |
| `system/bin/recovery` | `100755` | 2,855,224 | `de7837cc23e6b014fb5f2ca9cf39ab5000010f05eb08e5186dffaaca6d7629a7` |
| `system/etc/init/hw/init.rc` | `100644` | 7,231 | `d6eb97edb36a2af18b9243df3cce976745ad0a35c0e8edd1072fb29ca1eb07a8` |
| `init.recovery.common.rc` | `100750` | 5,843 | `2f44b37f7212bd7722c3b9f21bf1ba4c17f18ef11112c937d40c07a30579d453` |
| `init.recovery.usb.rc` | `100750` | 2,453 | `b99628ed3daeb0358ad15dc4c8223066ce204fafc0fa9326f4e780dd7cda60c0` |
| `init.recovery.ums9230_hulk.rc` | `100750` | 549 | `002b7738a857bf9cb4e65c3d51ae8268f7ed4abc94ce9f9fedf5d80a4567489a` |
| `init.recovery.service.rc` | `100750` | 162 | `843977f52c06b826b98d03a5e4bd4ac3bfb9245e7f647ded722393457178ef66` |
| `system/etc/ueventd.rc` | `100644` | 3,084 | `f2223150afaa7dcaf20fe47dfe8a0fbf0d377f5f8065fecf373049e316a6d446` |
| `vendor/etc/ueventd.rc` | `100644` | 15,960 | `2b350dff1c9ed8ec833ab6336806e0959932333278ea1c2258d4b1a0e6685223` |
| `system/etc/ld.config.txt` | `100644` | 1,915 | `7bfbfea5b72869f089206a467515f38e5fbdc63d118749479d0d42be5ecaba18` |
| `prop.default` | `100644` | 35,644 | `91056f038b6673e864f29924c52c79c9d2b6b488f5e2864bb30e12f3f2c31998` |

`system/bin/adbd` (2,130,688 B) and `system/bin/fastbootd` (1,244,528 B) are
present executable; `system/bin/ueventd` is a symlink -> `init`. The three
overlay rc files are `0750 root:root` in the final CPIO; the other 33 overlay
files retain source modes. All 36 overlay files match `recovery/root/**`
byte-for-byte.

### 11.2 Stock / gopartner / run-6 component differential and boot-critical ranking

Entry counts from full CPIO parsing (non-trailer entries):

| Reference | Total | Regular | Symlink | Directory |
| --- | ---: | ---: | ---: | ---: |
| Stock A15 platform ramdisk (`stockplat.cpio`) | 1,136 | 857 | 223 | 56 |
| Gopartner RMX3760 reference (A12 / 4.233) | 4,036 | 3,721 | 207 | 108 |
| Actual run-6 | 1,329 | 985 | 228 | 116 |

Measured component comparison (unmeasured gopartner counts are marked `--`;
that reference is Android 12 / kernel 4.233, not a transferable parity target
for this Android 15 / kernel 5.15.178 tree):

| Area | Stock A15 platform | Gopartner (A12) | Actual run-6 | Finding |
| --- | --- | --- | --- | --- |
| `system/bin/init` | 3,030,544 B | -- | 1,975,480 B | init content differs; handoff open (11.3) |
| `system/etc/init/hw/init.rc` | 6,713 B | -- | 7,231 B | import/recovery-service layout differs; static rc checks clean |
| `system/bin` direct / `system/bin/hw` | 24 reg + 205 sym / 2 | 66 reg + 185 sym / 0 | 64 reg + 208 sym / 2 | all stock non-resource paths present |
| `system/lib64` / `system/lib64/hw` | 72 reg / 1 | 181 reg / 34 | 178 reg / 4 | ELF closure clean except unused `openaes`/helper |
| `lib/modules` | 171 entries / 166 `.ko`, 28,227,256 B | 144 `.ko` | 171 / 166, 28,227,256 B | metadata byte-identical to stock; complete for 5.15.178 |
| `vendor/bin` + `vendor/bin/hw` | none | `--` / 49 | 1 (`tee_rpc`) + 3 `hw` | minimal stock TEE/gatekeeper/keymint closure |
| `vendor/etc/init` / `vendor/etc/vintf/manifest` / `vendor/firmware` | 0 / 0 / 0 | 11 / 41 / 21 | 4 / 6 / 0 | no `/vendor/firmware` in stock or run-6; gopartner firmware is A12/4.233 and cannot be copied |
| `system/etc/init` (+ `hw` dir) | 3 + dir | 11 + dir | 13 + dir | rc audit found no overlay defect |
| `vendor/lib64` + `vendor/lib64/hw` | none | -- | 17 + 1 `hw` | stock closure libs; no missing `NEEDED` |
| `res/` -> OrangeFox `twres/` | 525 `res/` files | -- | 4 `res/` + 440 `twres/` | UI resources only; not early init/USB startup |

Relative to stock A15 platform, run-6 has **no missing non-resource path**:
the 525 missing stock non-directory entries are all under `res/`; run-6 adds
775 entries (440 `twres/`, 186 `system/`, 45 `vendor/`, 32 `FFiles/`, 20
`sbin/`, 4 `res/`, 2 `lib/`, plus top-level entries). Boot-criticality
ranking of what is absent or differs in run-6 (highest first):

1. **`/init` selection / init handoff (`system/bin/init`, `init.rc`)**:
   highest boot-critical difference; final `/init` is the stock init_boot
   regular file, not the vendor-ramdisk symlink, while `/system/bin/init` is
   OrangeFox's 1,975,480 B binary (section 11.3). Static rc closure is clean,
   but runtime handoff is unverified.
2. **Kernel modules**: no missing or differing module payload or metadata;
   166 `.ko` and all five module metadata files are byte-identical to stock
   platform (section 10.4). This removes missing/mismatched modules as a static
   defect; runtime module loading itself remains unverified.
3. **Firmware (`/vendor/firmware`)**: absent in both stock A15 platform and
   run-6; only gopartner has 21 older A12/4.233 files (including Himax,
   Chipone and FocalTech touch firmware, `regulatory.db`, `sipa.bin`), which
   must not be copied. No evidence missing firmware blocks early init/USB;
   touch/display/WiFi firmware behavior would be a later runtime issue.
4. **SELinux / ueventd / service closure**: `sepolicy` matches gopartner,
   overlay `vendor/etc/ueventd.rc` matches stock `rootfs/vendor_a/etc/ueventd.rc`,
   and `system/etc/ueventd.rc` matches the gopartner/our variant. Only the
   documented stock-absent imports (`/init.recovery.mksh.rc`,
   `/odm/etc/ueventd.rc`) remain, and duplicate disabled `servicemanager`
   definition is logged, not proven fatal (sections 10.1 and 10.4). No static
   boot blocker.
5. **Vendor HAL/service closure**: run-6 has only four stock TEE/gatekeeper/
   keymint vendor services plus their libraries, rc and VINTF manifests;
   ELF/rc/VINTF closure is clean (sections 5 and 10.4). Gopartner's larger
   Android 12 vendor set (49 `vendor/bin/hw`, 11 init rc, 41 manifests, 34
   `system/lib64/hw`) is not a parity requirement and its USB controller
   property differs from stock and is not copied; runtime service crashes
   remain possible but unproven.
6. **USB configfs runtime**: not a missing component; run-6 ordering is
   consistent (`on init` creates `g1`/functionfs; `on fs` starts `adbd`; `on
   boot` sets `sys.usb.configfs 1`; OrangeFox triggers bind UDC
   `musb-hdrc.0.auto`), but actual UDC/functionfs/adbd/fastbootd behavior is
   unverified on hardware.
7. **Display/UI/touch and DRM**: resource bundle replacement and unverified
   DRM/minui are least consistent with total absence of USB (an independent
   gadget/adbd should enumerate while userspace runs). Keep upstream
   `graphics_drm.cpp`, keep `issue_atomic/` empty.

### 11.3 Stock `init_boot` layering and `/init` handoff

- Stock platform ramdisk root `init` is symlink `0120750` 16 B ->
  `/system/bin/init`; stock platform `system/bin/init` is 3,030,544 B (Build
  ID `908a486a07741a476d0521464b201046`); `stockplat.cpio` has 1,137 entries
  including trailer (1,136 non-trailer).
- Stock `init_boot_a` ramdisk is 2,606,251 B SHA-256
  `78ac4e0a497920a25b7177413fea8dc1511b4b7f1d5eb842e3206311d4cb6e0e`
  (`init_boot_b` 2,606,253 B) with 21 non-trailer entries. Its root `init` is
  regular `0100750` 3,473,832 B (Build ID
  `8fc54a8d95bd40d6434a59596924b0a4`); the archive also contains `dev/`,
  `dev/null`, `dev/console`, `dev/urandom`, `debug_ramdisk`, `metadata`,
  `mnt`, `proc`, `second_stage_resources`, `sys`, `system/bin/snapuserd`
  symlink 17 B -> `snapuserd_ramdisk`, `system/bin/snapuserd_ramdisk`
  1,354,008 B, `system/etc/init/snapuserd.rc` 537 B and
  `system/etc/ramdisk/build.prop` 846 B. Stock `boot_a` v4 header has
  `kernel_size=49,789,440`, `ramdisk_size=0`, kernel at `0x1000`.
- Run-6 `init.rc` (7,231 B) imports `init.recovery.logd.rc`, `ldconfig`,
  `mksh` (absent), `usb`, `service` and `${ro.hardware}`; unlike stock
  platform `init.rc` (6,713 B, imports `/init.recovery.common.rc` and defines
  `service recovery /system/bin/recovery`), run-6 gets `service recovery` from
  overlay `init.recovery.service.rc` (162 B). Static analysis found no
  syntax/import defect in this chain (section 10.1), but compatibility with
  the stock init_boot `/init` handoff is part of hypothesis 1.
- The stock kernel CPIO duplicate helper (11.4) removes the vendor-ramdisk
  `/init` symlink when appended `init_boot` supplies regular `/init` (type
  bits `0xa000` vs `0x8000`). On a boot using the stock `init_boot` ramdisk
  (the intended deployment of this recovery `vendor_boot`, which does not
  provide `init_boot`), final `/init` is therefore the 3,473,832 B regular
  `init_boot` file, while `/system/bin/init` remains OrangeFox's 1,975,480 B
  file at its own path. The vendor-ramdisk symlink target is not the file
  installed at `/init`.
- This geometry is identical on stock A15 (stock platform also ships the
  `/init` symlink and stock init_boot ships regular `/init`), so it is normal
  stock layering, not a run-6-only overlay defect. Static analysis did not
  establish whether/how the stock init_boot `/init` hands off to
  `/system/bin/init`; do not claim `/system/bin/init` is the executed `/init`
  on stock layering. Whether OrangeFox's `system/bin/init` and rc chain work
  correctly after this handoff is a top unproven runtime hypothesis, testable
  only by serial/log evidence.

### 11.4 LK v4 loader, bootconfig/initrd semantics and kernel CPIO parser

**LK v4 loading and corrected address mapping.** LK dispatch `0x9d0c` indexes
the relocated pointer table at raw `0xbe418`; `header_version=4` selects
parser `0x9114`. The parser reads v4 header fields `0x834` dtb_size, `0x840`
table_size, `0x844` entry_num, `0x848` entry_size and `0x84c`
bootconfig_size, but ignores `entry_num`/`entry_size` and preserves the whole
vendor ramdisk as one chunk for handoff `0xd65c`. `.data` at `0x927020`
matches the stock kernel `0x2f817f0` Globals used by bootconfig/initrd code.
The apparent state-base `0x182000` mismatch is resolved: parser `0x9190` at
runtime `0x9f008f90` and loader `0xd710` at runtime `0x9f00d510` both resolve
to runtime state `0x9f142000`; the difference was a `.dynsym` link-label
artifact from stripping the `0x200`-byte DHTB header. `uboot.elf` disassembly
addresses are raw file offsets minus `0x3d0`.

**LK bootconfig trailer and FDT initrd range.** LK `0xb328` pads bootconfig to
4 bytes with zero, computes a byte-sum checksum, writes the 20-byte trailer
(`u32 aligned_size`, `u32 checksum`, 12-byte `#BOOTCONFIG\n`) and returns
trailer end (`+0x14`). Final call
`0x39da0(0x9df00000, 0xa0000000, trailer_end, 1)` sets `/chosen`
`linux,initrd-start` (`0x39e08 -> 0xd09b8`) and `linux,initrd-end`
(`0x39e50 -> 0xd09f8`). The historical stock `uboot_log` (18,773 lines,
multiple builds and slots; **not proven to contain run-6**) records the
current-A15 sequence:

```text
[00003645] vendor_boot_a ramdisk read OK, size = 36105869, locate to 0xa0000000!
[00003659] init_boot_a ramdisk read OK, size = 2606251, locate to 0xa226ee8d!
[00003659] vendor_boot_a bootconfig read OK, size = 57, locate to 0xa24eb338!
[00003700] add bootconfig tailer:size = 00000538, checksum: 123212 locate to 0xa24eb870!
[00003703] [start_linux] start linux at PC:0x80080000, dt_addr:0x9df00000
```

This proves the stock LK places `init_boot_a` immediately after the raw
vendor ramdisk with no padding (`0xa0000000 + 36,105,869 = 0xa226ee8d`) and
passes the bootconfig trailer end as `linux,initrd-end`. For run-6, the same
layout is conditional on the runtime bootconfig length: vendor ramdisk at
`0xa0000000` (38,019,872 B) ends at `0xa2442320`; stock init_boot ramdisk
(2,606,251 B) ends at `0xa26be7cb`; bootconfig starts there. If the final
aligned bootconfig length is the stock-observed `0x538` (same 57 B raw stock
bootconfig content, but LK adds runtime cmdline properties), the trailer
starts at `0xa26bed03` and FDT `linux,initrd-end` is `0xa26bed17`. The runtime
value for run-6 was not captured; this is a conditional calculation, not an
observed run-6 address.

**Kernel bootconfig trimming.** Stock kernel `0x2a69ac4` reads `initrd_end`
from `[0x2f817f0]` and `initrd_start` from `[0x2f817e8]`, scans `x8` in
`{0,-1,-2,-3}` for the 12-byte `#BOOTCONFIG\n` sequence at
`initrd_end + x8`, reads trailer `aligned_size` at `[x12-0x14]` and checksum
at `[x12-0x10]`, computes trimmed end as
`initrd_end + x8 - aligned_size - 0x14`, rejects results below `initrd_start`
with `bootconfig size %d is greater than initrd size %ld` (message at
`0x202328d`), and stores the trimmed end. Setup `0x2a690d8` calls it at
`0x2a6910c` (caller `0x2a68b10`), validates size `< 0x7fff`, verifies the
checksum, allocates/copies/NUL-terminates, calls `0x2a968c4` (`xbc_init`) and
resolves `/kernel` and `/init` nodes via `0x2a69bd0`. Relevant stock kernel
strings: `#BOOTCONFIG\n` at `0x208492a`, `load bootconfig` at `0x1fb1ba4`,
checksum/init/parse errors at `0x202dbb9`/`0x202dbd7`/`0x204f90a`. Bootconfig
data and trailer lying inside the `linux,initrd-end` range are therefore
normal stock A15 behavior, and the kernel trims the initrd before
decompression/unpacking; this is not a stock boot defect.

**Kernel CPIO parser and duplicate-path semantics.** Stock kernel initramfs
state table at file offset `0x2ca8910` (relocated thunks at `0x17ce100`):
state 0 `0x2a6be44`, state 1 `0x2a6bed4`, state 2 `0x2a6bfa4` (magic check
accepts `070701`/`070702`; rejects with `no cpio magic` at `0x20c2f4d` or
`incorrect cpio method used: use -H newc option` at `0x20adadd`), state 3
`0x2a6c190`, state 4 `0x2a6c220` (`do_name`), state 5 `0x2a6c478`, state 6
`0x2a6c618` (`do_symlink`, symlink `S_IFLNK` 0xa000 with size <=0x1000),
state 7 `0x2a6c754` (scans NUL padding; logs `broken padding` at `0x1f92ace`).
`do_name` calls helper `0x2a6c7d4`, dispatches regular `0x2a6c3f0`, directory
`0x2a6c308` and special `0x2a6c38c`; regular handles `maybe_link` `0x2a6c8ec`
and opens via `0x569594`. The duplicate helper `0x2a6c7d4(name, mode)` calls
`0x2a8c714` with flags `0x100` (`lstat` semantics with
`AT_SYMLINK_NOFOLLOW`); if an entry exists and
`(old_mode ^ mode) & 0xffff >= 0x1000`, it removes the old entry through
`0x58c428` plus `0x583438` for directories or `0x583744` for non-directories.
This is why appended init_boot regular `/init` (0x8000) removes the vendor
ramdisk `/init` symlink (0xa000); `/system/bin/init` is untouched.

**Stock-state LZ4/CPIO simulator checks.** A temporary simulator modeled the
stock `unlz4` and CPIO state machine on all reference streams and passed every
case (all end in reset state 7, full input consumed, no junk/padding errors;
max compressed block below the `0x808090` bound):

| Case | LZ4 magics (offsets) | Blocks | CPIO regular+dir entries | Trailer | Output / notes |
| --- | --- | ---: | ---: | --- | --- |
| Stock A platform | 1 (`0x0`) | 10 | 913 | `0x4844b34` | decompressed `0x4844c00` |
| Stock B platform | 1 (`0x0`) | 10 | 914 | `0x486826c` | decompressed `0x4868300` |
| Gopartner | 2 (`0x0`,`0x4`) | 16 | 3,829 | `0x7f82304` | decompressed `0x7f82400` |
| Run-5 | 2 (`0x0`,`0x4`) | 12 | 1,101 | `0x5985abc` | decompressed `0x5985c00` |
| Actual run-6 | 2 (`0x0`,`0x4`) | 12 | 1,101 | `0x59864a4` | decompressed `0x5986600`; max compressed block 4,145,413 B |
| Merged stock-A + run-5 | 2 (`0x0`,`0x226ee8d`) | 22 | 2,014 | second `0xa1ca6bc` | two archives; 80 zeros between trailers; decompressed `0xa1ca800` |

The simulator counts regular+directory records; the actual run-6 CPIO parser
additionally counts 228 symlinks (1,329 total). These checks disprove the
repeated-LZ4-magic/framing hypothesis as stated: stock `unlz4` accepts
repeated `0x184C2102`, all six streams validate, and the stock LK log proves
immediate vendor-RAMDISK/init_boot-RAMDISK adjacency. Framing, CPIO trailer
padding, bootconfig trimming and FDT `linux,initrd-end` are normal stock
semantics, not a run-6 boot blocker by themselves.

### 11.5 Proven static findings, resolved points and remaining unknowns

Proven static findings:

- Actual run-6 recovery fragment is 38,019,868 B / 93,873,664 B decompressed /
  1,329 entries and matches the recorded CPIO SHA-256; all 36 overlay files
  match source byte-for-byte (three overlay rc modes `0750` in CPIO). The old
  `/opt/rmx3834/rmx3834-work/lead-inspect/our` root is stale scratch, not
  run-6.
- LK ignores fragment entry types and loads the whole vendor ramdisk; stock
  LK history and the simulator show repeated LZ4 magic, no padding between
  vendor/init_boot ramdisks, and normal bootconfig trailer/FDT initrd end;
  stock kernel trims bootconfig from initrd end and parses concatenated newc
  archives. No framing/resource defect explains the freeze.
- Stock kernel CPIO duplicate handling removes the vendor `/init` symlink in
  favor of appended init_boot regular `/init`; stock and run-6 share this
  geometry. The executed `/init` on stock layering is the init_boot regular
  file; do not claim the vendor symlink target is executed as `/init`.
- Run-6 contains every stock non-resource path (only stock `res/` is replaced
  by OrangeFox `twres/`), 166 modules and metadata identical to stock, and a
  complete static ELF/rc/VINTF closure except unused `system/bin/openaes ->
  libopenaes.so` and helper `FFiles/ps -> /sbin/linker64`.
- Resolved analysis artifacts: the LK parser state-base `0x182000` mismatch was
  a `.dynsym` artifact (both resolve to `0x9f142000`); `.data` at `0x927020`
  matches `0x2f817f0`; parser dispatch/table addresses resolved.

Remaining unknowns (not proven defects; no overlay fix authorized):

- Whether stock init_boot `/init` hands off correctly to OrangeFox's
  `/system/bin/init` + run-6 rc chain on this device, and the last stage
  reached before freeze.
- Whether kernel modules load and early userspace services/SELinux/ueventd
  reach `g1` creation, `adbd`, `fastbootd` and configfs UDC bind at runtime.
- Whether the actual USB controller/UDC (`musb-hdrc.0.auto`), functionfs
  mounts, UDC writes and function bind work on hardware; no run-6 serial/
  pstore/ADB/host USB capture exists.
- Runtime firmware/touch/display/DRM behavior (including OrangeFox DRM/minui
  path) and the run-6 conditional final bootconfig/FDT addresses.

### 11.6 Updated ranked hypotheses and next discriminating tests

Ranked hypotheses (all unproven; no overlay defect proven):

1. **Early init handoff / userspace startup failure before USB configfs is
   ready (highest)** — stock init_boot `/init` + OrangeFox `/system/bin/init`
   + run-6 rc/services/ueventd/module loading stalls or fails before configfs
   gadget/adbd/fastbootd. Fits total absence of USB and clean static closure.
2. **Runtime configfs gadget/UDC/functionfs or adbd/fastbootd failure after
   init starts** — script ordering is coherent and stock controller property
   is `musb-hdrc.0.auto`, but actual UDC/functionfs/adbd enable is unverified.
3. **Runtime missing/incompatible non-overlay component or HAL/service crash**
   — no stock non-resource path/module is missing and gopartner Android 12
   modules/firmware/vendor HAL set is not transferable, but an unlogged runtime
   service/HAL/firmware failure cannot be excluded without logs.
4. **Kernel/LK/FDT/bootconfig/CPIO framing** — downgraded to non-blocker by
   the completed stock-kernel/LK simulation and run-5 merged test; only
   unobserved runtime bootconfig length/init handoff remains.
5. **Display/DRM/minui crash after USB is alive (least likely)** — independent
   USB gadget/adbd should still enumerate if userspace and USB are healthy;
   leave `issue_atomic/` empty and upstream `graphics_drm.cpp` in place.

Next discriminating tests (diagnostic; no speculative overlay edits):

- **Serial console capture** (`console=ttyS1,115200n8`; stock cmdline/DTB
  already carries it) from LK through init. Record LK bootconfig
  `aligned_size`/trailer/FDT addresses and whether stock init_boot `/init`
  or OrangeFox `/system/bin/init` logs first/last; capture the final init
  error or hang point. If serial is unavailable, retrieve `/sys/fs/pstore`
  or last-kmsg through a working stock path.
- **Host USB bus capture** (`lsusb`, host `dmesg`, `usbmon`) while the phone
  sits at the Realme logo. Distinguish no enumeration (favors hypothesis 1)
  from enumeration/gadget error (favors hypothesis 2/3).
- **If any runtime access is obtained**, capture `getprop sys.usb.controller`
  (`musb-hdrc.0.auto`), `sys.usb.configfs` (`1`), `sys.usb.config` (`adb`),
  `sys.usb.ffs.ready`, `sys.usb.state`; `/sys/class/udc`,
  `/config/usb_gadget/g1/{UDC,idVendor,idProduct,configs/b.1/f1}`;
  `/dev/usb-ffs/adb/ep0`; init/ueventd/module/SELinux logs. Expected benign
  noise includes duplicate functionfs mounts and OrangeFox `configfs=0`
  legacy writes before `on boot`.
- **Deployment safety unchanged**: do not flash whole built `vendor_boot` as
  a permanent image; use OrangeFox v4 ZIP ramdisk install or stock
  `FOX_REFERENCE_VENDOR_BOOT_IMAGE`. Run-5 merged stock-PLATFORM comparison
  already froze identically, so framing/empty-PLATFORM is not the primary
  differentiator.
- **Only after USB/ADB is reachable**, capture DRM/minui logs (`Using drm
  graphics.` vs `Using fbdev graphics.`) before changing display code;
  `recovery/root/**` and `issue_atomic/` remain unchanged.

### 11.7 Audit closeout

No file under `recovery/root/**` changed; `issue_atomic/` remained empty.
The temporary follow-up scratch and caches noted in section 1 were removed
before handoff. Required validators were re-run after this update; results
are recorded in section 8.

## 12. Run-7 early persistent recovery diagnostics overlay

Run 7 adds persistent early-recovery diagnostics to narrow the otherwise
unlogged hardware freeze. It does not change USB, adbd, fastbootd, mounts,
properties or display code, and no run-6 overlay defect was proven. This
section records the static/local-simulation preparation only; the run-7
payload is **not built, flashed or hardware-validated** and does not prove
a root cause or hardware success.

### 12.1 Files changed

- Added `recovery/root/system/bin/rmx3834-diag.sh` (mode `0755`, 325 lines,
  8,478 B, SHA-256
  `ba6424b57edda972c0281bc47f3574999ad41cad01ca2bcd3276bad07392ebff`),
  `#!/system/bin/sh`, mksh-compatible, `PATH=/system/bin:/sbin:/vendor/bin`,
  using existing rootfs toybox/toolbox applets (`dd`, `head`, `tail`, `cat`,
  `tr`, `cut`, `grep`, `find`, `ls`, `ps`, `getprop`, `getenforce`,
  `lsmod`, `sleep`, `date`). No temporary files or `/tmp` directory are
  required.
- Extended `recovery/root/init.recovery.common.rc` (162 lines, 6,246 B,
  SHA-256
  `ea0c9b8b62ee71a7eb58f2a6df91b91bdb4c7f3332e0fa08ddcca66e81930d40`) with
  the `rmx3834-diag` service and an `on init` `start rmx3834-diag` line.
  Every pre-existing line, service, configfs gadget command, USB property,
  mount and import is preserved. `recovery/root/init.recovery.usb.rc` and
  `issue_atomic/` (still empty) were not changed.
- Overlay inventory is now 37 files / 2,564,830 B (36 previous files plus
  the 8,478 B diagnostic script and 403 B of rc additions).

### 12.2 Raw `misc` storage contract

Raw `misc` is treated as a 1 MiB (`0x100000`) partition. Stock `misc` data
resides only at `0x800` and `0x8000`; the diagnostic script never writes
below `0x20000` or at/above `0x80000`, so those stock regions are untouched.

| Slot | Byte offset | Decimal | dd target | Max region | Use |
| --- | --- | --- | --- | --- | --- |
| 0 | `0x20000` | 131072 | `bs=4096 seek=32` | 128 KiB | Fixed boot snapshot, written once, never overwritten |
| 1 | `0x40000` | 262144 | `bs=4096 seek=64` | 128 KiB | Heartbeat ring slot for odd `seq` |
| 2 | `0x60000` | 393216 | `bs=4096 seek=96` | 128 KiB | Heartbeat ring slot for even `seq` |

Each write streams the snapshot directly into
`dd of=$MISC bs=4096 seek=$((offset/4096)) conv=notrunc,fsync`; toybox
supports `conv=notrunc,fsync`. `MISC` is located with retries for up to
about 15 s in this order:
`/dev/block/by-name/misc`,
`/dev/block/platform/*/by-name/misc`,
`/dev/block/bootdevice/by-name/misc`, then scanning
`/sys/class/block/*/uevent` for `PARTNAME=misc` and using
`/dev/block/<name>`.

### 12.3 Snapshot framing, schedule and caps

Every snapshot begins with
`RMX3834_DIAG_BEGIN kind=<boot|heartbeat> seq=<n> uptime=<sec>` and ends
with a matching
`RMX3834_DIAG_END kind=<boot|heartbeat> seq=<n> uptime=<sec>` line
(`uptime` sampled from `/proc/uptime`; tags include `kind`, `seq` and
`uptime`). Header lines also record `kind`, `seq`, `uptime`, `date` and
`boot_id` when readable.

- Boot snapshot: `kind=boot`, `seq=0`, written immediately once `misc` is
  found, total cap below 120 KiB (actual local simulation 91,269 B).
- Heartbeats: `kind=heartbeat`, `seq=1..12`, written approximately at
  cumulative 1, 3, 5, 10, 15, 20, 30, 45, 60, 90, 120 and 180 s after the
  boot snapshot; `seq 1,3,5,7,9,11` use slot 1 (`0x40000`), `seq
  2,4,6,8,10,12` use slot 2 (`0x60000`). Total cap below 40 KiB (actual
  local simulation 37,566 B). The script then exits cleanly.

Sections and hard pipe caps (boot / heartbeat):

- `/proc/cmdline` (1024 / 192 B), `/proc/bootconfig` (2048 / 384 B),
  `/proc/device-tree/chosen/bootargs` with NULs stripped (1024 / 160 B),
  `/proc/version` (512 / 96 B), `/proc/sys/kernel/printk` (128 / 32 B),
  `/proc/loadavg` (128 / 32 B), `getenforce` (128 / 32 B).
- Selected `getprop`: `sys.usb.{config,configfs,state,controller,ffs.ready}`,
  `service.adb.root`, `ro.adb.secure`, `ro.debuggable`, `ro.hardware`,
  `ro.bootmode`, `ro.boot.slot_suffix`, `ro.serialno`,
  `sys.boot_completed`, `init.svc.*`, all `ro.boot.*` and error lines
  (6144 / 900 B).
- `/proc/mounts` (4096 / 300 B), `ps -A` (4096 / 300 B), `lsmod` with
  `/proc/modules` fallback (6144 / 384 B).
- `ls -l` of `misc`, `/dev/block/by-name/misc`,
  `/dev/usb-ffs{,/adb,/fastboot}` (2048 / 448 B for the node group).
- USB/configfs: `ls -l /sys/class/udc`; for each UDC directory,
  `state`, `function`, `current_speed` and `soft_connect` with labels;
  `find /config/usb_gadget/g1 -maxdepth 4 -print` if present; `UDC` and
  `state` attributes; `ls -l /sys/class/android_usb` (12288 / 1792 B for
  the USB group).
- `dmesg` tail capped at 64 KiB in the boot snapshot and 16 KiB in
  heartbeats, plus a targeted `dmesg` grep tail for
  `usb|musb|udc|ffs|configfs|selinux|avc|denied|panic|oops|BUG|Call trace|init`
  (6144 / 512 B).
- Heartbeat only: tail of `/tmp/recovery.log` capped at 16 KiB when the
  file is readable; otherwise a not-present note. Not required at service
  start and no `/tmp` files are created.

### 12.4 Init service wiring

Added to `recovery/root/init.recovery.common.rc`:

```rc
service rmx3834-diag /system/bin/sh /system/bin/rmx3834-diag.sh
    user root
    group root system
    disabled
    oneshot
    seclabel u:r:recovery:s0
```

and `start rmx3834-diag` in `on init` next to the existing
`start create_splloader_dual_slot_byname_path`. `u:r:recovery:s0` is an
existing recovery domain (the new service does not use
`create_spl_link_recovery`). `oneshot`/`disabled` keeps the 180 s
heartbeat loop asynchronous to init; existing configfs gadget creation and
`sys.usb.configfs 1` behavior are unchanged.

### 12.5 Run-7 validation performed

- `bash -n recovery/root/system/bin/rmx3834-diag.sh`: PASS; mode verified
  `0755`.
- Local simulation against a fake 1 MiB misc file (0x5A fill, stock test
  bytes at `0x800`/`0x8000`, redirected `/proc`, `/sys`, `/dev`, `/tmp`,
  `/config` paths and stubbed commands via private temp root only):
  - 13 writes performed: boot snapshot 91,269 B, 12 heartbeat snapshots
    37,566 B each; all below the 120 KiB / 40 KiB caps.
  - Every snapshot had `RMX3834_DIAG_BEGIN`/`RMX3834_DIAG_END` with matching
    `kind`, `seq` and `uptime`, all required section labels and selected
    properties, no NUL bytes, and `dd` arguments `of=<misc> bs=4096
    seek=32|64|96 conv=notrunc,fsync` with alternating heartbeat slots.
  - `/tmp/recovery.log` tail present only in heartbeats; sleep sequence was
    `1,2,2,5,5,5,10,15,15,30,30,60` (180 s total).
  - Stock bytes at `0x800`/`0x8000` and all bytes outside the three slot
    regions remained unchanged after the run.
  - Fallback discovery test via `/sys/class/block/mmcblk0p5/uevent`
    (`PARTNAME=misc`) selected `/dev/block/mmcblk0p5` and completed all 13
    writes.
- Static validator:
  `PYTHONDONTWRITEBYTECODE=1 python3 .github/scripts/validate_static.py`
  -> `Summary: 61 passed, 0 failed, 1 warning(s)` / `RESULT: PASS`
  (expected warning remains the optional absent
  `issue_atomic/graphics_drm.cpp`).
- Ramdisk tests:
  `PYTHONDONTWRITEBYTECODE=1 RMX3834_TEST_TMPDIR=/tmp/rmx3834/rmx3834-test-tmp python3 tests/test_ramdisk_tools.py`
  -> `Ran 19 tests in 4.383s` / `OK (skipped=2)`.

### 12.6 Open limitations

No RMX3834 hardware run, serial/pstore capture, ADB/fastboot access, build
or flash was performed. The simulation used host shell/dd and redirected
paths, not the device toybox/mksh runtime or real block device flush
semantics. The run-6/run-7 freeze cause remains unproven; these diagnostics
only provide bounded post-freeze evidence in `misc` if the service starts
before a hang.

## 13. Run-8 diagnostics fixes and expanded misc slot contract

Run-8 replaces the run-7 diagnostic script after run-7 findings showed the
payload needed stronger signal capture and dedicated early-evidence slots.
No USB, adbd, fastbootd, mount, property, display or other overlay behavior
is changed; the init service invocation and configfs gadget setup are
preserved. Run-8 is **not built, flashed or hardware-validated**; no root
cause or hardware success is claimed.

### 13.1 Run-7 findings addressed

- Run-7 `show_props` used an overbroad non-assignment fallback pattern that
  matched every bracketed `[key]: [value]` getprop line and filled its cap
  before `sys.*` / `init.svc.*` entries were reached.
- Run-7 boot `ps -A` was capped at 4,096 bytes and cut off after only the
  first few PIDs.
- Run-7 captured no `logcat` buffers at all.
- Run-7 targeted dmesg grep + tail missed early adbd start/exit lines and
  was flooded by own-command `getprop` audit lines, `musb` idle messages and
  `keystore2` init chatter.
- Run-7 boot snapshot commands were slow: snapshot start ~5.79 s and dmesg
  capture ~9.27 s, partly from the broad configfs directory walk.
- Run-7 read a nonexistent gadget-root `state` attribute instead of the
  per-UDC `/sys/class/udc/*/state` files.
- Run-7 used three slots, so later heartbeats overwrote earlier evidence.

### 13.2 Run-8 files changed

- Rewrote `recovery/root/system/bin/rmx3834-diag.sh` (mode `0755`, 453
  lines, 12,799 B, SHA-256
  `330245f72cc053decd00bed72a293c0df0992a08768de053cece373a4c9bd652`);
  shebang remains `#!/system/bin/sh`, POSIX/mksh-compatible, no temp files.
- Updated only the descriptive comment in
  `recovery/root/init.recovery.common.rc` (163 lines, 6,310 B, SHA-256
  `790d1af10f525235cf084c637a8e826b29b8ceebd9ca4adb849f9f6de2c2ab57`);
  `service rmx3834-diag` (`u:r:recovery:s0`, `root`, `root system`,
  `disabled`, `oneshot`) and `start rmx3834-diag` in `on init` are
  unchanged, and all configfs gadget commands are preserved.
- Overlay inventory remains 37 files / 2,569,215 B.

### 13.3 Run-8 misc slot layout and write order

Raw `misc` is 1 MiB (`0x100000`). Stock data at `0x800` and `0x8000` is
never touched and no write targets anything below `0x20000`. All seven
slots are 128 KiB (`0x20000`), 4 KiB aligned, written by streaming each
snapshot through `head -c 131072` into
`dd of=$MISC bs=4096 seek=offset/4096 conv=notrunc,fsync`.

| Slot | Offset (hex / dec) | `seek` | Kind / seq | Purpose |
| --- | --- | --- | --- | --- |
| 0 | `0x20000` / 131072 | 32 | `boot` seq 0 | Fixed boot snapshot, written once |
| 1 | `0x40000` / 262144 | 64 | `heartbeat` odd seq 1,3,5,7,9,11 | Heartbeat ring |
| 2 | `0x60000` / 393216 | 96 | `heartbeat` even seq 2,4,6,8,10,12 | Heartbeat ring |
| 3 | `0x80000` / 524288 | 128 | `klog` seq 0 | Earliest dmesg, written first |
| 4 | `0xA0000` / 655360 | 160 | `adbd` seq 0 | Early persistent adbd snapshot |
| 5 | `0xC0000` / 786432 | 192 | `adbd-late` seq 0 | Second adbd snapshot after hb6 (~20 s) |
| 6 | `0xE0000` / 917504 | 224 | `adbd-late` seq 1 | Third adbd snapshot after hb10 (~90 s) |

Order after `wait_misc` succeeds (with the same ordered device discovery,
~15 s retry, as run-7): write slot 3 `klog` 0, then slot 4 `adbd` 0, then
slot 0 `boot` 0, then heartbeats with sleeps `1,2,2,5,5,5,10,15,15,30,30,60`
(after each sleep: hb1 at ~1 s through hb12 at ~180 s). Slot 5
`adbd-late` 0 is written immediately after hb6, and slot 6 `adbd-late` 1
immediately after hb10. Dedicated slots preserve early klog/adbd and boot
evidence while heartbeats cycle slots 1/2.

### 13.4 Snapshot framing, content and caps

Every snapshot starts with
`RMX3834_DIAG_BEGIN kind=<kind> seq=<seq> uptime=<u>` and ends with
`RMX3834_DIAG_END kind=<kind> seq=<seq> uptime=<u>`, plus header fields
`kind`, `seq`, `uptime`, `date` and `boot_id`. All snapshots are hard-piped
through `head -c 131072` before `dd`, and per-section emit caps sum below
131072 so the end marker always fits.

- **`klog` (slot 3):** header + label + `dmesg 2>&1 | head -c 120000`
  (oldest 120,000 bytes) + end marker, total hard cap 120,400 B section
  limit (~120.8 KiB worst case including framing, <131072).
- **`adbd` / `adbd-late` (slots 4/5/6):**
  - Targeted dmesg grep runs **first** in the snapshot, covering `adbd`,
    `ffs`, `functionfs`, `musb`, `gadget`, `udc`, `configfs`,
    `/dev/usb-ffs`, `init: ` service lines, AVC denials related to
    `adbd|usb|ffs|functionfs|configfs`, and fault markers, followed by
    `tail -c 16384`. It excludes `sm_work: idle state`,
    `waiting musb udc start`, `keystore2`, and own-command comms
    `getprop/find/cat/ls/ps/dmesg/logcat/sh`, preserving init service
    `adbd` start/exit lines.
  - `logcat`: guarded by `command -v logcat`; runs
    `timeout 5 logcat -d -v threadtime 2>&1 | head -c 32768` and
    `timeout 5 logcat -d -b crash -v threadtime 2>&1 | head -c 8192`.
  - Getprops: full unfiltered `getprop | head -c 32768`, plus targeted
    cap 8192 using `^\[(sys\.usb\.|service\.adb\.|ro\.adb\.|ro\.debuggable|ro\.bootmode|persist\.sys\.usb\.|init\.svc|ro\.boot\.slot_suffix|ro\.hardware|ro\.serialno|ro\.build\.fingerprint)` matching
    `[key]: [value]` output.
  - adbd process block: reads `init.svc.adbd` and
    `init.svc_debug_pid.adbd`, extracts a numeric pid, and if
    `/proc/$pid` exists prints status (2048 B), comm (128 B), wchan
    (64 B), NUL-to-space cmdline (256 B), and `ls -l /proc/$pid/fd`
    (4096 B); otherwise it clearly prints missing/dead pid.
  - `ps -A` cap 8192.
  - Fast USB block: `ls -l /sys/class/udc`; for each UDC prints
    `state`, `function`, `current_speed`; prints
    `/config/usb_gadget/g1/UDC`; `ls -l` of
    `/config/usb_gadget/g1`, `functions`, and `configs/b.1` (showing the
    `f1` symlink); `ls -l /dev/usb-ffs{,/adb,/fastboot}`; and legacy
    `/sys/class/android_usb/android0/state` only if present. It does not
    read the nonexistent gadget-root state or run a broad configfs find.
  - Emit caps total 119,584 B (dmesg 16,512; logcat 41,100; full getprop
    32,900; targeted getprop 8,300; adbd proc 7,200; ps 8,240; USB
    5,632) plus ~0.4 KiB framing, safely <131,072 so END fits. The
    explicitly required individual caps alone sum to 112,640 B, so a
    strict 110,000 B worst-case sum is not possible while honoring all
    of them; normal simulation measured ~94 KiB and an all-caps stress
    simulation 118,464 B, both with END present and under 131,072.
- **`boot` (slot 0):** keeps proc, props, mounts, ps, modules, nodes, USB,
  dmesg tail and targeted grep; targeted getprop uses the fixed regex with
  cap 8192; ps cap 8192; fast USB block without gadget-root state/find;
  quiet targeted dmesg grep cap 6144; dmesg tail cap 65536; mounts 4096.
  Emit caps total 117,292 B; worst-case with framing is ~117.7 KiB
  (<118,000 B and <131,072).
- **`heartbeat` (slots 1/2):** proc 1536, fixed targeted getprop 1024,
  mounts 448, `ps -A` 1024, modules 512, nodes 448, fast USB 2560,
  filtered dmesg tail 16464, filtered targeted dmesg grep 1088,
  `/tmp/recovery.log` tail 16480; emit caps total 41,712 B plus framing
  (<42.2 KiB, <131,072).

### 13.5 Run-8 verification performed

- `bash -n` and `bash --posix -n`: PASS; non-executable stale literals
  checked absent (`NO_BAD_FALLBACK`, `NO_G1_STATE`), and no broad configfs
  `find` command exists in the script.
- Private regular-file simulation under `/tmp/rmx3834/rmx3834-run8-sim`
  (fake 1 MiB misc with stock sentinels at `0x800`/`0x8000`, redirected
  paths, stubbed outputs, real host `dd` writing only to the temp file):
  - 17 writes, all with `bs=4096`, exact `conv=notrunc,fsync` and seeks
    `32/64/96/128/160/192/224`; order was klog, adbd, boot, hb1..hb6,
    adbd-late0, hb7..hb10, adbd-late1, hb11..hb12; sleeps matched
    `1,2,2,5,5,5,10,15,15,30,30,60`; zero `find` calls.
  - Every snapshot <=131072 B with matching BEGIN/END kind/seq/uptime;
    normal sizes: klog 76,491 B, boot 95,187 B, adbd ~94,276 B, late
    adbd ~94,291 B, heartbeats 38,745 B. Stock sentinels and all bytes
    below `0x20000` were byte-identical after the run.
  - Targeted dmesg ordering/filtering verified: early adbd init start/exit
    and AVC lines retained; own `getprop`/`cat`/`ls` comms, musb idle
    smoke, keystore2 noise excluded; adbd proc pid 4242 status/wchan/
    cmdline/fd present; full getprop includes noisy entries while targeted
    getprop excludes them; ps includes PIDs beyond the first few;
    logcat timeout calls were exactly `timeout 5 logcat -d -v threadtime`
    and `timeout 5 logcat -d -b crash -v threadtime` (6 total) with
    main/crash buffers bounded; USB block shows per-UDC state/function/
    current_speed, `UDC`, `f1` symlink, `/dev/usb-ffs` and legacy state,
    with no gadget-root state label.
  - All-caps stress simulation (hundreds of config/getprop/ps/proc/fd/
    dmesg entries): klog 120,243 B, boot 111,526 B, adbd 118,464 B,
    heartbeat 40,947 B; all END markers present; max write 120,243 B
    (<131072); stock and below-`0x20000` bytes unchanged.
  - Fallback `PARTNAME=misc` discovery via
    `/sys/class/block/mmcblk0p5/uevent` selected
    `/dev/block/mmcblk0p5` and completed all 17 writes.
  - Missing-`logcat` guard test: no timeout/invocation occurred and each
    adbd snapshot printed `logcat unavailable` twice; END markers intact.
- Static validator:
  `PYTHONDONTWRITEBYTECODE=1 python3 .github/scripts/validate_static.py`
  -> `76 passed, 1 failed, 1 warning`. All run-8 script/rc checks passed;
  the sole failure is outside owned files:
  `tools/verify_diag_image.py` still contains stale run-7 wording
  (validator check at `tools` scope; not modified here).
- Ramdisk tests:
  `PYTHONDONTWRITEBYTECODE=1 RMX3834_TEST_TMPDIR=/tmp/rmx3834/rmx3834-test-tmp python3 tests/test_ramdisk_tools.py`
  -> `Ran 19 tests in 4.323s` / `OK (skipped=2)`.

### 13.6 Open limitations and deviations

No hardware, build, flash or real block-device write was performed; the
local simulation used host shell/coreutils and stubbed outputs, not the
device toybox/mksh runtime or flash durability. As noted in 13.4, the
adbd worst-case cap sum is ~120 KiB rather than a strict 110,000 B because
the mandated section caps alone total 112,640 B; actual measured outputs
were ~94 KiB normal and 118,464 B under synthetic all-caps stress, all
below the 131,072 B hard bound with END intact. The static validator's
one failure is the out-of-scope `tools/verify_diag_image.py` stale wording.
Run-7/run-8 hardware behavior and the freeze root cause remain unproven.

## 14. Run-11 VINTF, SELinux/init and ueventd repair

Run 11 targets normal recovery boot (`adb reboot recovery`) on RMX3834
OrangeFox so recovery reaches UI/decryption, preserving OrangeFox
recovery/adbd/su and the hardware-confirmed DRM fix. Only
`recovery/root/**` and this audit file are edited; there are no commits,
pushes, downloads, flashes or device changes. All new manifests use
meta-version `1.0`, matching built `libvintf` AOSP 12.1
`kMetaVersion=4.0`.

### 14.1 Run-10 failure evidence addressed

- The run-10 live dump showed `libvintf` failing to load a vendor manifest
  (`/vendor/etc/vintf/manifest_ums9230.xml not found`, then
  `/vendor/etc/vintf/manifest.xml` missing) and the framework manifest
  lookup failing for keymaster; `servicemanager` repeatedly reported
  `Could not find 'aidl/android.system.keystore2.IKeystoreService/default'`.
- Init service failures in run 10:
  `vendor.tee_rpc` started then was killed;
  `vendor.boot-default` failed with
  `cannot execv('/system/bin/hw/android.hardware.boot-service.default_recovery') Permission denied`;
  `vendor.sprd.boot-aidl-V1-recovery` failed;
  `keystore2` received signal 11.
- `ueventd` rejected two stock `vendor/etc/ueventd.rc` regions:
  lines 43-44 `Invalid section keyword found`, and lines 200-204
  `/sys/ lines must have 5 or 6 entries`.
- Run 10 did not start the enforcing Trusty/gatekeeper/keymint stack with
  the file labels and device contexts it requires, and the `recovery`
  split contexts lacked entries for the AIDL boot/trusty services.

### 14.2 New VINTF manifests

- **`vendor/etc/vintf/manifest.xml`** (new, 306 B, SHA-256
  `4785feec7eeee12d476e65808b071a88d5ed7a9751dd145142c6ba48c3a08070`):
  main vendor device manifest, `version="1.0" type="device"`, declaring
  AIDL `android.hardware.boot` / `IBootControl/default` and
  `vendor.sprd.hardware.boot` / `IUniBootControl/default`. This is the
  manifest `VintfObject::fetchDeviceHalManifest` loads directly from
  `/vendor/etc/vintf/manifest.xml`; fragment manifests under
  `/vendor/etc/vintf/manifest/` are still scanned.
- **`vendor/etc/vintf/manifest/android.hardware.boot@1.1.xml`** (new,
  51 B, SHA-256
  `35a68dbf7f8d08195eb3afc5cd10814de4ad81604e18aae60e14ebc87a268442`):
  empty `version="1.0" type="device"` manifest with no `<hal>` entries,
  overlaying the built fragment of the same name to remove the HIDL
  major-1 conflict with the existing `android.hardware.boot@1.2.xml`
  fragment while keeping the fragment directory complete.
- **`system/manifest.xml`** (new, 259 B, SHA-256
  `edc64051ccd295c0b29fadcf087b6869c8c310657e725868866a424dad679199`):
  legacy framework manifest, `version="1.0" type="framework"`, declaring
  AIDL `android.system.keystore2` with interface `IKeystoreService` and
  instance `default` via `<interface>` tags. Using the legacy
  `/system/manifest.xml` path avoids loading the stock `version="8.0"`
  system fragment manifests under `/system/etc/vintf/`, which exceed the
  built `libvintf` meta-version `4.0`.
- Existing overlay fragments remain unchanged:
  `android.hardware.gatekeeper@1.0-service.trusty.xml` (HIDL
  `IGatekeeper/default`),
  `android.hardware.security.keymint@2.0-unisoc.service.trusty.xml` (AIDL
  keymint/secureclock/sharedsecret entries), and `trusty-default.xml`
  (AIDL `ITrustyClientProvider/default`), all `version="1.0"` and
  `type="device"`.

### 14.3 Service contexts and service registration

- **`vendor_service_contexts`** (new, 115 lines, 6,897 B, SHA-256
  `319c63e7d506fffa45115220d0f08685c37ecae72e717c842fcd9aca03452dd9`):
  copy of the 111-line baseline with two changes:
  - line 80 remaps
    `vendor.sprd.hardware.trusty.ITrustyClientProvider/default` from
    absent type `hal_trustyclientaidl_service` to existing
    `recovery_service`;
  - appended lines 113-115 add comment plus
    `android.hardware.boot.IBootControl/default` and
    `vendor.sprd.hardware.boot.IUniBootControl/default`, both mapped to
    `recovery_service`.
  `recovery_service` exists in the built policy and is a
  `service_manager_type`.
- New overlay boot service rc files preserve names, `class early_hal`,
  `user root`, `group root` and `interface aidl` lines, changing only
  `seclabel` to `u:r:recovery:s0`:
  - `system/etc/init/android.hardware.boot-service.default_recovery.rc`
    (service `vendor.boot-default`, interface
    `android.hardware.boot.IBootControl/default`; original seclabel
    `u:r:hal_bootctl_default:s0` expects a `hal_bootctl_default_exec`
    entrypoint that the `/system/bin/hw/android.hardware.boot-service.default_recovery`
    binary does not carry).
  - `system/etc/init/vendor.sprd.hardware.boot-service.default_recovery.rc`
    (service `vendor.sprd.boot-aidl-V1-recovery`, interface
    `vendor.sprd.hardware.boot.IUniBootControl/default`; original
    seclabel `u:r:hal_bootctrl_aidl_default:s0` is absent from the built
    policy).
  - `recovery` is typepermissive in the built policy and the recovery
    rootfs binaries retain the entrypoint that domain can execute.
- **`vendor/etc/init/trusty-default.rc`**: added `seclabel u:r:recovery:s0`
  to service `vendor.sprd.hardware.trusty-service`; class `hal`,
  `user system`, `group system` and executable path unchanged. This
  matches the other recovery-ramdisk vendor services and avoids relying
  on an unlabeled rootfs default transition.

### 14.4 SELinux file contexts and targeted restorecon

- **`vendor_file_contexts`** (new, 100 lines, 12,079 B, SHA-256
  `008dc227b8df8b8a7748b87982460ea377c90c96619704aaed491a0f26ad1ce2`):
  first 96 lines are byte-identical to the baseline built
  `vendor_file_contexts` (`cmp` OK), with four entries appended at lines
  97-100:
  - `/(vendor|system/vendor)/bin/tee_rpc` -> `u:object_r:tee_exec:s0`
  - `/(vendor|system/vendor)/bin/hw/android\.hardware\.gatekeeper@1\.0-service\.trusty`
    -> `u:object_r:hal_gatekeeper_default_exec:s0`
  - `/(vendor|system/vendor)/bin/hw/android\.hardware\.security\.keymint@2\.0-unisoc\.service\.trusty`
    -> `u:object_r:hal_keymint_default_exec:s0`
  - `/dev/trusty-ipc-dev0` -> `u:object_r:tee_device:s0`
  Baseline lines 32/70 match only old non-`.trusty` gatekeeper/keymint
  names, and no baseline `/dev` entry existed; these explicit entries win
  over generic rules. `tee_rpc.rc` remains unchanged with
  `seclabel u:r:tee:s0`. Gatekeeper and keymint rc files remain without
  `seclabel`, relying on built `init -> exec_type -> domain` type
  transitions and execute allows plus these file labels.
- **`init.recovery.common.rc`**: line 17 changes invalid
  `u:r:create_spl_link_recovery:s0` to `u:r:recovery:s0` for
  `create_splloader_dual_slot_byname_path`. Lines 111-122 add a comment
  and targeted `restorecon` block in `on post-fs-data` right after
  `restorecon /data`:
  - `restorecon /system/bin/linker64`
  - `restorecon_recursive /system/lib64`
  - `restorecon_recursive /vendor/lib64`
  - `restorecon_recursive /linkerconfig`
  - `restorecon /vendor/bin/tee_rpc`
  - `restorecon /vendor/bin/hw/android.hardware.gatekeeper@1.0-service.trusty`
  - `restorecon /vendor/bin/hw/android.hardware.security.keymint@2.0-unisoc.service.trusty`
  - `restorecon /dev/trusty-ipc-dev0`
  This covers the dynamic linker, shared libraries, linkerconfig and IPC
  node needed by enforcing `tee_rpc`/gatekeeper/keymint while avoiding
  recursive relabeling of `/system/bin`, `/system/bin/hw` or
  `/vendor/bin/hw`. Files executed by `u:r:recovery:s0` services
  (`/system/bin/recovery`, `/system/bin/hw/*`,
  `/vendor/bin/hw/vendor.sprd.hardware.trusty-service` and the AIDL boot
  binaries) remain labeled `rootfs`; `/vendor/etc/selinux/vendor_file_contexts`
  is absent from the built root, so root `/plat_file_contexts` +
  `/vendor_file_contexts` are the active file context sources.

### 14.5 `vendor/etc/ueventd.rc` parse fixes

Baseline file was 15,960 B; updated file is 16,104 B (266 lines, SHA-256
`94d23b3a6dfe486a1b4943245f080f221fabbf2136422f9dc856c0d694e192a3`).
Only lines 43-44 and 200-204 differ from stock:

- Lines 43-44: prefixed both invalid `Operator_Bin` paths with `#`
  (`#/vendor/odm/etc/ncfg_def/Operator_Bin/*`,
  `#/odm/etc/ncfg_def/Operator_Bin/*`). The built `ueventd` parser only
  accepts `/dev/` and `/sys/` sections and imports, so these lines
  produced `Invalid section keyword found`; the stock gopartner
  `vendor/etc/ueventd.rc` also comments both lines (lines 30-31).
- Lines 200-204: rewrote the five `/sys/class/modem` entries from
  4-field path-only lines into 5-token parent/attribute form required by
  the built parser:
  - `/sys/class/modem/debug-log channel 0664 system system`
  - `/sys/class/modem/serdes0 channel 0664 system system`
  - `/sys/class/modem/serdes1 channel 0664 system system`
  - `/sys/class/modem/serdes0 freq 0664 system system`
  - `/sys/class/modem/serdes1 freq 0664 system system`
  Mode `0664`, owner `system` and group `system` are preserved exactly
  from the stock 4-field lines; stock gopartner `vendor/etc/ueventd.rc`
  comments the same five lines (lines 167-171), confirming these
  modem sysfs attributes are optional/unsupported there, but we keep
  their intended permissions in valid syntax. All other 261 lines,
  including `/dev/trusty-ipc-dev0` at lines 99 and 106, are unchanged.

This intentionally supersedes section 4.7's earlier statement that
`vendor/etc/ueventd.rc` was a byte-identical stock copy; the earlier
hash table remains the historical stock baseline.

### 14.6 Run-11 changed/new file inventory

| Path under `recovery/root/` | Change | Bytes / lines | SHA-256 |
| --- | --- | --- | --- |
| `vendor/etc/vintf/manifest.xml` | new | 306 B | `4785feec7eeee12d476e65808b071a88d5ed7a9751dd145142c6ba48c3a08070` |
| `vendor/etc/vintf/manifest/android.hardware.boot@1.1.xml` | new | 51 B | `35a68dbf7f8d08195eb3afc5cd10814de4ad81604e18aae60e14ebc87a268442` |
| `system/manifest.xml` | new | 259 B | `edc64051ccd295c0b29fadcf087b6869c8c310657e725868866a424dad679199` |
| `vendor_file_contexts` | new | 100 lines / 12,079 B | `008dc227b8df8b8a7748b87982460ea377c90c96619704aaed491a0f26ad1ce2` |
| `vendor_service_contexts` | new | 115 lines / 6,897 B | `319c63e7d506fffa45115220d0f08685c37ecae72e717c842fcd9aca03452dd9` |
| `system/etc/init/android.hardware.boot-service.default_recovery.rc` | new | 231 B | `642f5f375a51d058390f33365fb1260bb2cd2e93c0064b082fd91824e02c2b31` |
| `system/etc/init/vendor.sprd.hardware.boot-service.default_recovery.rc` | new | 256 B | `b8f0aa58118335fe291ad6f88cbdc54d14a6976cdfa942b8ced1077f2e5b584b` |
| `vendor/etc/init/trusty-default.rc` | modified | 171 B | `c548aee15460d2d71a3889ddd786cd713d507aae1ed8a0b4eabd0824507e3756` |
| `init.recovery.common.rc` | modified | 175 lines / 6,992 B | `5c1c540eef966f1d92225a1c9693db4a1959d732f62c4b2eae1696dde0b78875` |
| `vendor/etc/ueventd.rc` | modified | 266 lines / 16,104 B | `94d23b3a6dfe486a1b4943245f080f221fabbf2136422f9dc856c0d694e192a3` |

### 14.7 Run-11 verification performed

- All six overlay XML files parse with Python `ElementTree`; manifest
  versions (`1.0`), types (`device`/`framework`) and HAL fqnames were
  verified.
- All overlay rc files inspected; `ueventd.rc` token check passed for
  every active `/dev/`, `/sys/` and non-`/dev`/`/sys` line (five/six
  tokens for `/sys/` entries; no malformed active lines remain).
- All 44 files under `recovery/root/` pass
  `prepare_recovery.overlay_is_protected` as allowed (no protected path
  is overlaid).
- Static validator (historical `.github/scripts/validate_static.py`
  extracted from commit `5c05eeb~1`, because the current tree removed
  `.github`):
  `PYTHONDONTWRITEBYTECODE=1 python3 /tmp/rmx3834/validate_static.py --root .`
  -> `66 passed, 3 failed, 1 warning`. All overlay/XML/init-rc sanity
  checks passed; the only three failures are the expected missing
  out-of-scope `.github/workflows/validate.yml`,
  `.github/workflows/build-orangefox.yml` and
  `.github/scripts/validate_static.py` required-file checks.
- Ramdisk tests:
  `PYTHONDONTWRITEBYTECODE=1 python3 tests/test_ramdisk_tools.py`
  -> `Ran 19 tests in 4.4s` / `OK (skipped=2)`.

### 14.8 Open limitations

No build, flashing or device test was performed. Run-11 hardware behavior
(UI/decryption reachability, enforcing Trusty/gatekeeper/keymint startup,
VINTF matching and the DRM fix preservation) remains unverified on the
device; the three static-validator failures are solely the intentionally
removed `.github` files and outside owned scope.

## 15. Run-12 linker config, service environment/SELinux and boot AIDL repair

Run 12 targets normal recovery boot (`adb reboot recovery`) on RMX3834
OrangeFox by fixing the `LD_CONFIG_FILE` target, vendor-first library
resolution for the keymint/gatekeeper recoveries, recovery-domain SELinux
labels, and the boot AIDL crash-loop. Only `recovery/root/**` and this
audit file are edited; there are no commits, pushes, downloads, flashes,
reboots or persistent device changes. OrangeFox recovery/adbd/su and the
existing DRM fix are untouched. Target diagnostics were restricted to
serial `YOUR_DEVICE_SERIAL` (read-only or temporary `/tmp`); the unrelated
`<private-lan-ip>:5555` transport was never accessed.

### 15.1 Root causes and decisions

1. **`LD_CONFIG_FILE` pointed at the rootfs copy.**
   The generated baseline `init.recovery.ldconfig.rc` is:
   `on fs` / `export LD_CONFIG_FILE /system/etc/ld.config.txt`.
   On the target, `/system/etc/ld.config.txt` is labeled `rootfs` and
   `/linkerconfig/ld.config.txt` is labeled `linkerconfig_file`; both are
   1915 B and share SHA-256
   `7bfbfea5b72869f089206a467515f38e5fbdc63d118749479d0d42be5ecaba18`.
   Run-11 logs show `hal_keymint_default` (103 events),
   `hal_gatekeeper_default` (17 events) and one `u:r:tee:s0` event denied
   `getattr` on `/system/etc/ld.config.txt` with `permissive=0`.
   OrangeFox `init.rc` copies the overlay `ld.config.txt` to
   `/linkerconfig/ld.config.txt` with label `linkerconfig_file`, so the
   new overlay `init.recovery.ldconfig.rc` exports that path instead.
   `[recovery]` keeps its system-only path; `[vendor]` keeps vendor-first
   order `/vendor/${LIB}`, `/vendor/${LIB}/hw`, `/system/${LIB}`.
   `/system/etc/ld.config.txt` itself is byte-unchanged. Its stale header
   comment still names the old export path; the comment is not edited to
   avoid touching the file content/hash and has no runtime effect.

2. **Global `LD_LIBRARY_PATH` was system-first.**
   Run-11 shell and service environments (for example PIDs 291, 295 and
   adbd) had `LD_LIBRARY_PATH=/system/lib64:/vendor/lib64/hw` and
   `LD_CONFIG_FILE=/system/etc/ld.config.txt`. Under that order keymint
   resolved system copies of `libkeymaster_messages.so` and `libkeymint.so`
   and failed with missing symbol
   `_ZN9keymaster20__buffer_bound_checkEPKhS1_m` (exported by vendor
   `libkeymaster_messages.so` and `libkeymaster_portable.so`); gatekeeper
   resolved system `android.hardware.gatekeeper@1.0.so` and
   `libgatekeeper.so`, both differing from the vendor copies. The keymint
   closure has four differing duplicate basenames
   (`lib_android_keymaster_keymint_utils.so`, `libkeymaster_messages.so`,
   `libkeymint.so`, plus the vendor-only NDK/trusty libraries); gatekeeper
   has two (`android.hardware.gatekeeper@1.0.so`, `libgatekeeper.so`) plus
   vendor-only `libtrusty.so`. Target read-only linker resolution with
   `LD_LIBRARY_PATH=/vendor/lib64:/vendor/lib64/hw:/system/lib64` mapped
   all differing duplicates and vendor-only libraries to `/vendor/lib64`
   and system-only libraries (`libbase`, `libbinder_ndk`, `libhardware`,
   `liblog`, `libutils`, `libc++`, `libc`, `libm`, `libdl`) to
   `/system/lib64` for both services.
   - keymint and gatekeeper service blocks now set
     `setenv LD_LIBRARY_PATH /vendor/lib64:/vendor/lib64/hw:/system/lib64`.
   - A captured manual candidate keymint run with
     `LD_CONFIG_FILE=/linkerconfig/ld.config.txt` and vendor-first
     `LD_LIBRARY_PATH` logged `Adding service instance:` for
     `IKeyMintDevice/default`, `ISecureClock/default`,
     `ISharedSecret/default` and `IRemotelyProvisionedComponent/default`,
     and `servicemanager` logged `Found ... in device VINTF manifest.`
     This was a manual test, not an init-managed service: no persistent
     process or `/proc/<pid>/maps` context proof was captured, and it is
     not proof of end-to-end decryption.
   - `tee_rpc` audit: NEEDED closure is `liblog.so`, `libcutils.so`,
     `libtrusty.so`, `libc++.so`, `libc.so`, `libm.so`, `libdl.so`.
     Only `libtrusty.so` is vendor-only (no duplicate basenames); the
     service ran alive in run-11 under `u:r:tee:s0` in
     `tipc_read_iter`. Built policy already allows `tee` access to
     `linkerconfig_file`; the `LD_CONFIG_FILE` fix removes its rootfs
     `getattr` denial. No service env change is justified for `tee_rpc.rc`.
   - `trusty-default` audit: `vendor.sprd.hardware.trusty-service` needs
     vendor-only `vendor.sprd.hardware.trusty-V1-ndk.so`,
     `vendor.sprd.hardware.trusty-impl.so` and `libtrusty.so`, and has one
     differing duplicate `libclang_rt.ubsan_standalone-aarch64-android.so`
     (system vs vendor). It ran alive in run-11 under `u:r:recovery:s0`
     with the default environment resolving the system ubsan runtime; no
     failure or denial attributable to that duplicate was observed.
     Therefore `trusty-default.rc` is left unchanged under the
     add-only-with-evidence rule; revisit only if a future run shows a
     vendor-service crash tied to the ubsan runtime.
   - The proposed syntax change from `setenv` to `env` was verified and
     rejected: target stock
     `/system/etc/init/android.hardware.boot@1.0-service.rc` line 4 and
     `android.hardware.boot@1.2-service.rc` line 7 use
     `setenv LD_LIBRARY_PATH ...`; the built init contains
     `android::init::ServiceParser::ParseSetenv` at `0x104e10` and the
     option keyword `setenv`; `Service::Start()` child env loop calls
     `setenv@plt` at `0xd7cbc` with overwrite `w2=1` before
     `ExpandArgsAndExecv` calls `execv@plt` at `0xd8130`. So service
     `setenv` overrides inherited global `export` values while preserving
     the global OrangeFox paths for recovery/twrp/adbd.

3. **SELinux domain transitions denied gatekeeper/keymint registration.**
   Gatekeeper and keymint rc files had no `seclabel`; init transitioned
   them to `u:r:hal_gatekeeper_default:s0` and
   `u:r:hal_keymint_default:s0`, while `trusty-default.rc` already used
   `u:r:recovery:s0`. Run-11 evidence includes a gatekeeper binder `call`
   denial to `u:r:recovery:s0` (`permissive=0`), and both `hal_*` domains
   had rootfs `ld.config.txt` `getattr` denials. Built policy marks
   `recovery` `typepermissive`, and an explicit `seclabel` overrides
   init->domain transitions. Both services now add
   `seclabel u:r:recovery:s0`, matching `trusty-default.rc` and avoiding
   any policy change. Class, user and group lines are unchanged.
   `tee_rpc.rc` keeps its existing `seclabel u:r:tee:s0`; it did not show
   a block or denial requiring a domain change.

4. **Boot AIDL services crash-looped on missing libc++ ABI.**
   Run-11 logs show both
   `/system/bin/hw/android.hardware.boot-service.default_recovery` and
   `/system/bin/hw/vendor.sprd.hardware.boot-service.default_recovery`
   failing every ~5 s with
   `cannot locate symbol "_ZNSt3__122__libcpp_verbose_abortEPKcz"`.
   `/vendor/lib64/libc++.so` and `/vendor/lib64/hw/libc++.so` do not
   exist, and the built `/system/lib64/libc++.so` lacks that newer ABI.
   Replacing `/system/lib64/libc++.so` would affect the whole recovery
   and is deliberately rejected without full symbol/NEEDED proof.
   Both overlay service files now add `disabled` with an explanatory
   comment; class/user/group/seclabel and AIDL interface lines remain.
   Boot control is not required by recovery/decryption. VINTF manifests
   are unchanged.

5. **Gatekeeper Trusty TA timeout is separate and unresolved.**
   Run-11 and candidate diagnostic logs show repeated
   `libtrusty: tipc_connect: can't connect to tipc service
   "com.android.trusty.gatekeeper" (err=110)` followed by
   `TrustyGateKeeper: try connect gatekeeper ta count0..4`,
   `Error initializing trusty session: -110` and
   `Could not register service for Gatekeeper 1.0 (trusty)
   (-2147483648)`. Moving gatekeeper to `u:r:recovery:s0` removes the
   SELinux binder-call denial, and vendor-first env selects vendor
   libraries, but neither proves TA connectivity. The `err=110` timeout
   may still block keystore2/decryption and is recorded as an open
   blocker, not claimed fixed.

### 15.2 Run-12 changed/new file inventory

| Path under `recovery/root/` | Change | Mode | Bytes / lines | SHA-256 |
| --- | --- | --- | --- | --- |
| `init.recovery.ldconfig.rc` | new | 0644 | 272 B / 5 | `d012f58b64e770348c37e017d8ed4b2c346f06a1679d274e02cd5e65dc16a169` |
| `vendor/etc/init/android.hardware.security.keymint@2.0-unisoc.service.trusty.rc` | modified | 0644 | 321 B / 9 | `52479ea4d7a8fe0cacce221513787eebd9b333c7af30909e8d3e058d5c840af0` |
| `vendor/etc/init/android.hardware.gatekeeper@1.0-service.trusty.rc` | modified | 0644 | 240 B / 6 | `01029ab02448dfb0977ccbd178b4a303c6655d156ae031cfd3ee9fb80d11ccb8` |
| `system/etc/init/android.hardware.boot-service.default_recovery.rc` | modified | 0644 | 551 B / 13 | `976ce543ef3e60911106603816650f298c65ac8ab7c2c5ca1d75fcd98bd3b54b` |
| `system/etc/init/vendor.sprd.hardware.boot-service.default_recovery.rc` | modified | 0644 | 576 B / 13 | `6e7d932475685d8e2eccd1934f00e613d57ca380749c6f91a1ae55bdcc4e46bf` |

Unchanged reference files: `vendor/etc/init/tee_rpc.rc` (115 B, SHA-256
`934182f7a90b155219b0ea199993de57a7633e4e6c85caf5e45576e69b534810`),
`vendor/etc/init/trusty-default.rc` (171 B, SHA-256
`c548aee15460d2d71a3889ddd786cd713d507aae1ed8a0b4eabd0824507e3756`)
and `system/etc/ld.config.txt` (1915 B, SHA-256
`7bfbfea5b72869f089206a467515f38e5fbdc63d118749479d0d42be5ecaba18`).

### 15.3 Run-12 verification performed

- Overlay protection: all 45 files under `recovery/root/` pass
  `prepare_recovery.overlay_is_protected(rel, kind)` as allowed (0
  protected/skipped); specifically `init.recovery.ldconfig.rc` is allowed
  because `_is_top_level_nonrecovery_init` excludes `init.recovery.*`.
- Merge/replacement check: a temporary synthetic CPIO + generated
  `init.recovery.ldconfig.rc` baseline simulation using
  `prepare_recovery.prepare(...)` with the real `recovery/root` overlay
  produced `overlay_applied: 45`, `overlay_unchanged: 0`,
  `overlay_skipped_protected: 0`, mode `0644` and SHA-256
  `d012f58b64e770348c37e017d8ed4b2c346f06a1679d274e02cd5e65dc16a169`,
  confirming the overlay replaces the generated/staged file.
- RC/XML checks: all 6 overlay XML manifests parse with `ElementTree`;
  all 11 overlay rc files pass active-line token checks (`setenv` has
  three tokens, `seclabel` has two; quotes and service/action lines
  balanced).
- Static validator: current tracked `ci/validate_static.py` gives
  `107 passed, 0 failed, 1 warning` / `RESULT: PASS` (warning is the
  expected optional absent `issue_atomic/graphics_drm.cpp`). The
  historical `/tmp/rmx3834/validate_static.py --root .` additionally
  reports `66 passed, 3 failed, 1 warning`; those three failures are only
  the intentionally absent out-of-scope `.github` files.
- Tests: `tests/test_ramdisk_tools.py` `Ran 19 tests ... OK (skipped=2)`;
  `tests/test_validate_static.py` `Ran 17 tests ... OK`;
  `tests/test_patch_graphics_drm.py` `Ran 13 tests ... OK (skipped=2)`;
  `tests/test_verify_diag_image.py` `Ran 25 tests ... OK (skipped=19)`.
- Live target diagnostics captured before disconnect:
  `adb devices -l` listed serial `YOUR_DEVICE_SERIAL` in recovery; shell and
  service env showed `LD_CONFIG_FILE=/system/etc/ld.config.txt` and
  `LD_LIBRARY_PATH=/system/lib64:/vendor/lib64/hw`; target linker
  resolution with candidate env resolved vendor duplicates/library paths
  as described above; manual candidate keymint run registered all four
  service instances with servicemanager VINTF lookups. Gatekeeper TA
  `err=110` persisted across retries. Last inspected device `/tmp` was
  empty; device `/tmp` temporary files created by diagnostics were
  cleaned. After diagnostics, serial `YOUR_DEVICE_SERIAL` disappeared from
  `adb devices -l` (only the forbidden `<private-lan-ip>:5555` remained), so
  final on-device cleanup/recheck and post-edit boot verification could
  not be repeated.
- Scope check: `git status --short` showed only the four modified files
  and new `init.recovery.ldconfig.rc` under `recovery/root/`, plus this
  audit file; no other path changed, no commit created.

### 15.4 Open limitations

No build, flash, reboot or post-edit device boot was performed. Run-12
edits are statically verified and supported by pre-edit run-11 plus
manual target diagnostics only; hardware UI/decryption reachability,
init-managed keymint/gatekeeper persistence under the new env and
`seclabel`, and keystore2 recovery remain unproven on hardware. The
gatekeeper `com.android.trusty.gatekeeper` `err=110` timeout and
registration failure remain unresolved and may still block decryption.
The boot AIDL services are intentionally disabled pending a compatible
libc++ solution. `tee_rpc` and `trusty-default` were audited and left
unchanged; no policy or `/system/lib64/libc++.so` replacement was made.

## 16. Run-13 KeyMint patchlevel property override

Run 12 reached OrangeFox and started keymint/keystore2, but `/data`
decryption failed during keyblob upgrade with `ErrorCode(-33)`
(`INVALID_KEY_BLOB`). Run 13 changes only the stock `prop.default` merge in
`tools/prepare_recovery.py`, its tests, and this audit. No overlay file,
service rc, sepolicy, fingerprint/build-release property, or device was
changed.

### 16.1 Evidence and mechanism

- Run-12 live log `/opt/rmx3834/rmx3834-artifacts/run-12/live/logcat.txt`:
  - `:1645`: `keymaster:  patchlevel string does not match expected format.  Using patchlevel 0`
  - `:2750-2751`: `TrustyKeymaster: Response of size 4 contained error code -33` / `trusty_keymaster_hal: Cmd 4 returned error: -33`
  - `:2755-2756`: `keystore2: In upgrade_keyblob_if_required_with: Called closure failed.` / `Error::Km(ErrorCode(-33))`.
- The stock keymint HAL includes `GetOsPatchlevel`/`GetVendorPatchlevel`
  symbols and the error string `Failed to configure keymaster vendor
  patchlevel:`. AOSP `keymaster_configuration.cpp` reads
  `ro.build.version.security_patch` (OS patchlevel, `YYYYMM`) and
  `ro.vendor.build.security_patch` (vendor patchlevel, `YYYYMMDD`).
  `android_keymaster.cpp` `LoadKey -> CheckVersionInfo -> CheckPatchLevel`
  returns `KM_ERROR_INVALID_KEY_BLOB` (-33) when the blob's stored
  patchlevel is newer than the configured patchlevel.
- The generated recovery `prop.default` carried stale/empty values (inspected
  built roots: `/opt/rmx3834/rmx3834-artifacts/run-7/rootfs/prop.default:38,163`
  and `/opt/rmx3834/rmx3834-work/inspect2/our_root/prop.default:38,159`):
  `ro.build.version.security_patch=2022-04-05` and
  `ro.vendor.build.security_patch=` (empty). The stock vendor ramdisk
  `/opt/rmx3834/rmx3834-work/unpack/vendor_rd/prop.default:47,321` has
  both as `2026-05-01`, and stock
  `/opt/rmx3834/rmx3834-work/rootfs/vendor_a/build.prop:168` has
  `ro.vendor.build.security_patch=2026-05-01`. They survived because
  `prepare_recovery.py` previously only appended missing stock keys and
  let generated values win.

### 16.2 Change

- `tools/prepare_recovery.py`: added an explicit
  `STOCK_AUTHORITATIVE_PROPS` allowlist containing
  `ro.build.version.security_patch` and
  `ro.vendor.build.security_patch`. `_merge_prop_data()` now:
  - replaces existing allowlisted values in place with the first non-empty
    stock value, including stale or empty generated values;
  - preserves line endings and a missing final newline, and skips blank
    lines, comments, imports, duplicate stock keys and non-property lines
    safely;
  - keeps ordinary stock keys append-only when missing, so generated values
    still win for every non-allowlisted key;
  - writes only when merged bytes differ, making repeat runs
    byte-idempotent with no rewrite or count when values already match;
  - reports `props_overridden` (actual changed property keys) and adds an
    explanatory note; `props_appended` retains missing-keys-appended
    semantics, and `print_report` displays `overridden=`.
- `tests/test_ramdisk_tools.py`: added tests for stale/empty patchlevel
  replacement while other generated props win, missing-key append counts,
  byte-identical repeat runs with `props_overridden == 0` and
  `props_appended == 0`, empty/missing stock values not clobbering existing
  generated values, non-allowlisted stock keys not overriding generated
  values, and no-trailing-newline preservation.
- Deliberately not changed: SELinux/sepolicy, keymint/gatekeeper service rc
  files, fingerprints and build-release identity properties, other overlay
  files, storage-proxy/tee properties, and device state. No adb, flash,
  reboot or download was used. The `com.android.trusty.gatekeeper` `err=110`
  timeout remains separate and unresolved.

### 16.3 Verification

- `python3 -m py_compile tools/prepare_recovery.py tests/test_ramdisk_tools.py`: passed.
- `python3 -m unittest tests/test_ramdisk_tools.py`: `Ran 22 tests`,
  `OK (skipped=2)` (stock-fixture skips); all added patchlevel tests passed.
- `git diff --check`: clean.
- Residual risk: the run-13 overlay has not been built, flashed or booted on
  hardware. A normal-recovery hardware test must confirm both patchlevel
  properties resolve to `2026-05-01`, the keymaster invalid-patchlevel
  warning disappears, keymint `Cmd 4` no longer returns `-33`, and
  `/data` keyblob upgrade/decryption proceeds. Gatekeeper `err=110` may
  still block recovery and is not addressed here.

## 17. Run-14 KeyMint patchlevel alignment with installed Android 17 keyblob

Run 14 addresses the remaining KeyMint `-33` failure after run 13. Run 13's
hardware test confirmed that setting the recovery props to the stock ramdisk
value `2026-05-01` removed the KeyMint patchlevel-format warning, but `/data`
metadata decryption still failed with KeyMint `-33` (`INVALID_KEY_BLOB`).
The installed Android 17 ROM that owns `/data` requires higher OS and vendor
patchlevels than the older stock recovery ramdisk carried. Run 14 therefore
sets the two recovery KeyMint patchlevel properties to the real patchlevels
bound into the installed ROM's keyblob. Only
`tools/prepare_recovery.py`, `tests/test_ramdisk_tools.py` and this audit
were edited; no overlay file, service rc, sepolicy, build fingerprint or
device state was changed, and no download, flash, reboot or build was
performed.

### 17.1 Evidence and mechanism

- Run-13 normal recovery used the stock-value overrides
  `ro.build.version.security_patch=2026-05-01` and
  `ro.vendor.build.security_patch=2026-05-01`. The patchlevel-format warning
  disappeared from the log, but `/data` metadata decryption still failed
  with KeyMint `-33` (`INVALID_KEY_BLOB`), proving the stock `2026-05-01`
  values do not match the installed ROM's keyblob.
- Trusty log `/tmp/rmx3834/trusty_log_run13.txt` lines 711-714 report the
  TA's current OS patchlevel as `202605` and its current vendor patchlevel as
  `20260501`, i.e. the values configured from the too-low recovery props.
- The live keyblob
  `/metadata/vold/metadata_encryption/key/keymaster_key_blob` (copy at
  `/tmp/rmx3834/run13_keymaster_key_blob.bin`, mtime 2026-12-24) stores
  `TAG_OS_VERSION=170000`, `TAG_OS_PATCHLEVEL=202611`,
  `TAG_VENDOR_PATCHLEVEL=20260701` and `TAG_BOOT_PATCHLEVEL=20260701`.
  KeyMint rejects the blob with `KM_ERROR_INVALID_KEY_BLOB` (-33) when the
  configured OS/vendor patchlevel is older than the blob's stored values,
  which is what happened with the recovery props at `2026-05-01`.
- The active slot is `_b`. Live `/dev/block/by-name/vbmeta_b` (copy at
  `/tmp/rmx3834/live_vbmeta_b.img`) carries
  `com.android.build.boot.security_patch=2026-07-01`, so LK configures the
  KeyMint boot patchlevel to `20260701` at boot, which already matches the
  keyblob's `TAG_BOOT_PATCHLEVEL=20260701`. Only recovery's OS and vendor
  patchlevel properties were too low.
- The correct recovery values are therefore the installed Android 17 ROM's
  real patchlevels, not fabricated values:
  - `ro.build.version.security_patch=2026-11-01` (matches keyblob
    `TAG_OS_PATCHLEVEL=202611`, Android 17 / OS version `170000`);
  - `ro.vendor.build.security_patch=2026-07-01` (matches keyblob
    `TAG_VENDOR_PATCHLEVEL=20260701`, matching the active `_b` vbmeta boot
    security patch date).

### 17.2 Change

- `tools/prepare_recovery.py`: replaced the run-13
  `STOCK_AUTHORITATIVE_PROPS` allowlist (removed) with the explicit
  `KEYMINT_PATCHLEVEL_OVERRIDES` mapping:

  ```python
  KEYMINT_PATCHLEVEL_OVERRIDES = {
      b"ro.build.version.security_patch": b"2026-11-01",
      b"ro.vendor.build.security_patch": b"2026-07-01",
  }
  ```

  `_merge_prop_data(existing: bytes, stock_data: bytes)` keeps its signature
  and `(merged, appended_keys, overridden_keys)` return tuple. Ordinary
  stock keys still append only when missing, so generated values win for
  every unrelated property. The two override keys always end up with the
  override values regardless of generated or stock values: stale, empty or
  older stock `2026-05-01` values are replaced in place preserving line
  endings and a missing final newline; missing keys are appended with the
  override values (even when stock carries a different or empty value).
  Repeat runs are byte-identical and idempotent with zero appended/overridden
  counts. If generated `prop.default` is absent, the stock file is copied
  and the same overrides are applied before writing. Module docstring and
  comments were updated to describe the installed-ROM contract.
- `tests/test_ramdisk_tools.py`: updated the run-13 patchlevel tests to the
  run-14 values and added coverage for stock `2026-05-01` being overridden,
  stale generated values replaced, empty generated values replaced, missing
  override keys appended, a second run being byte-identical/idempotent with
  zero counts, unrelated stock props still appending without clobbering
  generated values, copied-stock props receiving the same overrides, and
  unchanged `default.prop` symlink behavior (existing symlink preserved,
  absent symlink created as `default.prop -> prop.default`).
- Deliberately unchanged: all `recovery/root/**` overlay files, service rc
  files, sepolicy/contexts, fingerprints and other build identity properties,
  storage/tee properties, and device state.

### 17.3 Verification and open issues

- `python3 -m py_compile tools/prepare_recovery.py tests/test_ramdisk_tools.py`:
  passed.
- `PYTHONDONTWRITEBYTECODE=1 RMX3834_TEST_TMPDIR=/tmp/rmx3834/rmx3834-test-tmp python3 tests/test_ramdisk_tools.py -v`:
  `Ran 23 tests in 5.283s`, `OK (skipped=2)` (the two stock-CPIO-fixture
  tests skip because `/tmp/rmx3834/vendor_ramdisk_cli.cpio` is absent; the
  stock LZ4 prebuilt test and all patchlevel tests passed).
- No run-14 build, flash or hardware boot has been performed yet. Pending
  hardware test on normal recovery must confirm both recovery properties
  resolve to `2026-11-01` and `2026-07-01`, the Trusty TA reports OS
  patchlevel `202611` and vendor patchlevel `20260701`, KeyMint no longer
  returns `-33` for the `/data` metadata keyblob, and `/data` decryption
  proceeds.
- Separate unresolved issue: gatekeeper `err=110` (`tam_load_request` failed
  `-2` for `com.android.trusty.gatekeeper`) remains an independent
  gatekeeper/Trusty problem and is not addressed by these patchlevel
  overrides. Run-15 audit correction: `/odm` mounts at 19.032 (dm-4) before
  the first TA request at 23.740 and `/odm/firmware/gatekeeper.elf` is
  present; the cause is the missing userspace TAM loader (stock
  `vendor.tsupplicant`/`com.android.trusty.tamanager`) that uploads
  `com.android.trusty.gatekeeper` from `/odm/firmware/gatekeeper.elf`. This
  must be evaluated separately from the KeyMint patchlevel alignment if
  recovery still fails after run 14.

## 18. Run-15 boot HAL compatibility libraries

> **Superseded by run 16:** run-15 hardware testing proved the stock
> `libc++.so`/`libbase.so` boot-compat libraries load, but the AOSP 1.2 HIDL
> wrapper rejects the stock SPRD implementation on a descriptor mismatch.
> See section 19 for the run-16 stock SPRD wrapper, rc and minimal
> `vendor_hwservice_contexts` fix.

Run 15 targets the remaining `/data` metadata decryption blocker after run
14's KeyMint patchlevel fix. Run-14 hardware testing confirmed the patchlevel
change works: the KeyMint keyblob upgrade succeeds with zero `-33`
(`INVALID_KEY_BLOB`) errors. However, `/data` mount then hangs in
vold/OrangeFox `cp_needsCheckpoint()` while waiting for HIDL
`android.hardware.boot@1.0::IBootControl/default` `getService()`, so recovery
never gets past the UI splash/early mount stage. Run 15 adds a per-service
boot HAL compatibility directory populated from stock libraries and enables
the lazy HIDL boot service that `cp_needsCheckpoint()` requires. Only
`tools/prepare_recovery.py`, `tests/test_ramdisk_tools.py`,
`recovery/root/system/etc/init/` boot rc files and this audit are changed; no
binary libraries are added to `recovery/root`, and no commit, push, build,
flash, reboot, download or device access was performed.

### 18.1 Run-14 hardware evidence

- Run-14 hardware logcat showed `/data` mount waiting on
  `cp_needsCheckpoint()` and its `android.hardware.boot@1.0::IBootControl`
  `getService()` call, which triggered lazy service `boot-hal-1-2`
  (`/system/bin/android.hardware.boot@1.2-service`).
- That stock Android 15 service dlopens
  `/system/lib64/hw/android.hardware.boot@1.0-impl-1.2.so` and crash-loops
  with:

  ```text
  dlopen failed: cannot locate symbol "_ZNSt3__122__libcpp_verbose_abortEPKcz" referenced by "/system/lib64/hw/android.hardware.boot@1.0-impl-1.2.so"
  ```

- The built AOSP `/system/lib64/libc++.so` is older than the stock Android 15
  vendor libraries and lacks `__libcpp_verbose_abort`; the built
  `/system/lib64/libbase.so` is also older. The service's
  `IBootControl` wait loop never succeeds, so `/data` metadata mount is
  blocked and the recovery UI stalls at the splash screen.

### 18.2 Static ELF symbol audit

- `/system/lib64/hw/android.hardware.boot@1.0-impl-1.2.so` requires
  `__libcpp_verbose_abort` (`_ZNSt3__122__libcpp_verbose_abortEPKcz`) from a
  newer `libc++.so`.
- The impl and `vendor.sprd.hardware.boot@1.2.so` also require newer
  `android::base` symbols from a newer `libbase.so`:
  `Trim(string_view)`, `Basename(string_view)`, `Tokenize(string,string)` and
  `HexString(void const*, unsigned long)`.
- Static ELF audit of the HIDL boot service chain with stock
  `/system/lib64/libc++.so` + stock `/system/lib64/libbase.so` reports **0
  strong unresolved symbols**.
- The stock libraries are taken from the extracted stock vendor ramdisk
  (`prebuilt/vendor_ramdisk00.lz4`, already decoded by prepare):
  - `system/lib64/libc++.so`: 1,083,168 B, SHA-256
    `794eb8fafd7be35da3725e9ec0b15189c6f4f2544f5b78afd8a647dde5b69195` (stock
    CPIO mode `0644`, mtime 0);
  - `system/lib64/libbase.so`: 235,304 B, SHA-256
    `404b929eb577c19d8b072be4fa1073ad99d7fd2fbf43ea6ef977e694b8c0c584` (stock
    CPIO mode `0644`, mtime 0).
- Global replacement of stock `libc++`/`libbase` in `/system/lib64` was
  rejected: global stock `libbase.so` breaks built `init`/`ueventd` (its fmt
  v7 requirements conflict with the built binaries). The approved design is
  therefore a per-service compatibility directory, not a global library swap.

### 18.3 Bionic linker semantics and per-service compat directory

- `recovery/root/system/etc/ld.config.txt` defines `[recovery]` with
  `namespace.default.isolated = false` and search/asan/hwasan paths but does
  not override `namespace.default.library_paths`. Bionic therefore leaves
  `ld_library_paths` generated from the process `LD_LIBRARY_PATH`
  intact/ahead of the default search paths. Because Android init supports
  `setenv` inside a `service` block (parsed as a service option and applied
  before `execv`), a per-service `setenv LD_LIBRARY_PATH` changes resolution
  only for that service while other recovery processes keep the built libs.
- `tools/prepare_recovery.py` now populates
  `system/lib64/boot-compat/` in the prepared root after stock extraction,
  merge and overlay:
  - copies byte-identical stock `libc++.so` and `libbase.so` from the
    extracted stock `system/lib64/` into `system/lib64/boot-compat/`, using
    stock mode/mtime (`0644`, mtime 0), atomic temp-file replace, O_NOFOLLOW
    parent traversal, and no-write skipping when bytes/mode/mtime already
    match;
  - fails closed with `PrepareError` before creating the compat directory if
    either stock file is missing, not a regular file, unreadable or empty;
  - protects `system/lib64/boot-compat` and its subtree from both stock and
    overlay replacement (`overlay_is_protected`/`stock_is_protected`), so a
    future overlay cannot swap the compat libs;
  - adds `boot_compat_files_written` / `boot_compat_files_unchanged` report
    fields, a `boot-compat (...): written=N unchanged=M` report line, and
    notes when entry is populated;
  - duplicate binary libraries are **not** committed under `recovery/root/`;
    they are produced at prepare time from the tracked stock ramdisk.
- New `recovery/root/system/etc/init/android.hardware.boot@1.2-service.rc`
  (mode `0644`, 13 lines, 743 B, SHA-256
  `8eea2cd4fa8bf920903a5f3513f642cfd4b8db4c32eceb498c112a3ab5b19085`) defines
  the lazy service `boot-hal-1-2` with binary
  `/system/bin/android.hardware.boot@1.2-service`, all three interfaces
  `android.hardware.boot@1.0::IBootControl default`,
  `android.hardware.boot@1.1::IBootControl default` and
  `android.hardware.boot@1.2::IBootControl default`, `user root`,
  `group root`, `disabled`, `seclabel u:r:recovery:s0`, and final line:

  ```text
  setenv LD_LIBRARY_PATH /system/lib64/boot-compat:/vendor/lib64:/vendor/lib:/system/lib64:/system/lib:/sbin
  ```

  `setenv` is inside the service block; the comment documents run 15 and the
  bionic `[recovery]` `ld_library_paths`/`LD_LIBRARY_PATH` precedence.
- Existing AIDL boot rc files remain **disabled** (only HIDL
  `IBootControl` is needed by `cp_needsCheckpoint()`):
  - `recovery/root/system/etc/init/android.hardware.boot-service.default_recovery.rc`
    (mode `0644`, 11 lines, 500 B, SHA-256
    `14cc4498a56d70920455eebc8a8e361f031db86f783530ca4cbe22934985d9fa`):
    comments updated to say AIDL stays disabled because `boot-hal-1-2` with
    stock compat libs satisfies checkpoint checks; service block unchanged;
  - `recovery/root/system/etc/init/vendor.sprd.hardware.boot-service.default_recovery.rc`
    (mode `0644`, 11 lines, 532 B, SHA-256
    `26ea4b2c712a2401ef3ff300b308d9e5260686a6b54f0f0e5d7046158d5b491e`):
    same comment update; service block unchanged.
  Neither file still claims "no compatible libc++ exists"; both preserve
  `disabled`.

### 18.4 Run-15 verification performed

- `python3 -m py_compile tools/prepare_recovery.py tests/test_ramdisk_tools.py`:
  passed.
- `PYTHONDONTWRITEBYTECODE=1 RMX3834_TEST_TMPDIR=/tmp/rmx3834/rmx3834-test-tmp python3 -m unittest tests.test_ramdisk_tools -v`:
  `Ran 26 tests in 5.697s`, `OK (skipped=2)`; the two stock-CPIO fixture
  tests skip because `/tmp/rmx3834/vendor_ramdisk_cli.cpio` is absent. New
  focused tests cover exact compat copies/modes/types, fail-closed missing or
  invalid stock libs with no partial compat directory, overlay protection,
  report fields/notes/print line, and repeat-run idempotency with unchanged
  inode/mode/mtime and tree manifest.
- Real prepare smoke test on a temporary root under `/tmp/rmx3834` using
  `prebuilt/vendor_ramdisk00.lz4` and the real `recovery/root` overlay:
  first run `written=2 unchanged=0`, second run `written=0 unchanged=2`,
  recursive manifest identical, compat files byte-identical to stock
  `libc++.so`/`libbase.so` (`0644`, sizes/SHA-256 above), staging cleaned;
  temporary files and smoke root removed afterwards.
- `git diff --check`: clean.

### 18.5 Open limitations

- No build, flash, boot or hardware test has been run for run 15. Hardware
  verification is pending: normal recovery must resolve
  `/system/lib64/boot-compat/libc++.so` and `libbase.so` for
  `boot-hal-1-2`, the `dlopen failed: cannot locate symbol
  "_ZNSt3__122__libcpp_verbose_abortEPKcz"` crash-loop must disappear,
  `cp_needsCheckpoint()`/`IBootControl` must return, `/data` metadata mount
  and decryption must proceed, and the full OrangeFox UI must load.
- Static/local checks do not prove runtime bionic symbol resolution,
  SELinux/permission behavior of the new rc/directory, or that no other
  pre-UI blocker remains after the boot HAL path succeeds.

## 19. Run-16 stock SPRD HIDL boot wrapper

Run 16 targets the run-15 normal-recovery hardware failure that kept `/data`
unmounted and the OrangeFox UI on the splash screen. Run-15's per-service
stock `libc++.so`/`libbase.so` boot-compat libraries loaded and the KeyMint
patchlevel properties remained correct, and `/metadata` mounted, but
`/data` stayed unmounted. The live logcat repeated every ~2 s:

```text
LegacySupport: Implementation of android.hardware.boot@1.0::IBootControl/default is actually vendor.sprd.hardware.boot@1.2::IBootControl, not a android.hardware.boot@1.2::IBootControl!
init: Service 'boot-hal-1-2' (pid ...) exited with status 1
```

### 19.1 Run-15 hardware evidence and root cause

- The AOSP 1.2 wrapper `/system/bin/android.hardware.boot@1.2-service`
  registers/validates `android.hardware.boot@1.2::IBootControl` and rejects
  the stock SPRD implementation whose actual leaf descriptor is
  `vendor.sprd.hardware.boot@1.2::IBootControl`; this descriptor mismatch
  made `boot-hal-1-2` exit with status 1 every time `cp_needsCheckpoint()`
  retried `IBootControl/default`.
- Run 16 replaces only the service binary with the stock SPRD HIDL wrapper
  from the stock vendor tree. It calls the 3-argument
  `registerPassthroughServiceImplementation`:
  `registerPassthroughServiceImplementation("android.hardware.boot@1.0::IBootControl::descriptor", "vendor.sprd.hardware.boot@1.2::IBootControl::descriptor", "default")`,
  so the service is registered under the parent 1.0/1.1/1.2 interfaces with
  the stock SPRD 1.2 descriptor.

### 19.2 Wrapper provenance and closure

- Provenance: stock vendor tree
  `/opt/rmx3834/rmx3834-work/rootfs/vendor_a/bin/hw/vendor.sprd.hardware.boot@1.2-service`
  copied byte-exact to
  `recovery/root/system/bin/vendor.sprd.hardware.boot@1.2-service`. Size
  26,080 B, mode `0755`, ELF, SHA-256
  `691e74eea0e34065e81650b0ca2bf12862a2310b1ba0d0c6daa126b11ec7e368`
  (`cmp` identical; binary unmodified).
- Closure audit for the stock wrapper + stock
  `android.hardware.boot@1.0-impl-1.2.so` with stock boot-compat
  `libc++.so`/`libbase.so`, `/system/lib64/hw` and the built system
  libraries: 24 libraries, **0 unresolved** strong symbols, 0 symbol
  version mismatches.
- The stock wrapper also directly NEEDs
  `android.hardware.boot@1.0-impl-1.2.so`, which lives in
  `/system/lib64/hw`, and that directory is not in the built `[recovery]`
  `ld.config` search paths. The `boot-hal-1-2` service rc
  (`recovery/root/system/etc/init/android.hardware.boot@1.2-service.rc`,
  16 lines, 952 B, mode `0644`, SHA-256
  `e472826b966c8e8b1dcb1d03ab2d9bb1f9d1423258c87c1f3ba8f0aef9c1716d`)
  therefore keeps the run-15 boot-compat-first
  `LD_LIBRARY_PATH` semantics and adds `/system/lib64/hw`:

  ```text
  setenv LD_LIBRARY_PATH /system/lib64/boot-compat:/vendor/lib64:/vendor/lib:/system/lib64:/system/lib64/hw:/system/lib:/sbin
  ```

  Bionic's `[recovery]` `ld.config` leaves service `LD_LIBRARY_PATH`
  intact, so only `boot-hal-1-2` gets the stock compat libs and the `/hw`
  impl directory; other recovery processes keep the built libraries. The rc
  still defines exactly one lazy `boot-hal-1-2` service with all three
  interfaces (`android.hardware.boot@1.0::IBootControl default`,
  `@1.1`, `@1.2`), `user root`, `group root`, `disabled` and
  `seclabel u:r:recovery:s0`. Both AIDL boot rc files remain disabled.

### 19.3 Minimal vendor_hwservice_contexts label

- Root cause: the built/live `/vendor/etc/selinux/vendor_hwservice_contexts`
  was 0 B. `hwservicemanager` `AccessControl::canAdd` performs
  `selabel_lookup(fqName)` and returns false with `No match for interface`
  for an unlabeled fqName, so even a descriptor-compatible service cannot be
  registered.
- The needed mapping `vendor.sprd.hardware.boot::IBootControl` exists only
  in the stock `vendor_a/etc/selinux/vendor_hwservice_contexts`:

  ```text
  vendor.sprd.hardware.boot::IBootControl   u:object_r:hal_bootctl_hwservice:s0
  ```

- The built `/sepolicy` defines `hal_bootctl_hwservice` but does not define
  most other types referenced by the 26-line stock file. Overlaying the
  whole stock file would fail at load time, so run 16 overlays only the
  single needed line in
  `recovery/root/vendor/etc/selinux/vendor_hwservice_contexts` (78 B, mode
  `0644`, one newline-terminated active line, no comments, SHA-256
  `db20e89d7fc5120445a36ff5833bd6868a71c009663610d68e2e10540a94e29a`).
  No `restorecon` and no sepolicy replacement is added.
- `tools/prepare_recovery.py`'s overlay merge runs after stock extraction
  and atomically replaces the existing 0-byte `/vendor/etc/selinux/vendor_hwservice_contexts`
  with this overlay line; the stock full file is never installed.

### 19.4 Manifest unchanged

- The manifest is unchanged: the live
  `/vendor/etc/vintf/manifest/android.hardware.boot@1.2.xml` declares the
  HIDL 1.2 hwbinder HAL, the run-11
  `recovery/root/vendor/etc/vintf/manifest/android.hardware.boot@1.1.xml`
  overlay stays empty, and the leaf `vendor.sprd.hardware.boot@1.2::IBootControl`
  fqName is absent from the manifest. After the ACL check passes,
  `hwservicemanager` skips the parent-manifest check for this leaf fqName,
  and the client (`kEnforceVintfManifest=false`) retries `sm->get`. No
  manifest edit is needed.

### 19.5 File inventory

| File under `recovery/root/` | Change | Size | Mode | SHA-256 |
| --- | --- | ---: | --- | --- |
| `system/bin/vendor.sprd.hardware.boot@1.2-service` | new stock SPRD wrapper | 26,080 B | `0755` | `691e74eea0e34065e81650b0ca2bf12862a2310b1ba0d0c6daa126b11ec7e368` |
| `system/etc/init/android.hardware.boot@1.2-service.rc` | updated rc binary, comments, LD path | 952 B | `0644` | `e472826b966c8e8b1dcb1d03ab2d9bb1f9d1423258c87c1f3ba8f0aef9c1716d` |
| `vendor/etc/selinux/vendor_hwservice_contexts` | new one-line hwservice label | 78 B | `0644` | `db20e89d7fc5120445a36ff5833bd6868a71c009663610d68e2e10540a94e29a` |
| `system/etc/init/android.hardware.boot-service.default_recovery.rc` | unchanged, disabled | 500 B | `0644` | `14cc4498a56d70920455eebc8a8e361f031db86f783530ca4cbe22934985d9fa` |
| `system/etc/init/vendor.sprd.hardware.boot-service.default_recovery.rc` | unchanged, disabled | 532 B | `0644` | `26ea4b2c712a2401ef3ff300b308d9e5260686a6b54f0f0e5d7046158d5b491e` |
| `vendor/etc/vintf/manifest/android.hardware.boot@1.1.xml` | unchanged, empty overlay | 51 B | `0644` | `35a68dbf7f8d08195eb3afc5cd10814de4ad81604e18aae60e14ebc87a268442` |
| `vendor/etc/vintf/manifest.xml` | unchanged | 306 B | `0644` | `4785feec7eeee12d476e65808b071a88d5ed7a9751dd145142c6ba48c3a08070` |

### 19.6 Verification and limitations

- Static validation (`ci/validate_static.py`) checks the wrapper ELF
  size/hash/mode, the exact rc service/binary/interfaces/disabled/seclabel/new
  `LD_LIBRARY_PATH`, both AIDL services disabled, the exact one-line
  `vendor_hwservice_contexts` mapping, this section, and build/GitHub/GitLab
  run-16 wiring. `tests/test_ramdisk_tools.py` checks the prepared overlay
  replaces a pre-existing 0-byte `vendor_hwservice_contexts` target with the
  exact overlay line.
- **Hardware not yet tested:** no build, flash or boot has been run for run
  16. Normal recovery testing must confirm `boot-hal-1-2` stays up, the
  descriptor mismatch/`exited with status 1` loop disappears, the
  `vendor.sprd.hardware.boot::IBootControl` hwservice registers without
  `No match for interface`, `cp_needsCheckpoint()` returns, `/data` mounts
  and the OrangeFox UI loads. Gatekeeper `err=110` remains unchanged and
  unresolved: as corrected by the run-15 audit, `/odm` mounts at 19.032
  (dm-4) before the first TA request at 23.740 and
  `/odm/firmware/gatekeeper.elf` is present, but the stock userspace TAM
  loader (`vendor.tsupplicant`/`com.android.trusty.tamanager`) that uploads
  `com.android.trusty.gatekeeper` from `gatekeeper.elf` is missing.

## 20. Stage 1: stock tsupplicant TAM loader closure

> **Status: statically validated and unit-tested only; not built or
> hardware-tested.** This section records the Stage 1 Gatekeeper/TAM closure
> added on `test/next-fbe`. Stage 1 adds no storage proxies; the separate
> Stage 2 prodNV storage proxy is recorded in section 21 and adds only the
> prodNV proxy.

### 20.1 Failure addressed

The recovery Gatekeeper HAL connected to `com.android.trusty.gatekeeper`
six times and got `tipc_connect: can't connect ... (err=110)`, followed by
`Error initializing trusty session: -110`, while Trusty logged repeated
`tam_load_request:1513: load look up com.android.trusty.gatekeeper` and
`handle_conn_req:412: failed (-2) to send response`. The Trusty dynamic TA
stub is present, but recovery had no userspace TAM loader to satisfy the TAM
load request: stock `vendor.tsupplicant` and `/vendor/firmware/gatekeeper.elf`
were absent from the overlay. The previous run-16 `err=110` was therefore a
missing TAM-loader closure, not a gatekeeper TA storage failure.

### 20.2 Overlay inventory and provenance

Stage 1 adds exactly three files under `recovery/root/`:

| Overlay file | Provenance | Size | Mode | SHA-256 |
| --- | --- | ---: | --- | --- |
| `vendor/bin/tsupplicant` | stock `vendor_a/bin/tsupplicant`, copied byte-exact | 11,232 B | `0755` | `2b9fd66cf8d3e45ac51690ac0d80042c3d79408c9b07e36fd721b063e1c7e343` |
| `vendor/firmware/gatekeeper.elf` | stock `odm_a/firmware/gatekeeper.elf`, whole ASTO container | 90,448 B | `0644` | `6132b71ff6764901e8e18996ca343202589714f5325164a561263b0e49dd6e0d` |
| `vendor/etc/init/tsupplicant.rc` | authored minimal recovery service rc | 420 B | `0644` | `97bd2ba828755142189bd4c97ac554ba5ebbddbeb08193b4d991196adc4dfae4` |

- `tsupplicant` is the stock ELF64 AArch64 TAM loader. All eight `DT_NEEDED`
  libraries are already in the built recovery ramdisk/overlay (`libtrusty.so`,
  `libcutils.so`, `libutils.so`, `liblog.so`, `libc++.so`, `libc.so`,
  `libm.so`, `libdl.so`); no linker/`ld.config.txt` change is made. It does
  not read a config file, and its three firmware search directories are its
  stock argv arguments.
- `gatekeeper.elf` is the **whole 90,448 B ASTO container**: magic `ASTO` at
  offset 0, with the embedded ELF starting at offset `0x30` (48-byte ASTO
  header plus the 90,400 B ELF). Copying the 90,400 B bare ELF extraction is a
  trap: `tsupplicant` uploads the raw file bytes and TAM expects the ASTO
  container. The bytes are byte-identical to the stock file known to be
  accepted by stock normal boot.
- The authored `vendor/etc/init/tsupplicant.rc` (mode `0644`) contains a
  concise comment explaining the class-core recovery start and exactly:

  ```rc
  service vendor.tsupplicant /vendor/bin/tsupplicant odm/firmware odm/firmware/fingerprint vendor/firmware
      class core
      user system
      group system
      seclabel u:r:recovery:s0
  ```

  It has no `disabled`, `oneshot`, stock `factorytest`/`ro.bootmode=cali`/
  property triggers, `vendor.tsupplicant-cali`, storage proxy or duplicate
  service name. `class core` is started by the existing board `on boot` before
  `class_start hal`; no board rc ordering change is needed. The choice of
  `seclabel u:r:recovery:s0` matches the other recovery HALs and avoids
  requiring a stock enforcing `tee_exec`/policy transition; it does not claim
  stock SELinux parity.

### 20.3 Closure and deliberately unchanged files

- Gatekeeper rc
  `recovery/root/vendor/etc/init/android.hardware.gatekeeper@1.0-service.trusty.rc`
  is unchanged (SHA-256
  `01029ab02448dfb0977ccbd178b4a303c6655d156ae031cfd3ee9fb80d11ccb8`) and
  keeps `class hal`, `user system`, `group system`, recovery seclabel and its
  existing `LD_LIBRARY_PATH`.
- `recovery/root/init.recovery.ums9230_hulk.rc` keeps `class_start core`
  before `class_start hal` in `on boot`.
- The deferred `install_keyring` block
  (`on property:ro.crypto.state=encrypted && property:ro.crypto.type=file`
  -> `install_keyring`) remains the final action in
  `recovery/root/init.recovery.common.rc` and is unchanged.
- UI files, board rc ordering, gatekeeper rc, keymint, linker/`ld.config.txt`,
  fstab, SELinux policy/contexts and the VINTF manifest are not modified.
- **Stage 1 adds no storage proxies**: Stage 1 adds no `sprdstorageproxyd`,
  no `storageproxyd_android.rc`/`storageproxyd_recovery.rc`, and no storage
  proxy service or trigger. The separate Stage 2 prodNV proxy in section 21
  adds only `vendor.prodproxy`; rpmb/ns/teens proxies remain deferred. Stock
  `storageproxyd_android.rc` cannot be copied verbatim because its early
  `post-fs-data`/`class core` mkdirs and services run before `/data` and
  `/mnt/vendor` are mounted and its `ro.vendor.tee.gpapi.support=true` trigger
  fires in recovery.

### 20.4 Expected hardware evidence and pre-PIN gate

Expected `tsupplicant` log evidence after the gatekeeper HAL connects:

```text
fopen (/vendor/firmware/gatekeeper.elf) success!
fize_sizse is 90448
```

The gatekeeper HAL must register
`android.hardware.gatekeeper@1.0::IGatekeeper/default` without the previous
six-attempt `tipc_connect ... (err=110)` loop and without `Error initializing
trusty session: -110`; Trusty must stop repeating `tam_load_request ... failed
(-2) to send response` for `com.android.trusty.gatekeeper`, and keymint must
remain responsive. Registration alone is not proof of a live Trusty session.

Before any PIN entry attempt, run this exact command on the recovery boot,
wait a few seconds, and run it again:

```bash
adb -s YOUR_DEVICE_SERIAL shell "ps -A | grep -iE 'tsupp|storageproxy|gatekeeper|hwservicemanager'"
```

Require `hwservicemanager`, the gatekeeper HAL
(`android.hardware.gatekeeper@1.0-service.trusty`) and `tsupplicant` to be
present in both outputs with identical PIDs. If any expected process is
missing, restarting, or its PID changes between the two reads, **do not
attempt the PIN**: capture `dmesg` and `/tmp/recovery.log` (plus logcat/Trusty
log if available) and stop. Only after two stable checks may one PIN attempt
be made; if unlock fails or hangs, capture logs and classify TIPC/TAM vs
auth-token vs storage/v2 errors rather than retrying blindly.

### 20.5 Static verification and limitations

- `tests/test_tsupplicant_closure.py` checks the exact tsupplicant and ASTO
  gatekeeper.elf size/hash/mode, whole-container magic and embedded ELF at
  `0x30`, exact tsupplicant rc service/options and comment, absence of
  disabled/oneshot/triggers/duplicates/storage proxy, `class hal` gatekeeper
  rc, core-before-hal board ordering and unchanged deferred keyring block.
- `ci/validate_static.py` adds `check_stage1_tsupplicant_closure` with
  fail-closed static checks for artifacts, rc, unique services, only the
  exact Stage 2 prodNV artifacts allowed with unrelated storage proxies
  absent, unchanged gatekeeper/board/keyring state, docs/audit and
  build/workflow wiring; `tests/test_validate_static.py` adds mutation
  coverage in repository style.
- `ci/build_orangefox.sh` adds `verify_stage1_tsupplicant_closure`
  (`STAGE1_STATUS`/`STAGE1_RESULT`, summary
  `stage1_gatekeeper_tam_closure`/`stage1_gatekeeper_tam_verify`), and
  `.github/workflows/build-orangefox.yml` separately verifies the prepared
  payload and writes `STAGE1_GATEKEEPER_TAM_PAYLOAD_VERIFIED.txt`.
- **Not proven until hardware:** no build, flash or hardware boot has been
  run for Stage 1. TAM acceptance of the stock ASTO image in recovery is
  inferred from stock normal-boot acceptance of identical bytes; the exact
  TAM verification control flow was not resolved statically. Recovery has no
  `gatekeeperd`, and whether recovery's gatekeeper Verify request uses v0/v1
  (storage-free on success) or v2 (TN/TD-dependent) is unproven. Failed-PIN
  bookkeeping and Enroll/Delete storage dependencies also remain open. The
  separate Stage 2 (section 21) now adds only the prodNV storage proxy and a
  fail-closed mount gate after `/mnt/vendor` is really mounted; ns/rpmb/
  teens proxies remain deferred.

## 21. Stage 2: prodNV storage proxy and fail-closed mount gate

> **Status: statically validated and unit-tested; GitHub Actions run
> `53059989073` built the initial Stage 2 image successfully, but the
> hardware pre-PIN gate failed at `sprdstorageproxyd` linker startup with
> `CANNOT LINK` for `android::base::Tokenize`.** This revision relocates the
> per-service stock VNDK33 `libbase.so` closure described in 21.3 to the
> recovery rootfs path `system/lib64/prodproxy/libbase.so` and removes
> `vendor/lib64/prodproxy`, because dm-2 `/vendor` mounts can hide the old
> vendor path. The relocation still requires the next hardware boot to prove
> no `CANNOT LINK`, a stable running `vendor.prodproxy`, `client.tn` and real
> PIN unlock.

### 21.1 Failure addressed and scope

Recovery Verify reached the Gatekeeper TA and followed its v2
`GetSecureFailureRecord` path, but the TA's TN open had no storage proxy:
`com.android.trusty.storage.client.tn` was absent because no
`sprdstorageproxyd -f prodnv` process was running. The failed TN open timed
out with `-13`, Verify reported status `3`, and the HAL emitted `fail:3`.
Stock `sprdstorageproxyd` for prodNV serves that TN from the prodNV
filesystem mounted at `/mnt/vendor` (`/dev/block/by-name/prodnv` resolves to
`/dev/block/mmcblk0p1`, ext4), using the existing
`/mnt/vendor/productinfo/sprd_ss` directory. Recovery previously had no
`/mnt/vendor` mount and only an init-created empty
`/mnt/vendor/productinfo` directory. Stage 2 is deliberately minimal: only
the `prodnv` proxy is added; `rpmb`, `ns`, `emmc` and `teens` proxies are not
added, `client.td` is not causal, and no Gatekeeper/tsupplicant restart is
needed because the TA opens TN on each Verify.

The first Stage 2 hardware boot showed the fail-closed helper mounted and
verified prodNV correctly, then `vendor.prodproxy` exited with status 1.
Logcat recorded
`F linker : CANNOT LINK EXECUTABLE "/vendor/bin/sprdstorageproxyd":
cannot locate symbol "_ZN7android4base8TokenizeERKNSt3__112basic_stringIcNS1_11char_traitsIcEENS1_9allocatorIcEEEES9_"
referenced by "/vendor/bin/sprdstorageproxyd"`. OrangeFox recovery's
`/system/lib64/libbase.so` therefore cannot satisfy the stock binary; the
per-service closure in 21.3 fixes this without touching global libraries.

### 21.2 Overlay inventory and provenance

Stage 2 adds exactly four files under `recovery/root/` and edits two rc files:

| Overlay file | Provenance | Size | Mode | SHA-256 |
| --- | --- | ---: | --- | --- |
| `vendor/bin/sprdstorageproxyd` | stock `vendor_a/bin/sprdstorageproxyd`, copied byte-exact | 96,776 B | `0755` | `1dc7403462f9ba422b21440cbe4ad825774a76e67b3727ec1d80a7cc3388b473` |
| `system/lib64/prodproxy/libbase.so` | stock VNDK33 `lib64/libbase.so`, copied byte-exact | 251,152 B | `0644` | `0504e8d6b8c362e2b3d5ee4f14e8ce719176109e01a3ac2a277af6fabbc82ed9` |
| `vendor/etc/init/storageproxyd_recovery.rc` | authored recovery-only prodNV helper/proxy services | 1,022 B | `0644` | `88ed310782e9e4424952e66a435f853e05c238af4ca895aa1bfc5a33548bb5c7` |
| `system/bin/rmx3834-prodnv-setup.sh` | authored fail-closed root setup helper | 4,174 B | `0755` | `51bfba52df64be34136b7b8620fba7bd1576c3b868189f35475d3bd82b220d08` |

- `sprdstorageproxyd` is the byte-identical stock ELF64 AArch64 binary
  (96,776 B, mode `0755`). Its eight `DT_NEEDED` libraries exist in recovery
  `/system/lib64`, but the original global recovery `libbase.so` is
  incompatible; the closure audit and isolated VNDK33 `libbase.so` are in
  21.3. At startup it logs `ss filesystem: <path>` and `trusty dev: <path>`;
  `-f prodnv` stores the `-p` path only and does not create or validate
  `/mnt/vendor/productinfo/sprd_ss`.
- The authored `recovery/root/vendor/etc/init/storageproxyd_recovery.rc`
  contains a concise comment explaining the recovery-only prodNV gate and
  per-service libbase path, and defines exactly two disabled oneshot services
  with no `on` triggers, no mkdir and no stock `factorytest`/
  `ro.bootmode=cali`/`vendor.sprd.storageproxyd.enabled`/
  `ro.vendor.tee.gpapi.support` triggers:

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

  `vendor.prodproxy` omits `user` because the stock binary drops to uid/gid
  1000 itself; both services use `seclabel u:r:recovery:s0` because stock
  `u:r:tee:s0` is not a recovery drop-in. Stock
  `storageproxyd_android.rc` is not copied (early `post-fs-data` mkdirs,
  non-firing `factorytest`, unstared `late_start` in recovery and the
  `ro.vendor.tee.gpapi.support=true` trigger that starts unrelated
  `teensproxy`).
- The authored `system/bin/rmx3834-prodnv-setup.sh` (mode `0755`, root
  oneshot helper service) waits boundedly for `/dev/block/by-name/prodnv`
  and requires `realpath` `/dev/block/mmcblk0p1`. It creates only the
  `/mnt/vendor` mount point (`mkdir -p /mnt/vendor`), never productinfo or
  `sprd_ss`. If `/mnt/vendor` is already mounted it validates the existing
  source/fstype; otherwise it mounts
  `mount -t ext4 -o noatime,nosuid,nodev,nomblk_io_submit,noauto_da_alloc`
  with bounded retries. It then verifies `/proc/mounts` source resolves to
  `/dev/block/mmcblk0p1`, fstype `ext4`, and `mountpoint -q /mnt/vendor`.
  It requires the existing `/mnt/vendor/productinfo/sprd_ss` directory on
  that real mount and **never creates** `/mnt/vendor/productinfo` or
  `sprd_ss`: missing content logs the real mount listing and exits non-zero
  without starting the proxy (fail-closed, no empty-directory fallback).
  After `/dev/trusty-ipc-dev0` exists it runs only `start vendor.prodproxy`.
  The helper never starts, stops or restarts `tsupplicant`, `gatekeeper` or
  any other service.
- `recovery/root/init.recovery.ums9230_hulk.rc` `on boot` runs
  `class_start core`, `class_start hal`, `class_start early_hal`, then
  `start vendor.sprdstorage-setup`; no rc action starts `vendor.prodproxy`
  directly. `recovery/root/init.recovery.common.rc` removes
  `mkdir /mnt/vendor/productinfo 0771 system root`, keeps
  `restorecon_recursive /vendor/lib64` unchanged (it does not cover the
  rootfs `system/lib64/prodproxy` path; recovery runs permissive SELinux and
  no policy/context change is added) and keeps the deferred `install_keyring`
  block unchanged and last. No UI, fstab, SELinux policy/context,
  `ld.config.txt`, keymint, gatekeeper or tsupplicant file is changed.

### 21.3 Library closure and per-service linker isolation

The stock binary requires `android::base::Tokenize` from `libbase.so`.
Linkage closure was audited over all 18 loaded libraries (the eight direct
`DT_NEEDED` entries and transitive dependencies, including `libc++.so`,
`liblog.so`, `libcutils.so`, `libhardware_legacy.so`, `libc.so`, `libm.so`
and `libdl.so`): no `DT_NEEDED` library is missing. Candidate `libbase.so`
files from recovery/OrangeFox, `system_a`, `product_a` and the stock ramdisk
all fail strong closure because they lack
`_ZNSt3__122__libcpp_verbose_abortEPKcz`, and the recovery `libbase.so` also
lacks `_ZN7android4base8TokenizeERKNSt3__112basic_stringIcNS1_11char_traitsIcEENS1_9allocatorIcEEEES9_`.
Stock VNDK33 `lib64/libbase.so` is the only audited candidate with
**zero strong unresolved** symbols; its only undefined symbols are 13 nonfatal weak
symbols (`__scudo_*`, `android::CallStack` hooks, `__sanitizer_cov_dump`).
It is 251,152 B, mode `0644`, SHA-256
`0504e8d6b8c362e2b3d5ee4f14e8ce719176109e01a3ac2a277af6fabbc82ed9`, exports
`android::base::Tokenize`, has SONAME `libbase.so`, `BIND_NOW`, and
`DT_NEEDED` `liblog.so`, `libc++.so`, `libc.so`, `libm.so`, `libdl.so`.

The initial Stage 2 revision placed this library at
`recovery/root/vendor/lib64/prodproxy/libbase.so`, but dm-2 mounts `/vendor`
over the recovery vendor tree during boot and hides that file; the proxy
then resolved the incompatible `/system/lib64/libbase.so` and failed with
`CANNOT LINK`. The VNDK33 library is therefore copied byte-exact to the
isolated rootfs path `recovery/root/system/lib64/prodproxy/libbase.so`
(`/system` is not hidden by dm-2 `/vendor` mounts) and loaded only by
`vendor.prodproxy` through the service-local rc environment
`setenv LD_LIBRARY_PATH /system/lib64/prodproxy:/vendor/lib64:/vendor/lib64/hw:/system/lib64`.
The legacy `recovery/root/vendor/lib64/prodproxy` directory and
`vendor/lib64/prodproxy/libbase.so` are removed, and
`tools/prepare_recovery.py`, tests, the static validator, build verification
and the GitHub workflow reject any legacy vendor path. Bionic searches
`LD_LIBRARY_PATH` before namespace/default paths, and recovery's
`ld.config.txt` routes `/vendor/bin` into the non-isolated `[vendor]`
namespace (`dir.vendor = /vendor/bin`, permitted/search paths include
`/vendor/${LIB}`, `/vendor/${LIB}/hw`, `/system/${LIB}`), matching the proven
per-service `setenv LD_LIBRARY_PATH` mechanism used by the run-15/run-16 boot
HAL. No `ld.config.txt` change is needed or made; its SHA-256 remains
`7bfbfea5b72869f089206a467515f38e5fbdc63d118749479d0d42be5ecaba18`.
There is **no global** `/system/lib64/libbase.so` replacement, no extra file
under `system/lib64/prodproxy/`, no `vendor/lib64/prodproxy/libbase.so` or
legacy directory, and only `storageproxyd_recovery.rc` may reference
`/system/lib64/prodproxy`. Recovery runs permissive SELinux; the existing
`restorecon_recursive /vendor/lib64` remains unchanged and does not cover the
new rootfs subdirectory, and no policy or file_contexts change is required.

### 21.4 Hard evidence gate and hardware pre-PIN procedure

Real prodNV must be mounted before the proxy starts; the helper refuses an
empty rootfs `/mnt/vendor/productinfo`/`sprd_ss` fallback. On a recovery
boot using `adb -s YOUR_DEVICE_SERIAL` only (never flash, never create empty
directories, never loop PIN attempts):

1. Capture `dmesg`, `/tmp/recovery.log`, logcat and Trusty log if available.
   Expect helper log tag `rmx3834-prodnv-setup` with the real prodNV mount
   (`/dev/block/mmcblk0p1`, ext4) and `started only vendor.prodproxy`. If
   missing `/mnt/vendor/productinfo/sprd_ss` is logged, stop; **do not
   create** an empty `/mnt/vendor/productinfo` or `sprd_ss` directory and do
   not start/restart services manually.
2. `STAGE2_PRE_PIN_COMMAND`:
   `adb -s YOUR_DEVICE_SERIAL shell "ps -A | grep -iE 'tsupp|storageproxy|gatekeeper|hwservicemanager'"`
   Run twice a few seconds apart. Require two stable reads with
   **unchanged PIDs** for `hwservicemanager`, `tsupplicant`, the gatekeeper HAL
   (`android.hardware.gatekeeper@1.0-service.trusty`) and **stable running
   `vendor.prodproxy`** (`sprdstorageproxyd`). If `vendor.prodproxy` is
   missing or restarting, stop before PIN.
3. `STAGE2_LINKER_CHECK_COMMAND`:
   `adb -s YOUR_DEVICE_SERIAL shell "logcat -d -v brief | grep -E 'CANNOT LINK|sprdstorageproxyd'; ps -A | grep -i sprdstorageproxyd"`
   Require **no `CANNOT LINK`** line (and no linker failure for
   `sprdstorageproxyd`) plus a stable running `vendor.prodproxy` PID. Any
   `CANNOT LINK` or `cannot locate symbol` output means stop before PIN.
4. `STAGE2_LIBBASE_MAPS_COMMAND`:
   `adb -s YOUR_DEVICE_SERIAL shell "grep -H -e /system/lib64/prodproxy/libbase.so -e /vendor/lib64/prodproxy/libbase.so /proc/[0-9]*/maps 2>/dev/null; ps -A | grep -i sprdstorageproxyd"`
   Using the stable `vendor.prodproxy` (`sprdstorageproxyd`) PID, require its
   `/proc/<pid>/maps` to map the rootfs `/system/lib64/prodproxy/libbase.so`
   and contain no legacy `/vendor/lib64/prodproxy/libbase.so`. A missing
   rootfs mapping or any legacy vendor mapping means stop before PIN.
5. `STAGE2_MOUNT_CHECK_COMMAND`:
   `adb -s YOUR_DEVICE_SERIAL shell "grep /mnt/vendor /proc/mounts; ls -ld /mnt/vendor/productinfo/sprd_ss"`
   Require `/mnt/vendor` mounted from `/dev/block/mmcblk0p1` (or a source
   resolving to it) with fstype `ext4` and an existing
   `/mnt/vendor/productinfo/sprd_ss` directory.
6. Inspect Trusty/logcat for `com.android.trusty.storage.client.tn`
   creation (`client.tn` created) or at least no TA line 330 `-13` (TN open
   timeout) error. Only after steps 2-5 pass and Trusty shows `client.tn`
   or no line 330 `-13` may you type **one PIN**. If the PIN fails, capture
   logs and classify TIPC/TAM vs auth-token vs storage/v2 vs `-13` errors;
   do not retry blindly.

### 21.5 Static verification and limitations

- `tests/test_prodnv_stage2.py` checks the exact stock binary and VNDK33
  `libbase.so` size/hash/mode/ELF magic/`Tokenize` export, sole per-service
  `libbase.so` at rootfs `system/lib64/prodproxy/libbase.so` with no global
  replacement and no legacy `vendor/lib64/prodproxy` file or directory,
  unchanged `ld.config.txt` and proxy-only `LD_LIBRARY_PATH`, exact
  two-service rc and options (disabled oneshot, no user on
  `vendor.prodproxy`, recovery seclabel, no triggers or forbidden proxies),
  fail-closed helper markers/mount/verification/start order, board/common
  invariants, removed rootfs fallback, hardware pre-PIN rootfs mapping gate
  and unchanged Stage 1 files.
- `ci/validate_static.py` adds `check_stage2_prodnv_proxy` with fail-closed
  checks for artifacts, rc, helper, scope, per-service libbase isolation,
  explicit rejection of legacy `vendor/lib64/prodproxy` and rc references,
  `prepare_recovery.py` rootfs protection, unchanged `ld.config.txt`, board
  ordering, docs/audit and build/workflow wiring;
  `tests/test_validate_static.py` adds mutation coverage for missing or
  mutated libbase, wrong mode, missing Symbol/Tokenize export, global
  libbase, legacy vendor libbase/directory/path, extra prodproxy files,
  wrong/missing/out-of-order `LD_LIBRARY_PATH`, changed ld.config and missing
  linker/maps-gate markers.
- `ci/build_orangefox.sh` adds `verify_stage2_prodnv_proxy`
  (`STAGE2_STATUS`/`STAGE2_RESULT`, summary
  `stage2_prodnv_storage_proxy`/`stage2_prodnv_storage_proxy_verify`) and
  explicitly rejects the legacy vendor prodproxy directory/file and rc path;
  `.github/workflows/build-orangefox.yml` separately verifies the prepared
  payload, rejects legacy vendor paths, records the rootfs maps gate and
  writes `STAGE2_PRODNV_PROXY_PAYLOAD_VERIFIED.txt`, including the per-service
  VNDK33 libbase hash and unchanged ld.config.
- **Hardware status:** GitHub Actions run `53059989073` built the previous
  Stage 2 payload successfully; the hardware pre-PIN gate then failed with
  `CANNOT LINK` for `Tokenize` and `vendor.prodproxy` was absent. The initial
  per-service libbase closure was hidden by dm-2 `/vendor` mounts, so this
  revision relocates it to the rootfs path and removes the legacy vendor
  path. The relocation is validated statically and by unit tests; the next
  hardware boot must confirm no `CANNOT LINK`, stable running
  `vendor.prodproxy`, rootfs `/system/lib64/prodproxy/libbase.so` mapped in
  its `/proc/<pid>/maps` with no legacy vendor mapping, Trusty `client.tn`
  creation, removal of TA line 330 `-13`, Verify status change from `3`,
  actual PIN unlock, and TWRP/OrangeFox `Update_Size`/unmount interaction
  with an early `/mnt/vendor` mount. `rpmb`, `ns` and `teens` proxies are
  intentionally not included.
