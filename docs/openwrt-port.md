# OpenWrt port for WRE6505 v1

Current state of the OpenWrt port and the information needed to rebuild, reinstall or move it to a newer
OpenWrt release. Related documents:

- [backup-and-recovery.md](backup-and-recovery.md): flash backup from the vendor firmware, U-Boot menu, restore paths.
- [openwrt-test-results.md](openwrt-test-results.md): hardware checks and throughput measurements.
- [openwrt-buttons-and-leds.md](openwrt-buttons-and-leds.md): buttons, AP/Repeater switch and LEDs.

## Status

| Item | State |
|---|---|
| OpenWrt | `openwrt-25.12` branch (v25.12.7, 28b2ec1), Linux 6.12.122 |
| Patches | [`0001`](../openwrt-port/0001-ramips-add-support-for-Zyxel-WRE6505.patch) device support (suitable for upstream), [`0002`](../openwrt-port/0002-ramips-mt7620-WRE6505-factory-reset-on-long-WPS-press.patch) factory reset by a long WPS press (local only) |
| Installed | in flash, booting from flash, configuration on a 960 KiB jffs2 overlay |
| Works | Ethernet, both radios, WPA3 (SAE) with MFP on both bands, all LEDs, WPS button, AP/Repeater switch events, LuCI, sysupgrade, factory reset |
| Use | wired access point, 5 GHz only (2.4 GHz disabled) |
| Upstream | not submitted |

The previous work this port is based on: systemcrash's OpenWrt port from 2019 (Linux 4.14, initramfs only,
files in `openwrt/`) and the forum thread
https://forum.openwrt.org/t/help-completing-dts-for-zyxel-wre6505-mt7620a-mt7610e/41721.

## Hardware

| Part | Chip | Linux driver |
|---|---|---|
| SoC, 2.4 GHz radio | MediaTek MT7620A (MIPS 24KEc, 580 MHz), 2T2R b/g/n | `rt2800soc` (`kmod-rt2800-soc`) |
| 5 GHz radio | MediaTek MT7610EN on PCIe, 1T1R ac | `mt76x0e` (`kmod-mt76x0e`) |
| Flash | Macronix MX25L6405D/6406E, 8 MiB SPI NOR | `spi-nor` |
| RAM | 64 MiB DDR2 | |
| Ethernet | one 10/100 port, MT7620 switch port 4 | `mtk_soc_eth`, `gsw_mt7620` (swconfig) |
| Console | UART (uartlite), 57600 8N1, 3.3 V | `ttyS0` |
| Buttons | WPS (GPIO 25), AP/Repeater switch (GPIO 63) | `gpio-keys` |
| LEDs | power, LAN, 2.4G green/red, 5G green/red, WPS blue | `gpio-leds` |

There is no USB port and no reset button.

## Boot loader and flash

