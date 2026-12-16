#!/bin/sh
# Run on the Cerbo GX as root: sh install.sh <name>
# The name must be 1-32 characters: letters, digits, '-', '_', '.'.
set -e
name="$1"
case "$name" in
	""|*[!A-Za-z0-9._-]*) echo "usage: sh install.sh <name>  (letters, digits, - _ .)"; exit 1 ;;
esac
[ ${#name} -le 32 ] || { echo "name longer than 32 characters"; exit 1; }
DIR=/data/magi-wifi-name
mkdir -p "$DIR"
cp wifi-name.sh "$DIR/"
chmod 755 "$DIR/wifi-name.sh"
echo "$name" > "$DIR/name"
LINE="$DIR/wifi-name.sh > /var/log/magi-wifi-name.log 2>&1 &  # magi-wifi-name"
[ -f /data/rc.local ] || printf '#!/bin/sh\n' > /data/rc.local
sed -i "/# magi-wifi-name/d" /data/rc.local
echo "$LINE" >> /data/rc.local
chmod 755 /data/rc.local
# apply now, detached: the hotspot restarts and drops this connection
setsid "$DIR/wifi-name.sh" > /var/log/magi-wifi-name.log 2>&1 < /dev/null &
echo "installed; the hotspot is now called $name (reconnect to it)"
