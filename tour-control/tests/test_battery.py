"""Replayed M2 packets, synthetic voltage services and offline diagnostic checks."""

import os
import time
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from tests.test_headset import ADDR, MODE
from tourcontrol.bluetooth import (
    BATTERY_SERVICE,
    CHAR,
    ENERGY_STATUS,
    SERVICE,
    VOLTAGE,
    Headset,
    voltage_sources,
)
from tourcontrol.controller import Controller
from tourcontrol.diagnostics import FILTERS, Trace, battery_values, filtered, report
from tourcontrol.linux import State
from tourcontrol.protocol import BATTERY_READ, decode, energy_voltage

# Observed on an unplugged Tour One M2, 6.8.0. No address or identifying data.
M2 = bytes.fromhex('aa 25 0d 01 00 00 3c 3c ff ff ff ff ff ff ff ff')
CHARGING = M2[:6] + b'\xbc\xbc' + M2[8:]


class PacketTests(unittest.TestCase):
    def test_primary_level_and_charge_bit(self):
        for byte, percent, charging in [
            (0, 0, False),
            (60, 60, False),
            (128, 0, True),
            (188, 60, True),
            (228, 100, True),
            (255, None, None),
            (127, None, None),
            (101, None, None),
        ]:
            expected = {'battery': percent, 'charging': charging}
            self.assertEqual(decode(M2[:7] + bytes([byte]) + M2[8:]), ('battery', expected))
            info = b'\xaa\x12\x1d' + bytes(19) + bytes([byte]) + bytes(9)
            self.assertEqual({k: v for k, v in decode(info)[1].items() if k in expected}, expected)
        self.assertIsNone(decode(M2[:-1]))
        self.assertIsNone(decode(bytes.fromhex('aa 25 01 01')))
        self.assertIsNone(decode(M2[:3] + b'\0' + M2[4:]))
        self.assertEqual(BATTERY_READ, bytes.fromhex('aa 25 01 01'))

    def test_vendor_tail_is_never_used_as_a_voltage(self):
        self.assertEqual(decode(M2), decode(M2[:10] + bytes.fromhex('10 0e 78 0e cc 0c')))

    def test_energy_status(self):
        # 384 * 10^-2 V with and without optional external source power.
        for value in ('02 80 e1', '03 00 00 80 e1', '07 00 00 80 e1 44 00'):
            self.assertEqual(energy_voltage(bytes.fromhex(value)), 3840)
        for value in (
            '',
            '00',
            '01 80 e1',
            '02 80',
            '02 80 e1 00',
            '03 80 e1',
            '02 fe 07',
            '02 ff 07',
            '02 00 08',
            '02 00 00',
            '02 ff ff',
            '02 09 00',
            '82 80 e1 00 00',
        ):
            self.assertIsNone(energy_voltage(bytes.fromhex(value)), value)

    def test_single_verified_battery_source(self):
        service = {SERVICE: {'Device': '/le', 'UUID': BATTERY_SERVICE}}
        char = {CHAR: {'Service': '/bas', 'Flags': ['read'], 'UUID': ENERGY_STATUS}}
        objects = {'/bas': service, '/energy': char}
        self.assertEqual(voltage_sources(objects, '/le'), {ENERGY_STATUS: '/energy'})
        self.assertFalse(voltage_sources(objects, '/wrong'))
        self.assertFalse(voltage_sources(objects | {'/duplicate': service}, '/le'))
        self.assertFalse(voltage_sources(objects | {'/ambiguous': char}, '/le'))
        char[CHAR]['Flags'] = ['notify']
        self.assertFalse(voltage_sources(objects, '/le'))


class BatteryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.c = c = Controller(Mock())
        c.blue = Mock()
        c.db = State(ADDR, tmp.name)
        c.trace = Trace(c.db)
        self.h = h = Headset(c.blue, c.stopping)
        c.h = h
        h.observe = c.trace.observe
        h.verified = c.ready = c.online = True
        h.tx = '/tx'
        self.trace = c.trace

    def packet(self, at, frame=M2):
        self.h.incoming.put((at, frame))
        self.h.drain()

    def test_verified_startup_to_report_and_disconnect(self):
        c, h = self.c, self.h
        h.fields.update(decode(M2)[1], firmware='6.8.0')
        h.battery_at = time.time()
        c.poll_power()
        h.blue.call.assert_not_called()
        with patch('tourcontrol.controller.GLib.idle_add') as post:
            c.post()
            data = post.call_args.args[1]
            self.assertFalse(data['voltage_supported'])
            self.assertEqual(data['power']['battery'], 60)
            self.assertIs(data['power']['charging'], False)
            h.voltage_paths = {ENERGY_STATUS: '/energy'}
            h.blue.call.return_value = (bytes.fromhex('02 80 e1'),)
            c.poll_power()
            c.post()
            self.assertEqual(post.call_args.args[1]['power']['mv'], 3840)
            c.release()
            c.post()
            self.assertEqual(post.call_args.args[1]['power'], {})
            self.assertEqual(data['power']['battery'], 60)
        c.action('lost', '/control', 'org.bluez.Reason.Timeout', time.time(), 'Control')
        self.assertIn('3.840 V', c.db.history[0]['text'])
        self.assertIn('60% · Not charging', report(c.db.history))

    def test_stable_charge_is_logged_sparingly(self):
        for at in range(100, 411, 10):
            self.packet(at)
        rows = list(filtered(self.c.db.history, FILTERS.index('Battery')))
        self.assertEqual([e['at'] for e in rows], [400, 100])
        self.assertEqual(self.trace.power['battery_at'], 410)
        self.trace.log('Marker', 'marker', 'Dropout marked', at=415)
        self.assertIn('5s earlier', self.c.db.history[0]['text'])

    def test_voltage_fallback_and_errors(self):
        h = self.h
        h.voltage_paths = {ENERGY_STATUS: '/standard', VOLTAGE: '/voltage'}
        h.verified = False
        self.assertIsNone(h.battery_voltage())
        h.request_battery()
        h.blue.call.assert_not_called()
        h.verified = True
        h.blue.call.side_effect = [
            (bytes.fromhex('02 80 e1'),),
            OSError(),
            (b'\xf0\x00',),
            (b'',),
            (b'\xff\xff',),
        ]
        self.assertEqual(h.battery_voltage(), 3840)
        self.assertEqual(h.battery_voltage(), 3750)
        self.assertIsNone(h.battery_voltage())
        self.assertTrue(all(call.args[2] == 'ReadValue' for call in h.blue.call.call_args_list))
        h.close()
        self.assertFalse(h.voltage_paths)

    def test_quiet_monitor_and_read_failure_leave_controls_running(self):
        now = time.time()
        self.packet(now - 10)
        self.c.poll_power()
        self.h.blue.call.assert_not_called()
        self.h.battery_at = now - 31
        self.h.blue.call.side_effect = OSError()
        self.c.poll_power()
        self.assertEqual(self.h.blue.call.call_args.args[2], 'WriteValue')
        raw = self.h.blue.call.call_args.args[3].unpack()[0]
        self.assertEqual(bytes(raw), BATTERY_READ)
        self.assertTrue(self.h.verified and self.c.ready)
        self.packet(now, MODE)
        self.assertEqual(self.h.fields['mode'], 0)

    def test_power_changes_filter_export_and_reconnect(self):
        self.packet(100)
        self.packet(110)
        self.packet(120, CHARGING)
        self.packet(121, CHARGING)
        self.trace.sample({'mv': 3840}, 122)
        self.trace.sample({'mv': 3843}, 123)
        self.trace.sample({'mv': 3800}, 124)
        self.trace.log('Audio', 'timeout', 'Disconnect reason · Timeout', at=128)
        self.c.release()
        self.trace.log('Marker', 'marker', 'Dropout marked', at=129)
        entries = list(filtered(self.c.db.history, FILTERS.index('Battery')))
        self.assertEqual(len(entries), 6)
        self.assertIn('Charging (7s earlier)', entries[1]['text'])
        self.assertIn('3.800 V (4s earlier)', entries[1]['text'])
        text = report(State(ADDR, self.root).history)
        for item in (
            'Not charging',
            '60% · Charging',
            'Voltage unavailable',
            '3.840 V',
            'Dropout marked',
        ):
            self.assertIn(item, text)
        self.assertNotIn(ADDR, text)
        self.trace.reset_power()
        self.trace.log('Control', 'lost', 'Control link lost', at=130)
        self.assertNotIn('Last battery', self.c.db.history[0]['text'])

    def test_no_stale_future_or_guessed_charge(self):
        self.packet(100)
        self.trace.sample({'mv': 3810}, 125)
        self.assertEqual(battery_values(self.trace.power, 146), (None, None, 3810))
        self.assertEqual(self.trace.power_context(99), '')
        self.assertEqual(self.trace.power_context(171), '')
        self.packet(175, M2[:7] + b'\xff' + M2[8:])
        self.assertEqual(self.trace.power_context(176), '')
        self.assertNotIn('Charging', self.c.db.history[0]['text'])

    def test_battery_updates_during_unrelated_request(self):
        self.h._send = lambda raw: [self.h.incoming.put(x) for x in (M2, CHARGING, MODE)]
        self.assertEqual(self.h.query('mode'), {'mode': 0})
        self.assertTrue(self.trace.power['charging'])
        self.assertEqual(len(list(filtered(self.c.db.history, 5))), 2)

    @unittest.skipUnless(os.environ.get('TOUR_TEST_GUI') == '1', 'GTK display required')
    def test_gui_charge_unknown_offline_and_filter(self):
        from tourcontrol.app import Window

        with patch('tourcontrol.app.Controller', return_value=Mock()):
            w = Window(None)
        self.addCleanup(w.destroy)
        self.packet(time.time(), CHARGING)
        self.trace.sample({'mv': 3860}, time.time())
        data = w.last | {
            'online': True,
            'ready': True,
            'busy': '',
            'paired': True,
            'fields': self.h.fields.copy(),
            'power': self.trace.power.copy(),
            'history': tuple(self.c.db.history),
        }
        w.render(data)
        w.tab(3)
        w.diag_filter.set_selected(FILTERS.index('Battery'))
        self.assertEqual(w.diag_total.get_text(), '2 of 3 events')
        self.assertEqual([x.get_text() for x in w.power_values], ['60%', 'Charging', '3.860 V'])
        w.render(data | {'power': data['power'] | {'mv': None}, 'voltage_supported': False})
        self.assertEqual(w.power_values[2].get_text(), 'Not reported')
        w.render(data | {'online': False, 'ready': False, 'fields': {}})
        self.assertEqual(
            [x.get_text() for x in w.power_values], ['Unknown', 'Unknown', 'Unavailable']
        )
        self.assertIn('offline', w.power_note.get_text())
