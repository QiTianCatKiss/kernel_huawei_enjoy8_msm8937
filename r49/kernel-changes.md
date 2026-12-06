# 内核源码改动（非 FDT，共 3 处，均最小 diff）

基线：`/home/qitian/msm-4.9`（CAF LA.UM.7.6.2.c27，Linux 4.9.112）。
所有改动都是为了「华为 3.18 硬件 + 4.9 内核」的兼容，或临时诊断。

---

## 1. `drivers/usb/phy/phy-msm-usb.c` — vbus_otg 改为可选（np7，保留）

`msm_otg_set_host()` 中 `devm_regulator_get(motg->phy.dev, "vbus_otg")` 在本设备上永久失败
（4.9 regulator 框架没有注册同名 regulator），原代码直接 `return PTR_ERR` 导致 host 注册失败、
`msm_hsusb_host` 无法绑定 transceiver。

```c
 	if (host) {
 		vbus_otg = devm_regulator_get(motg->phy.dev, "vbus_otg");
 		if (IS_ERR(vbus_otg)) {
-			msm_otg_dbg_log_event(&motg->phy,
-					"UNABLE TO GET VBUS_OTG",
-					otg->state, 0);
-			pr_err("Unable to get vbus_otg\n");
-			return PTR_ERR(vbus_otg);
+			/*
+			 * 4.9 regulator framework has no vbus_otg regulator on this
+			 * board (PMIC driver difference).  Skip vbus control and
+			 * continue host registration, same as phy_reset /
+			 * phy_por_reset are already optional.
+			 */
+			pr_warn("vbus_otg not available, skipping vbus control\n");
+			vbus_otg = NULL;
 		}
 	}
```

NULL 安全性：全文件唯一解引用点是 `msm_hsusb_vbus_power()`，其上方已有 `if (!vbus_otg)` 保护。

---

## 2. `drivers/usb/gadget/ci13xxx_msm.c` — UDC 注册名对齐（np15，保留）

`udc->gadget.name = driver->name`（ci13xxx_udc.c:3814），原值 `"ci13xxx_msm"`，
而本机 vendor rc / GSI configfs 约定 UDC 名为 `"msm_hsusb"`（`sys.usb.controller`）。
名不匹配则 configfs 绑定 UDC 永远失败。改 UDC driver 的 name：

```c
 static struct ci13xxx_udc_driver ci13xxx_msm_udc_driver = {
-	.name			= "ci13xxx_msm",
+	.name			= "msm_hsusb",
 	.flags			= CI13XXX_REGS_SHARED |
```

注意：platform driver `ci13xxx_msm_driver.driver.name` 原本就是 `"msm_hsusb"`（未动）。

---

## 3. `drivers/usb/gadget/ci13xxx_msm.c` — 3 条诊断打印（np14，临时）

用于确认 probe 是否被调用（当时 ddrlog 环形覆盖导致误判"零痕迹"）：

```c
 static int ci13xxx_msm_probe(struct platform_device *pdev)
 {
 	struct resource *res;
 	int ret;
 	struct ci13xxx_platform_data *pdata = pdev->dev.platform_data;
 	bool is_l1_supported = false;
 
+	pr_info("ci13xxx_msm_probe: entered, pdev=%s\n", dev_name(&pdev->dev));
 	dev_dbg(&pdev->dev, "ci13xxx_msm_probe\n");
```

```c
 	res = platform_get_resource(pdev, IORESOURCE_MEM, 0);
 	if (!res) {
+		pr_info("ci13xxx_msm_probe: num_resources=%d\n", pdev->num_resources);
 		dev_err(&pdev->dev, "failed to get platform resource mem\n");
 		return -ENXIO;
 	}
```

```c
 	ret = udc_probe(&ci13xxx_msm_udc_driver, &pdev->dev, _udc_ctxt.regs);
 	if (ret < 0) {
 		dev_err(&pdev->dev, "udc_probe failed\n");
 		goto iounmap;
 	}
+	pr_info("ci13xxx_msm_probe: udc_probe OK\n");
```

诊断结果：probe 一直成功（`entered, pdev=msm_hsusb` + `udc_probe OK`），
之前的"零痕迹"是 ddrlog 环形覆盖造成的误判。这 3 条打印为临时诊断，**验证完成后可移除**。

---

## 附：np12 的错误改动（已撤销，仅记录）

`inject_smmu_clkname.py` 曾把 smmu-kgsl 的 `clock-names` 从 `"gpu_ahb_clk"` 改成
`"gcc_oxili_ahb_clk"`（误以为 arm-smmu 走 clkdev lookup con_id）。实际 arm-smmu 用
`devm_clk_get()`，在 dev 有 of_node 时先走 `of_clk_get_by_name`（按 clock-names 索引匹配），
标准 4.9 dts 写的就是 `"gpu_ahb_clk"`。np21 已改回。
教训：**对照标准 dts 时，字符串字面量以 dts 为准，不要从驱动 lookup 表反推。**
