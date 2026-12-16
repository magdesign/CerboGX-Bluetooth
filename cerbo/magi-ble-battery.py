#!/usr/bin/python3 -u
# magi-ble-battery: broadcast the battery state of a Victron GX device
# (Cerbo GX, Venus OS) over Bluetooth LE, so a phone can read it
# without Wi-Fi, pairing or a connection.
#
# Reads the battery, solar and AC load values from the Venus OS D-Bus
# every 5 s and puts them in
# the manufacturer data of an extra, non-connectable BlueZ
# advertisement (company id 0xFFFF = none/test, so Victron apps ignore
# it). Victron's own vesmart-server advertisement is not touched: the
# controller has several advertising instances.
#
# Payload, little endian (24 bytes; with the flags it fills the 31 bytes
# of a legacy advertisement exactly):
#   0  'M' 'B'   magic
#   2  u8        version (2)
#   3  u16       state of charge, 0.1 %   (0xFFFF = unknown)
#   5  u16       voltage, 0.01 V          (0xFFFF = unknown)
#   7  i16       current, 0.1 A, + = charging (0x7FFF = unknown)
#   9  i16       power, W                 (0x7FFF = unknown)
#  11  u16       time to go, minutes      (0xFFFF = unknown)
#  13  u8        counter, +1 per change (lets the reader spot stale data)
#  14  i16       battery temperature, 0.1 degC (0x7FFF = unknown)
#  16  u16       lowest cell voltage, mV  (0xFFFF = unknown)
#  18  u16       highest cell voltage, mV (0xFFFF = unknown)
#  20  u16       solar power, W           (0xFFFF = unknown)
#  22  u16       AC loads, W, all phases  (0xFFFF = unknown)
#
# Exits on any BlueZ problem; run.sh restarts it.

import struct
import sys

import dbus
import dbus.service
import dbus.mainloop.glib
from gi.repository import GLib

COMPANY = 0xFFFF
AD_PATH = '/com/magi/battery/advertisement0'
AD_IFACE = 'org.bluez.LEAdvertisement1'
PROP_IFACE = 'org.freedesktop.DBus.Properties'
PERIOD_S = 5
# The Cerbo's controller (RTL8723D, Bluetooth 4.2) sends one
# advertisement at a time; BlueZ rotates between ours and Victron's.
# Use the shortest interval a non-connectable advertisement may have
# (100 ms), so a phone at the edge of the range gets as many packets as
# possible.
INTERVAL_MS = 100

U16_NA = 0xFFFF
I16_NA = 0x7FFF


def log(*a):
	print(*a, flush=True)


class Advertisement(dbus.service.Object):
	def __init__(self, bus, quit_cb):
		self.quit_cb = quit_cb
		self.payload = self.pack([None] * 10, 0)
		dbus.service.Object.__init__(self, bus, AD_PATH)

	@staticmethod
	def pack(vals, counter):
		soc, volt, cur, power, ttg, temp, cmin, cmax, pv, ac = vals

		def u16(v, scale):
			if v is None:
				return U16_NA
			return max(0, min(0xFFFE, int(round(v * scale))))

		def i16(v, scale):
			if v is None:
				return I16_NA
			return max(-0x7FFF, min(0x7FFE, int(round(v * scale))))

		return b'MB' + struct.pack('<BHHhhHBhHHHH', 2, u16(soc, 10), u16(volt, 100),
					   i16(cur, 10), i16(power, 1),
					   u16(None if ttg is None else ttg / 60, 1),
					   counter & 0xFF, i16(temp, 10),
					   u16(cmin, 1000), u16(cmax, 1000),
					   u16(pv, 1), u16(ac, 1))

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
		obj = bus.get_object(service, path)
		v = obj.GetValue(dbus_interface='com.victronenergy.BusItem')
	except dbus.exceptions.DBusException:
		return None
	# invalid values are empty arrays
	if isinstance(v, dbus.Array):
		return None
	try:
		return float(v)
	except (TypeError, ValueError):
		return None


def get_value_raw(bus, path):
	try:
		obj = bus.get_object('com.victronenergy.system', path)
		v = obj.GetValue(dbus_interface='com.victronenergy.BusItem')
	except dbus.exceptions.DBusException:
		return None
	return None if isinstance(v, dbus.Array) else v


def main():
	dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
	bus = dbus.SystemBus()
	loop = GLib.MainLoop()
	status = [0]

	def quit(code):
		status[0] = code
		loop.quit()

	ad = Advertisement(bus, quit)
	counter = [0]

	battery = [None]

	def battery_service():
		# '/ActiveBatteryService' is 'com.victronenergy.battery/512':
		# find the bus name with that device instance
		active = get_value_raw(bus, '/ActiveBatteryService')
		if not active or '/' not in str(active):
			return None
		kind, inst = str(active).rsplit('/', 1)
		if battery[0] and str(get_value(bus, '/DeviceInstance', battery[0])) == str(float(inst)):
			return battery[0]
		battery[0] = None
		for name in bus.list_names():
			if name.startswith(kind + '.') and \
			   get_value(bus, '/DeviceInstance', name) == float(inst):
				battery[0] = str(name)
				break
		return battery[0]

	def update():
		vals = [get_value(bus, '/Dc/Battery/' + p)
			for p in ('Soc', 'Voltage', 'Current', 'Power', 'TimeToGo', 'Temperature')]
		bat = battery_service()
		vals += [get_value(bus, '/System/MinCellVoltage', bat),
			 get_value(bus, '/System/MaxCellVoltage', bat),
			 get_value(bus, '/Dc/Pv/Power')]
		ac = [get_value(bus, '/Ac/Consumption/L%d/Power' % i) for i in (1, 2, 3)]
		ac = [v for v in ac if v is not None]
		vals.append(sum(ac) if ac else None)
		new = ad.pack(vals, counter[0])
		if new[:13] + new[14:] != ad.payload[:13] + ad.payload[14:]:
			counter[0] = (counter[0] + 1) & 0xFF
			ad.set_payload(ad.pack(vals, counter[0]))
		return True

	update()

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
				dbus_interface='org.freedesktop.DBus',
				arg0='org.bluez')

	GLib.timeout_add_seconds(PERIOD_S, update)
	loop.run()

	try:
		mgr.UnregisterAdvertisement(dbus.ObjectPath(AD_PATH))
	except dbus.exceptions.DBusException:
		pass
	return status[0]


if __name__ == '__main__':
	sys.exit(main())
