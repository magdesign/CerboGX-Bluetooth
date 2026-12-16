#!/usr/bin/python3 -u
# magi-ble-battery: broadcast the battery state of a Victron GX device
# (Cerbo GX, Venus OS) over Bluetooth LE, so a phone can read it
# without Wi-Fi, pairing or a connection.
#
# Reads the battery, solar and AC load values from the Venus OS D-Bus
# every 10 s and puts them in the manufacturer data of a
# non-connectable BlueZ advertisement (company id 0xFFFF = none/test,
# so Victron apps ignore it).
#
# Victron's own advertisement (vesmart-server, for VictronConnect) is
# switched off by run.sh: the Cerbo's RTL8723D sends one advertisement
# at a time, and with two BlueZ swaps them every 2 s, about 3 HCI
# commands a second around the clock; after a while the chip stopped
# sending anything until the Cerbo was rebooted.
#
# Payload version 4, little endian, 24 bytes (with the flags BlueZ adds
# this fills the 31 bytes of an advertisement):
#   0  'M' 'B'   magic
#   2  u8        version (4)
#   3  u16       state of charge, 0.1 %          (0xFFFF = unknown)
#   5  u16       voltage, 0.01 V                 (0xFFFF = unknown)
#   7  i16       current, 0.1 A, + = charging    (0x7FFF = unknown)
#   9  u8        generator (0xFF = no generator start/stop service):
#                bit 0 running, bit 1 manual start on, bit 2 auto start
#                enabled, bit 3 error; bits 4-7 the reason it runs
#                (/RunningByConditionCode: 0 stopped, 1 manual, 2 test
#                run, 3 loss of communication, 4 SoC, 5 AC load,
#                6 battery current, 7 battery voltage, 8 inverter high
#                temperature, 9 inverter overload; 15 = 15 or more)
#  10  u8        AC input of the inverter/charger (VE.Bus): bit 0 known,
#                bit 1 connected (power present and accepted)
#                (battery power is not sent: the reader uses V x I)
#  11  i16       battery temperature, 0.1 degC   (0x7FFF = unknown)
#  13  u16       lowest cell voltage, mV         (0xFFFF = unknown)
#  15  u8        highest minus lowest cell, mV   (0xFF = unknown)
#  16  u16       solar power, W                  (0xFFFF = unknown)
#  18  u16       AC loads, W, all phases         (0xFFFF = unknown)
#  20  4 bytes   IPv4 address of the Cerbo: LAN (Ethernet or Wi-Fi
#                client) if it has one, else its hotspot (0.0.0.0 = none)
#
# Exits on any BlueZ problem; run.sh restarts it.

import socket
import struct
import subprocess
import sys

import dbus
import dbus.service
import dbus.mainloop.glib
from gi.repository import GLib

COMPANY = 0xFFFF
AD_PATH = '/com/magi/battery/advertisement0'
AD_IFACE = 'org.bluez.LEAdvertisement1'
PROP_IFACE = 'org.freedesktop.DBus.Properties'
PERIOD_S = 10
# 4 packets a second: plenty for a phone nearby, and easy on the chip
INTERVAL_MS = 250

U16_NA = 0xFFFF
I16_NA = 0x7FFF


def log(*a):
	print(*a, flush=True)


def u16(v, scale):
	return U16_NA if v is None else max(0, min(0xFFFE, int(round(v * scale))))


def i16(v, scale):
	return I16_NA if v is None else max(-0x7FFF, min(0x7FFE, int(round(v * scale))))


def pack(v):
	cmin, cmax = v['cell_min'], v['cell_max']
	delta = 0xFF if cmin is None or cmax is None else \
		max(0, min(0xFE, int(round((cmax - cmin) * 1000))))
	return b'MB' + struct.pack('<BHHhBBhHBHH', 4,
				   u16(v['soc'], 10), u16(v['voltage'], 100),
				   i16(v['current'], 10), v['generator'], v['ac_in'],
				   i16(v['temperature'], 10), u16(cmin, 1000), delta,
				   u16(v['solar'], 1), u16(v['ac'], 1)) + v['ip']


def cerbo_ip():
	# 'ap0 172.24.24.1/24' lines; prefer a real LAN address
	try:
		out = subprocess.run(['ip', '-4', '-o', 'addr'], capture_output=True,
				     text=True, timeout=5).stdout
	except (OSError, subprocess.SubprocessError):
		return bytes(4)
	lan = ap = None
	for line in out.splitlines():
		f = line.split()
		if len(f) < 4:
			continue
		ifc, addr = f[1], f[3].split('/')[0]
		if ifc == 'lo' or ifc.startswith('ll-') or addr.startswith('169.254.'):
			continue
		if ifc == 'ap0':
			ap = addr
		elif lan is None:
			lan = addr
	addr = lan or ap
	return socket.inet_aton(addr) if addr else bytes(4)


