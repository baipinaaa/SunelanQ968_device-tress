# Sunelan Q968 (YQ5 / Unisoc UMS9620) TWRP 移植分析汇总

设备标识：`Q968` / `YQ5_10CN_FIH` / Android 13 / GKI `5.4.210-android12-9-g96901d45d5a5-ab50`
（`ums9620` 平台，实际基线为 `ums9157` 的 `qogirn6pro` 设备树）。

## 输入与约束

- 内核输入：项目根 `boot.img`（BakaSU 内核，boot header v4，kernel 31,506,944 B，
  md5 `dbb20ea44324ec8f918e5107ef16fb14`，内嵌 stock vbmeta 2304 B）。
- 原厂取证：E 盘 BF 目录只读；小件已复制到 `twrp/stock/`（27 项 + `SHA256SUMS.txt`），
  `super.bin` 未整拷，直接解析 LP metadata 导出 A 槽逻辑分区镜像。
- 编译策略：**仅 GitHub Actions 云端编译**，本地不编译、不刷机。

## S0 解包结果

- super LP 元数据：block 4096、12 个分区（A 槽 6 个 extent）、分组 `group_unisoc_a/b`
  大小 5,867,831,296；导出镜像位于 `twrp/extract/super/`：
  `vendor_a.img` 516,657,152 B、`odm_a.img` 237,281,280 B、`product_a.img` 163,180,544 B、
  `system_ext_a.img` 276,586,496 B、`vendor_dlkm_a.img` 7,958,528 B。
- 逻辑分区文件系统均为 **EROFS（LZ4_0PADDING）**；自研只读读取器
  `twrp/tools/erofs.py` 解包至 `twrp/extract/{vendor,odm,product,system_ext,vendor_dlkm}/`；
  `twrp/tools/lp_extract.py` 的 system_keys 从 system_a EROFS 读取关键文件到
  `twrp/extract/system_keys/`（391 文件）。
- `vendor_ramdisk.cpio` 完整解包到 `twrp/extract/vendor_ramdisk/`（676 条目，157 个 `.ko`），
  其中 `modules.load.recovery` 已复制为设备树 `modules.load.recovery`。

## S1 关键结论（报告见 `twrp/logs/`）

- **S1-1 AVB**：`twrp/logs/S1-1_avb.md`
  - 所有 vbmeta 为 AVB0 v1.0、RSA4096、flags=0；`boot_a`/`boot.img` 内嵌未改签的
    stock vbmeta（sha256 前缀 `0918e8ab96dd8043`）；`vbmeta_a` 通过 chain descriptor
    链式校验 boot/vendor_boot/dtbo 等 12 个分区。
  - `uboot_log.bin` 捕获时设备锁定，但当前设备运行 BakaSU 内核（与 stock kernel 不同）
    且可启动，说明实际已绕过/解锁验证；真机验证前仍需在线确认
    `ro.boot.vbmeta.device_state`。
- **S1-2 启动机制**：`twrp/logs/S1-2_recovery_boot.md`
  - 初始分析曾按“无 recovery 分区 → recovery-as-boot 替换 boot”实现；真机验证
    （run 8 `twrp-q968-boot.img`）卡第一屏自动重启，且 TWRP 未加载 vendor_boot
    的显示/触摸模块。Android 13 GKI 的正确方案是 **recovery-in-vendor_boot**：
    stock `boot`（GKI 内核 + generic first-stage ramdisk）保持不动，TWRP 资源
    作为 vendor_boot ramdisk 构建（`BOARD_USES_GENERIC_KERNEL_IMAGE=true`、
    `BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT=true`、
    `TW_LOAD_VENDOR_BOOT_MODULES=true`），并刷入 `vendor_boot` 分区。
  - 触发：`adb reboot recovery`/`fastboot reboot recovery`/misc BCB `boot-recovery`；
    物理按键也可由 LK keypad 触发。解锁后 `fastboot flash vendor_boot` 刷入；
    回滚刷原厂 `vendor_boot_a.bin` 与原厂 `boot_a.bin`。
- **S1-3 原厂配置**：`twrp/logs/S1-3_stock_config.md`
- **S1-4 显示/触摸**：`twrp/logs/S1-4_display_touch.md`
  - 面板 NT36672E（1080x2400 DSC，备用 TD4320 1080x2340），`hyn_ts` 触摸
    （I2C 0x15，reset GPIO14，irq GPIO13），背光 `sprd,qogirn6pro-backlight`，
    DRM/minui 后端；density 采用 480。
