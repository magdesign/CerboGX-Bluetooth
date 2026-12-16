#!/bin/sh
# Run on the Cerbo GX as root, from the folder with these files.
set -e
DIR=/data/magi-ble-battery
mkdir -p "$DIR"
cp magi-ble-battery.py run.sh "$DIR/"
chmod 755 "$DIR/run.sh" "$DIR/magi-ble-battery.py"
LINE="start-stop-daemon -S -b -m -p /var/run/magi-ble-battery.pid -x $DIR/run.sh  # magi-ble-battery"
[ -f /data/rc.local ] || printf '#!/bin/sh\n' > /data/rc.local
sed -i "/# magi-ble-battery/d" /data/rc.local
echo "$LINE" >> /data/rc.local
chmod 755 /data/rc.local
# (re)start: stop a running copy first, so the new file is used
pkill -f "$DIR/run.sh" || true
pkill -f "$DIR/magi-ble-battery.py" || true
start-stop-daemon -S -b -m -p /var/run/magi-ble-battery.pid -x "$DIR/run.sh"
echo "installed; log: /var/log/magi-ble-battery.log"
