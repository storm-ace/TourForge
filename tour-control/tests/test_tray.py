"""Tray status and GTK window lifetime, without registering in the user's panel."""

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from tourcontrol.tray import status_text


class StatusTests(unittest.TestCase):
    def test_disconnect_and_stale_fields(self):
        data = dict(online=True, ready=True, fields={'mode': 0, 'battery': 0})
        self.assertEqual(status_text(data), 'Noise cancelling · 0%')
        self.assertEqual(status_text(data | {'ready': False}), 'Connected · 0%')
        self.assertEqual(status_text(data | {'online': False}), 'Disconnected')

    def test_unavailable_battery_and_mode(self):
        for fields in ({}, {'battery': 255, 'mode': 23}, {'battery': None, 'mode': None}):
            self.assertEqual(status_text(dict(online=True, ready=True, fields=fields)), 'Connected')


@unittest.skipUnless(os.environ.get('TOUR_TEST_GUI') == '1', 'GTK display required')
class TrayTests(unittest.TestCase):
    def setUp(self):
        from tourcontrol.app import App, Gio, GLib, Window

        self.app = App()
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.app.preference = Path(folder.name) / 'settings' / 'close-to-tray'
        self.app.hide_action = Gio.SimpleAction.new('hide', None)
        self.app.close_action = Gio.SimpleAction.new_stateful(
            'close-to-tray', None, GLib.Variant('b', True)
        )
        self.controller = Mock()
        with patch('tourcontrol.app.Controller', return_value=self.controller):
            self.window = self.app.window = Window(None)
        self.addCleanup(self.window.destroy)
        self.addCleanup(self.window.stop_monitoring)

    def test_close_only_hides_while_tray_is_available(self):
        self.app.tray_available(True)
        self.window.present()
        with patch.object(self.window, 'get_application', return_value=self.app):
            self.assertTrue(self.window.closing())
            self.assertFalse(self.window.get_visible())
            self.controller.stop.assert_not_called()
            with patch.object(self.app, 'activate', self.app.do_activate):
                self.app.tray_available(False)
            self.assertTrue(self.window.get_visible())
            self.assertFalse(self.app.hide_to_tray())
            self.assertFalse(self.window.closing())
        self.window.stop_monitoring()
        self.controller.stop.assert_called_once()

    def test_preference_can_be_saved_and_disabled(self):
        from tourcontrol.app import GLib

        for enabled in (True, False):
            self.app.set_close_to_tray(self.app.close_action, GLib.Variant('b', enabled))
            self.assertEqual(self.app.preference.is_file(), enabled)
            self.assertEqual(self.app.close_action.get_state().get_boolean(), enabled)
        self.app.tray_available(True)
        with patch.object(self.window, 'get_application', return_value=self.app):
            self.assertFalse(self.window.closing())
        self.controller.stop.assert_called_once()

    def test_marker_requires_a_paired_device(self):
        self.app.mark_dropout()
        self.controller.send.assert_not_called()
        self.window.render(self.window.last | {'paired': True})
        self.app.mark_dropout()
        self.controller.send.assert_called_once_with('mark')

    def test_missing_host_falls_back_to_window(self):
        self.app.tray_available(False)
        with patch.object(self.app, 'activate', self.app.do_activate):
            self.assertFalse(self.app.tray_timeout())
        self.assertTrue(self.window.get_visible())
        self.assertFalse(self.app.hidden_in_tray)