class Advertisement(dbus.service.Object):
	def __init__(self, bus, payload, quit_cb):
		self.quit_cb = quit_cb
		self.payload = payload
		dbus.service.Object.__init__(self, bus, AD_PATH)

	def props(self):
		return {
			'Type': 'broadcast',
			'Discoverable': dbus.Boolean(False),
			'MinInterval': dbus.UInt32(INTERVAL_MS),
			'MaxInterval': dbus.UInt32(INTERVAL_MS),
			'ManufacturerData': dbus.Dictionary(
				{dbus.UInt16(COMPANY): dbus.Array(self.payload, signature='y')},
				signature='qv'),
		}

	def set_payload(self, payload):
		if payload == self.payload:
			return
		self.payload = payload
		self.PropertiesChanged(AD_IFACE, {'ManufacturerData': self.props()['ManufacturerData']}, [])

	@dbus.service.method(PROP_IFACE, in_signature='s', out_signature='a{sv}')
	def GetAll(self, interface):
		if interface != AD_IFACE:
			raise dbus.exceptions.DBusException('org.freedesktop.DBus.Error.InvalidArgs')
		return self.props()

	@dbus.service.signal(PROP_IFACE, signature='sa{sv}as')
	def PropertiesChanged(self, interface, changed, invalidated):
		pass

	@dbus.service.method(AD_IFACE, in_signature='', out_signature='')
	def Release(self):
		log('advertisement released by BlueZ')
		self.quit_cb(1)


def get_value(bus, path, service='com.victronenergy.system'):
	if service is None:
		return None
	try:
		v = bus.get_object(service, path).GetValue(dbus_interface='com.victronenergy.BusItem')
	except dbus.exceptions.DBusException:
		return None
	# invalid values are empty arrays
	if isinstance(v, dbus.Array):
		return None
	if isinstance(v, dbus.String):
		return str(v)
	try:
		return float(v)
	except (TypeError, ValueError):
		return None


class Reader:
	def __init__(self, bus):
		self.bus = bus
		self.battery = None

	def battery_service(self):
		# '/ActiveBatteryService' is like 'com.victronenergy.battery/512':
		# find the bus name with that device instance
		active = get_value(self.bus, '/ActiveBatteryService')
		if not isinstance(active, str) or '/' not in active:
			return None
		kind, inst = active.rsplit('/', 1)
		try:
			inst = float(inst)
		except ValueError:
			return None
		if self.battery and get_value(self.bus, '/DeviceInstance', self.battery) == inst:
			return self.battery
		self.battery = None
		for name in self.bus.list_names():
			if name.startswith(kind + '.') and \
			   get_value(self.bus, '/DeviceInstance', name) == inst:
				self.battery = str(name)
				break
		return self.battery

	def generator(self):
		svc = 'com.victronenergy.generator.startstop0'
		state = get_value(self.bus, '/State', svc)
		if state is None:
			return 0xFF
		flag = lambda p: 1 if get_value(self.bus, p, svc) else 0
		cond = get_value(self.bus, '/RunningByConditionCode', svc)
		cond = 0 if cond is None else min(15, int(cond))
		return (1 if state == 1 else 0) | flag('/ManualStart') << 1 | \
			flag('/AutoStartEnabled') << 2 | (1 if state == 10 else 0) << 3 | cond << 4

	def read(self):
		g = lambda p: get_value(self.bus, p)
		bat = self.battery_service()
		ac = [g('/Ac/Consumption/L%d/Power' % i) for i in (1, 2, 3)]
		ac = [x for x in ac if x is not None]
		vebus = get_value(self.bus, '/VebusService')
		conn = get_value(self.bus, '/Ac/ActiveIn/Connected', vebus if isinstance(vebus, str) else None)
		return {
			'ac_in': 0 if conn is None else 1 | (2 if conn else 0),
			'generator': self.generator(),
			'soc': g('/Dc/Battery/Soc'),
			'voltage': g('/Dc/Battery/Voltage'),
			'current': g('/Dc/Battery/Current'),
			'temperature': g('/Dc/Battery/Temperature'),
			'cell_min': get_value(self.bus, '/System/MinCellVoltage', bat),
			'cell_max': get_value(self.bus, '/System/MaxCellVoltage', bat),
			'solar': g('/Dc/Pv/Power'),
			'ac': sum(ac) if ac else None,
			'ip': cerbo_ip(),
		}


def main():
	dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
	bus = dbus.SystemBus()
	loop = GLib.MainLoop()
	status = [0]

	def quit(code):
		status[0] = code
		loop.quit()

	reader = Reader(bus)
	ad = Advertisement(bus, pack(reader.read()), quit)

	def update():
		ad.set_payload(pack(reader.read()))
		return True

	mgr = dbus.Interface(bus.get_object('org.bluez', '/org/bluez/hci0'),
			     'org.bluez.LEAdvertisingManager1')

	def registered():
		log('advertising, payload', ad.payload.hex())

	def failed(err):
		log('RegisterAdvertisement failed:', err)
		quit(1)

	mgr.RegisterAdvertisement(dbus.ObjectPath(AD_PATH), {},
				  reply_handler=registered, error_handler=failed)

	# BlueZ restarted: our advertisement is gone, start over
	def owner_changed(name, old, new):
		if name == 'org.bluez' and old:
			log('bluetoothd went away')
			quit(1)

	bus.add_signal_receiver(owner_changed, signal_name='NameOwnerChanged',
				dbus_interface='org.freedesktop.DBus', arg0='org.bluez')

	GLib.timeout_add_seconds(PERIOD_S, update)
	loop.run()

	try:
		mgr.UnregisterAdvertisement(dbus.ObjectPath(AD_PATH))
	except dbus.exceptions.DBusException:
		pass
	return status[0]


if __name__ == '__main__':
	sys.exit(main())
