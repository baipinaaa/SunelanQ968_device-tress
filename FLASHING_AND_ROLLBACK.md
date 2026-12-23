# Q968 TWRP 刷机与回滚说明（离线阶段，暂不执行）

> 本阶段**没有**执行任何刷机；以下步骤留待后续用户确认后进行。

## 1. 前置条件与风险

- 设备为 A/B、无 `recovery_a/b` 分区，TWRP 镜像必须烧录到 **`boot`** 分区
  （recovery-as-boot），`vendor_boot` 保持原厂不动。
- 原厂 vbmeta 链为 RSA4096 签名且 `flags=0`；TWRP 使用 stock `boot.img` 内嵌
  vbmeta，boot 哈希未重签。**仅在 bootloader 已解锁（或已验证关闭 vbmeta 校验）时
  才能通过启动验证**。刷前用 `fastboot getvar unlocked` / 在线 `getprop
  ro.boot.vbmeta.device_state` 确认；若为 locked，必须先由用户确认是否解锁
  （解锁会清 userdata）。
- 若解锁状态不明，优先尝试 `fastboot boot out/twrp-q968-boot.img` 临时启动
  （不写分区），但该 LK 可能不支持 `fastboot boot`，不支持时再刷 `boot_a`。
- 全程只操作当前 slot（`boot_a`）；不要用 `--slot all`。

## 2. 刷入前备份（必须）

```bash
# 1) 备份当前 boot（含 BakaSU 内核的 boot.img 或原厂 boot_a.bin 均可恢复）
adb -s C65GA202401048747 exec-out su -c 'dd if=/dev/block/by-name/boot_a' > boot_a_backup.img
sha256sum boot_a_backup.img

# 2) 保存原厂 vbmeta 相关镜像与分区表（只读）
adb -s C65GA202401048747 exec-out su -c 'cat /proc/partitions' > partitions_before.txt
```

项目内已有原厂 `boot_a.bin` 副本（`twrp/stock/`）及项目根 `boot.img`；
回滚可刷回 `boot_a.bin`（恢复 stock 内核）或 `boot.img`（恢复当前 BakaSU 内核）。

## 3. 检查云端构建产物（本地只静态校验，不编译）

从 GitHub Actions 下载 artifact `twrp-q968-recovery-<run>.zip` 后：

```bash
unzip twrp-q968-recovery-*.zip
sha256sum -c twrp-q968-boot.img.sha256
python3 twrp/build/extract_boot.py --boot twrp-q968-boot.img --inspect
```

确认：
- size = 67,108,864（64 MiB），header v4，kernel_size = 31,506,944，
  kernel md5 `dbb20ea44324ec8f918e5107ef16fb14`；
- ramdisk 为 TWRP 编译产物（非原厂 1,471,146 B generic ramdisk）；
- footer `orig_size == vbmeta_offset`，vbmeta sha256 前缀 `0918e8ab96dd8043`。

## 4. 刷入（用户确认后）

```bash
# 进入 fastboot（当前启动模式）
adb -s C65GA202401048747 reboot bootloader
# 或确保 fastboot 能看到设备
fastboot devices

# 优先临时启动，不写分区（若 LK 不支持会失败，不影响设备）
fastboot boot twrp-q968-boot.img

# 临时启动不可用时的正式刷写（当前 slot boot_a）
fastboot flash boot twrp-q968-boot.img
fastboot reboot recovery
```

首次启动请检查：TWRP 界面显示/触摸、`adb shell` 是否可用、
`/dev/block/by-name` 分区、`mount` 逻辑分区、备份 boot、FBE 解密或仅 format data。

## 5. 回滚

```bash
# 回到原厂内核/原厂 boot
fastboot flash boot twrp/stock/boot_a.bin
# 或回到当前 BakaSU 内核
fastboot flash boot boot.img
fastboot reboot
```

若因 vbmeta 校验无法启动（fastboot 仍可进入）：可刷回原厂 `boot` 后正常启动；
不要随意擦除 `misc` 的 offset 2032+ A/B metadata 区域。
