# RMX3834 OrangeFox recovery overlay audit

Target: Realme Note 50 (`RMX3834` / board `ums9230_hulk`), OrangeFox `fox_12.1` (R12.0).

This document records the provenance and rationale for every file under
`recovery/root/`, the decision for `issue_atomic/graphics_drm.cpp`, and the
verification actually performed. It is intentionally outside `recovery/root/`
so it is not merged into the recovery ramdisk.

## 1. Scope and constraints observed

- Owned paths only: `recovery/**` and `issue_atomic/**`.
- No makefiles, README, `prebuilt/`, `tests/`, `tools/`, or `.github/` files
  were modified. No git repository was created.
- The stock dump was treated as read-only. No files were downloaded.
- Scratch work for this revision lived under
  `/tmp/rmx3834/rmx3834-usb-work/` and was removed after the merge smoke
  test. The `/opt/rmx3834` external disk was used only for minimal
  inspection, not for scratch or test temp files.
- `issue_atomic/` is intentionally left empty; see section 6.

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

Stock `vendor_boot_a` bootconfig (57 B) contains exactly:

```text
androidboot.hardware=ums9230_hulk
androidboot.dtbo_idx=0
```

Therefore OrangeFox `init.rc`'s `import /init.recovery.${ro.hardware}.rc`
resolves to `/init.recovery.ums9230_hulk.rc` on this stock bootconfig.

## 3. Overlay inventory

`recovery/root/` contains **36 files, 2,555,949 bytes**:

- 14 curated configuration/rc/VINTF files (34,469 B)
- 22 stock closure binaries (2,521,480 B)
  (22 binaries + 34,469 = 2,555,949 bytes total)

No other files are overlaid. In particular, the 14 stock closure files already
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

Device-pending (not tested on a physical RMX3834):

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

Result: **PASS** — `Summary: 52 passed, 0 failed, 1 warning(s)` (the warning is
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

Result: **19 tests, OK** (5.998 s), including full stock CPIO merge counts
and LZ4 stock fixture decode. Test temp data was overridden to `/tmp/rmx3834`
so no scratch or pycache was written under `/opt/rmx3834` or the device
tree.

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

The temporary smoke root, manifests, test temp dir, `/tmp` CPIO/root
extractions and symlink were deleted after verification; no scratch files
remain under `/tmp/rmx3834/rmx3834-usb-work/`, and `/opt/rmx3834` was not
used for writes.

## 9. Next rebuilt image: evidence to collect

No physical RMX3834 run has validated this USB change yet. On the next built
`vendor_boot`/recovery ramdisk, collect from a boot that reaches recovery or
from serial/`pstore`/last-kmsg if it still stalls:

- `ls /sys/class/udc` — confirm the actual controller name; stock props use
  `musb-hdrc.0.auto` (`getprop sys.usb.controller`). If UDC write fails with
  `-19`/`No such device`, compare this list before changing anything.
- `getprop sys.usb.configfs` (`1`), `sys.usb.config` (`adb` on debug builds),
  `sys.usb.ffs.ready` (`1` after adbd/fastbootd opens functionfs) and
  `sys.usb.state`.
- Existence and contents of `/config/usb_gadget/g1/UDC` (bound controller),
  `/config/usb_gadget/g1/idVendor` (`0x18d1`), `idProduct` (`0xd001` ADB /
  `0x4ee0` fastboot), `configs/b.1/f1` symlink target (`ffs.adb` or
  `ffs.fastboot`) and `/dev/usb-ffs/adb/ep0` permissions.
- Init/kmsg logs around `init`: absence of `failed to start g1`, `Unable to
  write ... UDC`, repeated configfs property-trigger loops, or symlink
  `File exists` on the first bind. Benign expected noise: duplicate
  functionfs mounts from OrangeFox `on fs` (already mounted in `on init`,
  matching stock layout) and OrangeFox's remaining legacy `configfs=0`
  branches before `on boot`.
- Host side: USB enumeration as `18d1:d001` for ADB/sideload (`adb devices`
  shows recovery) and `18d1:4ee0` for fastboot (`fastboot devices`).
- Only after USB/ADB is reachable: capture DRM/minui logs (`Using drm
  graphics.` vs `Using fbdev graphics.`) before changing
  `graphics_drm.cpp` or display properties; `issue_atomic/` remains empty.
