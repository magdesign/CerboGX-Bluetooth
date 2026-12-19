#!/usr/bin/python3
"""Victron Battery: the battery state that the Cerbo GX broadcasts, as symbols.

Listens over Bluetooth LE only (see read-battery.py, which decodes it).
"""
import glob
import os
import sys
import time
from importlib.util import module_from_spec, spec_from_file_location

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, Gio, GLib, Graphene, Gsk, Pango

APP_ID = "org.magi.victronBattery"
STALE = 60          # s without the broadcast: the values are old

BZ = "org.bluez"
ADAPTER = "/org/bluez/hci0"
ADAPTER_IF = BZ + ".Adapter1"
DEVICE_IF = BZ + ".Device1"
PROPS = "org.freedesktop.DBus.Properties"
OBJECTS = "org.freedesktop.DBus.ObjectManager"

GREEN, ORANGE, RED = "#33c46b", "#ff9f2e", "#ff5c5c"
YELLOW, BLUE, WHITE, GREY = "#ffd23f", "#5aa9ff", "#dddddd", "#77777f"

# SVG paths on a 24 x 24 grid, drawn as lines
SUN = ("M12 8a4 4 0 1 0 0 8a4 4 0 1 0 0 -8z M12 2v2 M12 20v2 M2 12h2 M20 12h2 "
       "M4.9 4.9l1.4 1.4 M17.7 17.7l1.4 1.4 M4.9 19.1l1.4 -1.4 "
       "M17.7 6.3l1.4 -1.4")
HOUSE = "M2.5 11.5L12 3L21.5 11.5 M5 9.5V21H19V9.5 M13 9.5L10 14H14L11 18.5"
THERMOMETER = "M10 14.5V5a2 2 0 0 1 4 0v9.5a4 4 0 1 1 -4 0z M12 9v8.5"
CELLS = ("M3 7h4v13h-4z M10 7h4v13h-4z M17 7h4v13h-4z "
         "M5 4v3 M12 4v3 M19 4v3")
# the electrical symbol: G and a sine wave in a circle
GENSET = ("M12 2a10 10 0 1 0 0 20a10 10 0 1 0 0 -20z "
          "M14.8 7.2a4 4 0 1 0 0 5.6v-2.8h-2.6 M8.5 17.5q1.75 -2 3.5 0t3.5 0")
GLOBE = ("M12 2a10 10 0 1 0 0 20a10 10 0 1 0 0 -20z M2 12h20 "
         "M12 2c-5.5 6 -5.5 14 0 20 M12 2c5.5 6 5.5 14 0 20")
BLUETOOTH = "M6 7l12 10l-6 5V2l6 5L6 17"
BOLT = "M13.5 2L5 13.5H11L10 22L19 10H12.5z"

CSS = """
window { background: #000; color: #fff; }
.power { font-size: 34px; font-weight: 700; }
.volt { font-size: 22px; }
.value { font-size: 24px; }
.bluetooth { padding: 14px; }
"""


def load_decoder():
    """read-battery.py: next to this file (installed) or one folder up."""
    here = os.path.dirname(os.path.realpath(__file__))
    sys.dont_write_bytecode = True      # no __pycache__ in ~/.local/bin
    for folder in (here, os.path.dirname(here)):
        path = os.path.join(folder, "read-battery.py")
        if os.path.exists(path):
            spec = spec_from_file_location("read_battery", path)
            module = module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    sys.exit("read-battery.py not found")


reader = load_decoder()


def now():
    """Seconds, going on while the phone sleeps."""
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def screen_off():
    states = []
    for path in glob.glob("/sys/class/drm/card*-*/dpms"):
        try:
            with open(path) as f:
                states.append(f.read().strip())
        except OSError:
            pass
    return bool(states) and "On" not in states


def rgba(text):
    color = Gdk.RGBA()
    color.parse(text)
    return color


def text(value, form):
    return "–" if value is None else form % value


