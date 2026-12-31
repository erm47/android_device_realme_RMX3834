#
#	This file is part of the OrangeFox Recovery Project
#	Copyright (C) 2026 The OrangeFox Recovery Project
#
#	OrangeFox-specific settings for RMX3834.
#	Included by twrp_RMX3834.mk (via inherit-product-if-exists) when
#	building the product, and by BoardConfig.mk for config visibility.
#	OrangeFox is distinguished by the bootable/recovery + vendor/twrp
#	sources, not by PRODUCT_NAME: do not alter PRODUCT_NAME here so
#	OrangeFox keeps deriving FOX_DEVICE=RMX3834 from twrp_RMX3834.
#

# Display geometry: expected 720x1600 panel, stock density 320.
# These values are consistent with the stock panel/DTBO data but are not
# confirmed on physical hardware yet.
OF_SCREEN_W := 720
OF_SCREEN_H := 1600
OF_STATUS_H := 72
OF_STATUS_INDENT_LEFT := 48
OF_STATUS_INDENT_RIGHT := 48
OF_CLOCK_POS := 2
OF_ALLOW_DISABLE_NAVBAR := 0
OF_HIDE_NOTCH := 1

# Conservative recovery behavior for a non-Xiaomi virtual A/B device.
OF_DONT_PATCH_ENCRYPTED_DEVICE := 1
OF_NO_TREBLE_COMPATIBILITY_CHECK := 1
OF_QUICK_BACKUP_LIST := /boot;/data;/vendor_boot;
OF_OPTIONS_LIST_NUM := 8

# Flashlight: RMX3834 has no LED-class torch node. The SPRD flash test node
# accepts raw "0x0012\n" (on) and "0x0013\n" (off); tools/patch_flashlight.py
# teaches upstream gui/action.cpp to use it via of_fl_path_1/of_flash_on.
OF_FLASHLIGHT_ENABLE := 1
OF_FL_PATH1 := /sys/devices/virtual/misc/sprd_flash/test
