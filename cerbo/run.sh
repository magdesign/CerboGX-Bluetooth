#!/bin/sh
# Keeps magi-ble-battery.py running on the Cerbo GX. Started from
# /data/rc.local at boot; /data survives Venus OS firmware updates.
DIR=/data/magi-ble-battery
LOG=/var/log/magi-ble-battery.log
while :; do
	python3 -u "$DIR/magi-ble-battery.py" > "$LOG" 2>&1
	sleep 10
done
