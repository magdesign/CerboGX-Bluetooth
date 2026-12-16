#!/bin/sh
# Give the Cerbo GX Wi-Fi hotspot its own name (SSID).
#
# Venus OS builds the hotspot config at start in /run/hostapd.conf
# (name venus-<serial>-<id>, key from the device) and only builds it if
# the file does not exist yet. This waits for that file, replaces the
# ssid line and restarts the hotspot. The key stays the factory one.
# Started from /data/rc.local at boot; /run is cleared at every boot,
# so without this script the Cerbo is back to the factory name.

NAME_FILE=/data/magi-wifi-name/name
CONF=/run/hostapd.conf

name=$(cat "$NAME_FILE" 2>/dev/null)
[ -n "$name" ] || exit 0

# wait up to 5 min for Venus OS to create the config (hotspot on)
i=0
while [ ! -s "$CONF" ]; do
	i=$((i + 1))
	[ $i -gt 300 ] && { echo "no $CONF (hotspot off?)"; exit 0; }
	sleep 1
done

grep -qx "ssid=$name" "$CONF" && exit 0

sed -i "s/^ssid=.*/ssid=$name/" "$CONF"
echo "hotspot name set to $name"
svc -t /service/hostapd
