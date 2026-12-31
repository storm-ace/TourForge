"""Automatic policy update for the TourForge virtual board only.

The two RAM slots model atomic boot metadata and a single trial boot.
No filesystem, network or device access. Only the emulator runs the ARM code.
"""

from dataclasses import dataclass
from struct import Struct

# Shared with embedded/controller.c. All delays are in milliseconds.
_POLICY = Struct('<4sHHIII')
BASE = _POLICY.pack(b'TFS1', 1, 0, 0, 0, 0)
UPDATE = _POLICY.pack(b'TFS1', 2, 800, 3000, 10000, 25000)


@dataclass
class VirtualBoard:
    confirmed: bytes = BASE
    candidate: bytes = b''
    pending: bool = False
    trying: bool = False

    def stage(self, data, *, cut=None):
        """Write the inactive slot and schedule one trial after exact readback."""
        if self.confirmed != BASE or self.pending or self.trying or data != UPDATE:
            raise ValueError('Expected the built-in virtual board upgrade from policy 1 to 2.')
        self.candidate = data[:cut]
        self.pending = self.candidate == UPDATE

    def boot(self):
        # Consume the trial before starting it. Reset without confirmation reverts.
        self.trying = self.pending and self.candidate == UPDATE
        self.pending = False
        if self.trying:
            return self.candidate
        self.candidate = b''
        if self.confirmed not in (BASE, UPDATE):
            raise ValueError('No valid confirmed policy.')
        return self.confirmed

    def confirm(self):
        if not self.trying or self.candidate != UPDATE:
            raise ValueError('No intact trial to confirm.')
        self.confirmed = self.candidate
        self.candidate = b''
        self.trying = False


def recovery_check():
    """Exercise all partial writes, damaged storage, reset and successful boot."""
    for cut in range(len(UPDATE)):
        board = VirtualBoard()
        board.stage(UPDATE, cut=cut)
        if board.boot() != BASE:
            raise ValueError('An incomplete write was accepted.')
    board = VirtualBoard()
    board.stage(UPDATE)
    board.candidate = b'corrupt'
    if board.boot() != BASE:
        raise ValueError('Damaged policy was accepted.')
    board.stage(UPDATE)
    if board.boot() != UPDATE or board.boot() != BASE:
        raise ValueError('Reset during trial did not roll back.')
    board.stage(UPDATE)
    if board.boot() != UPDATE:
        raise ValueError('Trial did not start.')
    board.confirm()
    if board.boot() != UPDATE:
        raise ValueError('Confirmed policy did not persist.')
    return len(UPDATE)
