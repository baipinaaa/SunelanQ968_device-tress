LOCAL_PATH := $(call my-dir)

# Device-specific build rules for Sunelan Q968 (YQ5).

# Use the Unisoc-compatible legacy DRM backend (avoids TWRP 12.1 atomic-DRM
# black screen on this platform).
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/prebuilt/graphics_drm.cpp:bootable/recovery/minuitwrp/graphics_drm.cpp
