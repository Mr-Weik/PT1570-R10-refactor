# PT1570-H10-CI

友华 **PT1570-H10**（Realtek **RTL9617C**）的 OpenWrt FIT 固件云编译仓库。

采用 P3TERX `Actions-OpenWrt` 的"定制层"思路：**本仓库不存 OpenWrt 源码**，只放板级
支持、驱动 overlay、rootfs 默认值和防回归断言；GitHub Actions 在 runner 上克隆上游源码、
注入定制、编译、校验产物，最后发布到 Release。

> 本仓库 2026-11-29 起为 **PT1570-H10 单机型仓库**（由 PT1570-R10 仓库改写）。
> H10 与 R10 的差异：多一个 **2.5G 网口**，且面板只有 **3 个千兆口**（R10 是 4 个）。

- 上游基座（**纯 refactor 单基线**）：`lyq1996/rtl9617c-openwrt`
  - **克隆基线 = `refactor` @ `c815335`**（2026-11-27 HEAD，Taurus 平台驱动线；
    含 8192XB 闭环射频校准、PCIe coherent ATU / irq-affinity，以及 wifi
    flush/beacon 超时、txpower 下发与 rmmod 崩溃修复，见 §6）

---

## 1. 硬件规格

| 项目 | 规格 |
|---|---|
| SoC | Realtek RTL9617C，4×ARM Cortex-A55，target `rtl9617c/generic`（`aarch64_cortex-a55`） |
| 有线 | **1×2.5G + 3×GE**，面板标 LAN1–LAN4 |
| 上行 | PON（`rtl9617c-pon-control` 驱动，外部 feed；**无默认 WAN**，自行配置 VLAN/协议） |
| 5G | RTL8852CE（PCIe0 → `phy0`），rtw89 mac80211 backport + AP 固件，协议/信道由驱动推导（HE80 / auto） |
| 2.4G | RTL8192XBE（PCIe1 → `phy1`），同上方案（HE20 / auto） |
| 存储 | SPI NAND + UBI 5 分区；rootfs 以 FIT 子镜像形式挂在 `/dev/fit0` |
| 按键 | reset(gpio8)、rfkill(gpio99)、lights-toggle(gpio103) |
| 灯 | GPIO 灯 12 颗（internet / los / pon / phone / usb0 / usb1 / power / wps / lan2–4）+ RTL8221B 自带 2.5G 灯 |
| factory 卷 | `0x1000` MAC、`0x2000` 5G 校准、`0x3000` 2.4G 校准、`0x4000` BOSA、`0x5000` PON A2H |

### 面板接线（用户 2026-11-29 确认）

面板共 **5 个 RJ45**：

| 面板口 | 类型 | 芯片侧 |
|---|---|---|
| **1** | **2.5G** | 外置 RTL8221B PHY（MDIO 6）→ SoC SerDes S3 → NI `port@6`；灯由 PHY 自己的 LED 引擎驱动 |
| **2 / 3 / 4** | 千兆 | 内部 GPHY（MDIO 2 / 3 / 4）→ NI `port@1 / @2 / @3`；链路灯 `LED_EPHY1 / 2 / 3` |
| **5** | 电话 (FXS) | 灰色单独标识，非以太网口 |

内部 GPHY 共 4 颗（MDIO 1–4），但本板只有 **3 个**引到面板，MDIO 1（NI `port@0`）未接面板，
因此不建 netdev。

**端口 ↔ 面板映射依据**（不是猜的）：

| 依据 | 内容 |
|---|---|
| 上游 `rtl9617c-openwrt` `rtl9617c-pt1500-h10-2p5g.dts` | 同为「友华 H10 + 外置 2.5G」的板级定义，已真机验证：`port@1→lan2`、`port@2→lan3`、`port@3→lan4`、`port@6→lan1`，且 `port@0` 不建 netdev —— 与本表完全一致 |
| 上游 `rtl9617c-uboot` `board/youhua/pt1570-h10-cu/desc-2p5g.c` | 面板灯物理顺序（真机 2026-11-14 逐位确认）：`#8 千兆口2 = LED_EPHY1`、`#7 千兆口3 = LED_EPHY2`、`#6 千兆口4 = LED_EPHY3`、`#9 2.5G口 = LED_EPHY0`（归 RTL8221B PHY 侧） |
| 真机 `device-tree_raw/ext_gphy` | `port_mapping_phyAddr = <0x06 0x06>` —— 外置 PHY 在 MDIO 6 且映射到 SoC port 6 |

