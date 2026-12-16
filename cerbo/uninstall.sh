#!/bin/sh
# Run on the Cerbo GX as root: stops the broadcast and removes it.
DIR=/data/magi-ble-battery
pkill -f "$DIR/run.sh" 2>/dev/null
pkill -f "$DIR/magi-ble-battery.py" 2>/dev/null
rm -f /var/run/magi-ble-battery.pid /var/log/magi-ble-battery.log
[ -f /data/rc.local ] && sed -i "/# magi-ble-battery/d" /data/rc.local
rm -rf "$DIR"
# Victron's own Bluetooth advertisement (VictronConnect) on again
svc -u /service/vesmart-server 2>/dev/null
echo "removed"
