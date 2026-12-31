"""BlueZ via the system bus. Run blocking operations off the GLib main thread."""

import queue
import time

from gi.repository import Gio, GLib

from .protocol import (
    BATTERY_READ,
    GROUP,
    MODEL,
    PRODUCTS,
    QUERIES,
    decode,
    encode,
    energy_voltage,
    matches_advert,
)

DEVICE = 'org.bluez.Device1'
ADAPTER = 'org.bluez.Adapter1'
CHAR = 'org.bluez.GattCharacteristic1'
SERVICE = 'org.bluez.GattService1'
UUID = '65786365-6c70-6f69-6e74-2e636f6d000'
BATTERY_SERVICE = '0000180f-0000-1000-8000-00805f9b34fb'
ENERGY_STATUS = '00002bf0-0000-1000-8000-00805f9b34fb'
VOLTAGE = '00002b18-0000-1000-8000-00805f9b34fb'
A2DP = '0000110b-0000-1000-8000-00805f9b34fb'


class LinkError(Exception):
    pass


def paired(objects, address=None):
    devices = [
        (str(path), obj[DEVICE])
        for path, obj in objects.items()
        if DEVICE in obj
        and obj[DEVICE].get('Paired')
        and not obj[DEVICE].get('Blocked')
        and A2DP in obj[DEVICE].get('UUIDs', [])
        and (
            obj[DEVICE].get('Address') == address
            if address
            else obj[DEVICE].get('Name', '').strip().upper() == MODEL
        )
    ]
    if not devices:
        return None, {}
    live = [d for d in devices if d[1].get('Connected')]
    if len(live or devices) != 1:
        raise LinkError('Connect just one paired Tour One M2, then refresh.')
    return (live or devices)[0]


def voltage_sources(objects, device):
    """Only read the verified LE peer's battery service, never an arbitrary voltage sensor."""
    services = [
        path
        for path, obj in objects.items()
        if obj.get(SERVICE, {}).get('Device') == device
        and obj[SERVICE].get('UUID') == BATTERY_SERVICE
    ]
    if len(services) != 1:
        return {}
    sources = {}
    for path, obj in objects.items():
        char = obj.get(CHAR, {})
        uuid = char.get('UUID')
        if (
            char.get('Service') == services[0]
            and uuid in (ENERGY_STATUS, VOLTAGE)
            and 'read' in char.get('Flags', ())
        ):
            if uuid in sources:
                return {}
            sources[uuid] = path
    return sources


class BlueZ:
    def __init__(self):
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)

    def call(self, path, interface, method, args=None, timeout=6000):
        return self.bus.call_sync(
            'org.bluez', path, interface, method, args, None, Gio.DBusCallFlags.NONE, timeout, None
        ).unpack()

    def objects(self):
        return self.call('/', 'org.freedesktop.DBus.ObjectManager', 'GetManagedObjects')[0]

    def watch(self, interface, signal, path, callback):
        return self.bus.signal_subscribe(
            'org.bluez', interface, signal, path, None, Gio.DBusSignalFlags.NONE, callback
        )


