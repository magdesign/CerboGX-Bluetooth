#!/usr/bin/python3
# Watch whether the Cerbo GX can be heard over Bluetooth LE.
# Every PERIOD_S seconds: scan SCAN_S seconds, then log one line with
# how often and how strong the Cerbo GX (Victron's own advertisement,
# by name), our battery broadcast (manufacturer data 0xFFFF 'MB') and
# the SmartSolar (as a reference) were heard. Listens only.
#
#   ble-watch.py [logfile]      default ~/cerbo-ble-watch.log

import os
import sys
import time

from gi.repository import Gio, GLib

PERIOD_S = 300
SCAN_S = 30
BZ = 'org.bluez'
ADAPTER = '/org/bluez/hci0'
WATCH = ('Cerbo GX', 'broadcast', 'SmartSolar')

log_path = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser('~/cerbo-ble-watch.log')
bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
loop = GLib.MainLoop()
names = {}      # device path -> name
ours = set()    # device paths sending our broadcast
hits = {}       # watched name -> list of RSSI
scanning = [False]


def call(path, iface, method, args=None):
	return bus.call_sync(BZ, path, iface, method, args, None, Gio.DBusCallFlags.NONE, -1, None)


def label(name):
	for w in WATCH:
		if name and name.startswith(w):
			return w
	return None


def seen(path, props):
	if 'Name' in props:
		names[path] = props['Name']
	md = props.get('ManufacturerData') or {}
	if 0xFFFF in md and bytes(md[0xFFFF])[:2] == b'MB':
		ours.add(path)
	w = 'broadcast' if path in ours else label(names.get(path))
	if w and scanning[0] and 'RSSI' in props:
		hits.setdefault(w, []).append(props['RSSI'])


def on_signal(conn, sender, path, iface, signal, params):
	if signal == 'InterfacesAdded':
		p, ifaces = params.unpack()
		if 'org.bluez.Device1' in ifaces:
			seen(p, ifaces['org.bluez.Device1'])
	elif signal == 'PropertiesChanged':
		ifc, changed, _ = params.unpack()
		if ifc == 'org.bluez.Device1':
			seen(path, changed)


def start_scan():
	hits.clear()
	try:
		call(ADAPTER, 'org.bluez.Adapter1', 'SetDiscoveryFilter', GLib.Variant('(a{sv})', ({
			'Transport': GLib.Variant('s', 'le'),
			'DuplicateData': GLib.Variant('b', True)},)))
		call(ADAPTER, 'org.bluez.Adapter1', 'StartDiscovery')
	except GLib.Error as e:
		write('scan failed: %s' % e.message)
		return True
	scanning[0] = True
	GLib.timeout_add_seconds(SCAN_S, stop_scan)
	return True


def stop_scan():
	scanning[0] = False
	try:
		call(ADAPTER, 'org.bluez.Adapter1', 'StopDiscovery')
	except GLib.Error:
		pass
	parts = []
	for w in WATCH:
		r = hits.get(w, [])
		parts.append('%s: %s' % (w, '%3d x, best %d dBm' % (len(r), max(r)) if r else '  -'))
	write('  '.join(parts))
	return False


def write(text):
	with open(log_path, 'a') as f:
		f.write('%s  %s\n' % (time.strftime('%F %T'), text))


bus.signal_subscribe(BZ, 'org.freedesktop.DBus.ObjectManager', 'InterfacesAdded',
		     None, None, Gio.DBusSignalFlags.NONE, on_signal)
bus.signal_subscribe(BZ, 'org.freedesktop.DBus.Properties', 'PropertiesChanged',
		     None, None, Gio.DBusSignalFlags.NONE, on_signal)
# names of devices BlueZ already knows
for path, ifaces in call('/', 'org.freedesktop.DBus.ObjectManager', 'GetManagedObjects').unpack()[0].items():
	if 'org.bluez.Device1' in ifaces and 'Name' in ifaces['org.bluez.Device1']:
		names[path] = ifaces['org.bluez.Device1']['Name']

write('watch started (scan %d s every %d s)' % (SCAN_S, PERIOD_S))
start_scan()
GLib.timeout_add_seconds(PERIOD_S, start_scan)
loop.run()