> ⚠️ 上游 `target/linux/rtl9617c/base-files/etc/board.d/01_leds` 里**没有**
> `youhua,pt1570-h10` 分支，所以 OpenWrt **不会**为本板自动生成任何 LAN 灯的 UCI 段。
> 三个千兆口的链路灯由 `files/etc/uci-defaults/96-pt1570-h10-leds` **从零创建**
> （`system.led_lan2/led_lan3/led_lan4`，`trigger=netdev`）。少了这一步三个千兆灯永远不亮。
>
> 面板 1（2.5G）的灯由 RTL8221B 自己的 LED 引擎驱动（DTS 里 `phy_2p5g` 的 `leds` 子节点，
> `function = LED_FUNCTION_LAN`），不归上述脚本管。
>
> **仍建议首次刷机后逐口插线复核**：`ip -br link` 看 netdev 列表，再逐口插网线看哪个
> netdev 亮。若对不上，只需改 `board/dts/rtl9617c-pt1570-h10.dts` 里的四个 `label`，
> 并同步 `files/etc/uci-defaults/96-pt1570-h10-leds` 的灯绑定。

### 2.5G 链路（缺一件就退化）

RTL8221B 走 SoC SerDes 到 NI `port@6`，DTS 里必须同时满足：

| 属性 | 作用 | 缺了会怎样 |
|---|---|---|
| `realtek,hisgmii` | `realtek_hisgmii.c` 才会绑定这颗 PHY | 掉到通用 C45 PHY，无 2.5G 能力 |
| `realtek,serdes-option-mode = <1>` | RTL8221B SerDes 切 HiSGMII | SerDes 模式不对，链路不通 |
| `phy-mode = "2500base-x"` | NI 侧协商 2.5G | 最高只到 1G |
| `phys = <&serdes>` | `ni_port.c` 里 `port->serdes` 的来源 | MAC 能力不加 `MAC_2500FD` |

### 硬件依据

