# Nikon Z50II C1.03 插件开发与刷写工程规范

本文档固化 Z50II C1.03 插件迭代（含后续 3 行 `i` 菜单与自定义图标开发）的硬性工程规范，避免重复踩坑、减少 NOR 闪存擦写损耗，并保证 QEMU 验证产物与真机刷写产物 100% 一致。

---

## 1. NOR `64 KiB` 擦写块集中对齐规范

Z50II `PATCH_EG` 的最小物理擦写单元为 **`64 KiB` (`0x10000`)**。无论是直接刷 `.zplugin` 还是未来通过 `ZFlashKit` 差分更新，写入耗时、回滚空间占用（`SAPHIST2` 私有 NAND 预算）和闪存 P/E 损耗都直接取决于触及的 `64 KiB` 单元数量：

1. **稳定跳板与高频载荷分离**：在原厂函数上的短跳转 Hook（4–16 B）一经定型尽量不动；业务逻辑与新 UI 代码集中链接到连续的空闲载荷区（例如固定在 `0x401A0000..0x401BFFFF` 内的 1–2 个 `64 KiB` 单元）。
2. **避免跨块浪费**：单个载荷段尽量不要无故跨越 `0x10000` 边界。
3. **构建期硬门禁**：每次打包 `.zplugin` 后必须运行单元预算检查：

```powershell
python tools/zplugin_to_patchmap.py --input <pkg.zplugin> --base <stock_eg.bi> --summary --max-nor-units 20
```

- 工具会自动输出触及的 `64 KiB` 单元数（`nor_units`）、具体基址列表以及跨块 hunk（`cross_unit_hunks`）；超出 `--max-nor-units` 直接非零退出。

---

## 2. 极简常驻壳 + SD 卡外置资源原则

凡是高频迭代或体积较大的数据，**不要硬编码进 NOR 固件**：

- **放 NOR**：极小、极稳定的 Hook 跳板与核心分发/渲染壳。
- **放 SD 卡（通过 `FILESRV` 读取）**：
  - 菜单自定义图标点阵 / 配色表（如 `SD:/Z502/icons.bin`）；
  - 插件开关持久化配置文件（如 `SD:/Z502/cfg.bin`），避免改动原厂 NAND 设置结构体长度导致相邻原厂选项损坏；
  - 大体积模型权重（延续 `v1.3` 鸟类模型热切方案）。

---

## 3. 同文件 `.zplugin` QEMU 闭环验证流程

严禁只测临时 `.bi` 而不测最终发布的 `.zplugin`。上线或刷真机前，必须用**同一份 `.zplugin` 文件**走完 QEMU 验收：

```powershell
# 1) 校验 .zplugin 签名、CRC32、preimage 与 64 KiB NOR 单元预算
python tools/zplugin_to_patchmap.py --input <pkg.zplugin> --base <stock_eg.bi> --summary --max-nor-units 20

# 2) 用同一份 .zplugin 一键拉起 QEMU + WebUI（自动生成隔离副本，不污染原厂镜像与 seed NAND）
#    务必带上 --dx-pattern colorbars --battery-standin（否则停在等待帧、MCU 按键不响应），WSL 下 QMP 套接字放 /tmp
wsl.exe --exec python3 tools/launch_z502.py --config .local/config.json --lens --battery-standin --dx-pattern colorbars --mode M --qmp-socket /tmp/z502.sock --webui --zplugin <pkg.zplugin>

# 3) 自动运行 i 菜单 / 主菜单 / 拍照宏回归并留存 PNG 截图
wsl.exe --exec python3 tools/camera_macro.py --preset i-menu-roundtrip --qmp-socket /tmp/z502.sock
```

---

## 4. 3 行 `i` 菜单扩展设计约束（路线 A）

将现有功能（V1.1 预拍、v19 电量 HUD、v1.3 模型热切等）整合进按 `i` 键弹出的快捷菜单时，遵循 **路线 A（叠画扩展 + 事件拦截）**：

1. **不动原厂 12 格数据结构与 NAND 存档**：保留原厂 2×6 网格及 `f1 自定义 i 菜单` 逻辑完全不变，在原 2 行上方叠画第 3 行 6 格自定义入口，仅在焦点越过顶部或触摸命中第 3 行区域时接管光标与 `OK` 事件。
2. **双屏同步验收**：必须同时验证 **LCD (`720×480`)** 与 **EVF (`1024×768`)**（通过 `eye-near=True` + `zf-panel-snapshot`），确认第 3 行不遮挡顶部曝光/状态栏。
3. **半透明图层注意点**：原厂 `i` 菜单依赖非 255 全局透明度叠加在 Live View 上；若在 QEMU 中观察到半透明浮层背景发黑，优先核对 GFX 层 `c47[0xc1]` 全局透明度合成。
4. **模拟器输入能力边界**：
   - 方向键 + `OK` + `i` 键 + 触摸屏：当前 QEMU **已完整支持**；
   - 主/副指令拨盘原地切换、照片/视频拨杆（`0x15432004`）录像 `i` 菜单、可调电池电压（`0x0A03CAF3EC`）：按需在后续扩展，不阻塞照片模式第 3 行首版开发。

---

## 5. 真机 `ZFlashCli` 刷写安全清单

1. **严禁叠包**：安装任何新 `.zplugin` 前必须先执行 `ZFlashCli history`，若非 `state=empty`（或存在中断的 `PREPARED` / `REVERTING` 事务），必须先执行 `revert` 恢复原厂再安装。
2. **识别 4 阶段进度，切勿在备份阶段拔电池**：`install` / `revert` 依次经历 `plan_check` → `archive_root_io`（写 `SAPHIST2` NAND 回滚日志）→ `target_io`（写 `64 KiB` NOR 单元）→ `verify`；`archive_root_io` 阶段看似停顿属正常现象。
3. **只读指纹探测技巧**：后续升级到差分刷机流时，可先用生产版 `check (0x14)` 跑 `original == result` 只读探针（`<1 s`）确认机内当前基线，再决定是否增量更新。
