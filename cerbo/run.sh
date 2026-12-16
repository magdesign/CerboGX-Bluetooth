#!/bin/sh
# Keeps magi-ble-battery.py running on the Cerbo GX. Started from
# /data/rc.local at boot; /data survives Venus OS firmware updates.
#
# Also switches off Victron's own Bluetooth advertisement
# (vesmart-server, VictronConnect over Bluetooth), so the Cerbo's chip
# has only one advertisement to send; see magi-ble-battery.py.
# uninstall.sh switches it on again.
DIR=/data/magi-ble-battery
LOG=/var/log/magi-ble-battery.log

# at boot the service may not be up yet: wait for it (max 2 min)
i=0
while [ ! -d /service/vesmart-server/supervise ] && [ $i -lt 120 ]; do
	sleep 1
	i=$((i + 1))
done
svc -d /service/vesmart-server 2>/dev/null

while :; do
	python3 -u "$DIR/magi-ble-battery.py" > "$LOG" 2>&1
	sleep 10
done
