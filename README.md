# victron-ble-battery

Read the battery state of a Victron system on a phone over Bluetooth:
no Wi-Fi, no pairing, no connection.

The Cerbo GX already knows the battery state (from the BMS on its
BMS-Can port). Victron does not send it over Bluetooth, so a small
script on the Cerbo broadcasts it, and the phone only listens.

```
cerbo/magi-ble-battery.py   broadcaster, runs on the Cerbo
cerbo/run.sh                restarts it if it stops
cerbo/install.sh            installs it on the Cerbo (also autostart)
cerbo/uninstall.sh          removes it again
wifi-name/                  optional: give the Cerbo's Wi-Fi hotspot its own name
read-battery.py             reader, runs on the phone (OP6, Poco, any Linux with BlueZ)
```

Tested with a Cerbo GX on Venus OS v3.66 and a OnePlus 6 (Fedora).

## What is sent

Every 5 s the Cerbo reads from its D-Bus: battery state of charge,
voltage, current, power, time to go and temperature
(`com.victronenergy.system /Dc/Battery/*`), lowest and highest cell
voltage (from the active battery service, i.e. the BMS), solar power
(`/Dc/Pv/Power`) and AC loads (`/Ac/Consumption/L1..L3/Power`, summed),
and puts them in an extra Bluetooth LE advertisement. Victron's own
advertisement (VictronConnect) is left alone: the Cerbo's controller
has 4 advertising slots and Victron uses one.

Manufacturer data, company id `0xFFFF` (no company, so Victron apps
ignore it), 24 bytes, little endian (with the flags this fills the 31
bytes of an advertisement exactly). Version 1 had only the first 14
bytes; the reader understands both.

| Offset | Type | Value |
|---|---|---|
| 0 | 2 bytes | `MB` (magic) |
| 2 | u8 | version, 2 |
| 3 | u16 | state of charge, 0.1 % (`0xFFFF` unknown) |
| 5 | u16 | voltage, 0.01 V (`0xFFFF` unknown) |
| 7 | i16 | current, 0.1 A, + = charging (`0x7FFF` unknown) |
| 9 | i16 | power, W (`0x7FFF` unknown) |
| 11 | u16 | time to go, minutes (`0xFFFF` unknown) |
| 13 | u8 | counter, +1 on every change |
| 14 | i16 | battery temperature, 0.1 °C (`0x7FFF` unknown) |
| 16 | u16 | lowest cell voltage, mV (`0xFFFF` unknown) |
| 18 | u16 | highest cell voltage, mV (`0xFFFF` unknown) |
| 20 | u16 | solar power, W (`0xFFFF` unknown) |
| 22 | u16 | AC loads, W (`0xFFFF` unknown) |

It is not encrypted: anyone nearby with a Bluetooth scanner can read
the battery level.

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
line to `/data/rc.local` (start at boot), and starts it. `/data`
survives Venus OS firmware updates. Running it again updates the files
and restarts the broadcast.

Check it:
```
ssh root@172.24.24.1 "cat /var/log/magi-ble-battery.log"
```
should show `advertising, payload 4d4202...`.

SSH on LAN can be switched off again afterwards; the broadcast keeps
running.

## Remove from the Cerbo

```
scp cerbo/uninstall.sh root@172.24.24.1:/tmp/
ssh root@172.24.24.1 "sh /tmp/uninstall.sh && rm /tmp/uninstall.sh"
```

This stops it, removes `/data/magi-ble-battery/` and the line in
`/data/rc.local`. Nothing else on the Cerbo was changed.

## Read the levels on the OP6

Needs Python 3 with PyGObject (in the magi Fedora image) and bluetooth
on. The phone has to be within Bluetooth range of the Cerbo.

Install (from this folder on the PC, OP6 on USB):
```
scp read-battery.py op6:.local/bin/
```

Use (on the OP6):
```
bluetoothctl power on
~/.local/bin/read-battery.py              # once, prints:
                                          #   Battery 55.0 %  discharging  49.75 V  -1.1 A  -54 W
                                          #   Temp 9.0 °C  cells 3.316 - 3.320 V
                                          #   Solar 0 W  AC loads 43 W
~/.local/bin/read-battery.py --watch      # print every change, Ctrl+C to stop
~/.local/bin/read-battery.py --json       # one JSON line, for scripts
```

`charging` / `discharging` / `idle` comes from the sign of the battery
current (as in the Venus OS GUI): above +0.1 A charging, below -0.1 A
discharging. It is worked out on the phone, so the broadcast stays the
same.

It gives up after 60 s with `no Victron battery broadcast found` (exit
code 1) when the Cerbo is out of range or the broadcast is not running.

Remove: `rm ~/.local/bin/read-battery.py`.

## Optional: rename the Cerbo's Wi-Fi hotspot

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

The Cerbo's Bluetooth (a Realtek RTL8723D Wi-Fi + Bluetooth chip on USB
inside the case) is much weaker than a SmartSolar's: in one test the Cerbo
received the SmartSolar at -48 dBm, a PC further away still at -78
dBm, but that PC did not hear the Cerbo at all. Near the edge of the
range packets get through only now and then, so a read can take from a
few seconds to a minute, or fail.

To help with that, the broadcast uses a 100 ms interval (the shortest
allowed for this kind of advertisement; Victron's own uses 152.5 ms)
and the reader waits up to 60 s. A BlueZ advertisement `Duration`
(more air time for ours) is not used: with it the Cerbo stopped
sending Victron's advertisement, so VictronConnect would not find the
Cerbo any more.

What really helps is a shorter distance or fewer walls between the
phone and the Cerbo.

Once (2026-12-16) the phone received nothing from the Cerbo for a long
time, not even Victron's own Cerbo advertisement, while the Cerbo
reported advertising as enabled; rebooting the Cerbo made it work
again. Reloading the Bluetooth firmware or switching Bluetooth off and
on did not help, so it was probably the range and not the Cerbo.
