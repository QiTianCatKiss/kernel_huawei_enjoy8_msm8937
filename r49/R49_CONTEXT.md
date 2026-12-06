# R49 线上下文压缩（交接文档，2026-12-06 08:45）

> 本文是 4.9 内核移植线的完整状态压缩版。后续会话读本文件即可续接，无需回溯对话。
> 详细日志：`E:\111\.workbuddy\memory\2026-12-06.md`（append-only，按时间有全部细节）。

## 1. 设备与环境

| 项 | 值 |
|---|---|
| 设备 | 华为畅享8 LDN-AL20（MSM8937/SD430，arm64） |
| 系统 | GSI LineageOS 18.1 / Android 11（phh，`/e/111/gsi/lineage18.1_arm64_avS_converted.img`） |
| Bootloader | 已解锁；fastboot 可用（`flash kernel` OK，`erase misc` 被拒） |
| 分区 | kernel / recovery_ramdisk / recovery_vendor / vendor / misc / bootfail_info |
| adb serial | 系统 `0123456789ABCDEF`；TWRP `SNMBB18711502533`（product:omni_8） |
| 内核源码 | `/home/qitian/msm-4.9`（CAF LA.UM.7.6.2.c27），编译 `O=/home/qitian/msm-4.9-build` |
| 工具链 | `/home/qitian/aarch64-linux-android-4.9/bin/aarch64-linux-android-` |
| 3.18 对照树 | `/home/qitian/kernsrc`（V11）；hw8937 参考 `E:\111\upstream\hw8937-l18`（4.9.325，git 对象完整，用 `git show` 读） |
| 日志通道 | 4.9/诊断内核 `ddrlog49` 写 srecorder（0x8F100000 4MiB）→ 刷 `kernel_R12dbg.img`（3.18+ddrlog）后读 `/proc/ddrlog` |
| ddrlog 解析 | 文件 4MiB+160B；前 64B 是头；控制块在文件偏移 `0x100040`；slots 从 `0x100080` 起 748×0x1000；slot 头 `<III`=magic 'SOLT'(0x544c4f53),seq,len，数据 +0x18；**seq 高位常被位翻转污染，按 slot 索引顺序为准** |

## 2. 目标与现状

**目标**：4.9 内核跑通本设备（GSI Android 11），剩余卡点是 surfaceflinger 崩 → 屏幕停 bootlogo。

**已完成（np11）**：**内核显示栈全通**——LAB/IBB regulator 注册成功 → DSI PLL 0/1 注册成功 →
`mdss_fb_probe: fb0` + `FrameBuffer[0] registered`，DSI `-517` 归零。
这是 4.9 移植最难的内核部分，已通关。

**进行中（np12-np21）**：GPU/IOMMU 修（为了 SF 起来）+ USB/adb 修（为了 logcat）。

## 3. 迭代史（每轮都说清改了什么、结果如何）

| 版本 | 改动 | 结果 |
|---|---|---|
| np7 | FDT 面板属性注入（opencode 漏跑脚本）+ vbus_otg 可选 | Panel Name ✓ / 不再 bootloop，zygote 全启 |
| np8 | pmi8940@2/@3 加 compatible="qcom,spmi-pmic" | 仍 -517 |
| np9 | spmi 容器 reg 1-cell→2-cell | 仍 -517 |
| np10 | spmi@ 节点补 `interrupt-names="periph_irq"` | **spmi 枚举首次运行**；labibb 首次 probe，卡 mode 属性 |
| np11 | 补 `qcom,qpnp-labibb-mode="lcd"`（4.9 用 qcom 前缀） | **显示链全通（LAB/IBB+PLL+fb0）** |
| np12 | smmu-kgsl clock-names 改 "gcc_oxili_ahb_clk" | **改错了**（标准是 "gpu_ahb_clk"），后续 np21 撤销 |
| np13-19 | USB/configfs 一系列（详见 §5） | 未打通 |
| np20 | smmu-kgsl 加 `qcom,use-3-lvl-tables` | fault 地址变化（FCE5E000→FD18A000，页表生效）但仍 fault；暴露出 `Couldn't get clock: gcc_oxili_ahb_clk` |
| np21 | smmu-kgsl clock-names 改回 `"gpu_ahb_clk"`（撤销 np12）+ 保留 3lvl | **已刷入，待读日志**（用户观察仍 bootlogo） |

## 4. GPU/SF 线（当前主线）

**已排除**：kgsl UAPI/IOCTL ABI 兼容问题（头文件明示 3.14 冻结向后兼容）。
**已确认**：kgsl-3d0 / kgsl-iommu / gfx3d_user ctx 的 DT 结构逐项与 4.9 标准一致；
GPU 固件 a530_pm4/pfp.fw 加载成功；`ci13xxx/udc-core` 正常。
**现象**：`GPU PAGE FAULT` 固定低地址 + `gfx3d_user TTBR0` 恒定 + `CP initialization failed to idle`
→ gralloc/SF 崩。

**当前假设链**：
1. ~~2 级 vs 3 级页表~~（np20 已加，fault 地址变了但仍 fault）
2. **SMMU clock 缺失**（np21 已修回 "gpu_ahb_clk"，**待验证**）
3. **若 2 之后仍 fault** → 下一个怀疑：a5xx 的 CP 微码/固件 buffer 分配到 **global 页表**失败
   （查 `drivers/gpu/msm/a5xx_gpu.c` 的 a5xx_cp_init / 固件映射、`kgsl_iommu` 的 global pt）
   或 `qcom,gpu-pwrlevels` 电压/gdsc（vddcx/vdd-supply = gdsc_oxili_cx/gx 是否注册）。

