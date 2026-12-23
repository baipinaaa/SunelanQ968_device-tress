# Inherit from those products. Most specific first.
$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/aosp_base.mk)

# Inherit TWRP common configuration.
$(call inherit-product, vendor/twrp/config/common.mk)

# Inherit from Q968 device.
$(call inherit-product, device/sunelan/q968/device.mk)

PRODUCT_DEVICE := q968
PRODUCT_NAME := twrp_q968
PRODUCT_BRAND := Sunelan
PRODUCT_MODEL := Q968
PRODUCT_MANUFACTURER := FIH

PRODUCT_BUILD_PROP_OVERRIDES += \
    PRIVATE_BUILD_DESC="YQ5_10CN_FIH-user 13 TP1A.220624.014 10CN_0_480 release-keys"

BUILD_FINGERPRINT := Sunelan/YQ5_10CN_FIH/YQ5:13/TP1A.220624.014/10CN_0_480:user/release-keys
