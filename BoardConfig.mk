#
# Copyright (C) 2022 The TWRP Open Source Project
# Copyright (C) 2026 The OrangeFox Recovery Project
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#

DEVICE_PATH := device/realme/RMX3834

# Build flags for a minimal fox_12.1 manifest
BUILD_BROKEN_DUP_RULES := true
ALLOW_MISSING_DEPENDENCIES := true

# Architecture (Unisoc UMS9230 / Tiger T612, arm64 + arm secondary)
TARGET_ARCH := arm64
TARGET_ARCH_VARIANT := armv8-a
TARGET_CPU_ABI := arm64-v8a
TARGET_CPU_ABI2 :=
TARGET_CPU_VARIANT := generic
TARGET_CPU_VARIANT_RUNTIME := cortex-a75

TARGET_2ND_ARCH := arm
TARGET_2ND_ARCH_VARIANT := armv7-a-neon
TARGET_2ND_CPU_ABI := armeabi-v7a
TARGET_2ND_CPU_ABI2 := armeabi
TARGET_2ND_CPU_VARIANT := generic
TARGET_2ND_CPU_VARIANT_RUNTIME := cortex-a55

TARGET_IS_64_BIT := true
TARGET_USES_64_BIT_BINDER := true
TARGET_SUPPORTS_64_BIT_APPS := true

# Platform / bootloader identity (stock Android 15 baseline)
TARGET_BOOTLOADER_BOARD_NAME := ums9230_hulk
TARGET_BOARD_PLATFORM := ums9230
TARGET_OTA_ASSERT_DEVICE := RMX3834
TARGET_NO_BOOTLOADER := true
ENABLE_CPUSETS := true
ENABLE_SCHEDBOOST := true

# A/B and dynamic partitions (stock: virtual A/B, metadata v10.2, 2 slots)
AB_OTA_UPDATER := true
AB_OTA_PARTITIONS += \
    boot \
    dtbo \
    init_boot \
    odm \
    product \
    system \
    system_ext \
    vbmeta \
    vbmeta_odm \
    vbmeta_product \
    vbmeta_system \
    vbmeta_system_ext \
    vbmeta_vendor \
    vendor \
    vendor_boot \
    vendor_dlkm

# Recovery-mode build shape: vendor_boot (header v4) only for the recovery
# product; future full-ROM products branch to a kernel-backed build.
ifeq ($(TARGET_PRODUCT),twrp_RMX3834)
    TARGET_NO_KERNEL := true
else
    # Future crDroid Android 17 full-ROM product: kernel-backed build.
    # Provisioning $(PRODUCT_OUT)/kernel from prebuilt/kernel stays deferred.
    TARGET_NO_KERNEL := false
endif
BOARD_VENDOR_BOOTIMAGE_PARTITION_SIZE := 104857600

# Partition sizes reserved for future full-ROM reuse (verified from stock
# partition.xml: boot 64 MiB, init_boot 8 MiB, dtbo 8 MiB).
BOARD_BOOTIMAGE_PARTITION_SIZE := 67108864
BOARD_INIT_BOOT_IMAGE_PARTITION_SIZE := 8388608
BOARD_DTBOIMG_PARTITION_SIZE := 8388608

# Boot header v4 (locked against stock vendor_boot_a)
BOARD_BOOT_HEADER_VERSION := 4
BOARD_KERNEL_PAGESIZE := 4096
BOARD_USES_GENERIC_KERNEL_IMAGE := true
BOARD_EXCLUDE_KERNEL_FROM_RECOVERY_IMAGE := true
BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT := true
BOARD_INCLUDE_RECOVERY_RAMDISK_IN_VENDOR_BOOT := true
BOARD_RAMDISK_USE_LZ4 := true
BOARD_INCLUDE_DTB_IN_BOOTIMG := true

BOARD_KERNEL_BASE := 0x00000000
BOARD_KERNEL_OFFSET := 0x00008000
BOARD_RAMDISK_OFFSET := 0x05400000
BOARD_TAGS_OFFSET := 0x00000100
BOARD_DTB_OFFSET := 0x01f00000