class Icon(Gtk.Widget):
    """One of the symbols above."""

    def __init__(self, path, name, size=36):
        super().__init__(width_request=size, height_request=size,
                         valign=Gtk.Align.CENTER, tooltip_text=name)
        self.path = Gsk.Path.parse(path)
        self.color = GREY

    def set_color(self, color):
        if color != self.color:
            self.color = color
            self.queue_draw()

    def do_snapshot(self, snap):
        scale = min(self.get_width(), self.get_height()) / 24
        snap.scale(scale, scale)
        stroke = Gsk.Stroke.new(1.6)
        stroke.set_line_cap(Gsk.LineCap.ROUND)
        stroke.set_line_join(Gsk.LineJoin.ROUND)
        snap.append_stroke(self.path, stroke, rgba(self.color))


class Battery(Gtk.Widget):
    """Battery filled to `soc` percent, with a bolt while charging."""
    state = None, False, True       # soc, charging, old

    def __init__(self):
        super().__init__(hexpand=True, vexpand=True, height_request=180)

    def update(self, *state):
        if state != self.state:
            self.state = state
            self.queue_draw()

    def do_snapshot(self, snap):
        soc, charging, old = self.state
        w, h = self.get_width(), self.get_height()
        bh = min(h * 0.86, w * 1.15)
        bw = bh * 0.56
        line = bh * 0.022
        x, y = (w - bw) / 2, (h - bh) / 2
        cap = bh * 0.06

        def box(x, y, w, h, r):
            rect = Gsk.RoundedRect()
            rect.init_from_rect(Graphene.Rect().init(x, y, w, h), r)
            path = Gsk.PathBuilder()
            path.add_rounded_rect(rect)
            return path.to_path()

        frame = rgba(GREY if old else WHITE)
        snap.append_fill(box(x + bw * 0.32, y, bw * 0.36, cap, line),
                         Gsk.FillRule.WINDING, frame)
        y, bh = y + cap + line, bh - cap - line
        snap.append_stroke(box(x + line / 2, y + line / 2, bw - line,
                               bh - line, bw * 0.12),
                           Gsk.Stroke.new(line), frame)
        if soc is not None:
            gap = line * 2.2
            full = bh - 2 * gap
            level = full * max(0, min(100, soc)) / 100
            color = (GREY if old else RED if soc < 15
                     else ORANGE if soc < 30 else "#259a52")
            # clipped, so that the corners stay right at a low level
            snap.push_clip(Graphene.Rect().init(x, y + gap + full - level,
                                                bw, level))
            snap.append_fill(box(x + gap, y + gap, bw - 2 * gap, full,
                                 bw * 0.07),
                             Gsk.FillRule.WINDING, rgba(color))
            snap.pop()

        layout = self.create_pango_layout(
            "–" if soc is None else reader.num(soc, "%"))
        font = self.get_pango_context().get_font_description().copy()
        font.set_absolute_size(bw * 0.27 * Pango.SCALE)
        font.set_weight(Pango.Weight.BOLD)
        layout.set_font_description(font)
        tw, th = layout.get_pixel_size()
        snap.save()
        snap.translate(Graphene.Point().init((w - tw) / 2,
                                             y + (bh - th) / 2))
        snap.append_layout(layout, rgba("#ffffff"))
        snap.restore()

        if charging:
            size = bw * 0.34
            snap.translate(Graphene.Point().init((w - size) / 2,
                                                 y + bh * 0.14))
            snap.scale(size / 24, size / 24)
            snap.append_fill(Gsk.Path.parse(BOLT), Gsk.FillRule.WINDING,
                             rgba(WHITE if old else YELLOW))


