# r49 — 4.9 内核移植预研（分支 `4.9-pre`）

本分支是 **LDN-AL20（MSM8937 / 骁龙 430 / arm64）** 跑 **Linux 4.9** 的预研工作区，
与 `main`/`debug`（3.18 日常内核）并列、互不影响。4.9 源码基线为
**CAF `LA.UM.7.6.2.c27`（4.9.112）**，配合 **LineageOS 18.1 GSI（Android 11, phh）**。

> 2026-12-06 一轮实机迭代的完整结论见 `R49_CONTEXT.md`（设备环境、np7→np21 迭代史、
> GPU/USB 两条子线的收敛过程、踩坑清单、产物 sha256）。

## 当前状态（一句话）

**内核显示链已全通**（`LAB/IBB registered` → `DSI PLL:0/1` → `mdss_fb0 registered`，
所有 DSI `-517` 归零）；剩余唯一卡点是 **GPU 的 CP 初始化**
（`CP initialization failed to idle` + 固件加载后固定地址 `GPU PAGE FAULT`）
→ surfaceflinger 崩 → 屏幕停 bootlogo。

## 目录

```
r49/
├── R49_CONTEXT.md        交接文档（完整状态压缩，续接本项目必读）
├── kernel-changes.md     内核 C 改动（vbus_otg 可选 / UDC 名 / 诊断打印）
├── artifacts.md          产物 sha256 表
└── fdt-scripts/          FDT 离线注入脚本（幂等、内核零改动）
    ├── inject_panel_fdts.py       lcdkit → qcom,mdss-dsi-* 面板属性
    ├── inject_pmic_compat.py      pmi8940 容器加 compatible
    ├── inject_spmi_reg2cell.py    spmi reg 2-cell + interrupt-names
    ├── inject_labibb_mode.py      qcom,qpnp-labibb-mode
    ├── inject_smmu_3lvl.py        qcom,use-3-lvl-tables
    └── inject_smmu_clkname.py     实验记录（该改动已被撤销，见 kernel-changes.md 附注）
```

## 工作方式

FDT 注入脚本作用于「4.9 专用 163-FDT 模板镜像」，把华为 3.18 风格的设备树**离线翻译**
成 4.9 CAF 驱动可识别的属性形态——**不改内核源码、可幂等重跑、每轮只改一处变量**，
便于真机逐层收敛。构建与刷机命令见 `R49_CONTEXT.md` §1。

⚠️ 刷机后务必清 misc（`dd if=/dev/zero of=.../misc bs=1M count=8`），否则会跳 recovery。