class Headset:
    def __init__(self, blue, stopping):
        self.blue, self.stopping = blue, stopping
        self.le = self.rx = self.tx = self.sub = None
        self.own = self.verified = False
        self.observe = None
        self.voltage_paths = {}
        self.battery_at = None
        self.fields = {}
        self.incoming = queue.Queue()

    def _find(self, device):
        adapter, addr = device['Adapter'], device['Address']
        b = self.blue

        def match(objects):
            # A cached device can outlive its rotating LE address. Require an
            # active connection or a signal received during discovery.
            for path, obj in objects.items():
                d = obj.get(DEVICE, {})
                if d.get('Adapter') != adapter or d.get('Address') == addr or d.get('Paired'):
                    continue
                if not d.get('Connected') and 'RSSI' not in d:
                    continue
                if matches_advert(d, addr):
                    return path, d

        result = match(b.objects())
        if result:
            return result
        arg = GLib.Variant(
            '(a{sv})',
            ({'Transport': GLib.Variant('s', 'le'), 'DuplicateData': GLib.Variant('b', True)},),
        )
        b.call(adapter, ADAPTER, 'SetDiscoveryFilter', arg)
        b.call(adapter, ADAPTER, 'StartDiscovery')
        try:
            end = time.monotonic() + 22
            while time.monotonic() < end and not self.stopping.wait(0.18):
                objects = b.objects()
                if not any(
                    o.get(DEVICE, {}).get('Address') == addr and o[DEVICE].get('Connected')
                    for o in objects.values()
                ):
                    raise LinkError('Audio disconnected during control discovery.')
                result = match(objects)
                if result:
                    return result
        finally:
            b.call(adapter, ADAPTER, 'StopDiscovery')
        raise LinkError('No matching control signal. Close the JBL phone app and try Refresh.')

    def open(self, device):
        self.close()
        if not (device.get('Paired') and device.get('Connected')):
            raise LinkError('Connect the paired headphones first.')
        b = self.blue
        self.le, d = self._find(device)
        if not d.get('Connected'):
            b.call(self.le, DEVICE, 'Connect', timeout=15000)
            self.own = True
        end = time.monotonic() + 7
        while not self.stopping.is_set():
            objects = b.objects()
            if objects.get(self.le, {}).get(DEVICE, {}).get('ServicesResolved'):
                break
            if time.monotonic() > end:
                raise LinkError('The headset did not expose its control service in time.')
            self.stopping.wait(0.15)
        if self.stopping.is_set():
            raise LinkError('Closing')
        services = {
            p
            for p, o in objects.items()
            if o.get(SERVICE, {}).get('Device') == self.le and o[SERVICE].get('UUID') == UUID + '0'
        }
        for path, obj in objects.items():
            c = obj.get(CHAR, {})
            if c.get('Service') not in services:
                continue
            if c['UUID'] == UUID + '1' and 'notify' in c['Flags']:
                self.rx = path
            if c['UUID'] == UUID + '2' and 'write' in c['Flags']:
                self.tx = path
        if not (self.rx and self.tx):
            raise LinkError('No JBL controls on this Bluetooth link.')
        inbox = self.incoming = queue.Queue()

        def received(bus, sender, path, interface, name, args):
            v = args.unpack()[1].get('Value')
            if v:
                inbox.put((time.time(), bytes(v)))

        self.sub = b.watch(
            'org.freedesktop.DBus.Properties', 'PropertiesChanged', self.rx, received
        )
        b.call(self.rx, CHAR, 'StartNotify')
        info = self.query('info')
        if (
            info['product'] not in PRODUCTS
            or info['address'] != device['Address']
            or info['model'] != MODEL
        ):
            raise LinkError('Headset identity mismatch. Controls locked.')
        self.verified = True
        self.voltage_paths = voltage_sources(objects, self.le)

    def battery_voltage(self):
        if not self.verified:
            return None
        for uuid in (ENERGY_STATUS, VOLTAGE):
            path = self.voltage_paths.get(uuid)
            if not path:
                continue
            try:
                (raw,) = self.blue.call(
                    path, CHAR, 'ReadValue', GLib.Variant('(a{sv})', ({},)), timeout=1200
                )
            except (GLib.Error, OSError):
                continue
            if uuid == ENERGY_STATUS:
                if (mv := energy_voltage(raw)) is not None:
                    return mv
            elif len(raw) == 2:
                # Bluetooth Voltage (0x2B18) uses units of 1/64 V.
                units = int.from_bytes(raw, 'little')
                if 64 <= units <= 320:
                    return round(units * 1000 / 64)
        return None

    def request_battery(self):
        # The M2 normally volunteers AA 25. Never wait for this optional reply
        # on the ANC worker. A reply is handled by the normal notification path.
        if self.verified:
            self._send(BATTERY_READ, timeout=1200)

    def close(self):
        self.verified = False
        self.fields.clear()
        self.voltage_paths.clear()
        self.battery_at = None
        if self.sub is not None:
            self.blue.bus.signal_unsubscribe(self.sub)
            self.sub = None
            try:
                self.blue.call(self.rx, CHAR, 'StopNotify', timeout=1800)
            except GLib.Error:
                pass
        # The temporary LE side is separate from the paired audio connection.
        if self.own and self.le:
            try:
                self.blue.call(self.le, DEVICE, 'Disconnect', timeout=2500)
            except GLib.Error:
                pass
        self.le = self.tx = self.rx = None
        self.own = False

    def _send(self, raw, timeout=4500):
        if self.stopping.is_set():
            raise LinkError('Closing')
        if not self.verified and raw != QUERIES['info']:
            raise LinkError('Unverified device')
        self.blue.call(
            self.tx,
            CHAR,
            'WriteValue',
            GLib.Variant('(aya{sv})', (raw, {'type': GLib.Variant('s', 'request')})),
            timeout=timeout,
        )

    def receive(self, timeout=0, reading=None):
        try:
            packet = self.incoming.get(timeout=timeout)
            at, raw = packet if isinstance(packet, tuple) else (time.time(), packet)
            parsed = decode(raw)
        except queue.Empty:
            return None
        if parsed and (self.verified or parsed[0] == 'info'):
            if 'battery' in parsed[1]:
                self.battery_at = at
            if self.observe and self.verified:
                self.observe(self.fields, parsed[1], at, reading == parsed[0])
            self.fields.update(parsed[1])
            return parsed

    def drain(self):
        while not self.incoming.empty():
            self.receive()

    def query(self, group):
        self.drain()
        self._send(QUERIES[group])
        end = time.monotonic() + 2.4
        while time.monotonic() < end and not self.stopping.is_set():
            answer = self.receive(0.12, group)
            if answer and answer[0] == group:
                return answer[1]
        raise LinkError(f'No {group} reply from the headset.')

    def change(self, key, value, before_write=None):
        if not self.verified:
            raise LinkError('Refresh the headset controls first.')
        group = GROUP[key]
        if group == 'advanced':
            self.query('mode')
        fields = self.query(group)
        if key not in fields:
            raise LinkError('Setting unavailable on this headset.')
        raw = encode(key, value, self.fields)
        if fields[key] != value:
            if before_write:
                before_write()
            self._send(raw)
            # Ignore acknowledgements and echoes. Require a fresh GET.
            self.stopping.wait(0.42)
            fields = self.query(group)
        if fields.get(key) != value:
            raise LinkError('The headset did not confirm the requested setting.')
        return fields
