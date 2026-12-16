#!/usr/bin/python3
# Read the battery state that magi-ble-battery broadcasts from a
# Victron Cerbo GX over Bluetooth LE. Listens only: no pairing, no
# connection, no Wi-Fi. Needs bluetooth on.
#
#   read-battery.py            print once and exit (timeout 60 s)
#   read-battery.py --watch    print every change
#   read-battery.py --json     one JSON line (for the bar/scripts)

import json
import struct
import sys

from gi.repository import Gio, GLib

COMPANY = 0xFFFF
TIMEOUT_S = 60

BZ = 'org.bluez'
ADAPTER = '/org/bluez/hci0'


GEN_REASONS = {0: 'stopped', 1: 'manual', 2: 'test run', 3: 'loss of communication',
	       4: 'state of charge', 5: 'AC load', 6: 'battery current',
	       7: 'battery voltage', 8: 'inverter temperature', 9: 'inverter overload'}


def gen_text(g):
	if g['error']:
		return 'error'
	if not g['running']:
		text = 'off'
	else:
		# the Cerbo's start signal; whether power comes: see AC input
		text = 'on (%s)' % g['reason']
	extra = []
	if g['manual_start']:
		extra.append('manual start on')
	if not g['auto_start']:
		extra.append('auto start off')
	return text + (', ' + ', '.join(extra) if extra else '')


def decode(data):
	if len(data) < 14 or data[:2] != b'MB' or data[2] not in (1, 2, 3, 4):
		return None
	ver = data[2]
	r = dict.fromkeys(('soc', 'voltage', 'current', 'power', 'time_to_go_min',
			   'temperature', 'cell_min', 'cell_max', 'solar_power',
			   'ac_loads', 'ip', 'generator', 'ac_in'))
	soc, volt, cur = struct.unpack('<HHh', data[3:9])
	r['soc'] = None if soc == 0xFFFF else soc / 10
	r['voltage'] = None if volt == 0xFFFF else volt / 100
	r['current'] = None if cur == 0x7FFF else cur / 10
	if ver < 4:
		power, = struct.unpack('<h', data[9:11])
		r['power'] = None if power == 0x7FFF else power
	elif r['voltage'] is not None and r['current'] is not None:
		r['power'] = round(r['voltage'] * r['current'])
	if ver >= 4 and data[10] & 1:
		r['ac_in'] = bool(data[10] & 2)
	if ver >= 4 and data[9] != 0xFF:
		g = data[9]
		r['generator'] = {
			'running': bool(g & 1), 'manual_start': bool(g & 2),
			'auto_start': bool(g & 4), 'error': bool(g & 8),
			'reason': GEN_REASONS.get(g >> 4, 'code %d' % (g >> 4)),
		}
	if ver in (1, 2):
		ttg, = struct.unpack('<H', data[11:13])
		r['time_to_go_min'] = None if ttg == 0xFFFF else ttg
	if ver == 2 and len(data) >= 24:
		temp, cmin, cmax, pv, ac = struct.unpack('<hHHHH', data[14:24])
		r['temperature'] = None if temp == 0x7FFF else temp / 10
		r['cell_min'] = None if cmin == 0xFFFF else cmin / 1000
		r['cell_max'] = None if cmax == 0xFFFF else cmax / 1000
		r['solar_power'] = None if pv == 0xFFFF else pv
		r['ac_loads'] = None if ac == 0xFFFF else ac
	if ver >= 3 and len(data) >= 24:
		temp, cmin, delta, pv, ac = struct.unpack('<hHBHH', data[11:20])
		r['temperature'] = None if temp == 0x7FFF else temp / 10
		r['cell_min'] = None if cmin == 0xFFFF else cmin / 1000
		r['cell_max'] = None if cmin == 0xFFFF or delta == 0xFF else (cmin + delta) / 1000
		r['solar_power'] = None if pv == 0xFFFF else pv
		r['ac_loads'] = None if ac == 0xFFFF else ac
		ip = data[20:24]
		r['ip'] = None if ip == bytes(4) else '.'.join(str(b) for b in ip)
	# Same rule as the Venus OS GUI: the sign of the battery current
	# (0.1 A dead band, the resolution of the broadcast)
	cur = r['current']
	r['state'] = None if cur is None else \
		'charging' if cur > 0.05 else 'discharging' if cur < -0.05 else 'idle'
	return r


def fmt(v, f, unit):
	return '?' if v is None else (f % v) + unit


def num(v, unit):
	# 65 instead of 65.0, 65.5 stays
	return '?' if v is None else ('%.1f' % v).rstrip('0').rstrip('.') + unit


