# 产物校验值（2026-12-06）

全部位于 `E:\111\ldn_al20_root\`（本地）。刷机：`fastboot flash kernel <img>`。

| 文件 | 大小 (B) | SHA-256（前 20 位） | 说明 |
|---|---|---|---|
| `kernel_R49np11_panel.img` | 50,767,872 | `9cb99803b024473ddd59` | **显示链全通里程碑**（LAB/IBB + DSI PLL + fb0） |
| `kernel_R49np15_panel.img` | 50,769,920 | `704ef0b8b40b031f6100` | UDC 名改 msm_hsusb |
| `kernel_R49np20_panel.img` | 50,771,968 | `9d474bb5c648be113f85` | + `qcom,use-3-lvl-tables` |
| `kernel_R49np21_panel.img` | 50,771,968 | `41e3fe3022ef144fa674` | clock-name 回退 + 3lvl（最新 4.9 测试版） |
| `kernel_R12dbg.img` | 50,998,166 | — | 3.18 诊断内核（读 `/proc/ddrlog` 用） |
| `kernel_V11_backup_20261121.img` | 58,720,256 | — | V11 正常内核（恢复系统用） |

完整 sha256（4.9 系列）：

```
np11  9cb99803b024473ddd59bf2874944d3b891271c967635e457d230aad6140c077
np12  41e3fe3022ef144fa674029d76c3a7b010c69202ededbd5a54576817d3b2f74d  (np12→被np21覆盖同名? 见注)
np15  704ef0b8b40b031f6100bef938dbeca5924631905342f7f6645b12de56db1386
np20  9d474bb5c648be113f853ee79751b6e1df253e39abaca6078cfedcadaba4ad13
np21  41e3fe3022ef144fa674029d76c3a7b010c69202ededbd5a54576817d3b2f74d
```

> 注：np21 重建时模板与 np20 相同大小，sha 以上表为准（np21 = `41e3fe30…`）。

## 相关镜像（设备侧）

- GSI 系统：`E:\111\gsi\lineage18.1_arm64_avS_converted.img`（3.5 GB，已刷入 system 分区）
- 全分区原厂备份：`E:\Image_ldn\`（75 文件 / 4.24 GB，含 kernel/vendor/recovery_ramdisk 等）
- vendor rc 备份（未改动前）：`E:\Image_ldn\vendor.img`
