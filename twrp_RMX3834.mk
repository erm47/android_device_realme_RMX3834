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

# Inherit from those products. Most specific first.
$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/base.mk)

# GSI AVB keys and emulated storage support
$(call inherit-product, $(SRC_TARGET_DIR)/product/gsi_keys.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/emulated_storage.mk)

# Virtual A/B OTA support (stock is virtual A/B)
$(call inherit-product, $(SRC_TARGET_DIR)/product/virtual_ab_ota.mk)

# Inherit from RMX3834 device
$(call inherit-product, device/realme/RMX3834/device.mk)

# Inherit OrangeFox-specific settings (product context)
$(call inherit-product-if-exists, device/realme/RMX3834/fox_RMX3834.mk)

# Inherit common TWRP/OrangeFox configuration.
# PRODUCT_NAME must remain twrp_RMX3834 so OrangeFox derives FOX_DEVICE=RMX3834.
$(call inherit-product, vendor/twrp/config/common.mk)

PRODUCT_DEVICE := RMX3834
PRODUCT_NAME := twrp_RMX3834
PRODUCT_BRAND := realme
PRODUCT_MODEL := RMX3834
PRODUCT_MANUFACTURER := realme
PRODUCT_GMS_CLIENTID_BASE := android-oppo
PRODUCT_BUILD_VENDOR_BOOT_IMAGE := true

# Stock Android 15 fingerprint for RMX3834 / RE5C9F
PRODUCT_BUILD_PROP_OVERRIDES += \
    TARGET_DEVICE="RMX3834" \
    PRODUCT_MODEL="RMX3834"

BUILD_FINGERPRINT := realme/RMX3834/RE5C9F:15/AP3A.240905.015.A2/T.R4T2.1777915073:user/release-keys