- `pt1570_h10_dump/gpio_debug.txt` —— 全部 GPIO 归属与极性（逐条核对）
- `pt1570_h10_dump/lsmod.txt` —— `extGphy` + `rtl8221b` 在载
- `pt1570_h10_dump/leds_list.txt` —— `LED_EPHY0..3` 与 `LED_8221B_P6_0..2`
- `pt1570_h10_dump/device-tree_raw/ext_gphy` —— `port_mapping_phyAddr = <0x06 0x06>`
- `pt1570_h10.dts` —— 原厂 device-tree 明文
- [`lyq1996/rtl9617c-uboot`](https://github.com/lyq1996/rtl9617c-uboot)
  `arch/arm/dts/rtl9617c-youhua-pt1570-h10-cu-2p5g.dts` —— 官方 H10-CU 2.5G 板级接线
  （`p0-phy-config=<1 0>` … `p3=<4 0>`，确认 4 个内部 GPHY 在 MDIO 1..4）

---

## 2. 快速开始

1. **Fork / 新建仓库**，把本目录内容全部上传（`.github`、`board`、`configs`、`files`、`scripts`、
   `diy-part1.sh`、`diy-part2.sh` 必须在仓库根目录）。
   > 换行符不用管：workflow 开头有一道 CRLF→LF 归一化（覆盖 `*.sh` / `*.py` / `*.c` / `*.h` /
   > `*.uc` / `*.dts` / `files/etc/**`），仓库里再放一个 `.gitattributes` 只是给本地 git 加保险。
   > ⚠️ 网页上传（拖文件夹）会静默丢掉点开头的文件，`.gitattributes` / `.gitignore` 常常传不上去；
   > 要补的话用 **Add file → Create new file**，文件名直接输 `.gitattributes` 即可。
2. 打开 **Actions → Build PT1570-H10 (rtl9617c FIT) → Run workflow**：

   | 输入 | 默认 | 说明 |
   |---|---|---|
   | `source_ref` | `c815335…` | 克隆基线 commit / 分支。默认 = `refactor` @ `c815335`（纯 refactor 单基线，无硬件层叠加，详见 §6） |
   | `target_model` | `youhua_pt1570_h10` | **选谁编谁**，只产出所选机型的固件 |
   | `upload_release` | `true` | 发布到固定 tag 的滚动 Release |
   | `prune_release` | `true` | 发布后删除该 Release 里不属于本次产物的旧附件（只留最新一套，见 §5.4） |
   | `build_initramfs` | `false` | 是否额外构建 initramfs 恢复镜像（+约 8 分钟，仅救砖用） |

3. 编译约 **1 小时**（命中 dl 缓存会明显更快）。产物在两处：
   - **Release**：`pt1570-h10`（或按机型的 tag）下直接下载 `.itb`
   - **Artifacts**：`pt1570-fit-<model>`（全套，含 sha256sums）、`sysupgrade-itb-<model>`（只有刷机那一个）

### 支持的机型

| `target_model` | 机型 | Release tag | 状态 |
|---|---|---|---|
| `youhua_pt1570_h10` | 友华 PT1570-H10 | `pt1570-h10` | ✅ 本仓库唯一目标机型（2026-11-29 改写完成，待真机复验） |
| `tianyi_tyfza1_2p5g` | 天邑 TYFZA1 2.5G | `tyfza1-2p5g` | 上游机型，未在本仓库真机验证 |
| `youhua_pt1500_h10_2p5g` | 友华 PT1500-H10 2.5G | `pt1500-h10-2p5g` | 上游机型，未在本仓库真机验证 |

---

## 3. 刷机

**用 `*-squashfs-sysupgrade-<时间戳>.itb`，不要用 `initramfs-recovery`**（后者跑在内存里，
重启即失、配置不保存，只适合救砖/试启动）。

```sh
# 路由器上（或 LuCI → 系统 → 备份/刷写固件）
sysupgrade -n /tmp/openwrt-...-youhua_pt1570_h10-squashfs-sysupgrade-20261129-1830.itb
```

文件名里的时间戳用 Windows 安全格式（`YYYYMMDD-HHMM`，无冒号/括号），下载解压不会出错；
可读时间（`YYYY-MM-DD HH:MM:SS`）写在 Release 说明里。

> ⚠️ **刷之前务必**：Telnet 进原厂固件，用 `cat /proc/mtd` 备份全部分区（尤其
> `boot` / `env` / `static_conf` / `ubi_device`），并记录 U-Boot 版本。
> DTS 里 `chosen/u-boot,version = "2026.07"` 是 `fitblk` 驱动的注册门闩，
> **必须与实际刷入的 U-Boot 版本一致**，否则 `/dev/fit0` 不会出现、根文件系统挂不上。
> 对应的 H10-CU 2.5G U-Boot：
> [`lyq1996/rtl9617c-uboot`](https://github.com/lyq1996/rtl9617c-uboot)
> → `youhua-pt1570-h10-cu-2p5g_defconfig` + `rtl9617c-youhua-pt1570-h10-cu-2p5g`。

---

## 4. 刷完的出厂默认值

| 项目 | 默认值 |
|---|---|
| 管理地址 | `192.168.1.1`（root 无密码，首登请自行设置） |
| 主机名 | 跟随机型，如 `PT1570-H10` |
| 5G | SSID `PT1570-H10-5G-<MAC后4位>`，**开放（无密码）**，htmode/信道交还驱动推导（预期 HE80 / auto） |
| 2.4G | SSID `PT1570-H10-<MAC后4位>`，**开放（无密码）**，htmode/信道交还驱动推导（预期 HE20 / auto） |
| 面板灯 | 三个千兆灯跟随真实网口（`LED_EPHY1/2/3` → `lan2/lan3/lan4`）；2.5G 灯由 RTL8221B 驱动 |

---

## 5. 目录结构

```
.
├── diy-part1.sh                    # feeds 之后、加载 .config 之前：往源码树"注入"
├── diy-part2.sh                    # 加载 .config 之后：默认值定制 + 两次 defconfig + 硬断言
├── configs/
│   └── youhua_pt1570-h10.config     # 机型无关的基础包集合（机型由 target_model 决定）
├── files/                           # 原样覆盖进 rootfs
│   ├── etc/hotplug.d/ieee80211/10-wifi-detect # 无线 add 后重跑 wifi config
│   ├── etc/uci-defaults/92-pt1570-h10-wifi-default  # 双频首启 SSID/加密
│   ├── etc/uci-defaults/92-pt1570-h10-wireless-country # 默认 country=CN
│   ├── etc/init.d/tyfza1-factory            # factory 卷提取（PON serial/MAC/BOSA；WiFi 校准已走 DTS nvmem）
│   ├── etc/init.d/wifi-regdom               # 开机兜底 regdomain=CN + 2.4G channel=6/HT20
│   ├── etc/uci-defaults/96-pt1570-h10-leds     # 面板灯 → 真实网口
│   ├── etc/uci-defaults/97-pt1570-h10-wifi24   # 2.4G 首启兜底
│   ├── etc/uci-defaults/98-pt1570-h10-wifi-stability  # 断流缓解
│   ├── etc/uci-defaults/99-pt1570-h10-fit          # 时区/主机名/FIT 接线兜底
│   └── lib/firmware/regulatory.db(+.p7s)       # 带签名的无线法规库（5G 必需）
├── board/
│   ├── dts/rtl9617c-pt1570-h10.dts  # 板级 DTS（基于 rtk-taurus.dtsi 重写，Taurus compatible）
│   └── devices/pt1570-h10.mk.inc    # image/Makefile 的 Device 定义片段（新 PON 包名 + rtw89 kmod）
├── scripts/
│   ├── apply-board.sh               # 注入 DTS + Device + sysupgrade 白名单（Taurus 树）
│   ├── overlay-theme.sh             # 拉库 ucode 版 design + 清 argon 残留（适配外部 feed PON 包）
│   ├── patch-upstream.sh            # 上游修补：fitblk 4MiB 上限 + NI EEE/LPI 关闭
│   ├── preflight.sh                 # 静态自检，编译前跑，任何 FAIL 立即终止
│   └── verify-fit-boot.py           # 产物 FIT 结构 + bootargs 可启动性校验
├── .github/workflows/
│   └── Build-PT1570-H10.yml         # 唯一 workflow（32 步）
├── .gitattributes                   # 全仓锁定 LF
└── .gitignore                       # 忽略编译产物 / 本地缓存
```

---
## 6. 上游与致谢

### 上游基座（纯 refactor 单基线 @ c815335）

| 项目 | 值 |
|---|---|
| 克隆基线 `SOURCE_REF` | `c81533502df6533b273c5201f99f67abd88c62ab`（`refactor` 2026-11-27 HEAD） |
| PON 包 | 外部 feed `crysister/rtl9617c-packages`（`rtl9617c-pon-control` / `luci-app-rtl9617c-pon`） |
| WiFi | 上游 mac80211 backport 补丁(100-103) + `kmod-rtw89-8852ce` / `kmod-rtw89-8192xbe` + `rtl*-ap-firmware` 包 |
| 2.5G PHY | 上游 `realtek_hisgmii.c`（`CONFIG_REALTEK_PHY_HISGMII`）+ `kmod-phy-realtek` |
| H10 板级 | 本仓库 `board/dts/rtl9617c-pt1570-h10.dts`（基于 `rtk-taurus.dtsi` 重写） |
| U-Boot | [`lyq1996/rtl9617c-uboot`](https://github.com/lyq1996/rtl9617c-uboot) `youhua-pt1570-h10-cu-2p5g`（2026.07） |

### 致谢

- 源码基座：[`lyq1996/rtl9617c-openwrt`](https://github.com/lyq1996/rtl9617c-openwrt)
- U-Boot / 板级接线参考：[`lyq1996/rtl9617c-uboot`](https://github.com/lyq1996/rtl9617c-uboot)
- 驱动参考：`dreamtekcat/PonWRT-TYFZA1`（pt1570 分支，PE IRAM revert 版）
- Workflow 结构参考：P3TERX `Actions-OpenWrt`
- DTS 依据：PT1570-H10 真机 `/proc/device-tree` 全量导出交叉核对

许可证随上游：GPL-2.0。刷机有风险，请先确认自己有救砖手段（U-Boot Web Failsafe / 串口）。