- **S1-5 加密**：`twrp/logs/S1-5_encryption.md`
  - Android 13 FBE fscrypt v2 + inlinecrypt + metadata；`/metadata` 先挂载；
    KeyMint AIDL 2.0 + Gatekeeper 1.0 over Trusty；无 Weaver/HIDL Keymaster。
- **S1-6 内核 config**：`twrp/logs/S1-6_kernel_config.md`
  - 现成内核已含 DM/FBE/EROFS LZ4/f2fs/ext4/USB configfs/Trusty/RPMB/DRM/input/SELinux；
    `CONFIG_FB=n`、`CONFIG_DRM_FBDEV_EMULATION=n`；无需改内核 config。

## S2 设备树与打包

- 设备树：`twrp/device/sunelan/q968/`
  - `BoardConfig.mk`、`device.mk`、`twrp_q968.mk`、`AndroidProducts.mk`、`Android.mk`
  - `recovery.fstab`、`twrp.flags`、`recovery/root/{init.recovery.YQ5.rc,ueventd.YQ5.rc,prop.default}`
  - `recovery/root/first_stage_ramdisk/`（stock fstab.YQ5 与首阶段文件，symlink 以普通文件副本保存）
  - `recovery/root/lib/modules/`（stock vendor_ramdisk 157 个 .ko + modules.load.recovery 等）
  - `prebuilt/dtb`（stock vendor_boot DTB 160,163 B）、`prebuilt/vendor_boot_vbmeta.bin`
    （stock vendor_boot 内嵌 vbmeta 2240 B）
  - `prebuilt/vendor/`（TEE/KeyMint/Gatekeeper 5 个二进制 + 12 个库 + 3 个 VINTF xml，
    合计约 1.4 MB，清单 `vendor-prebuilt.sha256`）与自动生成的 `vendor-prebuilt.mk`
- 脚本：`twrp/build/`
  - `extract_boot.py`：解析 boot v4、提取 kernel/ramdisk/vbmeta
  - `pack_vendor_boot.py`：解析/校验编译出的 vendor_boot v4，追加 stock vbmeta 与
    AVBf footer，填充 104,857,600 B
  - `pack_recovery.py`：旧 recovery-as-boot 打包脚本（已废弃，仅保留取证/参考）
  - `vendor_prebuilt.py`：生成 `prebuilt/vendor` 与 `vendor-prebuilt.mk`
  - 说明与 vbmeta/刷机风险：`twrp/build/README.md`
- 设备树权限：`prebuilt/vendor/bin/*` 需 0755（Windows 文件系统可能丢失可执行位，
  workflow 构建前已 `chmod +x`）。

## S3 云端构建

- workflow：`twrp/.github/workflows/build-twrp.yml`（仓库根即 `twrp/` 时对应
  `.github/workflows/build-twrp.yml`），**仅 main 分支** 触发（push/手动）。
- 方案：minimal manifest `twrp-12.1` + TeamWin recovery/vendor `android-12.1`
  （TWRP 3.7.1_12，因无 `twrp-13` 分支且 TeamWin `android-13` 为旧 3.6.2_12）；
  lunch `twrp_q968-eng`；`mka vendorbootimage`；最后用 `pack_vendor_boot.py`
  追加 stock vendor_boot vbmeta + AVBf footer（stock vbmeta + AVBf）。
- 不再需要 `boot.img` 内核输入/提取 `prebuilt/Image`；stock boot 保持原厂。
- 加速：`actions/cache` 缓存 `src/.repo` 与 `.ccache`，启用 `USE_CCACHE=1`
  （Make 模块），并输出各目录体积。
- 历史：run 8 / commit `ae5b6af` 的 recovery-as-boot `twrp-q968-boot.img` 42m49s
  构建成功但真机卡第一屏自动重启（`twrp/logs/S3-2_artifact_run8.md` 记录静态校验）；
  已改为 vendor_boot recovery 方案。

## 静态验证已完成

- `twrp/tools/elf_deps.py` 验证 TEE 闭包 17 个 ELF，无缺失 vendor 依赖；
- `twrp/build/extract_boot.py --boot boot.img --inspect` 校验 header v4/kernel/ramdisk/vbmeta；
- `twrp/build/pack_vendor_boot.py` 已用 stock `vendor_boot_a.bin` 作为输入自测打包/
  解析自校验通过（`twrp/device/sunelan/q968/prebuilt/dtb` 与 stock 一致）；
- 设备树文件与 workflow YAML 语法静态检查通过。
