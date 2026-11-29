#!/usr/bin/env python3
"""H10 仓库静态自检（Windows 上没有 bash，无法直接跑 preflight.sh；
这里用 Python 复刻关键断言 + 额外的 DTS 结构/语义检查）。

用法：python3 .h10_verify.py
"""
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from tools.taurus_labels import TAURUS_LABELS

ROOT = pathlib.Path(__file__).resolve().parent
FAILS = []
OKS = []


def ok(msg):
    OKS.append(msg)


def bad(msg):
    FAILS.append(msg)


def read(rel):
    p = ROOT / rel
    if not p.exists():
        return None
    return p.read_text(encoding='utf-8')


def must(cond, good, err):
    (ok if cond else bad)(good if cond else err)


# =============================================================== 1. 结构
print("=== 1. 项目结构 ===")
required = [
    'diy-part1.sh', 'diy-part2.sh',
    'configs/youhua_pt1570-h10.config',
    'scripts/apply-board.sh', 'scripts/overlay-theme.sh',
    'scripts/patch-upstream.sh', 'scripts/verify-fit-boot.py',
    'scripts/preflight.sh',
    'board/dts/rtl9617c-pt1570-h10.dts',
    'board/devices/pt1570-h10.mk.inc',
    'files/etc/uci-defaults/96-pt1570-h10-leds',
    'files/etc/uci-defaults/97-pt1570-h10-wifi24',
    'files/etc/uci-defaults/98-pt1570-h10-wifi-stability',
    'files/etc/uci-defaults/99-pt1570-h10-fit',
    'files/etc/uci-defaults/92-pt1570-h10-wifi-default',
    'files/etc/uci-defaults/92-pt1570-h10-wireless-country',
    'files/etc/init.d/tyfza1-factory',
    'files/lib/firmware/regulatory.db',
    'files/lib/firmware/regulatory.db.p7s',
]
for f in required:
    p = ROOT / f
    must(p.exists(), f"{f} 在位", f"缺 {f}")

wf = list((ROOT / '.github/workflows').glob('*.yml'))
must(len(wf) >= 1, f"workflow: {[w.name for w in wf]}", "缺 .github/workflows/*.yml")

for f in ['board/dts/rtl9617c-pt1570-r10.dts',
          'board/devices/pt1570-r10.mk.inc',
          'configs/youhua_pt1570-r10.config']:
    must(not (ROOT / f).exists(), f"旧资产已删除: {f}", f"旧 R10 资产仍在: {f}")

# =============================================================== 2. 换行符
print("=== 2. 换行符 (CRLF) ===")
crlf = []
for p in ROOT.rglob('*'):
    if not p.is_file():
        continue
    if '.git' in p.parts:
        continue
    if '__pycache__' in p.parts:
        continue
    if p.suffix.lower() in ('.bin', '.db', '.p7s'):
        continue
    if p.name.startswith('.h10_'):
        continue
    try:
        if b'\r' in p.read_bytes():
            crlf.append(str(p.relative_to(ROOT)))
    except Exception:
        pass
must(not crlf, "所有文本文件均为 LF", f"存在 CRLF: {crlf[:5]}")

# =============================================================== 3. DTS
print("=== 3. DTS 断言 ===")
DTS = read('board/dts/rtl9617c-pt1570-h10.dts')
must(DTS is not None, "DTS 可读", "DTS 读不到")

