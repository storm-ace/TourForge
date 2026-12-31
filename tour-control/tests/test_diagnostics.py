"""Simulate unsolicited changes through the normal packet decoder and write/readback path."""

import json
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from tests.test_headset import ADDR, MODE, curve
from tourcontrol.bluetooth import DEVICE, Headset
from tourcontrol.controller import Controller
from tourcontrol.diagnostics import LIMIT, AncLock, Trace, counts, filtered, nearby, report
from tourcontrol.linux import State
from tourcontrol.protocol import QUERIES

AMBIENT = bytes.fromhex('aa910712010002010300')
TALK = bytes.fromhex('aa910712010002000301')
OFF = bytes.fromhex('aa910712010002000300')
WRITE_ANC = bytes.fromhex('aa910710010102000300')


class LockTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.c = c = Controller(Mock())
        c.post = Mock()
        c.ready = c.online = True
        c.db = State(ADDR, tmp.name)
        c.trace = Trace(c.db)
        c.blue = Mock()
        c.h = Headset(c.blue, c.stopping)
        c.h.verified = True
        c.path = '/audio'
        c.h.le = '/control'
        c.h.observe = c.trace.observe
        c.blue.objects.return_value = {
            k: {DEVICE: {'Connected': True}} for k in ('/audio', '/control')
        }
        self.writes = []
        self.refuse = False
        self.mode = MODE

        def respond(raw):
            if raw == QUERIES['mode']:
                c.h.incoming.put(self.mode)
            else:
                self.writes.append(raw)
                if self.refuse:
                    c.h.incoming.put(bytes.fromhex('aa00029100'))
                else:
                    self.mode = bytes([*raw[:3], 0x12, *raw[4:]])
                    c.h.incoming.put(self.mode)

        c.h._send = respond
        c.h.query('mode')
        c.action('option', 'lock', True)

    def simulate(self, packet):
        self.mode = packet
        self.c.h.incoming.put(packet)
        self.c.h.drain()

    def correct(self):
        self.c.protect()
        if self.c.lock.due:
            self.c.lock.due = 0
        self.c.protect()

    def test_external_change_corrected_with_readback(self):
        self.simulate(AMBIENT)
        self.correct()
        self.assertEqual(self.writes, [WRITE_ANC])
        self.assertEqual(self.c.h.fields['mode'], 0)
        self.assertEqual(counts(self.c.db.history), (1, 1, 0, 0))
        data = report(self.c.db.history)
        self.assertIn('Noise cancelling → Ambient Aware', data)
        self.assertIn('No matching app write', data)
        self.assertIn('Matches #1', data)
        self.assertIn('Confirmed by readback', data)
        self.assertLess(data.index('Sending'), data.index('Confirmed by readback'))
        self.assertNotIn(ADDR, data)
        self.assertNotIn('/control', data)

    def test_talk_and_off(self):
        for pkt in [TALK, OFF]:
            self.simulate(pkt)
            self.correct()
        self.assertEqual(self.writes, [WRITE_ANC, WRITE_ANC])

    def test_user_change_disables_lock(self):
        self.c.action('set', 'mode', 1)
        self.correct()
        self.assertFalse(self.c.locked)
        self.assertEqual(len(self.writes), 1)
        self.assertEqual(self.c.h.fields['mode'], 1)
        self.assertEqual(counts(self.c.db.history), (0, 0, 0, 0))

    def test_transient_burst_preserved_no_write(self):
        for packet in [AMBIENT, AMBIENT, MODE, MODE]:
            self.c.h.incoming.put(packet)
        self.c.h.drain()
        self.correct()
        self.assertEqual(counts(self.c.db.history), (2, 0, 0, 0))
        self.assertFalse(self.writes)

    def test_no_write_when_fresh_read_already_anc(self):
        self.simulate(AMBIENT)
        self.mode = MODE
        self.correct()
        self.assertIn('No write needed', report(self.c.db.history))
        self.assertFalse(self.writes)
        self.assertEqual(counts(self.c.db.history)[1], 0)

    def test_rejection_does_not_count_or_spin(self):
        self.refuse = True
        self.simulate(AMBIENT)
        self.correct()
        for _ in range(10):
            self.c.protect()
        self.assertEqual(self.writes, [WRITE_ANC])
        self.assertIn('Unconfirmed', report(self.c.db.history))
        self.assertEqual(counts(self.c.db.history), (1, 0, 0, 0))
        self.assertEqual(self.c.h.fields['mode'], 1)

    def test_release_cancel_and_offline(self):
        self.simulate(AMBIENT)
        self.c.protect()
        self.c.action('option', 'lock', False)
        self.correct()
        self.assertFalse(self.writes)
        self.c.action('option', 'lock', True)
        self.c.blue.objects.return_value['/control'][DEVICE]['Connected'] = False
        self.correct()
        self.assertFalse(self.writes)
        self.c.release()
        self.assertIsNone(self.c.lock.due)
        self.assertTrue(self.c.locked)

    def test_initial_non_anc_reconnect(self):
        self.c.h.fields.clear()
        self.simulate(AMBIENT)
        self.correct()
        self.assertEqual(self.writes, [WRITE_ANC])
        self.assertEqual(counts(self.c.db.history), (0, 1, 0, 0))

    def test_budget_and_debounce(self):
        policy = AncLock()
        for n in (0, 2, 4, 6):
            policy.track(True, 1, n)
            self.assertFalse(policy.ready(n + 0.2))
            self.assertEqual(policy.ready(n + 1), n != 6)
        self.assertFalse(policy.ready(29))
        self.assertTrue(policy.ready(31))
        policy.track(True, 2, 33)
        policy.track(False, 2, 34)
        self.assertFalse(policy.ready(40))

    def test_marker_and_link_types(self):
        c = self.c
        c.audio = Mock()
        c.ready = False
        c.action('mark', 100)
        c.action('lost', '/control', 'org.bluez.Reason.Timeout', 115, 'Control')
        c.action('lost', '/audio', 'org.bluez.Reason.Timeout', 98, 'Audio')
        self.assertEqual(counts(c.db.history), (0, 0, 1, 1))
        text = report(c.db.history)
        self.assertIn('Control timeout 15.0s later', text)
        self.assertIn('Audio timeout 2.0s earlier', text)
        self.assertEqual(len(list(filtered(c.db.history, 4))), 3)
        self.assertEqual(len(list(filtered(c.db.history, 2))), 2)


