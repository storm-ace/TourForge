"""Tests for the in-memory controller policy. No real headset or firmware required."""

import unittest

from tourcontrol.firmware import BASE, UPDATE, VirtualBoard, recovery_check


class UpdateTests(unittest.TestCase):
    def test_partial_writes_and_reset(self):
        self.assertEqual(recovery_check(), len(UPDATE))

    def test_bad_target_or_version_cannot_stage(self):
        for data in (b'', BASE, UPDATE[:-1], b'2085' + UPDATE[4:], UPDATE + b'junk'):
            with self.subTest(data=data):
                board = VirtualBoard()
                with self.assertRaises(ValueError):
                    board.stage(data)
                self.assertEqual(board.boot(), BASE)

    def test_only_intact_running_trial_can_commit(self):
        board = VirtualBoard()
        board.stage(UPDATE)
        with self.assertRaises(ValueError):
            board.confirm()
        with self.assertRaises(ValueError):
            board.stage(UPDATE)
        self.assertEqual(board.boot(), UPDATE)
        board.candidate = b''
        with self.assertRaises(ValueError):
            board.confirm()
        self.assertEqual(board.boot(), BASE)
        with self.assertRaises(ValueError):
            board.confirm()

    def test_confirmed_update_cannot_be_replayed(self):
        board = VirtualBoard()
        board.stage(UPDATE)
        board.boot()
        board.confirm()
        with self.assertRaises(ValueError):
            board.stage(UPDATE)
        self.assertEqual(board.boot(), UPDATE)

    def test_unrecognized_fallback_stops(self):
        board = VirtualBoard()
        board.stage(UPDATE)
        board.confirmed = b'bad'
        with self.assertRaises(ValueError):
            board.boot()
