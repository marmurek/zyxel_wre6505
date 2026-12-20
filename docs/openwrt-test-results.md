# OpenWrt 25.12 on WRE6505 v1: test results

Results of the first tests of the port in `openwrt-port/0001-ramips-add-support-for-Zyxel-WRE6505.patch`
on a WRE6505 v1 (vendor firmware V1.00(AAQB.5)C0). The hardware and throughput tests ran on the initramfs image
booted from RAM; the installation to flash is described below.

Build: openwrt/openwrt `openwrt-25.12` (v25.12.7, 28b2ec1), Linux 6.12.122, default package set of the
mt7620 subtarget plus `kmod-mt76x0e`.

## Booting the initramfs image from RAM

U-Boot menu option `1` loads images to 0x80a00000. The decompressed initramfs kernel (about 12.7 MB from
0x80000000) overlaps that area, and option `1` also stores the entered IP addresses and file name in the
U-Boot environment. The U-Boot command line (menu option `4`) avoids both:

```
MT7620 # tftpboot 0x82000000 openwrt-ramips-mt7620-zyxel_wre6505-initramfs-kernel.bin
MT7620 # bootm 0x82000000
```

`tftpboot` uses `ipaddr` and `serverip` from the environment. The TFTP server can be `tools/tftpd.py`.

## Hardware

| Function | Result |
|---|---|
| Console | ttyS0 (uartlite), 57600 8N1, `bootargs` from the DTS |
| Flash partitions | as in the DTS; `factory` read-only, `firmware` 0x50000–0x7e0000 |
| Ethernet | switch port 4 (ePHY), 100 Mbit/s full duplex, swconfig, VLANs disabled |
| MAC addresses | LAN and 2.4 GHz: Factory 0x4; 5 GHz: Factory 0x8004 (+1); same as the vendor firmware |
| Radio calibration | read from the `factory` nvmem cells (wmac at 0x0, mt76 at 0x8000) |
| 2.4 GHz | `phy1` / `radio1`, rt2800soc (RT6352), 2T2R, HT20/HT40 |
| 5 GHz | `phy0` / `radio0`, mt76x0e (MT7610E), 1T1R, VHT80 |
| LEDs | all 7 work (GPIO 24, 27, 28, 29, 32, 33, 60, active low, confirmed in the GPL U-Boot `board.c`) |
| Buttons | WPS (`KEY_WPS_BUTTON`) and AP/Repeater switch (`BTN_0`, `EV_SW`), interrupt driven |
| WPA3 | `sae-mixed` with `ieee80211w=1` on both bands; clients connect with `auth_alg=sae`, MFP active |

Known harmless boot message: `pci 0000:00:00.0: BAR 0 [mem size 0x80000000]: failed to assign` (PCIe
root port window on mt7620; the MT7610E behind it works).

Load order puts mt76x0e before rt2800soc, so the 5 GHz radio is `phy0` and the 2.4 GHz radio `phy1`.
The LED triggers in the DTS (`phy0tpt`, `phy1tpt`) rely on this order.

## Installation to flash

From the initramfs image booted from RAM: `sysupgrade -T` (image check), then `sysupgrade -n` with the
`squashfs-sysupgrade.bin` including `luci-light` (6947083 bytes of 7929856). Result:

- U-Boot boots the kernel from 0xbc050000 (`Verifying Checksum ... OK`).
- mtdsplit splits `firmware` into `kernel`, `rootfs` and `rootfs_data` (0xf0000, 15 erase blocks,
  960 KiB jffs2 overlay). The first boot formats the overlay in the background and takes about 3 minutes
  until the network is up; `mount_root: jffs2 not ready yet` is expected then.
- `u-boot`, `u-boot-env`, `factory`, `edienvram` and `edinvram` are unchanged (md5 compared with the backup).
- LuCI answers on http://192.168.1.1/ (login page).

After sysupgrade the partition numbers change (`kernel`, `rootfs`, `rootfs_data` are inserted as
mtd4–mtd6), so compare partitions by name from `/proc/mtd`, not by number.

## Throughput (iperf3)

The iperf3 server ran on the AP itself (package built from the `packages` feed, installed to RAM together
with `libatomic1`). The client was a Linux PC. Sending from the AP costs CPU time on the 580 MHz MIPS core,
so the "AP → client" values are a lower bound of what the AP forwards as a bridge.

| Link | Client | Client → AP | AP → client |
|---|---|---|---|
| Ethernet | PC, cable | 94 Mbit/s | 94 Mbit/s |
| 5 GHz, VHT80, SAE | mt7921e (internal), -43 dBm, VHT-MCS 9 | 206 Mbit/s | 107 Mbit/s |
| 5 GHz, VHT80, SAE | rtw88 8822bu (USB) | 149 Mbit/s | 123 Mbit/s |
| 2.4 GHz, HT20, SAE, ch 11 | mt7921e (internal), -35 dBm, MCS 12 | 17.6 Mbit/s | 18.8 Mbit/s |
| 2.4 GHz, HT20, ch 1/11 | rtw88 8822bu (USB) | 4–10 Mbit/s | 16–22 Mbit/s |

The 100 Mbit/s Ethernet port is the bottleneck of an AP with a wired uplink; the 5 GHz radio is faster.

### 2.4 GHz

The 2.4 GHz radio reaches only about 18 Mbit/s in both directions, even with a strong signal and a good
client. Observations:

- Encryption has no measurable effect: WPA2-PSK without MFP and WPA2/WPA3 with MFP give the same result.
- Channel 1 (shared with a strong neighbouring AP) and channel 11 give similar results.
- The AP's rate control estimates about 25–35 Mbit/s (`expected throughput` in `iw station get`), with
  link rates of MCS 12–15.
- The USB adapter results are limited by the adapter: UDP from the client reaches only 3–4 Mbit/s with
  0.3–1.2 % loss, and the link is asymmetric (client hears the AP at -42 dBm, AP hears the client at -62 dBm).
- UDP sent by iperf3 on the AP is CPU bound (15–26 Mbit/s on both bands) and does not measure the radio.

Not investigated yet:

- HT40 on 2.4 GHz.
- The same client against the vendor firmware, to tell whether the limit comes from the rt2800soc driver
  or from the hardware.
- rt2800soc A-MPDU and rate control behaviour (`/sys/kernel/debug/ieee80211/phy1/`).

## Reproducing the measurements

The PC is connected to the AP both by cable and over Wi-Fi in the same subnet, so local delivery and ARP
would bypass the radio. The tests therefore used a temporary address on the AP and bound the client to
the Wi-Fi interface:

```sh
# on the AP (RAM only)
ip addr add <free-ip>/24 dev br-lan
iperf3 -s -D

# on the PC
iperf3 -c <free-ip> --bind-dev <wifi-if> -t 12        # client -> AP
iperf3 -c <free-ip> --bind-dev <wifi-if> -t 12 -R     # AP -> client
```

Compare the interface counters on the AP (`/sys/class/net/phyN-ap0/statistics/{rx,tx}_bytes`) before and
after a run to confirm that the traffic went over the radio.
