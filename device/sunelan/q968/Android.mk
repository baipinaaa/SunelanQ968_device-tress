LOCAL_PATH := $(call my-dir)

# Device-specific build rules for Sunelan Q968 (YQ5).
# The Unisoc-compatible graphics_drm.cpp is applied by the GitHub Actions
# workflow before building (cannot assign PRODUCT_COPY_FILES in Android.mk).