if DTS:
    must('#include "rtk-taurus.dtsi"' in DTS,
         "DTS 基于 rtk-taurus.dtsi", "DTS 未基于 rtk-taurus.dtsi")

    must('model = "Youhua PT1570-H10' in DTS, "model 含 PT1570-H10", "model 不是 PT1570-H10")
    must('compatible = "youhua,pt1570-h10", "realtek,rtl9617c"' in DTS,
         "compatible 首串为 youhua,pt1570-h10（board_name 靠它）",
         "compatible 首串必须是 youhua,pt1570-h10（否则 board_name 取错，sysupgrade 白名单不匹配）")

    must('realtek,hisgmii' in DTS, "有 realtek,hisgmii", "缺 realtek,hisgmii")
    must('realtek,serdes-option-mode = <1>' in DTS,
         "有 realtek,serdes-option-mode = <1>", "缺 serdes-option-mode")
    must('phy-mode = "2500base-x"' in DTS,
         "有 phy-mode = 2500base-x", "缺 phy-mode=2500base-x")
    must('phys = <&serdes>' in DTS,
         "有 phys = <&serdes>", "缺 phys=<&serdes>")
    must('ethernet-phy@6' in DTS,
         "2.5G PHY 在 MDIO 6（与真机 ext_gphy 一致）", "2.5G PHY 不在 MDIO 6")
    must(re.search(r'port@6\s*\{', DTS) is not None,
         "NI port@6 存在", "缺 NI port@6")

    m = re.search(r'port@6\s*\{(.*?)\n\t\t\};', DTS, re.S)
    must(m is not None, "解析到 port@6 节点", "无法解析 port@6")
    if m:
        body = m.group(1)
        must('phy-mode = "2500base-x"' in body, "port@6 内 phy-mode=2500base-x", "port@6 内缺 phy-mode")
        must('phys = <&serdes>' in body, "port@6 内 phys=<&serdes>", "port@6 内缺 phys")
        must('label = "lan1"' in body, "port@6 label=lan1（面板 1 = 2.5G）", "port@6 缺 label=lan1")

    # 端口映射依据上游已实测的同族定义 rtl9617c-pt1500-h10-2p5g.dts：
    # port@1->lan2 / port@2->lan3 / port@3->lan4 / port@6->lan1，
    # port@0（MDIO 1）不建 netdev。
    for port, label, phy in (('1', 'lan2', 'phy2'), ('2', 'lan3', 'phy3'), ('3', 'lan4', 'phy4')):
        mm = re.search(r'port@%s\s*\{(.*?)\n\t\t\};' % port, DTS, re.S)
        must(mm is not None, f"port@{port} 存在", f"缺 port@{port}")
        if mm:
            b = mm.group(1)
            must(f'label = "{label}"' in b, f"port@{port} label={label}", f"port@{port} label != {label}")
            must(f'phy-handle = <&{phy}>' in b, f"port@{port} phy-handle={phy}", f"port@{port} phy-handle != {phy}")
            must('phy-mode = "internal"' in b, f"port@{port} phy-mode=internal", f"port@{port} phy-mode != internal")

    must(re.search(r'port@0\s*\{', DTS) is None,
         "port@0 未建（MDIO 1 未引到面板）",
         "port@0 仍在 —— 本板 3 个千兆口走 MDIO 2/3/4，MDIO 1 未引出")

    must('usb-vbus-gpios = <&gpio_bank3 4 GPIO_ACTIVE_HIGH>' in DTS,
         "USB3 VBUS GPIO 已配（bank3 pin4）", "缺 USB3 VBUS gpio")
    must('u-boot,version = "2026.07"' in DTS,
         "chosen/u-boot,version = 2026.07", "u-boot,version 不是 2026.07")
    must('root=/dev/fit0' in DTS,
         "bootargs 含 root=/dev/fit0", "bootargs 缺 root=/dev/fit0")
    must('/dev/fitblk' not in DTS,
         "bootargs 未误写 /dev/fitblk0", "bootargs 误用 /dev/fitblk（块设备名应为 fit0）")

    must('realtek,ap-firmware' in DTS, "5G 有 realtek,ap-firmware", "5G 缺 realtek,ap-firmware")
    must(DTS.count('realtek,rfe-type = <54>') == 2,
         "双频 RFE54 共 2 处（eFEM）", f"RFE54 数量 = {DTS.count('realtek,rfe-type = <54>')}（应为 2）")
    must('realtek,rfe-type = <50>' not in DTS,
         "无 RFE50（iFEM 会让 2.4G 只收不发）", "残留 rfe-type=50")
    must('reset-gpios = <&gpio_bank3 5 GPIO_ACTIVE_LOW>' in DTS,
         "pcie0 PERST# 已配", "pcie0 缺 PERST#")
    must('reset-gpios = <&gpio_bank3 6 GPIO_ACTIVE_LOW>' in DTS,
         "pcie1 PERST# 已配", "pcie1 缺 PERST#")
    must('irq-affinity = <1>' in DTS and 'irq-affinity = <2>' in DTS,
         "两路 PCIe 父中断已绑核", "缺 irq-affinity")
    must('wifi_cal_radio0' in DTS and 'wifi_cal_radio1' in DTS,
         "绑定双频 factory 校准 cell", "未绑定 wifi_cal_radio0/1")

    defined = set(re.findall(r'^\s*([A-Za-z_][\w]*):\s', DTS, re.M)) | TAURUS_LABELS
    used = set(re.findall(r'&([A-Za-z_][\w]*)', DTS))
    undefined = sorted(u for u in used if u not in defined)
    must(not undefined, "DTS 内所有 &label 引用都有定义（本文件或 rtk-taurus.dtsi）",
         f"DTS 有未定义的 label 引用: {undefined}")

    must(DTS.count('{') == DTS.count('}'),
         f"DTS 花括号平衡 ({DTS.count('{')}/{DTS.count('}')})",
         f"DTS 花括号不平衡: {DTS.count('{')} vs {DTS.count('}')}")

