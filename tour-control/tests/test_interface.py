"""Desktop navigation and EQ interactions use a simulated headset."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from tests.test_headset import curve


@unittest.skipUnless(
    os.environ.get('TOUR_TEST_GUI') == '1', 'Set TOUR_TEST_GUI=1 with a GTK display'
)
class InterfaceTests(unittest.TestCase):
    def setUp(self):
        from tourcontrol.app import Window

        self.controller = Mock()
        with patch('tourcontrol.app.Controller', return_value=self.controller):
            self.window = Window(None)
        self.addCleanup(self.window.close)
        self.device = self.window.last | {
            'online': True,
            'ready': True,
            'busy': '',
            'paired': True,
            'fields': {'eq': curve(), 'mode': 0, 'battery': 64},
        }
        self.window.render(self.device)

    def test_optional_headset_photo(self):
        import cairo

        from tourcontrol.app import Gtk, device_header

        with (
            TemporaryDirectory() as folder,
            patch('tourcontrol.app.ASSETS', Path(folder)),
            patch('tourcontrol.app.USER_DATA', Path(folder) / 'data'),
        ):
            path = Path(folder) / 'tour-one-m2.png'
            for state in ('missing', 'invalid'):
                with self.subTest(state=state):
                    if state == 'invalid':
                        path.write_bytes(b'bad PNG')
                    status = Gtk.Label(label='Connected')
                    header = device_header(status)
                    model = header.get_first_child()
                    self.assertEqual(model.get_label(), 'JBL Tour One M2')
                    self.assertEqual(model.get_next_sibling(), status)

            cairo.ImageSurface(cairo.FORMAT_ARGB32, 2, 2).write_to_png(str(path))
            header = device_header(Gtk.Label())
            photo = header.get_first_child()
            self.assertIsInstance(photo, Gtk.Picture)
            self.assertEqual(photo.get_paintable().get_intrinsic_width(), 2)
            self.assertEqual(photo.get_next_sibling().get_label(), 'JBL Tour One M2')

            user_photo = Path(folder) / 'data' / path.name
            user_photo.parent.mkdir()
            cairo.ImageSurface(cairo.FORMAT_ARGB32, 3, 3).write_to_png(str(user_photo))
            header = device_header(Gtk.Label())
            self.assertEqual(header.get_first_child().get_paintable().get_intrinsic_width(), 3)

    def test_firmware_simulation_never_sends_commands(self):
        w = self.window
        w.tab(4)
        for product in (0x2085, 0x2086):
            fields = self.device['fields'] | {'product': product, 'firmware': '6.8.0'}
            w.render(self.device | {'fields': fields})
            self.assertIn(f'0x{product:04X}', w.fw_device.get_subtitle())
            self.assertIn('unavailable', w.fw_status.get_title())
        w.fw_test.emit('clicked')
        self.assertEqual(w.fw_result.get_title(), 'Simulation passed')
        w.render(self.device | {'online': False, 'ready': False, 'fields': {}})
        self.assertNotIn('6.8.0', w.fw_device.get_subtitle())
        with patch('tourcontrol.firmware.recovery_check', side_effect=ValueError('bad trial')):
            w.fw_test.emit('clicked')
        self.assertEqual(w.fw_result.get_title(), 'Simulation failed')
        self.assertEqual(w.fw_result.get_subtitle(), 'bad trial')
        self.controller.send.assert_not_called()

    def test_sidebar_and_shortcuts(self):
        from tourcontrol.app import TABS, Gdk

        w = self.window
        ctrl = Gdk.ModifierType.CONTROL_MASK
        for i, title in enumerate(TABS):
            self.assertTrue(w.shortcut(None, Gdk.KEY_1 + i, 0, ctrl))
            self.assertEqual(w.navigation.get_selected_row(), w.nav[i])
            self.assertEqual(w.page_title.get_title(), title)
            self.assertEqual(w.stack.get_visible_child_name(), str(i))
        w.split.set_collapsed(True)
        w.split.set_show_sidebar(True)
        w.navigation.emit('row-activated', w.nav[0])
        self.assertFalse(w.split.get_show_sidebar())
        self.assertEqual(w.stack.get_visible_child_name(), '0')
        self.assertFalse(w.shortcut(None, Gdk.KEY_d, 0, 0))
        self.controller.send.assert_not_called()
        self.assertTrue(w.shortcut(None, Gdk.KEY_d, 0, ctrl))
        self.controller.send.assert_called_once_with('mark')
        self.controller.send.reset_mock()
        w.render(self.device | {'busy': 'Refreshing…', 'paired': False})
        self.assertFalse(w.shortcut(None, Gdk.KEY_d, 0, ctrl))
        self.assertFalse(w.shortcut(None, Gdk.KEY_r, 0, ctrl))
        self.controller.send.assert_not_called()

    def test_adjustment_stays_local(self):
        from tourcontrol.app import Gtk

        w = self.window
        w.tab(1)
        w.preset_buttons['Warm'].emit('clicked')
        self.assertTrue(w.preset_buttons['Warm'].has_css_class('on'))
        w.bands[3].emit('change-value', Gtk.ScrollType.JUMP, -2.62)
        self.assertEqual(w.pending_eq.gains[3], -2.5)
        self.assertFalse(any(b.has_css_class('on') for b in w.preset_buttons.values()))
        w.tab(0)
        updated = self.device['fields'] | {'mode': 1}
        w.render(self.device | {'fields': updated})
        self.assertTrue(w.modes[1].has_css_class('on'))
        self.assertFalse(w.modes[0].has_css_class('on'))
        w.tab(1)
        self.assertEqual(w.pending_eq.gains[3], -2.5)
        self.controller.send.assert_not_called()
