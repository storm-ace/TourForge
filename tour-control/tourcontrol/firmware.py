"""Automatic policy update for the TourForge virtual board only.

The two RAM slots model atomic boot metadata and a single trial boot.
No filesystem, network or device access. Only the emulator runs the ARM code.
"""

from dataclasses import dataclass, field
from struct import Struct

# Shared with embedded/controller.c. All delays are in milliseconds.
_POLICY = Struct('<4sHHIII')
BASE = _POLICY.pack(b'TFS1', 1, 0, 0, 0, 0)
UPDATE = _POLICY.pack(b'TFS1', 2, 800, 3000, 10000, 25000)


@dataclass
class VirtualBoard:
    # The desktop supplies no files. The ARM harness substitutes its own two builds.
    base: bytes = BASE
    update: bytes = UPDATE
    confirmed: bytes = field(init=False)
    candidate: bytes = b''
    pending: bool = False
    trying: bool = False

    def __post_init__(self):
        self.confirmed = self.base

    def stage(self, data, *, cut=None):
        """Write the inactive slot and schedule one trial after exact readback."""
        if self.confirmed != self.base or self.pending or self.trying or data != self.update:
            raise ValueError('Unexpected virtual board update or boot state.')
        self.candidate = data[:cut]
        self.pending = self.candidate == self.update

    def boot(self):
        # Consume the trial before starting it. Reset without confirmation reverts.
        if self.confirmed not in (self.base, self.update):
            raise ValueError('No valid fallback.')
        self.trying = self.pending and self.candidate == self.update
        self.pending = False
        if self.trying:
            return self.candidate
        self.candidate = b''
        return self.confirmed

    def confirm(self):
        if not self.trying or self.candidate != self.update:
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
