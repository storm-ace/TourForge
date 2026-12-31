# Tour One M2 research

[Back to TourForge](../README.md) · Product 2085 · Firmware 6.8.0

This page records observations from one headset, the vendor update and public hardware references. The device still booted when tested. No flash write or boot recovery was attempted.

## Identify the product

| Evidence | Observation | Interpretation |
| --- | --- | --- |
| Classic Bluetooth record | Vendor `0x02B0` | [Bluetooth SIG assigned numbers](https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/Assigned_Numbers/out/en/Assigned_Numbers.pdf) identify Bestechnic. This alone cannot establish the exact chip. |
| Harman device information | Model `JBL TOUR ONE M2`, product `0x2085`, firmware `6.8.0` | The Harman product ID and the BlueZ PnP product field serve different purposes. |
| Stock application metadata | Two builds target `best1600` | This identifies a software target. The precise SoC package and board revision are unknown. |

The [archived 2086 manifest](https://github.com/vddCore/jbl-firmware-archive/blob/d7c5157fbeee00aaa87fbb7d77890c59861ec64c/Firmware/headset/JBL%20TOUR%20ONE%20M2/2086/release/ota_config.json) uses the same model name for another package. Tour Control recognizes both product identifiers. Live testing covered 2085 only. The offline checker intentionally accepts only the pinned 2085 release.

## What was observed on Linux

The headset exposes separate Bluetooth audio and control connections. A control timeout can interrupt monitoring while audio stays connected. Some observed audio timeouts followed control losses by roughly 20–26 seconds. Other control timeouts recovered without a logged audio disconnect. The timing does not identify a root cause.

For reproducible observations, use one source device at a time and keep the ANC and EQ settings fixed. Mark an incident, note whether one or both ears went silent, check whether playback paused and record whether the OS still reports a connection. Compare another source separately. Avoid inferring a firmware crash from a timeout alone.

The control link exposed a battery level and charging flag. Both standard battery services on the tested unit offered only Battery Level. No usable voltage or temperature reading was observed. The app tests positive charging and voltage handling with simulated inputs. See [battery monitoring](../tour-control/README.md#battery-monitoring) for how unavailable readings are displayed.

## Hardware references

[FCC exhibit 6130048](https://fccid.io/APITOURONEM2/Internal-Photos/Internal-Photos-6130048) covers a certification sample of APITOURONEM2. The following page numbers refer to the 21-page exhibit.

- Pages 7 and 16–17 show the speaker flex and main board. The available photos did not establish the exact chip or service pin assignments.
- Pages 19–21 show the three battery leads and USB-C connector on a separate curved board. The third lead could be a sensing connection. Its function is unresolved.
- The [Serbian repair video at 02:48](https://www.youtube.com/watch?v=kYjcy6QVeJA&t=168s) describes a silent left earcup. The presenter [works on the spring contacts](https://www.youtube.com/watch?v=kYjcy6QVeJA&t=893s) and [reports sound returning](https://www.youtube.com/watch?v=kYjcy6QVeJA&t=1056s). This helps identify the speaker connection. It does not demonstrate a fix for intermittent Bluetooth or ANC issues.

The 6.8.0 update includes labels for communication with a charging controller and an abnormal-temperature shutdown. Such messages describe possible code paths. They cannot establish that a thermal fault occurred. Leave charging and thermal safeguards intact.

## Stock release and memory

The [Harman manifest](https://storage.harman.com/MyJBLHeadphones/ota/release/2085/ota_config.json) and [archived 2085 release](https://github.com/vddCore/jbl-firmware-archive/tree/d7c5157fbeee00aaa87fbb7d77890c59861ec64c/Firmware/headset/JBL%20TOUR%20ONE%20M2/2085/release) identify the package. [Reproduce the offline check](../README.md#check-a-stock-update) using local files.

| Item | Result |
| --- | --- |
| Compressed update | 2,241,575 bytes |
| Expanded payload | 4,102,084 bytes in 16 LZMA parts |
| SHA-256 of the compressed update | `da24fef74c60c48d48ce3b716140ad41c887ceda055ff1d53f36e134f4d4c1db` |
| Main build | `Tour_One_2`, `CHIP_SUBSYS=bth`, `FLASH_SIZE=0x800000` (8 MiB) |
| DSP build | `dsp_m55_tour_one_2`, `FLASH_SIZE=0x100000` (1 MiB) |
| Shared build metadata | 25 March 2026, revision `2d2f9d84`, RTX5 |

Firmware diagnostics distinguish configured flash size from actual chip capacity. The size fields in those diagnostic messages are unfilled placeholders. There is no evidence that the DSP setting adds another MiB of physical storage.

The [storage calculator](../tools/flash-budget.html) assumes an 8 MiB budget and initially allows 200 KiB for other uses. The example treats the 128 KiB OTA code offset, 64 KiB audio section and 4 KiB each for user and factory data as separate costs. They may overlap or already be accounted for. The actual layout, alignment, voice prompts, update logs and workspace requirements remain unknown.

| Modeled storage alongside one running image of 4,102,084 bytes | Balance including the example allowance |
| --- | ---: |
| One expanded stock copy | 20,360 bytes over |
| One compressed stock copy | 1,840,149 bytes left |
| Compressed stock copy and another equally sized download | 401,426 bytes over |

The expanded payload is only a proxy for installed size. A compressed update also requires a working installer. These calculations cannot determine actual free space.

## Recovery remains unverified

[JBL’s factory reset](https://support.jbl.com/us/en/howto/factory-reset-procedure-tour-series-mhduwr4yuz-us/000053915.html) clears settings and pairing information. It does not document reinstalling firmware. The update includes labels for resuming a transfer. They leave open what happens when the device cannot start.

A reliable fallback needs a recovery path independent of the application being tested. The [MCUboot design](https://docs.mcuboot.com/design.html) illustrates how a trial image can be reverted after an unsuccessful boot. Whether this headset supports a comparable mechanism is unknown.

Before considering firmware changes, the unresolved questions are whether the physical memory and partition layout can be verified, how to preserve boot software and per-unit calibration, and whether an authorized recovery procedure works after a failed start or power loss on spare hardware. Keep a verified backup separately. The application update alone cannot establish a full restore path. [JBL service](https://support.jbl.com/) is the appropriate contact for model-specific recovery options.