class TraceTests(unittest.TestCase):
    def test_old_state_preserved_and_history_bounded(self):
        with TemporaryDirectory() as tmp:
            state = State(ADDR, tmp)
            state.original = curve()
            state.append('Prior entry')
            obj = json.loads(state.path.read_text())
            del obj['lock'], obj['history']
            state.path.write_text(json.dumps(obj))
            loaded = State(ADDR, tmp)
            self.assertFalse(loaded.options['lock'])
            self.assertEqual(loaded.original, curve())
            self.assertIn('Prior entry', loaded.events[0])
            self.assertFalse(loaded.history)
            trace = Trace(loaded)
            with patch.object(loaded, 'save'):
                for i in range(LIMIT + 10):
                    trace.log('App', 'request', f'Operation {i}')
            loaded.options['lock'] = True
            loaded.save()
            restored = State(ADDR, tmp)
            self.assertTrue(restored.options['lock'])
            self.assertEqual(len(restored.history), LIMIT)
            self.assertEqual(restored.history, loaded.history)

    def test_match_requires_same_setting_value_and_time(self):
        with TemporaryDirectory() as tmp:
            t = Trace(State(ADDR, tmp))
            t.begin('App', 'mode', 1)
            t.observe({'mode': 0}, {'mode': 1}, 1, True)
            with patch('time.time', return_value=100):
                t.sending()
            t.observe({'mode': 0}, {'mode': 1}, 99, False)
            t.observe({'mode': 1}, {'mode': 0}, 101, False)
            t.observe({'talk': 0}, {'talk': 1}, 102, False)
            t.observe({'mode': 0}, {'mode': 1}, 103, True)
            t.finish()
            t.observe({'mode': 0}, {'mode': 1}, 104, False)
            history = t.state.history
            self.assertEqual(sum(e['kind'] == 'matched' for e in history), 1)
            self.assertEqual(sum(e['kind'] == 'unmatched' for e in history), 5)
            self.assertEqual(counts(history)[0], 4)
            self.assertEqual(len(list(filtered(history, 3))), 3)

    def test_correlation_same_session_only(self):
        with TemporaryDirectory() as tmp:
            state = State(ADDR, tmp)
            t = Trace(state)
            t.log('Audio', 'timeout', 'Timeout', at=100)
            t = Trace(state)
            t.log('Control', 'lost', 'Lost', at=132)
            t.log('Marker', 'marker', 'Marked', at=101)
            self.assertEqual(nearby(state.history[0], state.history), '')

    def test_import_of_pre_upgrade_marker(self):
        from datetime import date

        from tourcontrol.diagnostics import prior_events

        earlier = list(
            prior_events(
                [
                    '31 Dec  10:39:27    Dropout marked · No audio profile',
                    '31 Dec  10:39:25    Bluetooth audio disconnected',
                    '31 Dec  10:39:25    Disconnect reason · Timeout',
                    '31 Dec  10:39:06    Control link lost',
                    '31 Dec  10:39:05    Control disconnect reason · Timeout',
                    '31 Dec  10:39:03    Noise mode · Ambient Aware',
                    '30 Dec  10:00:00    Disconnect reason · Timeout',
                ],
                date(2026, 12, 31),
            )
        )
        self.assertEqual(len(earlier), 6)
        self.assertEqual(counts(earlier), (0, 0, 1, 1))
        self.assertIn('Control timeout 20.0s earlier', nearby(earlier[2], earlier))
        self.assertIn('Audio timeout 2.0s earlier', nearby(earlier[0], earlier))
        self.assertIn('before command tracking', report(earlier))