# =============================================================== 4. Device 定义
print("=== 4. Device 定义 ===")
INC = read('board/devices/pt1570-h10.mk.inc')
must(INC is not None, "mk.inc 可读", "mk.inc 读不到")
if INC:
    must('define Device/youhua_pt1570_h10' in INC, "Device/youhua_pt1570_h10 定义存在", "缺 Device 定义")
    must('SUPPORTED_DEVICES += youhua,pt1570-h10' in INC,
         "SUPPORTED_DEVICES 含 youhua,pt1570-h10", "SUPPORTED_DEVICES 缺 H10")
    must('DEVICE_DTS := rtl9617c-pt1570-h10' in INC,
         "DEVICE_DTS 指向 h10", "DEVICE_DTS 不对")
    must('kmod-phy-realtek' in INC,
         "DEVICE_PACKAGES 含 kmod-phy-realtek（2.5G 驱动）", "DEVICE_PACKAGES 缺 kmod-phy-realtek")
    must('sysupgrade.itb' in INC and 'external-static-with-rootfs' in INC,
         "镜像规则为 FIT(sysupgrade.itb)", "镜像规则不对")
    must('fitblk' in INC, "DEVICE_PACKAGES 含 fitblk", "DEVICE_PACKAGES 缺 fitblk")

# =============================================================== 5. apply-board.sh
print("=== 5. apply-board.sh ===")
AB = read('scripts/apply-board.sh')
if AB:
    must('h10) PROFILE="youhua_pt1570_h10"' in AB, "board 判定为 h10", "board 判定不对")
    must('must be h10' in AB, "非 h10 时报错退出", "非 h10 时未报错")
    for needle, desc in [
        ('realtek,hisgmii', 'hisgmii 断言'),
        ('realtek,serdes-option-mode = <1>', 'serdes-option-mode 断言'),
        ('phy-mode = "2500base-x"', '2500base-x 断言'),
        ('phys = <&serdes>', 'serdes 断言'),
        ('usb-vbus-gpios = <&gpio_bank3 4 GPIO_ACTIVE_HIGH>', 'USB VBUS 断言'),
        ('u-boot,version = "2026.07"', 'u-boot 版本断言'),
    ]:
        must(needle in AB, f"apply-board 有 {desc}", f"apply-board 缺 {desc}")

# =============================================================== 6. config
print("=== 6. config ===")
CFG = read('configs/youhua_pt1570-h10.config')
if CFG:
    for sym in ['fitblk', 'kmod-phy-realtek', 'rtl9617c-pon-control',
                'luci-app-rtl9617c-pon', 'kmod-rtw89-8852ce', 'rtl8852ce-ap-firmware',
                'kmod-rtw89-8192xbe', 'rtl8192xbe-ap-firmware',
                'wpad-basic-mbedtls', 'kmod-usb3', 'kmod-gpio-button-hotplug']:
        must(f'CONFIG_PACKAGE_{sym}=y' in CFG, f"config 有 {sym}", f"config 缺 {sym}")

# =============================================================== 7. uci-defaults
print("=== 7. uci-defaults ===")
LED = read('files/etc/uci-defaults/96-pt1570-h10-leds')
if LED:
    must('[ "$(board_name)" = "youhua,pt1570-h10" ] || exit 0' in LED,
         "灯脚本只对 H10 生效", "灯脚本板型判定不对")
    must('bind_led led_lan2 lan2 LAN2 1' in LED
         and 'bind_led led_lan3 lan3 LAN3 2' in LED
         and 'bind_led led_lan4 lan4 LAN4 3' in LED,
         "灯绑定 EPHY1->lan2 / EPHY2->lan3 / EPHY3->lan4", "灯绑定不对")
    # 上游 01_leds 没有 youhua,pt1570-h10 分支 -> 灯段必须由本脚本从零创建
    must('uci set "system.$sec.name=' in LED
         and 'uci set "system.$sec.trigger=netdev"' in LED
         and 'uci set "system.$sec.dev=' in LED,
         "灯段从零创建（name/sysfs/trigger/dev 全写）", "灯段没有从零创建")
    # 必须先声明段类型：真机验证过，没有 `config led` 段时
    # `uci set system.led_lan2.name=LAN2` 会报 "Invalid argument" 并静默丢段。
    must('uci set "system.$sec=led"' in LED,
         "灯段先声明类型（uci set system.$sec=led）", "灯段未声明类型 —— uci set 会失败")
    # LED_EPHY0 是 2.5G 口的灯，归 RTL8221B PHY 侧驱动，不是 SoC GPIO 灯，
    # 所以不能出现在 bind_led 的调用里（注释里提到它是可以的）。
    must(not re.search(r'bind_led[^\n]*LED_EPHY0', LED),
         "不绑定 LED_EPHY0（2.5G 灯归 RTL8221B PHY 侧）",
         "误绑 LED_EPHY0")

