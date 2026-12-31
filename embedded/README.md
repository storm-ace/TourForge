# TourForge controller prototype

This is original controller firmware for a **virtual Cortex-M3 board**. The emulator runs the compiled ARM instructions. It has no M2 hardware drivers and cannot play audio or run on a headset. The emulated CPU and memory map are design choices for testing.

## What it does

- A simulated DSP reports whether ANC is running. If the user still wants ANC and the DSP stays inactive for 800 ms, the controller requests one restart. It waits for feedback before trying again. Whether the M2 exposes this feedback is unknown.
- Only a timeout on a previously active audio link schedules reconnect requests at 3, 10 and 25 seconds. Losing just the control link leaves playback alone. A successful connection cancels pending retries.
- Manual overrides, calls, charging and faults suppress requests. The prototype cannot control power, charging, the radio or the DSP.

## Run the emulator

Install an Arm bare-metal GCC toolchain with binutils and the Python 3 Unicorn 2 bindings. On Ubuntu the packages are `gcc-arm-none-eabi`, `binutils-arm-none-eabi` and `python3-unicorn`. From the repository root run

```sh
embedded/test-arm.sh
```

The script compiles [controller.c](controller.c) into a temporary directory, starts a new emulated CPU for each boot and checks the requested actions. It removes the temporary files on exit. [The test harness](simulate.py) supplies synthetic inputs over a virtual mailbox. It has no Bluetooth or USB interface.

## Update and rollback tests

The app and emulator share [one in-memory update model](../tour-control/tourcontrol/firmware.py). It updates a **20-byte policy record** for the virtual board. Revision 1 leaves automatic recovery off. Revision 2 enables the behavior above. The controller checks the board marker, revision and timing fields before requesting any action.

The model keeps a confirmed record while it writes a candidate into a second slot. Only an exact match can start a trial. A reset without confirmation selects the previous record. The test interrupts each byte of the write, corrupts a complete candidate and exercises both reset and confirmation. The GTK button runs the record tests. The separate ARM suite also executes the controller against the resulting records.

The ARM suite also compiles three complete programs for this virtual board. It stages a new controller beside a passive baseline, interrupts the image write at every byte boundary, and simulates a reset during trial execution. A deliberately stalled program exhausts its instruction budget. A responsive program with the wrong behavior fails its health check. In both cases the next boot selects the previous program. Only a trial that passes the ANC, retry and fault checks is confirmed.

The model assumes atomic metadata changes, reliable storage for the confirmed record and an independent reset. It does not test real flash erasure, interrupted metadata writes, a hardware watchdog or physical power loss. A passing test cannot establish that the headset has two slots or can roll back.

## What still blocks an M2 build

1. Confirm the exact board, memory map, driver interfaces and boot requirements for each supported product. See the [2085 hardware notes](../docs/tour-one-m2.md).
2. Implement and measure the actual radio and audio paths, including ANC feedback, calibration, safe output levels and the existing power and thermal protections.
3. Prove an independent recovery route on spare hardware. Preserve factory data and verify restoration after a failed boot or interrupted write. A factory reset only clears settings.
4. Verify device-specific update acceptance, image integrity, power-loss behavior and rollback before distributing any installable firmware.

Experimental firmware can permanently damage or disable a headset. Use it at your own risk. To the extent permitted by law, contributors accept no liability for damage or loss. See the [Apache 2.0 license](../LICENSE), sections 7 and 8.
