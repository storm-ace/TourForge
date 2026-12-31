"""No hardware, D-Bus services or running desktop required."""

import struct
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from tourcontrol.bluetooth import A2DP, DEVICE, Headset, LinkError, paired
from tourcontrol.controller import Controller, playback_state
from tourcontrol.linux import Recovery, State, audio_card, select_profile
from tourcontrol.protocol import (
    FREQUENCIES,
    MODEL,
    PRESETS,
    QUERIES,
    Curve,
    address_tag,
    decode,
    encode,
    matches_advert,
)

ADDR = '10:11:12:13:14:15'
OTHER = '22:22:22:22:22:22'
MODE = bytes.fromhex('aa910712010102000300')
ADVANCED = bytes.fromhex('aa910922010104040501a107')
FIXED = bytes.fromhex('aa910922010004040501a107')
STATUS = bytes.fromhex('aa220d300100ff00df58000101001e00')
AUDIO = {
    DEVICE: {
        'Address': ADDR,
        'Name': MODEL,
        'UUIDs': [A2DP],
        'Paired': True,
        'Connected': True,
        'Adapter': '/adapter',
    }
}


def curve():
    data = bytes.fromhex('aaa274000209000000003000000000000000000a')
    for f, gain in zip(FREQUENCIES, (4, 4.5, 4.5, 3.5, -1, 0, 0, 2, 2, 0)):
        data += struct.pack('<BffB', 1, gain, f, 1)
    return Curve.parse(data)