class VictronBattery(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        self.win = None
        self.data = None            # last decoded broadcast
        self.data_at = 0.0          # when it was last heard, see now()
        self.device = None          # BlueZ path of the Cerbo
        self.scanning = False
        self.busy = False
        self.bt_off = False
        self.error = None

    # --- window ---

    def do_activate(self):
        if self.win:
            self.win.present()
            return
        css = Gtk.CssProvider()
        css.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        Gtk.Settings.get_default().set_property(
            "gtk-application-prefer-dark-theme", True)

        self.battery = Battery()
        self.power = Gtk.Label(css_classes=["power", "numeric"])
        self.volt = Gtk.Label(css_classes=["volt", "numeric"])
        grid = Gtk.Grid(row_spacing=14, column_spacing=14, margin_top=12,
                        halign=Gtk.Align.CENTER)
        self.rows = {}
        for key, path, name, col, row, width in (
                ("solar", SUN, "Solar power", 0, 0, 1),
                ("loads", HOUSE, "AC loads", 2, 0, 1),
                ("temp", THERMOMETER, "Battery temperature", 0, 1, 1),
                ("genset", GENSET, "Generator", 2, 1, 1),
                ("cells", CELLS, "Lowest and highest cell", 0, 2, 3),
                ("ip", GLOBE, "IP address of the Cerbo", 0, 3, 3)):
            icon = Icon(path, name)
            label = Gtk.Label(xalign=0, css_classes=["value", "numeric"],
                              width_chars=7 if width == 1 else -1)
            grid.attach(icon, col, row, 1, 1)
            grid.attach(label, col + 1, row, width, 1)
            self.rows[key] = icon, label

        self.status = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER)
        symbol = Icon(BLUETOOTH, "Switch Bluetooth on", 40)
        symbol.set_color(BLUE)
        symbol.set_halign(Gtk.Align.CENTER)
        self.button = Gtk.Button(child=symbol, visible=False,
                                 css_classes=["bluetooth"])
        self.button.connect("clicked", self.on_bluetooth)

        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                       valign=Gtk.Align.CENTER)
        for w in (self.power, self.volt, grid, self.status, self.button):
            info.append(w)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                           margin_top=12, margin_bottom=12,
                           margin_start=12, margin_end=12)
        self.box.append(self.battery)
        self.box.append(info)
        self.win = Gtk.ApplicationWindow(
            application=self, title="Victron Battery", default_width=400,
            default_height=800, child=self.box)
        self.refresh()
        self.win.present()

        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        self.bus.signal_subscribe(BZ, OBJECTS, "InterfacesAdded", None, None,
                                  Gio.DBusSignalFlags.NONE, self.on_added)
        self.bus.signal_subscribe(BZ, PROPS, "PropertiesChanged", None, None,
                                  Gio.DBusSignalFlags.NONE, self.on_changed)
        Gio.bus_watch_name_on_connection(
            self.bus, BZ, Gio.BusNameWatcherFlags.NONE, None,
            self.on_bluez_gone)
        self.win.connect("notify::is-active", lambda *a: self.tick())
        self.tick()
        GLib.timeout_add_seconds(1, self.tick)

    def refresh(self):
        r = self.data or {}
        get = r.get
        age = now() - self.data_at
        old = not r or age > STALE

        def row(key, value, color):
            icon, label = self.rows[key]
            icon.set_color(GREY if old or value == "–" else color)
            label.set_text(value)

        self.battery.update(get("soc"), get("state") == "charging", old)
        self.power.set_text(text(get("power"), "%+d W"))
        self.volt.set_text("%s   %s" % (text(get("voltage"), "%.2f V"),
                                        text(get("current"), "%+.1f A")))
        solar, gen = get("solar_power"), get("generator")
        row("solar", text(solar, "%d W"), YELLOW if solar else GREY)
        row("loads", text(get("ac_loads"), "%d W"), BLUE)
        row("temp", "–" if get("temperature") is None
            else reader.num(get("temperature"), "°C"), ORANGE)
        row("genset", "–" if gen is None else "On" if gen["running"]
            else "Off", GREY if gen is None else RED if gen["error"]
            else GREEN if gen["running"] else GREY)
        row("cells", "–" if get("cell_min") is None else "%.3f – %s" % (
            get("cell_min"), text(get("cell_max"), "%.3f V")), GREEN)
        row("ip", get("ip") or "–", WHITE)

        if self.bt_off:
            message = "Bluetooth is off, tap to switch it on"
        elif self.error:
            message = self.error
        elif not r:
            message = "Searching…"
        elif old:
            message = "No signal for %d min" % (age // 60)
        else:
            message = ""
        self.status.set_text(message)
        self.status.set_visible(bool(message))
        self.button.set_visible(self.bt_off)
        for w in (self.power, self.volt, *(x[1] for x in self.rows.values())):
            w.set_opacity(0.5 if old else 1)

    def tick(self):
        # landscape: battery on the left, the rest on the right
        wide = self.win.get_width() > self.win.get_height()
        self.box.set_orientation(Gtk.Orientation.HORIZONTAL if wide
                                 else Gtk.Orientation.VERTICAL)
        self.box.set_homogeneous(wide)
        # scan only while somebody can see it: niri takes the focus away
        # from a covered window (other app, lock screen)
        visible = self.win.is_active() and not screen_off()
        if not self.busy and visible != self.scanning:
            if visible:
                self.start_scan()
            else:
                self.stop_scan()
        self.refresh()
        return GLib.SOURCE_CONTINUE

    # --- Bluetooth ---

    def call(self, path, iface, method, args=None, done=None):
        """Async D-Bus call; done(result or None, error or None)."""
        def finish(bus, res):
            try:
                result, error = bus.call_finish(res).unpack(), None
            except GLib.Error as e:
                result, error = None, e
            if done:
                done(result, error)
        self.bus.call(BZ, path, iface, method, args, None,
                      Gio.DBusCallFlags.NONE, 15000, None, finish)

    def start_scan(self):
        self.busy = True

        def known(result, error):
            if error:
                return finished(error)
            objects = result[0]
            if ADAPTER not in objects:
                return finished("No Bluetooth adapter")
            self.bt_off = not objects[ADAPTER][ADAPTER_IF]["Powered"]
            if self.bt_off:
                return finished(None)
            # BlueZ drops unpaired devices 30 s after a scan, so what it
            # still knows is recent
            for path, ifaces in objects.items():
                self.heard(path, ifaces.get(DEVICE_IF) or {})
            # DuplicateData: every advertisement, not only the first
            self.call(ADAPTER, ADAPTER_IF, "SetDiscoveryFilter",
                      GLib.Variant("(a{sv})", ({
                          "Transport": GLib.Variant("s", "le"),
                          "DuplicateData": GLib.Variant("b", True)},)),
                      lambda _r, e: finished(e) if e else self.call(
                          ADAPTER, ADAPTER_IF, "StartDiscovery", None,
                          started))

        def started(_result, error):
            if error and "InProgress" in error.message:
                error = None        # still running from before
            self.scanning = error is None
            finished(error)

        def finished(error):
            self.busy = False
            self.error = (error if error is None or isinstance(error, str)
                          else "Bluetooth: " + error.message)
            self.refresh()

        self.call("/", OBJECTS, "GetManagedObjects", None, known)

    def stop_scan(self):
        self.busy = True

        def done(_result, _error):
            self.busy = self.scanning = False
        self.call(ADAPTER, ADAPTER_IF, "StopDiscovery", None, done)

    def on_added(self, _bus, _sender, _path, _iface, _signal, params):
        path, ifaces = params.unpack()
        self.heard(path, ifaces.get(DEVICE_IF) or {})

    def on_changed(self, _bus, _sender, path, _iface, _signal, params):
        iface, changed, _ = params.unpack()
        if iface == DEVICE_IF:
            self.heard(path, changed)
        elif path == ADAPTER and changed.get("Powered") is False:
            self.scanning = False

    def on_bluez_gone(self, *_args):
        self.scanning = False

    def heard(self, path, props):
        raw = (props.get("ManufacturerData") or {}).get(reader.COMPANY)
        data = reader.decode(bytes(raw)) if raw else None
        if data:
            self.device = path
            self.data = data
        elif path != self.device or "RSSI" not in props:
            return
        self.data_at = now()
        if data:
            self.refresh()

    def on_bluetooth(self, _button):
        def unblocked(process, res):
            try:
                process.wait_finish(res)
            except GLib.Error:
                pass
            self.call(ADAPTER, PROPS, "Set", GLib.Variant(
                "(ssv)", (ADAPTER_IF, "Powered", GLib.Variant("b", True))))
            # the next tick sees whether it is on
        try:
            Gio.Subprocess.new(["rfkill", "unblock", "bluetooth"],
                               Gio.SubprocessFlags.NONE
                               ).wait_async(None, unblocked)
        except GLib.Error as e:
            self.status.set_text(e.message)


if __name__ == "__main__":
    VictronBattery().run()