def show(r, as_json):
	if as_json:
		print(json.dumps(r), flush=True)
		return
	lines = [
		'Battery %s %s' % (num(r['soc'], '%'), r['state'] or ''),
		'%s %s %s' % (fmt(r['voltage'], '%.2f', ' V'), fmt(r['current'], '%+.1f', ' A'),
			      fmt(r['power'], '%+d', ' W')),
		'Temp %s' % num(r['temperature'], '°C'),
		'cells %s - %s' % (fmt(r['cell_min'], '%.3f', ''), fmt(r['cell_max'], '%.3f', ' V')),
		'',
		'AC loads %s' % fmt(r['ac_loads'], '%d', ' W'),
		'Solar in %s' % fmt(r['solar_power'], '%d', ' W'),
	]
	if r['generator'] is not None:
		lines.append('Generator %s' % gen_text(r['generator']))
		if r['generator']['running'] and r['ac_in'] is False:
			lines.append('  but no power at the AC input!')
	if r['ac_in'] is not None:
		lines.append('AC input %s' % ('connected' if r['ac_in'] else 'none'))
	if r['time_to_go_min'] is not None:
		lines.insert(2, 'Time to go %dh%02d' % divmod(r['time_to_go_min'], 60))
	if r['ip'] is not None:
		lines += ['', 'Cerbo IP %s' % r['ip']]
	print('\n'.join(lines), flush=True)


def main():
	watch = '--watch' in sys.argv
	as_json = '--json' in sys.argv
	bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
	loop = GLib.MainLoop()
	state = {'last': None, 'rc': 1}

	def call(path, iface, method, args=None):
		return bus.call_sync(BZ, path, iface, method, args, None,
				     Gio.DBusCallFlags.NONE, -1, None)

	def handle(md):
		if md is None or COMPANY not in md:
			return
		r = decode(bytes(md[COMPANY]))
		if r is None:
			return
		key = tuple(r.values())
		if key != state['last']:
			state['last'] = key
			show(r, as_json)
		state['rc'] = 0
		if not watch:
			loop.quit()

	def on_signal(conn, sender, path, iface, signal, params):
		if signal == 'InterfacesAdded':
			_, ifaces = params.unpack()
			dev = ifaces.get('org.bluez.Device1')
			if dev:
				handle(dev.get('ManufacturerData'))
		elif signal == 'PropertiesChanged':
			ifc, changed, _ = params.unpack()
			if ifc == 'org.bluez.Device1':
				handle(changed.get('ManufacturerData'))

	bus.signal_subscribe(BZ, 'org.freedesktop.DBus.ObjectManager', 'InterfacesAdded',
			     None, None, Gio.DBusSignalFlags.NONE, on_signal)
	bus.signal_subscribe(BZ, 'org.freedesktop.DBus.Properties', 'PropertiesChanged',
			     None, None, Gio.DBusSignalFlags.NONE, on_signal)

	# Devices BlueZ already knows: an unpaired device is dropped 30 s
	# after the last scan, so its data is recent. BlueZ only signals
	# ManufacturerData when it changes, so without this a one-shot read
	# could wait for the next change.
	objs = call('/', 'org.freedesktop.DBus.ObjectManager', 'GetManagedObjects').unpack()[0]
	for ifaces in objs.values():
		dev = ifaces.get('org.bluez.Device1')
		if dev and dev.get('Adapter') == ADAPTER:
			handle(dev.get('ManufacturerData'))
	if state['rc'] == 0 and not watch:
		return 0

	# DuplicateData: report every advertisement, not only the first
	filt = GLib.Variant('(a{sv})', ({
		'Transport': GLib.Variant('s', 'le'),
		'DuplicateData': GLib.Variant('b', True),
	},))
	try:
		call(ADAPTER, 'org.bluez.Adapter1', 'SetDiscoveryFilter', filt)
		call(ADAPTER, 'org.bluez.Adapter1', 'StartDiscovery')
	except GLib.Error as e:
		print('bluetooth not available: %s' % e.message, file=sys.stderr)
		return 2

	if not watch:
		GLib.timeout_add_seconds(TIMEOUT_S, loop.quit)
	try:
		loop.run()
	except KeyboardInterrupt:
		pass
	try:
		call(ADAPTER, 'org.bluez.Adapter1', 'StopDiscovery')
	except GLib.Error:
		pass
	if state['rc']:
		print('no Victron battery broadcast found', file=sys.stderr)
	return state['rc']


if __name__ == '__main__':
	sys.exit(main())
