#!/bin/sh
# Run on the Cerbo GX as root: back to the factory hotspot name.
[ -f /data/rc.local ] && sed -i "/# magi-wifi-name/d" /data/rc.local
rm -rf /data/magi-wifi-name /var/log/magi-wifi-name.log
# let Venus OS build its own config again, detached: the hotspot
# restarts and drops this connection
rm -f /run/hostapd.conf
setsid svc -t /service/hostapd < /dev/null > /dev/null 2>&1 &
echo "removed; the hotspot is back to venus-<serial>-<id> (reconnect to it)"
