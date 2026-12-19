#!/bin/sh
# Installs the Victron Battery app for the current user. Run it on the phone,
# from a copy of the whole repository (it needs ../read-battery.py).
set -e
cd "$(dirname "$0")"
bin="$HOME/.local/bin"
apps="$HOME/.local/share/applications"
mkdir -p "$apps"
install -D -m 755 ../read-battery.py "$bin/read-battery.py"
install -D -m 755 victron-battery.py "$bin/victron-battery"
sed "s|^Exec=.*|Exec=$bin/victron-battery|" org.magi.victronBattery.desktop \
	> "$apps/org.magi.victronBattery.desktop"
echo "Victron Battery is installed, open it from the app menu"
