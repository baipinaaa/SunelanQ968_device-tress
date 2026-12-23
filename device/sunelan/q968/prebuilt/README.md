# Prebuilt vendor_boot recovery inputs

Q968 is an Android 13 GKI device: the stock `boot` partition (GKI kernel + generic
first-stage ramdisk) stays untouched and TWRP is built as the `vendor_boot` ramdisk.

This directory contains:

- `dtb`: stock `vendor_boot` DTB blob (160,163 bytes, extracted from
  `twrp/stock/vendor_boot_a.bin` at offset 23,310,336; identical to
  `recon/raw/dtb_vendor.dtb`).
- `vendor_boot_vbmeta.bin`: stock `vendor_boot` embedded AVB0 vbmeta (2,240 bytes,
  extracted from `twrp/stock/vendor_boot_a.bin` at offset 23,478,272). Used by
  `build/pack_vendor_boot.py` to append the unmodified stock vbmeta + AVBf footer.

The stock vendor ramdisk first-stage files and 157 kernel modules are in
`../recovery/root/first_stage_ramdisk/` and `../recovery/root/lib/modules/`.

`prebuilt/Image` is no longer used: the workflow builds `vendorbootimage` with
`TARGET_NO_KERNEL := true` and keeps the stock boot image unchanged.