FIT = read('files/etc/uci-defaults/99-pt1570-h10-fit')
if FIT:
    must("youhua,pt1570-h10) HOST_NEW='PT1570-H10'" in FIT,
         "主机名按 H10 设置", "主机名设置不对")
    must('youhua,pt1570-r10' not in FIT, "fit 脚本无 R10 分支", "fit 脚本仍有 R10 分支")
    must('DORMANT' not in FIT, "已解除 DORMANT", "fit 脚本仍标 DORMANT")

WFD = read('files/etc/uci-defaults/92-pt1570-h10-wifi-default')
if WFD:
    must('PT1570-H10-5G-' in WFD and 'PT1570-H10-' in WFD,
         "SSID 前缀为 PT1570-H10", "SSID 前缀不对")

for f in ['92-pt1570-h10-wifi-default', '92-pt1570-h10-wireless-country',
          '97-pt1570-h10-wifi24', '98-pt1570-h10-wifi-stability']:
    s = read(f'files/etc/uci-defaults/{f}')
    if s:
        must(not re.search(r'pon0\.|pppoe|PPPoE', s),
             f"{f} 无默认 WAN 注入", f"{f} 混入了默认 WAN")

# =============================================================== 8. diy-part1/2
print("=== 8. diy-part1/2 ===")
D1 = read('diy-part1.sh')
if D1:
    must('BOARD="h10"' in D1, "diy-part1 BOARD=h10", "diy-part1 BOARD 不对")
    must('r10' not in D1.replace('PT1570-R10', ''), "diy-part1 无 r10 残留", "diy-part1 仍有 r10 残留")

D2 = read('diy-part2.sh')
if D2:
    must('ALL_DEVICES="youhua_pt1570_h10' in D2, "diy-part2 机型列表含 H10", "机型列表不对")
    must('PROFILE="${TARGET_MODEL:-youhua_pt1570_h10}"' in D2,
         "diy-part2 默认 profile = H10", "默认 profile 不对")
    must('MODEL_LABEL="PT1570-H10"' in D2, "MODEL_LABEL = PT1570-H10", "MODEL_LABEL 不对")
    must('youhua,pt1570-h10)' in D2, "02_network 注入 H10 case", "02_network 未注入 H10")
    must('pt1570_r10' not in D2, "diy-part2 无 pt1570_r10 残留", "diy-part2 仍有 pt1570_r10")
    for needle in ['realtek,hisgmii', 'realtek,serdes-option-mode = <1>',
                   'phy-mode = "2500base-x"', 'phys = <&serdes>',
                   'u-boot,version = "2026.07"']:
        must(needle in D2, f"diy-part2 断言 {needle}", f"diy-part2 缺断言 {needle}")

# =============================================================== 9. workflow
print("=== 9. workflow ===")
for w in wf:
    s = w.read_text(encoding='utf-8')
    must('youhua_pt1570_h10' in s, f"{w.name} 目标机型含 H10", f"{w.name} 缺 H10 机型")
    must('configs/youhua_pt1570-h10.config' in s, f"{w.name} 引用 H10 config", f"{w.name} config 引用错")
    must('pt1570-r10' not in s, f"{w.name} 无 pt1570-r10 残留", f"{w.name} 仍有 pt1570-r10")
    must('youhua_pt1570_r10' not in s, f"{w.name} 无 youhua_pt1570_r10 残留", f"{w.name} 仍有 youhua_pt1570_r10")

# =============================================================== 10. preflight
print("=== 10. preflight.sh ===")
PF = read('scripts/preflight.sh')
if PF:
    must('rtl9617c-pt1570-h10.dts' in PF, "preflight 指向 H10 DTS", "preflight DTS 路径错")
    must('pt1570_r10' not in PF, "preflight 无 pt1570_r10 残留", "preflight 仍有 pt1570_r10")
    must('pt1570-r10' not in PF, "preflight 无 pt1570-r10 残留", "preflight 仍有 pt1570-r10")
    must('realtek,hisgmii' in PF, "preflight 断言 hisgmii", "preflight 缺 hisgmii 断言")

# =============================================================== 11. patch-upstream
print("=== 11. patch-upstream.sh ===")
PU = read('scripts/patch-upstream.sh')
if PU:
    must('PT1570-H10: EEE/LPI disabled' in PU, "EEE 标记为 H10", "EEE 标记不对")
    must('PT1570-R10' not in PU, "patch-upstream 无 R10 残留", "patch-upstream 仍有 R10")

# =============================================================== 汇总
print()
print("=" * 60)
print(f"OK: {len(OKS)}   FAIL: {len(FAILS)}")
if FAILS:
    print("\nFAILED:")
    for f in FAILS:
        print("  -", f)
    sys.exit(1)
print("\n全部通过")