# AOSP 12.1's vendor_boot rule passes --base/--pagesize/--vendor_cmdline/--dtb/
# --vendor_bootconfig, but not --header_version or the load offsets, so pass
# them here. Without --header_version 4, mkbootimg rejects the RECOVERY
# fragment arguments (--ramdisk_type/--ramdisk_name/--vendor_ramdisk_fragment).
BOARD_MKBOOTIMG_ARGS += --header_version $(BOARD_BOOT_HEADER_VERSION)
BOARD_MKBOOTIMG_ARGS += --kernel_offset $(BOARD_KERNEL_OFFSET)
BOARD_MKBOOTIMG_ARGS += --ramdisk_offset $(BOARD_RAMDISK_OFFSET)
BOARD_MKBOOTIMG_ARGS += --tags_offset $(BOARD_TAGS_OFFSET)
BOARD_MKBOOTIMG_ARGS += --dtb_offset $(BOARD_DTB_OFFSET)

# LK merges vendor_boot v4 cmdline tokens into DTB /chosen bootargs and skips
# any vendor token whose key (text before '=') already exists there. Stock DTB
# bootargs already set console=ttyS1,921600n8 and loglevel=1, so loglevel=7
# would be skipped. ignore_loglevel is new, so LK appends it and the kernel
# logs everything for diagnostics.
BOARD_KERNEL_CMDLINE := console=ttyS1,115200n8 ignore_loglevel
BOARD_BOOTCONFIG := androidboot.hardware=ums9230_hulk androidboot.dtbo_idx=0
BOARD_PREBUILT_DTBIMAGE_DIR := $(DEVICE_PATH)/prebuilt/dtb

# Super partition / AOSP 12.1 dynamic group metadata
# Stock super is 8,388,608,000 bytes with group_unisoc_a; the group size
# leaves 4 MiB for super metadata. system_dlkm is intentionally excluded on
# fox_12.1 because AOSP 12.1 rejects it in super partition lists.
BOARD_SUPER_PARTITION_SIZE := 8388608000
BOARD_SUPER_PARTITION_GROUPS := group_unisoc_a
BOARD_GROUP_UNISOC_A_PARTITION_LIST := system system_ext vendor odm product vendor_dlkm
BOARD_GROUP_UNISOC_A_SIZE := 8384413696

# Filesystems / copy-out paths (stock erofs/f2fs + metadata encryption)
BOARD_HAS_LARGE_FILESYSTEM := true
BOARD_FLASH_BLOCK_SIZE := 262144
BOARD_USES_METADATA_PARTITION := true
TARGET_USERIMAGES_USE_EXT4 := true
TARGET_USERIMAGES_USE_F2FS := true
TARGET_USES_MKE2FS := true
BOARD_USERDATAIMAGE_FILE_SYSTEM_TYPE := f2fs
BOARD_SYSTEMIMAGE_FILE_SYSTEM_TYPE := erofs
BOARD_SYSTEM_EXTIMAGE_FILE_SYSTEM_TYPE := erofs
BOARD_VENDORIMAGE_FILE_SYSTEM_TYPE := erofs
BOARD_PRODUCTIMAGE_FILE_SYSTEM_TYPE := erofs
BOARD_ODMIMAGE_FILE_SYSTEM_TYPE := erofs
BOARD_VENDOR_DLKMIMAGE_FILE_SYSTEM_TYPE := erofs
BOARD_SYSTEM_DLKMIMAGE_FILE_SYSTEM_TYPE := erofs
BOARD_USES_VENDOR_DLKM := true
TARGET_COPY_OUT_SYSTEM := system
TARGET_COPY_OUT_SYSTEM_EXT := system_ext
TARGET_COPY_OUT_VENDOR := vendor
TARGET_COPY_OUT_PRODUCT := product
TARGET_COPY_OUT_ODM := odm
TARGET_COPY_OUT_VENDOR_DLKM := vendor_dlkm
TARGET_COPY_OUT_SYSTEM_DLKM := system_dlkm

# System properties
TARGET_SYSTEM_PROP := $(DEVICE_PATH)/system.prop

