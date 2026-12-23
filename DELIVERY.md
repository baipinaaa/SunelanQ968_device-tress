# Q968 TWRP vendor_boot 交付记录（S4-1）

## 构建来源

- 仓库：`baipinaaa/SunelanQ968_device-tress`，分支 `main`（唯一分支）
- 提交：`a9000c9`（`Inherit launch_with_vendor_ramdisk for vendor_ramdisk staging`）
- GitHub Actions run：`51287712574`（成功）
- Artifact：`twrp-q968-vendor-boot-12`（id `17645683093`，71,034,410 bytes）

## 产物与 SHA256

下载后解压 `artifact.zip` 得到：

- `twrp-q968-vendor_boot.img`（最终 100 MiB 镜像）
  - SHA256：`df0507d22b9c3d24106e8c04cd541fbc2f7bb00f0dc92a6c1d88cb92e510aea2`
- `twrp-q968-vendor_boot-raw.img`（打包脚本输出，未填充）
  - SHA256：`ed440bf73205d9fb71ee50ec4d5274e3a00fca989005b59c07625963517b5b59`
- `twrp-q968-vendor_boot.img.sha256`

本地已下载并保存在 `twrp/out/run2_artifact/`。

## 离线静态校验结果

- 文件大小：104,857,600 bytes（100 MiB）；magic `VNDRBOOT`，header v4，page 4096
- 地址字段：`kernel_addr=0x8000`、`ramdisk_addr=0x5400000`、`tags_addr=0x100`、`dtb_addr=0x1f00000`，与 stock `vendor_boot_a.bin` 一致
- cmdline：`console=ttyS1,115200n8 buildvariant=user`
- vendor ramdisk：40,905,863 bytes，LZ4 legacy；解压后 96,681,216 bytes，cpio 条目 3835 个
  - 含 `init`（symlink → `/system/bin/init`）、`system/bin/recovery`（2,552,248 B）、`system/bin/init`（1,975,472 B）
  - 含 `first_stage_ramdisk/fstab.YQ5`、`lib/modules/modules.load.recovery`、`lib/modules/*.ko` 共 157 个
  - 含 `system/etc/recovery.fstab`、`system/etc/twrp.flags`、`init.recovery.YQ5.rc`、`prop.default`、`res/images/font.png`
- DTB：160,163 bytes，与 `device/sunelan/q968/prebuilt/dtb`（stock）逐字节一致
- AVB footer：magic `AVBf`，version 1.0，`original_image_size=vbmeta_offset=41,078,784`，`vbmeta_size=2240`；vbmeta 与 stock `vendor_boot_vbmeta.bin` 一致（SHA256 前缀 `917a11c2c1182f75`）
- `sha256sum -c`：OK

## 刷机与回滚

见 `FLASHING_AND_ROLLBACK.md`。本阶段**不操作手机**；真机验证需用户确认后自行执行或授权执行。

历史说明：run 8（`ae5b6af`，recovery-as-boot 进 boot 分区）在真机卡第一屏自动重启；run 12（commit `a9000c9`）已改为 Android 13 GKI `vendor_boot` recovery 方案。