**待做（读 np21 日志）**：
- `Couldn't get clock` 是否消失
- GPU PAGE FAULT 地址/次数变化
- CP init 是否通过
- 若 fault 依旧 → 转假设 3（a5xx 固件页表）

## 5. USB/adb 线（次要，为 logcat 服务）

**已确证**：
1. 4.9 `ci13xxx_msm` probe/udc_probe 一直成功（`udc_probe OK`）。
2. UDC 名原 "ci13xxx_msm"，np15 已改 "msm_hsusb"（对齐 vendor/GSI 约定）。
3. EMUI8 vendor rc（`/vendor/etc/init/hw/init.qcom.usb.rc`，1651 行）**自带完整 configfs**
   （mount configfs、g1、ffs.adb、functionfs 挂载）。
4. GSI `init.usb.configfs.rc` 全部门控在 `sys.usb.configfs=1`；`sys.usb.controller` 无人设置
   （3.18 由 Java usbd 设，SF 崩时不跑）。
5. **`exec` 在 vendor rc 被 init 拒绝**（np16/np18 零输出）——SELinux 不允许 init 域 exec vendor 脚本。
6. np19 改纯 init 原生命令（write/setprop/symlink/start adbd），但 `write /dev/kmsg` 标记零命中
   → 段是否执行未证实（kmsg 写入可能受限）。
**vendor rc 当前状态**：TWRP 里被多次改写，**末尾含 np19 段（对 3.18 无害）**。
**未完成**：np20 用 `write /cache/np19.txt`（普通文件，TWRP 可直读）验证 rc 段执行性；
以及 4.9 上 `/config/usb_gadget` 是否真实存在。

## 6. 关键教训（都踩过）

- **misc 分区 boot-recovery 残留**：多次 `adb reboot recovery` 后 bootloader 每次都进 recovery。
  修复：TWRP 里 `dd if=/dev/zero of=/dev/block/bootdevice/by-name/misc bs=1M count=8` + sync + reboot。
  `fastboot erase misc` 被华为 bootloader 拒绝。**每次用 recovery 后必须清 misc，或改用 TWRP 的 reboot。**
- **V11 文件位置**：`E:\111\ldn_al20_root\kernel_V11_backup_20261121.img`（58,720,256 B）。
  `E:\111\ldn-al20\out\kernel.img` 已被覆盖成 R12dbg（50,998,166 B），**不是 V11**。
- 刷 V11 后恢复流程：fastboot flash kernel V11 → reboot（若跳 recovery 则先清 misc）。
- **dtc 往返坑**：属性缩进 = 节点缩进+1 tab；同节点重复属性 dtc 报 duplicate 并 abort；
  幂等检查要按节点自身属性层（缩进）而非整块；`replace('"name"')` 对 `"a\0b"` 合并字符串无效。
- **`/tmp` 在 WSL 每次调用会清**，中间产物放 `/home/qitian/`。
- **adb shell 复杂引号在 PowerShell 里不靠谱**，脚本 push 后 `sh /tmp/x.sh` 更稳。
- **每次 dd 写 kernel 分区后 adb 会短暂断开**，reboot 命令要紧后或另发。
- 刷 4.9 卡屏后无 adb/fastboot，必须物理按键（长按电源 10s → 音量下+插线）。

## 7. 产物清单（`E:\111\ldn_al20_root\`）

| 文件 | 大小 | 说明 |
|---|---|---|
| `kernel_R49np11_panel.img` | 50,767,872 | **显示链全通里程碑**（sha 9cb99803…） |
| `kernel_R49np15_panel.img` | 50,769,920 | UDC 名改 msm_hsusb（sha 704ef0b8…） |
| `kernel_R49np20_panel.img` | 50,771,968 | +3lvl tables（sha 9d474bb5…） |
| `kernel_R49np21_panel.img` | 50,771,968 | clock-name 回退+3lvl（sha 41e3fe30…） **当前设备在跑这个** |
| `kernel_R12dbg.img` | 50,998,166 | 3.18 诊断内核（读 ddrlog 用），在 `E:\111\upstream\out\` |
| `kernel_V11_backup_20261121.img` | 58,720,256 | V11 正常内核（恢复用） |

注入脚本（`E:\111\upstream\r9_tools\`）：`inject_panel_fdts.py`（面板属性）、`inject_pmic_compat.py`、
`inject_spmi_reg2cell.py`（reg2cell+compat+spmi属性）、`inject_labibb_mode.py`、
`inject_smmu_clkname.py`（np12 错误改名）、`inject_smmu_3lvl.py`。
repack：`/mnt/e/111/repack_49nonpie.py`（模板 `kernel_R9_panel_template.img` + fresh Image）。
构建：`msm49_np14/np15_build.sh`（worker 流程）；WSL 内跑 `make O=/home/qitian/msm-4.9-build -j20 Image`。

## 8. 当前状态（2026-12-06 08:45）

- 设备：**跑 np21 卡屏**（bootlogo），无 adb/fastboot，**需物理按键进 fastboot**。
- 下一步（用户按键后）：
  1. fastboot flash R12dbg → 读 `/proc/ddrlog` → 分析 np21（§4 待做项）
  2. 若 fault 依旧 → 直接转 np22（a5xx 固件/global 页表假设）
  3. 若修好 → 屏幕出画面 → 记里程碑；再处理 SF 剩余问题
- 若用户叫停：刷 V11（§6）+ 清 misc → 设备恢复可用。

## 9. 团队

worker `np7-builder`（general-purpose，alive/idle）已掌握编译+repack 全流程，
可用 SendMessage 继续派活（改内核 C 代码 + 编译 + repack + 校验）。
ksu49 / dt49（alive/paused）是只读研究 worker，未参与本轮。
