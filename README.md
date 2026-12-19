# victron-ble-battery

**Read the battery state of a Victron system over Bluetooth:**
**no Wi-Fi, no pairing, no connection**

The Cerbo GX already knows the battery state (from the BMS on its
BMS-Can port). Victron does not send it over Bluetooth, so a small
script on the Cerbo broadcasts it, and the bluetooth device only listens.

```
cerbo/magi-ble-battery.py   broadcaster, runs on the Cerbo
cerbo/run.sh                restarts it if it stops
cerbo/install.sh            installs it on the Cerbo (also autostart)
cerbo/uninstall.sh          removes it again
wifi-name/                  optional: give the Cerbo's Wi-Fi hotspot its own name
read-battery.py             reader, runs on the phone (OP6, Poco, any Linux with BlueZ)
gui/                        the same as an app with symbols (GTK 4)
```

Tested with a Cerbo GX on Venus OS v3.66 and a linuxphone (Fedora), but should work with every device.

## What is sent

Every 10 s the Cerbo reads from its D-Bus: battery state of charge,
voltage, current, power and temperature\
(`com.victronenergy.system /Dc/Battery/*`),\
lowest and highest cell
voltage (from the active battery service, i.e. the BMS), solar power\
(`/Dc/Pv/Power`), AC loads (`/Ac/Consumption/L1..L3/Power`, summed)\
the generator start/stop state\
(`com.victronenergy.generator.startstop0`),\ 
whether the MultiPlus has
power at its AC input, and its own IPv4 address, and puts them in a Bluetooth LE
advertisement sent every 250 ms.

**Victron's own Bluetooth advertisement is switched off**
(`vesmart-server`, used by VictronConnect to find the Cerbo and only show
its network settings). 

VictronConnect still reaches the Cerbo over Wi-Fi
or Ethernet; `uninstall.sh` switches Victron's advertisement on again.

Manufacturer data, company id `0xFFFF` (no company, so Victron apps
ignore it), 24 bytes, little endian (with the flags this fills the 31
bytes of an advertisement exactly).

The reader also understands the
older versions: 1 and 2 (bytes 9-10 battery power, then time to go
and a counter; no IP) and 3 (bytes 9-10 battery power). Version 4
sends no battery power; the reader shows voltage x current.

