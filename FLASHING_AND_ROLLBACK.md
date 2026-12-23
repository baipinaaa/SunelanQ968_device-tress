# Q968 TWRP 刷机与回滚说明（vendor_boot recovery，暂不执行）

> 本阶段**没有**执行任何刷机；以下步骤留待后续用户确认后进行。

## 1. 前置条件与风险

- 设备为 A/B、无 `recovery_a/b` 分区，且为 Android 13 GKI：**stock `boot` 分区
  （GKI 内核 + generic first-stage ramdisk）保持不动，TWRP 镜像刷入 `vendor_boot`
  分区**（`vendor_boot` recovery ramdisk 方案）。
- 原厂 vbmeta 链为 RSA4096 签名且 `flags=0`；TWRP 使用 stock `vendor_boot` 内嵌
  vbmeta（`prebuilt/vendor_boot_vbmeta.bin`），vendor_boot ramdisk 哈希未重签。
  **仅在 bootloader 已解锁（或已验证关闭 vbmeta 校验）时才能通过启动验证**。
  刷前用 `fastboot getvar unlocked` / 在线 `getprop ro.boot.vbmeta.device_state`
  确认；若为 locked，必须先由用户确认是否解锁（解锁会清 userdata）。
- 若当前 `boot` 分区已被此前失败的 recovery-as-boot 镜像替换，**必须先把 `boot`
  刷回原厂 `boot_a.bin`（或项目根 `boot.img`，其 ramdisk 同为 stock generic
  first-stage ramdisk）**，再刷新的 `vendor_boot` 镜像；否则 first-stage init
  仍是错误的 TWRP ramdisk，会继续卡第一屏。
- 全程只操作当前 slot（`boot_a` / `vendor_boot_a`）；不要用 `--slot all`。
- 不要随意擦除 `misc` 的 offset 2032+ A/B metadata 区域。

## 2. 刷入前备份（必须）

```bash
# 1) 备份当前 boot 与 vendor_boot（当前 slot）
adb -s C65GA202401048747 exec-out su -c 'dd if=/dev/block/by-name/boot_a' > boot_a_backup.img
adb -s C65GA202401048747 exec-out su -c 'dd if=/dev/block/by-name/vendor_boot_a' > vendor_boot_a_backup.img
sha256sum boot_a_backup.img vendor_boot_a_backup.img

# 2) 保存分区表（只读）
adb -s C65GA202401048747 exec-out su -c 'cat /proc/partitions' > partitions_before.txt
```

项目根已有原厂 `boot_a.bin`，`twrp/stock/` 有原厂 `vendor_boot_a.bin` 及项目根
`boot.img`；回滚可刷回 `twrp/stock/vendor_boot_a.bin` 与项目根 `boot_a.bin`。

## 3. 检查云端构建产物（本地只静态校验，不编译）

从 GitHub Actions 下载 artifact `twrp-q968-vendor-boot-<run>.zip` 后：

```bash
unzip twrp-q968-vendor-boot-*.zip
sha256sum -c twrp-q968-vendor_boot.img.sha256
python3 twrp/build/pack_vendor_boot.py \
  --built-vendor-boot twrp-q968-vendor_boot-raw.img \
  --vbmeta twrp/device/sunelan/q968/prebuilt/vendor_boot_vbmeta.bin \
  --dtb twrp/device/sunelan/q968/prebuilt/dtb \
  --output twrp/out/check-vendor_boot.img \
  --part-size 104857600
```

确认：
- size = 104,857,600（100 MiB），header v4，page 4096；
- `kernel_addr=0x8000`、`ramdisk_addr=0x5400000`、`tags_addr=0x100`、
  `dtb_addr=0x1f00000`，cmdline 为 `console=ttyS1,115200n8 buildvariant=user`；
- ramdisk 为 TWRP 编译产物（lz4 legacy），含 `/system/bin/recovery`、
  `first_stage_ramdisk/fstab.YQ5`、`/lib/modules` 157 个 `.ko`；
- DTB 与 stock `twrp/device/sunelan/q968/prebuilt/dtb` 一致（160,163 B）；
- footer `orig_size == vbmeta_offset`，vbmeta 为 stock `vendor_boot` 的 2240 B。

## 4. 刷入（用户确认后）

```bash
# 先确保 boot 已恢复为原厂 GKI boot（如果之前刷过失败的 boot 镜像）
fastboot flash boot boot_a.bin

# 刷入 TWRP vendor_boot（当前 slot vendor_boot_a）
fastboot flash vendor_boot twrp-q968-vendor_boot.img

# 进入 recovery（按 LK 支持情况选一种；不要期待普通重启自动进 TWRP）
fastboot reboot recovery
# 或：adb reboot recovery
# 或：关机后按音量上+电源（由 LK keypad 触发 misc BCB）
```

首次启动请检查：TWRP 界面显示/触摸、`adb shell` 是否可用、
`/dev/block/by-name` 分区、`mount` 逻辑分区、备份 boot、FBE 解密或仅 format data。
注意：刷入 vendor_boot 后，正常开机仍由 stock boot 的 generic first-stage init
挂载 system 并运行系统 init；TWRP 仅在 recovery 触发时运行。

## 5. 回滚

```bash
# 回到原厂 vendor_boot 与原厂 boot
fastboot flash vendor_boot twrp/stock/vendor_boot_a.bin
fastboot flash boot boot_a.bin
# 或 boot 回到 BakaSU 内核（其 ramdisk 仍是 stock generic first-stage ramdisk）
fastboot flash boot boot.img
fastboot reboot
```

若因 vbmeta 校验无法启动（fastboot 仍可进入）：可刷回原厂 `vendor_boot` 与 `boot`
后正常启动；不要随意擦除 `misc` 的 offset 2032+ A/B metadata 区域。
