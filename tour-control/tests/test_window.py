"""Opt-in display test with a mock backend. No changes to the real headset."""

import os
import unittest
from unittest.mock import Mock, patch

from .test_headset import curve


@unittest.skipUnless(
    os.environ.get('TOUR_TEST_GUI') == '1', 'Set TOUR_TEST_GUI=1 with a GTK display'
)
class WindowTests(unittest.TestCase):
    def test_controls(self):
        from tourcontrol.app import Window
        from tourcontrol.protocol import PRESETS

        ctl = Mock()
        with patch('tourcontrol.app.Controller', return_value=ctl):
            w = Window(None)
        device = {
            'online': True,
            'ready': True,
            'busy': '',
            'problem': '',
            'message': '',
            'paired': True,
            'fields': {
                'mode': 0,
                'adaptive': 0,
                'level': 4,
                'ambient': 7,
                'battery': 30,
                'eq': curve(),
                'firmware': '6.8.0',
                'pause': 1,
                'timer': 0,
                'talk': 0,
                'dynamic': 1,
                'spatial': 1,
            },
            'profiles': ('a2dp-sink', 'a2dp-sink-sbc'),
            'profile': 'a2dp-sink',
            'transport': 'Streaming',
            'original': curve(),
            'options': {'recover': True, 'restore': False},
            'events': ('Headset connected',),
            'pending': 0,
        }
        w.render(device)
        w.tab(1)
        w.preset_buttons['Warm'].emit('clicked')
        self.assertEqual(tuple(s.get_value() for s in w.bands), PRESETS['Warm'])
        self.assertTrue(w.apply_eq.get_sensitive())
        w.bands[3].set_value(-4.5)
        w.render(device)
        self.assertEqual(w.pending_eq.gains[3], -4.5)
        w.reset.emit('clicked')
        self.assertEqual(w.pending_eq, curve())
        self.assertFalse(w.apply_eq.get_sensitive())
        ctl.send.assert_not_called()
        w.preset_buttons['Clarity'].emit('clicked')
        w.apply_eq.emit('clicked')
        ctl.send.assert_called_once_with('set', 'eq', curve().edit(PRESETS['Clarity']))
        ctl.send.reset_mock()
        w.render(device | {'fields': device['fields'] | {'eq': w.pending_eq}})
        self.assertFalse(w.apply_eq.get_sensitive())
        w.original.emit('clicked')
        self.assertEqual(w.pending_eq, curve())
        ctl.send.assert_not_called()
        w.tab(2)
        w.profile.set_selected(1)
        ctl.send.assert_called_once_with('profile', 'a2dp-sink-sbc')
        w.mark.emit('clicked')
        ctl.send.assert_called_with('mark')
        w.tab(0)
        w.modes[1].emit('clicked')
        ctl.send.assert_called_with('set', 'mode', 1)
        w.switches['adaptive'].set_active(True)
        ctl.send.assert_called_with('set', 'adaptive', 1)
        ctl.send.reset_mock()
        w.render(
            device
            | {'fields': {}, 'online': False, 'ready': False, 'profile': None, 'profiles': ()}
        )
        self.assertTrue(w.connect_audio.get_visible())
        self.assertFalse(w.strength.get_sensitive())
        self.assertFalse(w.eq_panel.get_sensitive())
        ctl.send.assert_not_called()
        w.destroy()

    def test_lock_diagnostics_and_export(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from gi.repository import Gio

        from tests.test_headset import ADDR
        from tourcontrol.app import Window
        from tourcontrol.diagnostics import Trace
        from tourcontrol.linux import State

        with TemporaryDirectory() as root:
            trace = Trace(State(ADDR, root))
            trace.observe({'mode': 0}, {'mode': 1}, 100, False)
            trace.log('Audio', 'timeout', 'Disconnect reason · Timeout', at=115)
            ctl = Mock()
            with patch('tourcontrol.app.Controller', return_value=ctl):
                w = Window(None)
            self.addCleanup(w.destroy)
            data = w.last | {
                'online': True,
                'ready': True,
                'paired': True,
                'busy': '',
                'fields': {'mode': 0},
                'options': {'lock': True},
                'history': tuple(trace.state.history),
                'lock_status': 'ANC locked',
            }
            w.render(data)
            self.assertTrue(w.switches['lock'].get_active())
            self.assertFalse(w.switches['restore'].get_sensitive())
            self.assertEqual(w.lock_note.get_text(), 'ANC locked')
            w.tab(3)
            self.assertEqual([x.get_text() for x in w.metrics], ['1', '0', '1', '0'])
            w.diag_filter.set_selected(1)
            self.assertEqual(w.diag_total.get_text(), '1 of 3 events')
            ctl.send.assert_not_called()
            file = Path(root) / 'report.txt'
            with patch('tourcontrol.app.Gtk.FileDialog') as dialog:
                dlg = dialog.return_value
                dlg.save_finish.return_value = Gio.File.new_for_path(str(file))
                w.diag_save.emit('clicked')
                dlg.save.call_args.args[2](dlg, Mock())
            content = file.read_text()
            self.assertIn('Audio timeout 15.0s later', content)
            self.assertIn('Monitoring started', content)
            self.assertNotIn(ADDR, content)
            self.assertEqual(w.diag_save.get_label(), 'Saved')
            w.tab(0)
            w.switches['lock'].set_active(False)
            ctl.send.assert_called_once_with('option', 'lock', 0)
            ctl.send.reset_mock()
            w.render(
                data
                | {
                    'ready': False,
                    'online': False,
                    'fields': {},
                    'lock_status': 'Waiting for controls',
                }
            )
            self.assertTrue(w.switches['lock'].get_active())
            self.assertEqual(w.lock_note.get_text(), 'Waiting for controls')
            ctl.send.assert_not_called()