# Recovery entry points driven by the device tree overlay and stock merge.
TARGET_NO_RECOVERY := true
TW_HAS_NO_RECOVERY_PARTITION := true
TARGET_RECOVERY_PIXEL_FORMAT := "RGBX_8888"
# Recursive assignment (=), not :=: envsetup.mk defines
# TARGET_RECOVERY_ROOT_OUT after including BoardConfig.mk, so it must be
# expanded when the recipe runs. A := assignment made it empty at parse time.
# AOSP 12.1 mkbootfs takes modes from fs_config(), whose built-in android_files
# table has no sbin rule, leaving /sbin regular files at 0644 in the recovery
# CPIO. Append the binary fs_config_files entry for sbin/* (0755, uid/gid 0)
# before the ramdisk fragment is packed so those files keep mode 0755.
BOARD_RECOVERY_IMAGE_PREPARE = $(DEVICE_PATH)/tools/prepare_recovery.sh $(TARGET_RECOVERY_ROOT_OUT) && mkdir -p $(TARGET_OUT)/etc && printf '\030\000\355\001\000\000\000\000\000\000\000\000\000\000\000\000sbin/*\000\000' >> $(TARGET_OUT)/etc/fs_config_files
TARGET_RECOVERY_FSTAB := $(DEVICE_PATH)/recovery/root/system/etc/recovery.fstab
TARGET_RECOVERY_FLAGS := $(DEVICE_PATH)/recovery/root/system/etc/twrp.flags

# Verified boot: stock private keys are unavailable, so the AOSP test key is
# used as a build-time placeholder. Device acceptance/flashing behavior is
# unverified; see NOTICE. Both vendor_boot key variable spellings are set
# consistently because AOSP 12.1 references both in the image rules.
BOARD_AVB_ENABLE := true
BOARD_AVB_ALGORITHM := SHA256_RSA4096
BOARD_AVB_KEY_PATH := external/avb/test/data/testkey_rsa4096.pem
BOARD_AVB_VENDOR_BOOT_ALGORITHM := SHA256_RSA4096
BOARD_AVB_VENDOR_BOOT_KEY_PATH := external/avb/test/data/testkey_rsa4096.pem
BOARD_AVB_VENDOR_BOOTIMAGE_KEY_PATH := external/avb/test/data/testkey_rsa4096.pem
BOARD_AVB_ROLLBACK_INDEX := 0
BOARD_AVB_VENDOR_BOOT_ROLLBACK_INDEX := 0
BOARD_AVB_VENDOR_BOOT_ROLLBACK_INDEX_LOCATION := 0

# TWRP / OrangeFox recovery configuration.
# Screen size/density follow the expected 720x1600 panel and stock density
# 320; brightness path/max and touch behavior still need on-device checks.
TARGET_SCREEN_DENSITY := 320
TW_THEME := portrait_hdpi
TW_USE_TOOLBOX := true
TW_INCLUDE_REPACKTOOLS := true
TW_INCLUDE_RESETPROP := true
TW_INCLUDE_LIBRESETPROP := true
TW_EXCLUDE_TWRPAPP := true
TW_EXCLUDE_APEX := true
TW_EXCLUDE_NANO := true
TW_INCLUDE_CRYPTO := true
TW_INCLUDE_CRYPTO_FBE := true
TW_USE_FSCRYPT_POLICY := 2
TW_INCLUDE_FBE_METADATA_DECRYPT := true
TW_BRIGHTNESS_PATH := "/sys/class/backlight/sprd_backlight/brightness"
TW_MAX_BRIGHTNESS := 4095
TW_DEFAULT_BRIGHTNESS := 1024
TW_INPUT_BLACKLIST := "hbtp_vm"
TWRP_INCLUDE_LOGCAT := true
TARGET_USES_LOGD := true

# Recovery lacks a registered android.hardware.health@2.0 IHealth, so use
# legacy direct battery sysfs reads (/sys/class/power_supply/battery).
# Do not set TW_CUSTOM_BATTERY_PATH: sc27xx-fgu reports tenths of a percent.
TW_USE_LEGACY_BATTERY_SERVICES := true

# OrangeFox-specific settings live in fox_RMX3834.mk; include them here so
# build config dumps (used by OrangeFox_A12.sh) see them consistently.
include $(DEVICE_PATH)/fox_RMX3834.mk