U-Boot 1.1.3 (Ralink SDK 4.1.2.0). Its menu on the UART console is the only way to install OpenWrt: the
vendor web interface rejects OpenWrt images. The menu, the TFTP options and the flash layout are described
in [backup-and-recovery.md](backup-and-recovery.md#u-boot-recovery-menu).

| Offset | Size | OpenWrt partition | Content |
|---|---|---|---|
| 0x000000 | 0x030000 | `u-boot` (ro) | boot loader |
| 0x030000 | 0x010000 | `u-boot-env` (ro) | U-Boot environment (first 4 KiB), Ralink NVRAM block at 0x2000 |
| 0x040000 | 0x010000 | `factory` (ro) | MAC at 0x4, 2.4 GHz EEPROM at 0x0, 5 GHz EEPROM at 0x8000; unique per unit |
| 0x050000 | 0x790000 | `firmware` | uImage kernel + squashfs + jffs2 overlay (split by mtdsplit) |
| 0x7e0000 | 0x010000 | `edienvram` (ro) | vendor configuration |
| 0x7f0000 | 0x010000 | `edinvram` (ro) | vendor configuration (SSID, WPS PIN, serial number) |

The vendor image is a single uImage whose data covers both the kernel and the squashfs, followed after the
kernel by the marker `EdI0412zYx\n`. U-Boot boots OpenWrt without the marker; it is presumably checked only
by the vendor web updater. The `firmware` partition keeps the vendor `EDI*` partitions; dropping them would
give 128 KiB more (0x7b0000).

## Port design

### Device tree (`mt7620a_zyxel_wre6505.dts`)

- Includes `mt7620a.dtsi`; `compatible = "zyxel,wre6505", "ralink,mt7620a-soc"`.
- **MAC addresses and calibration** come from nvmem cells in the `factory` partition: `eeprom_factory_0`
  (rt2800 wmac), `eeprom_factory_8000` (mt76), `macaddr_factory_4` (Ethernet). Both radios read their MAC
  from their own EEPROM data (0x4 and 0x8004 = label MAC + 1), which matches the vendor firmware, so no
  MAC handling is needed in `board.d`.
- **Ethernet:** the MT7620 switch in 25.12 is still swconfig (`gsw_mt7620`), not DSA. The vendor firmware
  powers down PHYs 0–3; the socket is port 4 (ePHY, the driver default). `mediatek,portmap` from the old
  DTS is not read by this driver and was dropped.
- **Console:** uartlite is `ttyS0`; the kernel takes `bootargs` from the DTS (`CONFIG_MIPS_CMDLINE_FROM_DTB`),
  so U-Boot's `console=ttyS1` is ignored.
- **Pinctrl:** groups `rgmii1` (GPIO 24–35) and `rgmii2` (GPIO 60–71) switched to GPIO for the LEDs and
  buttons; both RGMII ports are unused.
- **LEDs:** GPIO numbers confirmed in the vendor GPL U-Boot source (`board.c` LED test: 24, 27, 28, 29, 32,
  33, 60, active low). `color`/`function` bindings, status LED aliases on the power LED, `phy0tpt`/`phy1tpt`
  default triggers.
- **Keys:** interrupt-driven `gpio-keys`; WPS as `KEY_WPS_BUTTON`, the switch as `BTN_0` with `EV_SW`.
- **Partitions:** as in the table above; `firmware` uses `denx,uimage`. USB nodes stay disabled.

### Image and base files

- `Device/zyxel_wre6505` in `image/mt7620.mk`: `SOC := mt7620a`, `IMAGE_SIZE := 7744k` (= 0x790000),
  `DEVICE_PACKAGES := kmod-mt76x0e`. `kmod-rt2800-soc` and `wpad-basic-mbedtls` are already in the
  mt7620 `DEFAULT_PACKAGES`. Default uImage/lzma kernel, no `EdI0412zYx` marker.
- `02_network`: switch without VLANs, `lan` on `eth0`. `01_leds`: LAN LED on `switch0` port mask 0x10.
- Patch `0002` adds `/etc/rc.wps/10-factory-reset` to `mt7620/base-files`, limited to `zyxel,wre6505` by
  `board_name`. It is part of the image so that it survives the reset it performs.

## Building

Build on Linux with the OpenWrt prerequisites installed
(https://openwrt.org/docs/guide-developer/toolchain/install-buildsystem). A full build needs about 10 GB of
disk; with `-j16` it peaked at about 9.5 GB of RAM.

```sh
git clone -b openwrt-25.12 https://github.com/openwrt/openwrt.git
cd openwrt
git apply /path/to/zyxel_wre6505/openwrt-port/0001-ramips-add-support-for-Zyxel-WRE6505.patch
git apply /path/to/zyxel_wre6505/openwrt-port/0002-ramips-mt7620-WRE6505-factory-reset-on-long-WPS-press.patch

./scripts/feeds update packages luci
./scripts/feeds install luci-light
cat > .config <<'EOF'
CONFIG_TARGET_ramips=y
CONFIG_TARGET_ramips_mt7620=y
CONFIG_TARGET_ramips_mt7620_DEVICE_zyxel_wre6505=y
CONFIG_TARGET_ROOTFS_INITRAMFS=y
CONFIG_PACKAGE_luci-light=y
EOF
make defconfig
make -j"$(nproc)" download
make -j"$(nproc)"
```

Output in `bin/targets/ramips/mt7620/`:

| File | Size (25.12.7) | Use |
|---|---|---|
| `openwrt-ramips-mt7620-zyxel_wre6505-initramfs-kernel.bin` | 6.7 MB | boot from RAM for tests and installation |
| `openwrt-ramips-mt7620-zyxel_wre6505-squashfs-sysupgrade.bin` | 6947083 B of 7929856 B | installation in flash |

With LuCI about 0.9 MiB remains for the overlay. Check the size of every new build: the build fails at
`check-size` if the image exceeds `IMAGE_SIZE`, but a nearly full image also leaves too little overlay.

Additional packages for tests (for example `iperf3`) can be built as modules (`CONFIG_PACKAGE_iperf3=m`) and
installed to RAM with `apk add --no-network --allow-untrusted --force-non-repository <files>`; `iperf3`
also needs `libatomic1` from `package/toolchain`.

## Installation

Make a full flash backup first ([backup-and-recovery.md](backup-and-recovery.md)).

1. Connect the UART (57600 8N1) and the Ethernet port; run a TFTP server on the PC (`tools/tftpd.py`).
2. Interrupt the U-Boot countdown with `4` (command line) and boot the initramfs image from RAM:

   ```
   MT7620 # tftpboot 0x82000000 openwrt-ramips-mt7620-zyxel_wre6505-initramfs-kernel.bin
   MT7620 # bootm 0x82000000
   ```

   Menu option `1` also works, but it loads to 0x80a00000, which overlaps the decompressed kernel, and it
   saves the entered addresses and file name in the U-Boot environment.
3. From the initramfs system (192.168.1.1):

   ```sh
   scp -O openwrt-ramips-mt7620-zyxel_wre6505-squashfs-sysupgrade.bin root@192.168.1.1:/tmp/
   ssh root@192.168.1.1 'sysupgrade -T /tmp/*sysupgrade.bin && sysupgrade -n /tmp/*sysupgrade.bin'
   ```

   `sysupgrade` writes only the `firmware` partition. U-Boot menu option `2` with the sysupgrade image is
   an alternative.
4. The first boot formats the overlay and takes about 3 minutes until the network is up.

After installation the partition numbers change (`kernel`, `rootfs` and `rootfs_data` appear as mtd4–mtd6),
so compare partitions by name from `/proc/mtd`. `u-boot`, `u-boot-env`, `factory`, `edienvram` and
`edinvram` must keep the checksums of the backup.

## Updating OpenWrt

1. Save the configuration: `sysupgrade -b /tmp/backup.tar.gz` and copy it to the PC.
2. Check the new release for changes that affect the port:
   - Whether the device was added upstream; if so, use the upstream definition and drop patch `0001`.
   - **DSA for mt7620:** if the release moves the mt7620 switch from swconfig to DSA, the DTS needs switch
     port nodes (port 4 as the LAN port) and `02_network` a plain `lan` port instead of `switch0`; the LAN
     LED trigger in `01_leds` changes to a netdev trigger.
   - Changes in `mt7620a.dtsi` (node labels, pinctrl group names, nvmem bindings), `image/mt7620.mk`
     conventions and `board.d` scripts.
   - The image size against `IMAGE_SIZE := 7744k`.
3. Apply the patches with `git apply`; if they no longer apply, port the changes by hand and regenerate
   them (`git add -N <new files>; git diff -- target/linux/ramips`).
4. Build and boot the initramfs image from RAM first (Installation, step 2). Check `dmesg`, MAC addresses,
   both radios and Ethernet.
5. Install with `sysupgrade` (keeps the configuration) or `sysupgrade -n` followed by `sysupgrade -r`
   with the saved backup.

## Deployed configuration

The unit runs as a wired access point; the configuration lives in the overlay, not in the image:

```sh
uci set system.@system[0].hostname='WRE6505'
uci set system.@system[0].zonename='Europe/Warsaw'
uci set system.@system[0].timezone='CET-1CEST,M3.5.0,M10.5.0/3'
uci delete network.lan.ipaddr; uci delete network.lan.ip6assign
uci set network.lan.proto='dhcp'
uci set network.lan6=interface; uci set network.lan6.device='@lan'
uci set network.lan6.proto='dhcpv6'; uci set network.lan6.reqprefix='no'
uci set dhcp.lan.ignore='1'
uci set wireless.radio0.disabled='0'; uci set wireless.radio0.country='PL'
uci set wireless.radio0.channel='auto'; uci set wireless.radio0.htmode='VHT80'
uci set wireless.default_radio0.disabled='0'
uci set wireless.default_radio0.ssid='<ssid>'; uci set wireless.default_radio0.key='<password>'
uci set wireless.default_radio0.encryption='sae-mixed'; uci set wireless.default_radio0.ieee80211w='1'
uci set wireless.radio1.disabled='1'
uci commit
for s in firewall dnsmasq odhcpd; do /etc/init.d/$s disable; done
reboot
```

With `channel=auto` the radio picks a DFS channel when channels 36–48 are busy; DFS channels need a 60 s
channel availability check after every boot before the network appears.

## Open items

- **2.4 GHz throughput** is about 18 Mbit/s in both directions even with a good client
  ([details](openwrt-test-results.md#24-ghz)). Not investigated: HT40, the same client against the vendor
  firmware, rt2800soc A-MPDU and rate control.
- **Installation without UART:** whether the vendor web updater accepts an image with the `EdI0412zYx`
  marker or another vendor header; the validation code should be in `oem_source/`
  (`isorouter/models/ZYXEL_WRE6505AC_8MB_64MB_AAQB`).
- **AP/Repeater switch:** which position reports `pressed` is not determined; the switch has no function.
- **Upstream submission** of patch `0001` (pull request to openwrt/openwrt and a Table of Hardware entry).
- **Vendor firmware restore:** the official AAQB.5 `.bin` has not been compared with the backup format;
  restoring from the own backup is tested ([backup-and-recovery.md](backup-and-recovery.md)).

## Precautions

- Never write the `factory` partition, and never flash the dumps in `mtd_firmwares/` to another unit: they
  belong to a different unit and contain its calibration and MAC addresses.
- U-Boot menu options `7` and `9` rewrite the boot loader; a failure there needs an SPI programmer.
- Keep a full flash backup of each unit before installing.
- The vendor firmware is unsupported and has known vulnerabilities (for example CVE-2017-7964).