| Offset | Type | Value |
|---|---|---|
| 0 | 2 bytes | `MB` (magic) |
| 2 | u8 | version, 4 |
| 3 | u16 | state of charge, 0.1 % (`0xFFFF` unknown) |
| 5 | u16 | voltage, 0.01 V (`0xFFFF` unknown) |
| 7 | i16 | current, 0.1 A, + = charging (`0x7FFF` unknown) |
| 9 | u8 | generator (`0xFF` no generator start/stop): bit 0 on (the Cerbo's start signal), bit 1 manual start, bit 2 auto start enabled, bit 3 error, bits 4-7 reason (`/RunningByConditionCode`: 0 stopped, 1 manual, 2 test run, 3 loss of communication, 4 SoC, 5 AC load, 6 battery current, 7 battery voltage, 8 inverter temperature, 9 inverter overload) |
| 10 | u8 | AC input of the MultiPlus: bit 0 known, bit 1 connected |
| 11 | i16 | battery temperature, 0.1 °C (`0x7FFF` unknown) |
| 13 | u16 | lowest cell voltage, mV (`0xFFFF` unknown) |
| 15 | u8 | highest minus lowest cell voltage, mV (`0xFF` unknown) |
| 16 | u16 | solar power, W (`0xFFFF` unknown) |
| 18 | u16 | AC loads, W (`0xFFFF` unknown) |
| 20 | 4 bytes | Cerbo IPv4 address: LAN (Ethernet or Wi-Fi client) if it has one, else its hotspot address; `0.0.0.0` none |

> [!WARNING]
> It is not encrypted:
> anyone nearby with a Bluetooth scanner can read the battery level!



## Install on the Cerbo

1. On the Cerbo (screen or Remote Console): Settings → General →
   Access level → Superuser (hold the Access level row for about 5 s
   if Superuser is not in the list), set a root password, and switch
   on **SSH on LAN**. The Cerbo's factory default password, asked
   when you change the access level, is `ZZZ`.
2. Connect to the Cerbo's network: its Wi-Fi hotspot
   (`venus-HQ...`, Cerbo at `172.24.24.1`) or your LAN.
3. Back up the settings first:
   ```
   ssh root@172.24.24.1 "tar -C / -czf - --exclude=data/log --exclude=data/vrmfilescache data" > cerbo-data.tar.gz
   ```
4. Copy and install:
   ```
   scp -r cerbo root@172.24.24.1:/tmp/
   ssh root@172.24.24.1 "cd /tmp/cerbo && sh install.sh && rm -rf /tmp/cerbo"
   ```

`install.sh` copies the files to `/data/magi-ble-battery/`, adds one
line to `/data/rc.local` (start at boot), and starts it; `run.sh`
switches Victron's own Bluetooth advertisement off (see above). `/data`
survives Venus OS firmware updates. Running it again updates the files
and restarts the broadcast.

Check it:
```
ssh root@172.24.24.1 "cat /var/log/magi-ble-battery.log"
```
should show `advertising, payload 4d4203...`.

SSH on LAN can be switched off again afterwards; the broadcast keeps
running.

## Remove from the Cerbo

```
scp cerbo/uninstall.sh root@172.24.24.1:/tmp/
ssh root@172.24.24.1 "sh /tmp/uninstall.sh && rm /tmp/uninstall.sh"
```

This stops it, removes `/data/magi-ble-battery/` and the line in
`/data/rc.local`, and switches Victron's own Bluetooth advertisement
on again. Nothing else on the Cerbo was changed.

## Read the levels on a bt device

Needs Python 3 with PyGObject and bluetooth on.

Install (from this folder):
```
scp read-battery.py op6:.local/bin/
```

Useage:
```
bluetoothctl power on
~/.local/bin/read-battery.py              # once
~/.local/bin/read-battery.py --watch      # print every change, Ctrl+C to stop
~/.local/bin/read-battery.py --json       # one JSON line, for scripts
```

Output:
```
Battery 65% discharging
49.95 V -1.1 A -54 W
Temp 11°C
cells 3.330 - 3.333 V

AC loads 43 W
Solar in 0 W

Genset On
Cerbo IP 172.24.24.1
```

"Genset On" is the Cerbo's generator start signal (its relay). The
broadcast carries more (reason, manual start, auto start, error, AC
input); `--json` shows all of it.

`charging` / `discharging` / `idle` comes from the sign of the battery
current (as in the Venus OS GUI): above +0.1 A charging, below -0.1 A
discharging. It is worked out on the phone, so the broadcast stays the
same.

It gives up after 60 s with `no Victron battery broadcast found` (exit
code 1) when the Cerbo is out of range or the broadcast is not running.

Remove: `rm ~/.local/bin/read-battery.py`.

## App

<img src="gui/screenshot.png" width="300" alt="Battery with its level, and symbols for solar, loads, temperature, generator, cells and IP">

*Screenshot with sample data.*

Needs GTK 4.14 or newer, PyGObject and BlueZ. Copy this repository to the
phone and run there (no root needed, run it again to update):
```
./gui/install.sh
```
Then open **Victron Battery** from the app menu.

| Symbol | Value |
|---|---|
| Battery | state of charge: green, orange below 30 %, red below 15 %; a bolt while charging |
| Sun | solar power |
| House | AC loads |
| Thermometer | battery temperature |
| G in a circle | generator: green when on, red on an error |
| Three cells | lowest and highest cell voltage |
| Globe | IP address of the Cerbo |

Below the battery: its power, voltage and current (+ = charging).
Everything turns grey when the Cerbo was not heard for 60 s. If Bluetooth
is off, a button switches it on. The app only scans while it is in front
and the screen is on.

Remove:
```
rm ~/.local/bin/victron-battery ~/.local/bin/read-battery.py ~/.local/share/applications/org.magi.victronBattery.desktop
```

## Optional Info: rename the Cerbo's Wi-Fi hotspot

Venus OS names its hotspot `venus-<serial>-<id>` and has no setting to
change it. At every start it writes `/run/hostapd.conf`, and only if
that file does not exist yet. `wifi-name/wifi-name.sh` waits for the
file, replaces the `ssid=` line and restarts the hotspot. The key stays
the factory one (as on the sticker).

Install (`solarsystem-01` is the new name):
```
scp -r wifi-name root@172.24.24.1:/tmp/
ssh root@172.24.24.1 "cd /tmp/wifi-name && sh install.sh solarsystem-01; rm -rf /tmp/wifi-name"
```
The hotspot restarts and the connection drops: connect to the new
name with the same key. The Cerbo stays at `172.24.24.1`. On a phone
with NetworkManager, the saved connection can be renamed instead of
added again:
```
nmcli con modify venus-HQ... 802-11-wireless.ssid solarsystem-01 connection.id solarsystem-01
```

Remove (back to the factory name; the connection drops again):
```
scp wifi-name/uninstall.sh root@172.24.24.1:/tmp/
ssh root@172.24.24.1 "sh /tmp/uninstall.sh; rm /tmp/uninstall.sh"
```

Things to know:
- The name and QR code on the Cerbo's sticker no longer match.
- Every device that knew the old name has to connect again.
- If a Venus OS update changes how the hotspot is set up, the Cerbo
  falls back to the factory name; nothing else breaks.
- If the hotspot does not come up, the Cerbo can still be reached via
  its screen or Remote Console, Ethernet, or VictronConnect over
  Bluetooth. Removing the `# magi-wifi-name` line from `/data/rc.local`
  and rebooting restores the factory name.
- Log: `/var/log/magi-wifi-name.log`.

## Troubleshooting

The first version sent our advertisement next to Victron's. After a
while the Cerbo stopped sending over Bluetooth at all (VictronConnect
could not see it either) while the chip still reported advertising as
enabled; reloading the Bluetooth firmware did not help, only a reboot.
Without our broadcast, after a reboot, the Cerbo was heard at -51 to
-55 dBm from 1.5 m. That is why Victron's advertisement is now
switched off (see "What is sent").

`tools/ble-watch.py` (on the phone) logs every 5 minutes how often and
how strong the Cerbo, our broadcast and the SmartSolar were heard in a
30 s scan:
```
systemd-run --user --unit cerbo-ble-watch --collect python3 -u ~/ble-watch.py
cat ~/cerbo-ble-watch.log
systemctl --user stop cerbo-ble-watch
```