class ProtocolTests(unittest.TestCase):
    def test_device_tag(self):
        self.assertEqual(address_tag('36:35:34:33:32:31').hex(), 'e429')
        advert = {
            'ServiceData': {
                '0000fddf-0000-1000-8000-00805f9b34fb': bytes.fromhex('85200000120034')
                + address_tag(ADDR)
            }
        }
        self.assertTrue(matches_advert(advert, ADDR))
        self.assertFalse(matches_advert(advert, OTHER))
        self.assertFalse(matches_advert({'Name': 'JBL TOUR ONE'}, ADDR))

    def test_identity(self):
        addr = bytes.fromhex(ADDR.replace(':', ''))[::-1]
        info = decode(
            b'\xaa\x12\x1d'
            + MODEL.encode()
            + b'\0'
            + bytes.fromhex('8520001e')
            + addr
            + b'\x06\x08\x00'
        )
        self.assertEqual(info[1]['address'], ADDR)
        self.assertEqual(info[1]['product'], 0x2085)
        self.assertEqual(info[1]['firmware'], '6.8.0')

    def test_noise(self):
        state = decode(MODE)[1] | decode(ADVANCED)[1]
        self.assertEqual(state, {'mode': 0, 'adaptive': 1, 'level': 4, 'ambient': 7})
        self.assertEqual(encode('adaptive', 0, state).hex(), 'aa9103200100')
        with self.assertRaises(ValueError):
            encode('level', 4, state)
        state.update(decode(FIXED)[1])
        self.assertEqual(encode('level', 6, state).hex(), 'aa9103200406')
        self.assertEqual(encode('mode', 1, state).hex(), 'aa910710010002010300')
        self.assertEqual(encode('mode', 3, state).hex(), 'aa910113')
        for n in range(3):
            pkt = encode('mode', n, state)
            self.assertEqual(decode(pkt)[1]['mode'], n)
        self.assertEqual(encode('ambient', 5, state | {'mode': 1}).hex(), 'aa910320a105')
        for key, value in [('level', 8), ('mode', 4), ('adaptive', 2), ('ambient', 3), ('bad', 0)]:
            with self.assertRaises(ValueError):
                encode(key, value, state)

    def test_settings(self):
        state = decode(STATUS)[1]
        self.assertEqual(state, {'pause': 1, 'timer': 0, 'minutes': 30})
        self.assertEqual(encode('timer', 60, state).hex(), 'aa3303013c00')
        self.assertEqual(encode('pause', 0, state).hex(), 'aa350100')
        for raw, key, value, expected in [
            ('aa9f03020005', 'talk', 1, 'aa9f03000105'),
            ('aa9d03020102', 'spatial', 0, 'aa9d03000002'),
            ('aa9e020201', 'dynamic', 0, 'aa9e020000'),
        ]:
            self.assertEqual(encode(key, value, decode(bytes.fromhex(raw))[1]).hex(), expected)

    def test_eq(self):
        original = curve()
        self.assertEqual(original.gains[1], 4.5)
        for name, gains in PRESETS.items():
            eq = original.edit(gains)
            raw = eq.write()
            self.assertEqual(raw[:5], bytes.fromhex('aaa2740000'))
            self.assertEqual(raw[5], 0 if name == 'Flat' else 230)
            self.assertEqual(raw[6:20], original.raw[6:20])
            self.assertEqual(decode(eq.raw)[1]['eq'].gains, gains)
        for value in (7, -7, float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                original.edit([value] * 10)
        with self.assertRaises(ValueError):
            original.edit([0] * 9)
        self.assertEqual(original.write()[5], 9)

    def test_truncated_or_malformed(self):
        for frame in [curve().raw, MODE, ADVANCED, STATUS]:
            for n in range(len(frame)):
                self.assertIsNone(decode(frame[:n]))
        self.assertIsNone(decode(bytes.fromhex('aa910712010102010300')))
        for pos in [2, 3, 4, 5, 10, 19, 20, 28, 29]:
            raw = bytearray(curve().raw)
            raw[pos] = 255
            self.assertIsNone(decode(bytes(raw)))

    def test_no_write_without_identity(self):
        h = Headset(Mock(), threading.Event())
        with self.assertRaises(LinkError):
            h.change('mode', 0)
        with self.assertRaises(LinkError):
            h._send(QUERIES['mode'])
        h.blue.call.assert_not_called()

    def test_command_ack_without_change_is_not_success(self):
        device = Headset(Mock(), threading.Event())
        device.verified = True
        sent = []

        def reply(raw):
            sent.append(raw)
            device.incoming.put(
                {QUERIES['mode']: MODE, QUERIES['advanced']: ADVANCED}.get(
                    raw, bytes.fromhex('aa00029100')
                )
            )

        device._send = reply
        with self.assertRaises(LinkError):
            device.change('adaptive', 0)
        self.assertEqual(sent[-1], QUERIES['advanced'])
        self.assertEqual(device.fields['adaptive'], 1)

    def test_write_and_confirm_eq(self):
        h = Headset(Mock(), threading.Event())
        h.verified = True
        current = curve().raw

        def reply(data):
            nonlocal current
            if data == QUERIES['eq']:
                h.incoming.put(current)
            else:
                current = data[:4] + b'\x02' + data[5:]

        h._send = reply
        new = curve().edit(PRESETS['Warm'])
        self.assertEqual(h.change('eq', new)['eq'], new)
        self.assertEqual(h.change('eq', curve())['eq'], curve())


class LinuxTests(unittest.TestCase):
    def test_paired_only(self):
        other = {DEVICE: dict(AUDIO[DEVICE], Address=OTHER)}
        self.assertEqual(paired({'a': AUDIO})[0], 'a')
        self.assertIsNone(paired({'a': {DEVICE: dict(AUDIO[DEVICE], Paired=False)}})[0])
        with self.assertRaises(LinkError):
            paired({'a': AUDIO, 'b': other})
        self.assertEqual(paired({'a': AUDIO, 'b': other}, ADDR)[0], 'a')

    def test_recovery(self):
        r = Recovery()
        for why in ['Local', 'Remote', 'Suspend', 'Unknown', 'Authentication']:
            r.lost('org.bluez.Reason.' + why, True, 0)
            self.assertFalse(r.ready(100, False, True, True))
        r.lost('org.bluez.Reason.Timeout', True, 0)
        self.assertEqual([i for i in range(50) if r.ready(i, False, True, True)], [3, 10, 25])
        for connected, enabled, power in [
            (True, True, True),
            (False, False, True),
            (False, True, False),
        ]:
            r.lost('org.bluez.Reason.Timeout', True, 0)
            self.assertFalse(r.ready(5, connected, enabled, power))
            self.assertFalse(r.due)

    def test_real_worker_retries_only_paired_target(self):
        with TemporaryDirectory() as temp:
            c = Controller(Mock())
            c.blue = Mock()
            c.h = Mock(verified=False)
            c.db = State(ADDR, temp)
            c.path = '/audio'
            c.address = ADDR
            c.blue.objects.side_effect = [
                {
                    '/audio': {DEVICE: dict(AUDIO[DEVICE], Connected=False)},
                    '/adapter': {'org.bluez.Adapter1': {'Powered': True}},
                },
                {'/audio': AUDIO},
            ]
            with patch('tourcontrol.controller.time.monotonic', return_value=1):
                c.action('lost', '/control', 'org.bluez.Reason.Timeout')
                self.assertFalse(c.recovery.due)
                c.action('lost', '/audio', 'org.bluez.Reason.Timeout')
            with patch('tourcontrol.controller.time.monotonic', return_value=4):
                c.check()
            c.blue.call.assert_called_once_with('/audio', DEVICE, 'Connect', timeout=20000)

    def test_audio_isolation(self):
        obj = {
            'id': 28,
            'type': 'PipeWire:Interface:Device',
            'info': {
                'props': {'device.api': 'bluez5', 'api.bluez5.address': ADDR},
                'params': {
                    'Profile': [{'name': 'a2dp-sink'}],
                    'EnumProfile': [
                        {'name': 'a2dp-sink-sbc', 'index': 3},
                        {'name': 'off', 'index': 0},
                    ],
                },
            },
        }
        self.assertEqual(audio_card([obj], ADDR), (28, 'a2dp-sink', {'a2dp-sink-sbc': 3}))
        self.assertEqual(audio_card([obj], OTHER), (None, None, {}))
        with (
            patch('tourcontrol.linux.inspect_audio', return_value=audio_card([obj], ADDR)),
            patch('subprocess.run') as run,
        ):
            select_profile(ADDR, 'a2dp-sink-sbc')
            self.assertEqual(run.call_args.args[0], ['wpctl', 'set-profile', '28', '3'])
            with self.assertRaises(ValueError):
                select_profile(ADDR, 'off')
            run.assert_called_once()
        transport = {
            't': {
                'org.bluez.MediaTransport1': {
                    'Device': '/audio',
                    'UUID': '0000110a-test',
                    'State': 'active',
                }
            }
        }
        self.assertEqual(playback_state(transport, '/audio'), 'Streaming')
        self.assertIsNone(playback_state(transport, '/other'))

    def test_persistence(self):
        with TemporaryDirectory() as root:
            data = State(ADDR, root)
            data.original = curve()
            data.options['recover'] = False
            for i in range(101):
                data.append(f'Event {i}')
            saved = State(ADDR, Path(root))
            self.assertEqual(saved.original, curve())
            self.assertFalse(saved.options['recover'])
            self.assertEqual(len(saved.events), 100)
            self.assertNotIn(ADDR, saved.path.read_text())
            self.assertEqual(saved.path.stat().st_mode & 0o777, 0o600)


class ReconnectionTests(unittest.TestCase):
    def test_expired_control_address(self):
        radio = Mock()
        h = Headset(radio, threading.Event())
        stale = {
            'Adapter': '/adapter',
            'Address': OTHER,
            'Connected': False,
            'ManufacturerData': {0xECB: bytes.fromhex('85200000120034') + address_tag(ADDR)},
        }
        fresh = stale | {'Address': '33:33:33:33:33:33', 'RSSI': -58}
        cached = {'/audio': AUDIO, '/expired': {DEVICE: stale}}
        radio.objects.side_effect = [cached, cached | {'/current': {DEVICE: fresh}}]
        self.assertEqual(h._find(AUDIO[DEVICE])[0], '/current')
        self.assertEqual(radio.call.call_args.args[2], 'StopDiscovery')

    def test_fast_linux_reconnect_waits_for_profile(self):
        with TemporaryDirectory() as temp:
            c = Controller(Mock())
            c.blue = Mock()
            c.h = Mock(verified=False)
            c.db = State(ADDR, temp)
            c.path = '/audio'
            c.address = ADDR
            c.lost_link = True
            c.blue.objects.return_value = {
                '/audio': AUDIO,
                '/adapter': {'org.bluez.Adapter1': {'Powered': True}},
            }
            c.audio = Mock()
            c.refresh_controls = Mock()
            with patch('tourcontrol.controller.time.monotonic', return_value=1):
                c.action('lost', '/audio', 'org.bluez.Reason.Timeout')
            with patch('tourcontrol.controller.time.monotonic', return_value=3):
                c.check()
                self.assertFalse(c.recovery.due)
                self.assertTrue(c.online)
                c.refresh_controls.assert_not_called()
            with patch('tourcontrol.controller.time.monotonic', return_value=10):
                c.check()
                c.refresh_controls.assert_called_once()
            c.blue.call.assert_not_called()
