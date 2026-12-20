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
extract() { dd if=mtd0_ALL.bin of=$1 bs=64k skip=$(( $2 / 0x10000 )) count=$(( $3 / 0x10000 )) status=none; }
extract mtd1_Bootloader.bin 0x0      0x30000
extract mtd2_Config.bin     0x30000  0x10000
extract mtd3_Factory.bin    0x40000  0x10000
extract mtd4_Kernel.bin     0x50000  0x120000
extract mtd5_RootFS.bin     0x170000 0x690000
extract mtd6_EDINVRAM.bin   0x7f0000 0x10000
extract mtd7_EDIENVRAM.bin  0x7e0000 0x10000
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

The prompts for device IP, server IP and file name are pre-filled from the U-Boot environment and can be
edited with backspace. Factory values on the tested unit: device 192.168.2.1, server 192.168.2.100,
file name `WRE6505_V1.00(AAQB.0)B5_upg.bin`.

Options `1` and `2` store the entered values in the U-Boot environment (`saveenv`, first 4 KiB of the
`Config` partition), so option `1` is not completely free of flash writes. Only that block changes;
Bootloader, Factory, kernel, rootfs and the Ralink NVRAM block at Config+0x2000 stay untouched.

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
The same test passes with `tools/tftpd.py` as the server: 7929856 bytes in one transfer, checksum OK,
vendor firmware boots from RAM. Entering the values already stored in the environment leaves the `Config`
partition unchanged.

### OpenWrt is running

The OpenWrt `firmware` partition starts at 0x50000 and is 0x790000 bytes long, the same area as the restore image.
OpenWrt has no SFTP server, so current OpenSSH `scp` needs `-O` (legacy SCP protocol):

```sh
scp -O oem_firmware_0x50000-0x7e0000.bin root@192.168.1.1:/tmp/
```

OpenWrt booted from RAM (initramfs) does not use the flash, so the partition can be written directly:

```sh
mtd -r write /tmp/oem_firmware_0x50000-0x7e0000.bin firmware
```

OpenWrt installed in flash runs from the `firmware` partition itself. Use `sysupgrade`, which moves to a RAM
root before writing; `-F` accepts the vendor image without OpenWrt metadata, `-n` skips the configuration backup:

```sh
sysupgrade -F -n /tmp/oem_firmware_0x50000-0x7e0000.bin
```

### U-Boot is broken (no menu on UART)

Use an SPI programmer (e.g. CH341A **switched to 3.3 V**) with a SOIC8 clip on the MX25L6405D/6406E,
with the board unpowered. The chip IDs of MX25L6405D and MX25L6406E/6408E are identical, so flashrom asks
for a chip definition: run `flashrom -p ch341a_spi` first and pass one of the listed names with `-c`.
Then write the full dump (flashrom verifies after writing):

```sh
flashrom -p ch341a_spi -c "<chip>" -r before_restore.bin
flashrom -p ch341a_spi -c "<chip>" -w mtd0_ALL.bin
```

This restores the whole flash, including U-Boot, Factory and the EDI* partitions.

### Only Factory is damaged

flashrom writes the whole chip, so put the Factory backup into a fresh read of the chip and write that back.
Only the 64 KiB at 0x40000 differ, the rest is the current content:

```sh
flashrom -p ch341a_spi -c "<chip>" -r current.bin
cp current.bin fixed.bin
dd if=mtd3_Factory.bin of=fixed.bin bs=64k seek=4 conv=notrunc
cmp -l current.bin fixed.bin | awk '{ if ($1 - 1 < 262144 || $1 - 1 >= 327680) bad = 1 } END { exit bad }' && echo "only Factory differs"
flashrom -p ch341a_spi -c "<chip>" -w fixed.bin
```
