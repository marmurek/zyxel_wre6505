# OpenWrt on WRE6505 v1: buttons and LEDs

Behaviour of the buttons and LEDs in the OpenWrt 25.12 image built from
`openwrt-port/0001-ramips-add-support-for-Zyxel-WRE6505.patch` and
`openwrt-port/0002-ramips-mt7620-WRE6505-factory-reset-on-long-WPS-press.patch`, without user changes.
The description follows the scripts in that image (`/etc/diag.sh`, `/etc/rc.button/*`,
`/etc/hotplug-preinit.json`, `/etc/board.d/01_leds`).

## LEDs

| LED (sysfs name) | GPIO | Behaviour |
|---|---|---|
| Power, green (`green:power`) | 29 | Status LED (`led-boot`, `led-failsafe`, `led-running`, `led-upgrade`): blinks during preinit, blinks fast in failsafe mode, blinks during sysupgrade, on while the system runs |
| LAN, green (`green:lan`) | 32 | `switch0` trigger, port mask 0x10 (switch port 4): on with link, blinks with traffic |
| 2.4G, green (`green:wlan-2ghz`) | 28 | `phy1tpt`: shows activity of the 2.4 GHz radio; off while the radio is disabled |
| 5G, green (`green:wlan-5ghz`) | 33 | `phy0tpt`: shows activity of the 5 GHz radio; off while the radio is disabled |
| 2.4G, red (`red:wlan-2ghz`) | 60 | not used, off |
| 5G, red (`red:wlan-5ghz`) | 24 | not used, off |
| WPS, blue (`blue:wps`) | 27 | not used, off |

All LEDs are active low. The `phy0tpt`/`phy1tpt` triggers depend on the 5 GHz radio being `phy0`
and the 2.4 GHz radio `phy1`, which follows from the module load order (mt76x0e before rt2800soc).

The drivers also register `mt76-phy0` and `rt2800soc-phy1::{assoc,quality,radio}`; the board
configuration does not use them.

Unused LEDs can be assigned in LuCI (System → LED Configuration) or with `uci` (`system.led_*`
sections), for example:

```sh
uci set system.led_wps=led
uci set system.led_wps.name='WPS'
uci set system.led_wps.sysfs='blue:wps'
uci set system.led_wps.trigger='default-on'
uci commit system && /etc/init.d/led restart
```

## WPS button

GPIO 25, `KEY_WPS_BUTTON`, hotplug button name `wps`.

- **During boot:** any button event except a switch starts failsafe mode
  (`/etc/hotplug-preinit.json` runs `/etc/rc.button/failsafe`, which ignores `TYPE=switch`).
  Press WPS while the power LED blinks at the start of preinit; the console also offers
  `Press the [f] key and hit [enter] to enter failsafe mode`. Failsafe starts without the user
  configuration at 192.168.1.1 with SSH.
- **During operation:** on release, `/etc/rc.button/wps` runs the scripts in `/etc/rc.wps/` in
  order until one succeeds. `$SEEN` holds the press duration in seconds.

  | Press | Action |
  |---|---|
  | shorter than 3 s | WPS push-button on interfaces configured for it (`40-wps_ap`); WPS is disabled by default, so nothing happens |
  | 3–9 s | nothing |
  | 10 s or longer | factory reset (`10-factory-reset`, patch 0002): the power LED blinks fast, then `factoryreset -y && reboot` |

  The action runs on release, so hold the button for at least 10 s and then let go.
  After the reset the device starts with the default configuration (static 192.168.1.1, DHCP
  server on LAN, Wi-Fi disabled). The script is part of the image, so it also works after a reset.
  `/etc/rc.button/reset` is not used: it handles the button named `reset`, which this device does not have.
  Tested on hardware: short presses do nothing; a 12 s press prints `FACTORY RESET` on the console,
  reboots and starts with the defaults. Back up the configuration first (`sysupgrade -b`) and restore
  it afterwards with `sysupgrade -r` if needed.
- **Without the patch 0002 image**, reset the configuration from failsafe mode with
  `firstboot -y && reboot`.

## AP/Repeater switch

GPIO 63, `BTN_0` with `EV_SW`, hotplug button name `BTN_0`.

The switch sends `pressed`/`released` events when it is moved; there is no `/etc/rc.button/BTN_0`,
so it has no function. It does not start failsafe mode. Which position corresponds to `pressed`
has not been determined yet; `cat /sys/kernel/debug/gpio` shows the current level of `mode`.

A handler can give it a function, for example switching the 2.4 GHz radio:

```sh
cat > /etc/rc.button/BTN_0 <<'EOF'
#!/bin/sh
# pressed/released follow the switch position
[ "$ACTION" = "pressed" ] && state=0 || state=1
uci set wireless.radio1.disabled="$state"
uci commit wireless
wifi reload
EOF
chmod +x /etc/rc.button/BTN_0
```
