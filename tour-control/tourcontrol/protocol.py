"""Small, bounded subset of the Tour One M2 Harman protocol. No firmware commands."""

import math
import struct
from dataclasses import dataclass

MODEL = 'JBL TOUR ONE M2'
PRODUCTS = {0x2085, 0x2086}
MODES = ('Noise cancelling', 'Ambient Aware', 'TalkThru', 'Off')
FREQUENCIES = (32, 64, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
PRESETS = {
    'Flat': (0,) * 10,
    'Warm': (2, 2.5, 2, 1, 0, 0, -0.5, -1, -1, -0.5),
    'Vocals': (-2, -2, -1, 0, 1, 2, 2.5, 1.5, 0, -1),
    'Clarity': (-1, -0.5, 0, -1, -1, 0, 1, 2, 2, 1),
    'Deep bass': (4, 4, 3, 1, 0, -1, -1, 0, 0.5, 0),
}
BATTERY_READ = bytes.fromhex('aa 25 01 01')
QUERIES = {
    key: bytes.fromhex(value)
    for key, value in {
        'info': 'aa1100',
        'mode': 'aa910111',
        'advanced': 'aa910121',
        'talk': 'aa9f0101',
        'status': 'aa210130',
        'eq': 'aaa20201ff',
        'spatial': 'aa9d0101',
        'dynamic': 'aa9e0101',
    }.items()
}
GROUP = {
    'mode': 'mode',
    'adaptive': 'advanced',
    'level': 'advanced',
    'ambient': 'advanced',
    'talk': 'talk',
    'pause': 'status',
    'timer': 'status',
    'eq': 'eq',
    'dynamic': 'dynamic',
    'spatial': 'spatial',
}


def address_tag(address):
    # JBL advertises a CRC-16/ARC of the classic address in little-endian order.
    tag = 0
    for byte in bytes.fromhex(address.replace(':', ''))[::-1]:
        tag ^= byte
        for _ in range(8):
            tag = (tag >> 1) ^ (0xA001 if tag & 1 else 0)
    return tag.to_bytes(2, 'little')


def matches_advert(device, address):
    data = [v for k, v in device.get('ServiceData', {}).items() if k.startswith('0000fddf-')]
    data.append(device.get('ManufacturerData', {}).get(0x0ECB, []))
    return any(
        len(d) >= 9
        and int.from_bytes(d[:2], 'little') in PRODUCTS
        and bytes(d[7:9]) == address_tag(address)
        for d in data
    )


@dataclass(frozen=True)
class Curve:
    raw: bytes
    gains: tuple

    @classmethod
    def parse(cls, raw):
        if (
            len(raw) != 120
            or raw[:5] != bytes.fromhex('aaa2740002')
            or raw[19] != 10
            or raw[10] != 48
            or raw[5] not in (*range(13), 230)
        ):
            raise ValueError('Unsupported EQ table. Keeping it unchanged.')
        calibration, _rate, left, right = struct.unpack_from('<fBff', raw, 6)
        if not (math.isfinite(calibration) and -1 <= calibration <= 32 and left == right == 0):
            raise ValueError('Nonstandard EQ header')
        gains = []
        for i, hz in enumerate(FREQUENCIES):
            kind, db, freq, q = struct.unpack_from('<BffB', raw, 20 + i * 10)
            if (kind, freq, q) != (1, hz, 1) or not -6 <= db <= 6:
                raise ValueError('Unsupported EQ band')
            gains.append(db)
        return cls(bytes(raw), tuple(gains))

    def edit(self, gains):
        if len(gains) != 10 or not all(-6 <= g <= 6 for g in gains):
            raise ValueError('EQ requires ten gains between −6 and +6 dB')
        # Preserve the device's sample rate, calibration and exact filter layout.
        raw = bytearray(self.raw)
        raw[5] = 230 if any(gains) else 0
        for i, db in enumerate(gains):
            struct.pack_into('<f', raw, 21 + i * 10, db)
        return Curve.parse(bytes(raw))

    def write(self):
        Curve.parse(self.raw)
        return self.raw[:4] + b'\x00' + self.raw[5:]


def battery_fields(value):
    """The M2 packs charging into bit 7. Missing cells include 0x7f and 0xff."""
    level = value & 0x7F
    if level > 100:
        return {'battery': None, 'charging': None}
    return {'battery': level, 'charging': bool(value & 0x80)}


def energy_voltage(raw):
    """Battery Energy Status (0x2BF0), Present Voltage in IEEE 11073 medfloat16 volts."""
    if not raw:
        return None
    flags = raw[0]
    if flags & 0xC0 or not flags & 2 or len(raw) != 1 + 2 * flags.bit_count():
        return None
    offset = 3 if flags & 1 else 1  # Optional External Source Power precedes voltage.
    word = int.from_bytes(raw[offset : offset + 2], 'little')
    mantissa, exponent = word & 0xFFF, word >> 12
    # A positive single-cell reading only. Skip special values, negatives and zero.
    if not 0 < mantissa < 0x7FE:
        return None
    if exponent >= 8:
        exponent -= 16
    mv = round(mantissa * 10 ** (exponent + 3))
    return mv if 1000 <= mv <= 5000 else None


def decode(raw):
    """Return a group and validated fields. Ignore incomplete or unrelated notifications."""
    if len(raw) < 4 or raw[0] != 0xAA:
        return None
    cmd = raw[1]
    if cmd == 0xA2:
        try:
            return 'eq', {'eq': Curve.parse(raw)}
        except ValueError:
            return None
    p = raw[3:]
    if raw[2] != len(p):
        return None
    if cmd == 0x12 and len(p) >= 29:
        return 'info', {
            'model': p[:16].rstrip(b'\x00').decode('ascii', 'replace'),
            'product': int.from_bytes(p[16:18], 'little'),
            'address': p[20:26][::-1].hex(':').upper(),
            'firmware': '.'.join(map(str, p[26:29])),
            **battery_fields(p[19]),
        }
    if cmd == 0x91 and len(p) % 2:
        fields = dict(zip(p[1::2], p[2::2]))
        if p[0] in (0x12, 0x10) and fields.keys() == {1, 2, 3}:
            active = [k - 1 for k, v in fields.items() if v]
            if len(active) <= 1:
                return 'mode', {'mode': active[0] if active else 3}
        if p[0] == 0x22:
            values = {
                key: fields[k]
                for k, key, limit in [(1, 'adaptive', 1), (4, 'level', 7), (161, 'ambient', 7)]
                if k in fields and fields[k] <= limit
            }
            if values:
                return 'advanced', values
    if cmd == 0x9F and len(p) == 3 and p[0] == 2 and p[1] <= 1 and p[2] in (5, 15, 20):
        return 'talk', {'talk': p[1], 'seconds': p[2]}
    if cmd == 0x9D and len(p) == 3 and p[0] == 2 and p[1] <= 1 and 1 <= p[2] <= 3:
        return 'spatial', {'spatial': p[2] if p[1] else 0, 'scene': p[2]}
    if cmd == 0x9E and len(p) == 2 and p[0] == 2 and p[1] <= 1:
        return 'dynamic', {'dynamic': p[1]}
    if cmd == 0x22 and len(p) >= 13 and p[0] == 0x30:
        values = {}
        if p[8] <= 1:
            values['pause'] = p[8]
        minutes = int.from_bytes(p[11:13], 'little')
        if p[10] <= 1 and minutes in (30, 60, 120):
            values.update(timer=minutes if p[10] else 0, minutes=minutes)
        return 'status', values
    if cmd == 0x25 and len(p) >= 5 and p[0] == 1:
        # Primary level byte. Trailing vendor fields are undocumented on the M2.
        return 'battery', battery_fields(p[4])
    return None


def encode(key, value, state):
    if key not in GROUP or key not in state:
        raise ValueError('Read the setting before changing it.')
    if key == 'eq':
        return value.write()

    def frame(cmd, *payload):
        return bytes([0xAA, cmd, len(payload), *payload])

    if key == 'mode' and value in range(4):
        if value == 3:
            return frame(0x91, 0x13)
        return frame(0x91, 0x10, 1, value == 0, 2, value == 1, 3, value == 2)
    if key in ('level', 'ambient', 'adaptive') and value in range(8):
        if key == 'ambient' and state.get('mode') == 1:
            return frame(0x91, 0x20, 0xA1, value)
        if state.get('mode') == 0:
            if key == 'adaptive' and value in (0, 1):
                return frame(0x91, 0x20, 1, value)
            if key == 'level' and state.get('adaptive') == 0:
                return frame(0x91, 0x20, 4, value)
    if key == 'spatial' and value in range(4):
        return frame(0x9D, 0, bool(value), value or state['scene'])
    if key == 'timer' and value in (0, 30, 60, 120):
        return frame(0x33, bool(value), value or state['minutes'], 0)
    if value in (0, 1):
        if key == 'talk':
            return frame(0x9F, 0, value, state['seconds'])
        if key == 'pause':
            return frame(0x35, value)
        if key == 'dynamic':
            return frame(0x9E, 0, value)
    raise ValueError('This setting is unavailable in the current mode.')
