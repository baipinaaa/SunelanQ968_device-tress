# Sunelan Q968 (YQ5 / UMS9620) TWRP 13 recovery-as-boot

本目录是可直接作为 GitHub 唯一 `main` 分支仓库根目录的 TWRP 设备树/打包/CI 工程。
详细分析见 `ANALYSIS.md`，刷机/回滚见 `FLASHING_AND_ROLLBACK.md`，
原厂件与打包说明见 `build/README.md`。

## 目录

```
.github/workflows/build-twrp.yml   GitHub Actions（仅 main 分支触发，云端编译）
device/sunelan/q968/               TWRP 设备树（含原厂 TEE prebuilt 1.4MB）
build/                             extract_boot.py / pack_recovery.py / vendor_prebuilt.py
boot.img                           内核输入（项目根 boot.img 副本，BakaSU 内核，64MB）
ANALYSIS.md / FLASHING_AND_ROLLBACK.md
extract/ stock/ logs/              本地 S0/S1 取证产物（很大，.gitignore 排除，不提交）
tools/                             本地解包/分析工具（可选提交）
```

## 仓库与分支要求

- 仓库只维护一个分支：**`main`**（唯一分支），workflow 放仓库根
  `.github/workflows/build-twrp.yml`；
- 仓库链接由用户提供；推送/触发云端构建后下载 artifact；
- **不在本地编译**，内核输入固定为仓库根 `boot.img`。

## 云端构建流程（workflow 自动执行）

当前云端编译**已成功**：run 8（commit `ae5b6af`）42m49s 完成，artifact 静态校验见
`logs/S3-2_artifact_run8.md`。

实际分支组合（因 minimal manifest 无 `twrp-13`，且 TeamWin `android-13` recovery
为旧 `3.6.2_12` 需要 Android 13 build/soong）：**minimal manifest `twrp-12.1` +
TeamWin recovery/vendor `android-12.1`（TWRP 3.7.1_12）**，两者完全一致。

1. 恢复/保存 `src/.repo` 与 `.ccache` 缓存后 `repo init/sync` TWRP minimal manifest
   `twrp-12.1`；
2. 复制 `device/sunelan/q968`，用 `build/extract_boot.py` 从 `boot.img`
   提取内核到 `prebuilt/Image`（并 `chmod +x` prebuilt vendor 二进制）；
3. `lunch twrp_q968-eng`，`mka bootimage`（recovery-as-boot）；
   已启用 `USE_CCACHE=1`（Make 模块）并按 `run_id` 保存滚动缓存；
4. `build/pack_recovery.py` 用 `boot.img` 内核 + 编译出的 TWRP ramdisk
   打包，保留 stock vbmeta 并重建 AVBf footer；
5. 上传 artifact：`out/twrp-q968-boot.img`、`.sha256`、raw build 镜像。

## 编译加速

- 已加入 `actions/cache@v4`：`src/.repo`（repo 同步复用）与 `.ccache`（ccache）。
- 构建日志末尾会输出 `ccache -s`、`.ccache`、`src/.repo`、`src/out` 体积，
  用于评估下一轮是否缓存 `src/out`。
- 首次构建（无缓存）：sync 3m46s + build 38m34s；下一轮构建可对比日志评估提速效果。

## 已知待真机确认项

- 背光节点 `/sys/class/backlight/sprd_backlight/brightness`、最大亮度 255、
  density 480 需真机验证；
- KeyMint AIDL 2.0 / Trusty 解密链路需真机验证；若 TWRP 不兼容，先 format data
  作为降级方案并记录；
- 锁状态与 vbmeta 校验见 `FLASHING_AND_ROLLBACK.md`。
