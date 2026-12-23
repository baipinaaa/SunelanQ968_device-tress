# Q968 TWRP 打包与原厂件说明（S2-2）

## 1. 原厂 vendor 件选择

`twrp/build/vendor_prebuilt.py` 只选择解开 `/data` FBE 所需的原厂 TEE/KeyMint/Gatekeeper
用户态闭包（来源 `twrp/extract/vendor/`，A 槽原厂镜像）：

- 5 个可执行文件：
  - `bin/tee_rpc`
  - `bin/sprdstorageproxyd`
  - `bin/hw/android.hardware.security.keymint@2.0-unisoc.service.trusty`
  - `bin/hw/android.hardware.gatekeeper@1.0-service.trusty`
  - `bin/hw/vendor.sprd.hardware.trusty-service`
- 12 个 `/vendor/lib64` 依赖库（由 `twrp/tools/elf_deps.py` 从 ELF `DT_NEEDED`
  闭包解析得到）：
  - `hw/vendor.sprd.hardware.trusty-impl.so`
  - `android.hardware.gatekeeper@1.0.so`
  - `lib_android_keymaster_keymint_utils.so`
  - `libcppbor_external.so`
  - `libcppcose_rkp.so`
  - `libkeymaster_messages.so`
  - `libkeymaster_portable.so`
  - `libkeymint.so`
  - `libpuresoftkeymasterdevice.so`
  - `libsoft_attestation_cert.so`
  - `libtrusty.so`
  - `vendor.sprd.hardware.trusty-V1-ndk.so`
- 3 个 VINTF manifest（原样保留）：`etc/vintf/manifest/{android.hardware.gatekeeper@1.0-service.trusty.xml,android.hardware.security.keymint@2.0-unisoc.service.trusty.xml,trusty-default.xml}`

以上文件合计约 1.4 MB，复制到 `twrp/device/sunelan/q968/prebuilt/vendor/`；
`vendor-prebuilt.mk` 用 `PRODUCT_COPY_FILES` 安装到 recovery ramdisk 的 `/vendor/...`。
系统侧依赖（`libbase.so`/`libbinder_ndk.so`/`libc++.so`/`libhidlbase.so`/
`android.hardware.security.keymint-V2-ndk.so` 等）由 TWRP 构建系统（`TW_INCLUDE_CRYPTO`）提供，
不在原厂 vendor 件内重复拷贝。

注意：原厂 `twrp/extract` 解包未恢复可执行位，`vendor_prebuilt.py` 已把 5 个
`bin/` 文件权限设为 0755；若仓库托管在 Windows/Git，需确保 git 记录可执行位
（workflow 在构建前也会再次 `chmod +x`）。

## 2. 打包 / vbmeta 脚本

### `extract_boot.py`

读取 header v3/v4 的 boot 镜像，解析 kernel/ramdisk/AVBf footer/vbmeta，
可用于检查 boot 镜像（当前 vendor_boot 方案不再使用内核输入）：

```bash
python3 build/extract_boot.py --boot boot.img --inspect
```

### `pack_vendor_boot.py`（当前使用）

把 TWRP 构建出的 `vendor_boot.img`（header v4、lz4 legacy ramdisk、stock DTB）
校验并追加 stock vendor_boot vbmeta 与 AVBf footer，填充到 104,857,600 B：

```bash
python3 build/pack_vendor_boot.py \
  --built-vendor-boot out/target/product/q968/vendor_boot.img \
  --vbmeta device/sunelan/q968/prebuilt/vendor_boot_vbmeta.bin \
  --dtb device/sunelan/q968/prebuilt/dtb \
  --output out/twrp-q968-vendor_boot.img \
  --part-size 104857600
```

- 校验 vendor_boot magic/version 4/page 4096/header 2128/table entry 108；
- 校验 ramdisk/DTB/table 布局和 DTB 与 stock 一致；
- 追加 stock vbmeta（2240 B）并重建 AVBf footer，自检输出可重新解析；
- `--inspect-only` 只解析不写文件；`--stock-vendor-boot` 可从完整原厂
  vendor_boot 镜像提取 vbmeta。

### `pack_recovery.py`（旧 recovery-as-boot，已废弃）

历史脚本，用于把 `boot.img` 内核与 TWRP recovery ramdisk 打成 boot 分区镜像；
run 8 真机卡第一屏后已改用 `pack_vendor_boot.py`，保留仅供取证/参考。

### vbmeta / 刷机风险提示

- 原厂完整 vbmeta 链为 RSA4096 签名、flags=0；我们没有厂商私钥，无法重签
  TWRP ramdisk 对应的 boot hash。沿用 stock vbmeta 意味着 boot 哈希不匹配，
  **只有 bootloader 已解锁或已验证关闭 vbmeta 校验时才能启动**。
- 若需要关闭校验，可在 bootloader 解锁后按常规方式用 Android `avbtool`
  （或 TWRP 自带）生成 `--flags 2`/`3` 的 vbmeta 并 `fastboot flash vbmeta`，
  该操作会触发数据清除/需要用户明确确认，**本阶段不做**。
- 刷机前备份原 `boot_a.bin` 与 `vendor_boot_a.bin`；当前方案刷 `vendor_boot`，
  回滚用 `fastboot flash vendor_boot vendor_boot_a.bin`，并确保 `boot` 已恢复原厂
  `boot_a.bin`（或 ramdisk 相同的项目 `boot.img`）。
- 本阶段只生成脚本与离线文件，不本地编译、不刷机。
