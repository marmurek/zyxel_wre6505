# Backup and recovery (WRE6505 v1)

This document describes how to make a full flash backup of a Zyxel WRE6505 v1 running the vendor firmware
(tested on V1.00(AAQB.5)C0) and how to restore it. The procedures were tested on real hardware.

Never flash the dumps from `mtd_firmwares/` to another unit: the `Factory` partition contains per-unit
radio calibration and MAC addresses. Each unit needs its own backup.

## Requirements

- USB-UART adapter, **3.3 V** logic level (GND/TX/RX only, VCC not connected), terminal at 57600 8N1.
- Ethernet cable between the PC and the device.
- For recovery: a TFTP server on the PC (`tools/tftpd.py` or any other).

## Flash layout (vendor `/proc/mtd`)

| Offset | Size | Name | Notes |
|---|---|---|---|
| 0x000000 | 0x800000 | ALL | whole flash |
| 0x000000 | 0x030000 | Bootloader | U-Boot 1.1.3 |
| 0x030000 | 0x010000 | Config | U-Boot environment |
| 0x040000 | 0x010000 | Factory | MAC at 0x4/0x28, 2.4 GHz EEPROM at 0x0, 5 GHz EEPROM at 0x8000 |
| 0x050000 | 0x120000 | Kernel | uImage start |
| 0x170000 | 0x690000 | RootFS | squashfs; overlaps EDIENVRAM/EDINVRAM |
| 0x7e0000 | 0x010000 | EDIENVRAM | vendor configuration |
| 0x7f0000 | 0x010000 | EDINVRAM | vendor configuration (SSID, WPS PIN, serial number) |

The vendor uImage header at 0x50000 covers **both kernel and squashfs** (data size 3977152 bytes),
so the kernel partition alone is not a bootable image.

## Backup from the vendor firmware

The vendor firmware opens a root shell on the UART console. Its BusyBox has no `nc`, `tftp` or `ftpput`,
but `mini_httpd` is available, so the dump is copied to RAM and downloaded over HTTP.
The flash is only read, through the read-only `/dev/mtdNro` nodes.

On the device (UART shell):

```sh
mkdir -p /tmp/bk
cat /dev/mtd0ro > /tmp/bk/mtd0_ALL.bin
md5sum /tmp/bk/mtd0_ALL.bin /dev/mtd0ro      # two independent reads, hashes must match
for i in 1 2 3 4 5 6 7; do md5sum /dev/mtd${i}ro; done
mini_httpd -d /tmp/bk -u root -p 8081 -i /tmp/bk_httpd.pid   # "-u root" is required, there is no user "nobody"
```

On the PC (device IP from `ifconfig br0`):

```sh
curl -o mtd0_ALL.bin http://<device-ip>:8081/mtd0_ALL.bin
md5sum mtd0_ALL.bin
```

Split the dump into partitions and compare each with the hashes computed on the device:

```sh
cut() { dd if=mtd0_ALL.bin of=$1 bs=64k skip=$(( $2 / 0x10000 )) count=$(( $3 / 0x10000 )) status=none; }
cut mtd1_Bootloader.bin 0x0      0x30000
cut mtd2_Config.bin     0x30000  0x10000
cut mtd3_Factory.bin    0x40000  0x10000
cut mtd4_Kernel.bin     0x50000  0x120000
cut mtd5_RootFS.bin     0x170000 0x690000
cut mtd6_EDINVRAM.bin   0x7f0000 0x10000
cut mtd7_EDIENVRAM.bin  0x7e0000 0x10000
```

Create the restore image for U-Boot (vendor kernel + rootfs, without the EDI* partitions):

```sh
dd if=mtd0_ALL.bin of=oem_firmware_0x50000-0x7e0000.bin bs=64k skip=5 count=121   # 0x790000 bytes
```

Clean up on the device: `kill $(cat /tmp/bk_httpd.pid); rm -rf /tmp/bk /tmp/bk_httpd.pid`.

Keep the backup in at least two other places. It contains per-unit data and passwords, so do not publish it.

## U-Boot recovery menu

Press a key on the UART console during the boot countdown:

| Key | Action |
|---|---|
| `1` | Load image via TFTP to RAM (0x80a00000) and boot it. Flash is not written. |
| `2` | Load image via TFTP and write it to flash at 0x50000, then boot. |
| `3` | Boot from flash (default). |
| `4` | U-Boot command line. |
| `7`, `9` | Write the bootloader. **Do not use.** |

Defaults: device 192.168.1.6, TFTP server 192.168.1.5, file name `WRE6505_V1.00(AAQB.0)B5_upg.bin`.
The prompts are pre-filled with the default value and can be edited with backspace.

The bootloader lies outside every area that OpenWrt or the TFTP options write to (the OpenWrt `u-boot`
partition is read-only), so the menu stays available even if the installed firmware does not boot.

## Restore the vendor firmware

### U-Boot works

1. Set the PC address to 192.168.1.5/24, connect the cable, start the TFTP server with
   `oem_firmware_0x50000-0x7e0000.bin` (example: `python3 tools/tftpd.py <dir> 192.168.1.5`).
2. Power on the device, press `2`, confirm with `Y`.
3. Enter device IP 192.168.1.6, server IP 192.168.1.5 and the file name.

The image ends at 0x7e0000, so Bootloader, Config, Factory and the EDI* partitions are not modified.

Verified without writing to flash: option `1` with `oem_firmware_0x50000-0x7e0000.bin` transfers 7929856 bytes,
passes `Verifying Checksum ... OK` and boots the vendor kernel from RAM, which then mounts the rootfs from flash.
Option `1` with `mtd4_Kernel.bin` alone fails with `Bad Data CRC` (see the uImage note above).

### OpenWrt is running

The OpenWrt `firmware` partition starts at 0x50000 and is 0x790000 bytes long, the same area as the restore image:

```sh
scp oem_firmware_0x50000-0x7e0000.bin root@192.168.1.1:/tmp/
mtd -r write /tmp/oem_firmware_0x50000-0x7e0000.bin firmware
```

### U-Boot is broken (no menu on UART)

Use an SPI programmer (e.g. CH341A **switched to 3.3 V**) with a SOIC8 clip on the MX25L6405D/6406E,
with the board unpowered, and write the full dump:

```sh
flashrom -p ch341a_spi -r before_restore.bin
flashrom -p ch341a_spi -w mtd0_ALL.bin
```

This restores the whole flash, including U-Boot, Factory and the EDI* partitions.

### Only Factory is damaged

Write `mtd3_Factory.bin` back at 0x40000, preferably with an SPI programmer.
