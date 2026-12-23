# Product makefile for Sunelan Q968 (YQ5 / Unisoc UMS9620)

LOCAL_PATH := device/sunelan/q968

# TWRP minimal manifest twrp-12.1 ships system SDK 32; keep build shipping level <=32
PRODUCT_SHIPPING_API_LEVEL := 32
PRODUCT_CHARACTERISTICS := default

PRODUCT_USE_DYNAMIC_PARTITIONS := true
PRODUCT_BUILD_SUPER_PARTITION := false
PRODUCT_PROPERTY_OVERRIDES += ro.twrp.vendor_boot=true
AB_OTA_PARTITIONS := \
    boot \
    dtbo \
    system \
    system_ext \
    vendor \
    product \
    odm \
    vendor_boot \
    vendor_dlkm \
    vbmeta \
    vbmeta_system \
    vbmeta_vendor \
    vbmeta_odm \
    vbmeta_product \
    vbmeta_system_ext

# Recovery fstab, TWRP flags and device init/ueventd overrides
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/recovery.fstab:$(TARGET_COPY_OUT_RECOVERY)/root/system/etc/recovery.fstab \
    $(LOCAL_PATH)/twrp.flags:$(TARGET_COPY_OUT_RECOVERY)/root/system/etc/twrp.flags \
    $(LOCAL_PATH)/recovery/root/init.recovery.common.rc:$(TARGET_COPY_OUT_RECOVERY)/root/init.recovery.common.rc \
    $(LOCAL_PATH)/recovery/root/init.recovery.YQ5.rc:$(TARGET_COPY_OUT_RECOVERY)/root/init.recovery.YQ5.rc \
    $(LOCAL_PATH)/recovery/root/ueventd.YQ5.rc:$(TARGET_COPY_OUT_RECOVERY)/root/ueventd.YQ5.rc \
    $(LOCAL_PATH)/recovery/root/prop.default:$(TARGET_COPY_OUT_RECOVERY)/root/prop.default

PRODUCT_SOONG_NAMESPACES += $(LOCAL_PATH)

# Stock vendor prebuilts required for TEE / KeyMint / Gatekeeper decryption
# are listed in vendor-prebuilt.mk (prepared in the S2-2 packaging step).
-include $(LOCAL_PATH)/vendor-prebuilt.mk
