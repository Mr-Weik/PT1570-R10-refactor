#!/usr/bin/env python3
"""把 rtk-taurus.dtsi 标签表嵌入到校验器，用于解析 DTS 的 &label 引用。

上游 dtsi 在编译时由 apply-board.sh 注入源码树；这里抓一份快照用于离线校验。
来源：lyq1996/rtl9617c-openwrt @ c815335
      target/linux/rtl9617c/dts/rtk-taurus.dtsi
"""
TAURUS_LABELS = {
    'apb_clk', 'block_ext_rst', 'block_rst', 'cpu0', 'cpu1', 'cpu2', 'cpu3',
    'cpu_crit', 'cpu_daemon_clk', 'cpu_opp', 'cpu_passive', 'cpu_thermal',
    'crypto', 'div_c2f_clk', 'div_cci_clk', 'div_core_clk', 'div_cortex_clk',
    'div_crypto_clk', 'div_f2c_clk', 'div_f_clk', 'div_lsaxi_clk',
    'div_peaxi_clk', 'div_trc_clk', 'dphy_rst', 'factor_peripheral_clk',
    'factor_usb_suspend_clk', 'gate_pcie0_clk', 'gate_pcie1_clk',
    'gate_pcie2_clk', 'gic', 'gphy_calib', 'gphy_param', 'gphy_patch',
    'gpio0', 'gpio_bank0', 'gpio_bank1', 'gpio_bank2', 'gpio_bank3',
    'gpio_bank4', 'i2c0', 'i2c0_gpio_pins', 'i2c0_pins', 'i2c1', 'lane_phy',
    'leds', 'mdio', 'mux_cpu_clk', 'mux_pe_clk', 'mux_peaxi_clk',
    'ne_irq', 'ni', 'otp', 'pcie0', 'pcie0_intc', 'pcie0_port', 'pcie1',
    'pcie1_intc', 'pcie1_port', 'pcie2', 'pcie2_intc', 'pcie2_port',
    'per_ictl', 'phy_param0', 'phy_param1', 'pinctrl', 'pll_cpll_clk',
    'pll_epll_clk', 'pll_fpll_clk', 'pon', 'pon_rst', 'qspi', 'ref_clk',
    's0_pcie_phy0', 's0_pcie_phy1', 's0_rxaui_phy', 's1_pcie_phy0',
    's1_pcie_phy1', 's2_pcie_phy0', 's2_usb_phy', 's3_sgmii_phy', 's3_usb_phy',
    'serdes', 'soc_clks', 'soc_id', 'spare_reg', 'trng', 'uart0', 'uart1',
    'usb3', 'usb_hsphy', 'usb_ssphy', 'vsfc', 'watchdog',
}