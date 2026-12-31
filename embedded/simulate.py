"""Run the custom controller on an emulated Cortex-M3, with virtual peripherals."""

import struct
import sys
import unittest
from pathlib import Path

from unicorn import UC_ARCH_ARM, UC_MODE_MCLASS, UC_MODE_THUMB, UC_PROT_READ, UC_PROT_EXEC, Uc
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M3

from tourcontrol.firmware import BASE, UPDATE, VirtualBoard, recovery_check

IO = 0x40000000
WANT, RUNNING, UP, TIMEOUT, MANUAL, CALL, CHARGING, FAULT, CONTROL_ONLY = (1 << n for n in range(9))
RESTORE, RETRY, INVALID = 1, 2, 4


class Controller:
    def __init__(self, policy):
        self.cpu = cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        cpu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M3)
        cpu.mem_map(0, 0x10000, UC_PROT_READ | UC_PROT_EXEC)
        cpu.mem_write(0, IMAGE)
        cpu.mem_write(0xf000, policy)
        cpu.mem_map(0x20000000, 0x4000)
        cpu.mem_map(IO, 4096)
        sp, self.pc = struct.unpack_from('<II', IMAGE)
        cpu.reg_write(UC_ARM_REG_SP, sp)
        self.sequence = 0

    def step(self, now, flags):
        self.sequence += 1
        self.cpu.mem_write(IO, struct.pack('<III', self.sequence, now & 0xffffffff, flags))
        self.cpu.emu_start(self.pc, 0x10000, count=2000)
        self.pc = self.cpu.reg_read(UC_ARM_REG_PC) | 1
        result, reply = struct.unpack('<II', self.cpu.mem_read(IO+12, 8))
        if reply != self.sequence:
            raise TimeoutError('No matching ARM reply')
        return result


class ControllerTests(unittest.TestCase):
    def test_trial_reboot_and_confirmation(self):
        self.assertEqual(recovery_check(), 20)
        board = VirtualBoard()
        board.stage(UPDATE)
        for expected in [RESTORE, 0]:
            controller = Controller(board.boot())
            self.assertEqual(controller.step(1, WANT), 0)
            self.assertEqual(controller.step(801, WANT), expected)
        board.stage(UPDATE)
        self.assertEqual(board.boot(), UPDATE)
        board.confirm()
        self.assertEqual(board.boot(), UPDATE)
        self.assertEqual(Controller(BASE).step(1, WANT), 0)

    def test_interrupted_updates(self):
        for cut in range(len(UPDATE)):
            board = VirtualBoard()
            board.stage(UPDATE, cut=cut)
            cpu = Controller(board.boot())
            self.assertEqual([cpu.step(t, WANT) for t in (0, 801)], [0, 0])

    def test_corrupt_policy_never_requests_io(self):
        for i in range(len(UPDATE)):
            data = bytearray(UPDATE)
            data[i] ^= 1
            cpu = Controller(bytes(data))
            self.assertEqual(cpu.step(0, WANT | UP), INVALID)
            self.assertEqual(cpu.step(1000, WANT | TIMEOUT), INVALID)

    def test_anc_debounce_and_feedback(self):
        cpu = Controller(UPDATE)
        self.assertEqual(cpu.step(0, WANT), 0)
        self.assertEqual(cpu.step(700, WANT | RUNNING), 0)
        self.assertEqual([cpu.step(t, WANT) for t in (1000, 1799, 1800, 5400)], [0, 0, RESTORE, 0])
        self.assertEqual(cpu.step(5500, WANT | RUNNING), 0)
        self.assertEqual(cpu.step(8000, 0), 0)
        self.assertEqual(cpu.step(9000, 0), 0)

    def test_inhibitors_cancel_pending_actions(self):
        for reason in (MANUAL, CALL, CHARGING, FAULT):
            cpu = Controller(UPDATE)
            self.assertEqual(cpu.step(0, WANT | UP), 0)
            self.assertEqual(cpu.step(100, WANT | TIMEOUT), 0)
            self.assertEqual(cpu.step(3100, WANT | TIMEOUT | reason), 0)
            self.assertEqual(cpu.step(40000, TIMEOUT), 0)

    def test_audio_timeout_with_timer_wrap(self):
        cpu = Controller(UPDATE)
        start = 0xffffff00
        self.assertEqual(cpu.step(start - 1, UP | CONTROL_ONLY), 0)
        times = (0, 2999, 3000, 9999, 10000, 25000, 30000)
        self.assertEqual([cpu.step(start + t, TIMEOUT) for t in times], [0, 0, RETRY, 0, RETRY, RETRY, 0])

    def test_manual_disconnect_and_control_loss(self):
        for reason in (0, CONTROL_ONLY, MANUAL | TIMEOUT):
            cpu = Controller(UPDATE)
            self.assertEqual(cpu.step(0, UP), 0)
            self.assertEqual(cpu.step(10, reason), 0)
            self.assertEqual(cpu.step(30000, TIMEOUT), 0)

    def test_reconnect_cancels_and_late_poll_coalesces(self):
        cpu = Controller(UPDATE)
        events = [(0, UP), (5, TIMEOUT), (11000, TIMEOUT), (11001, TIMEOUT),
                  (12000, UP), (30000, UP)]
        self.assertEqual([cpu.step(*event) for event in events], [0, 0, RETRY, 0, 0, 0])


if __name__ == '__main__':
    IMAGE = Path(sys.argv.pop(1)).read_bytes()
    unittest.main(verbosity=2)
