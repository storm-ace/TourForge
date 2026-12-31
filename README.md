# TourForge

Linux controls and offline firmware research for the **JBL Tour One M2**. TourForge is an independent project with no affiliation to JBL or Harman.

| I want to… | Start here |
| --- | --- |
| Adjust ANC or the ten-band equalizer | [Tour Control](tour-control/README.md) |
| Track intermittent audio or ANC dropouts | [Diagnostics and event markers](tour-control/README.md#advanced-diagnostics) |
| Check a local copy of the stock 6.8.0 update | [Offline checker](#check-a-stock-update) |
| Estimate whether a recovery copy could fit | [Storage calculator](#compare-storage-requirements) |
| Review the hardware evidence and open questions | [Tour One M2 research](docs/tour-one-m2.md) |

Tour Control can change headset settings. The research tools run offline and never access a headset. This repository provides no firmware binaries, custom firmware or flashing utility. Recovery after a failed boot remains unverified.

## Run Tour Control

Use a Linux desktop with Python 3.10+, PyGObject, Pycairo, GTK 4.16+, libadwaita 1.6+, BlueZ, PipeWire and WirePlumber. The app uses the system Python bindings and has been tested on Ubuntu 26.04. Pair the headset in Bluetooth Settings first.

```sh
git clone https://github.com/storm-ace/TourForge.git
cd TourForge/tour-control
/usr/bin/python3 tour-control
```

To add a desktop entry, run `/usr/bin/python3 install-launcher` in the same directory. It points to the current checkout. No root privileges are needed.

- **Noise control** supports fixed and adaptive ANC, ambient modes and Smart Talk. Optional ANC Lock watches the reported mode and reselects noise cancelling after an unexpected change.
- **Equalizer** lets you preview ten band settings on a graph, apply a preset and restore the first compatible curve saved locally.
- **Connection** shows the Bluetooth audio and control links separately and offers bounded audio reconnection attempts after a timeout.
- **Diagnostics** records events locally. Press **Ctrl+D** when a dropout occurs. The battery panel shows charge level, charging status and voltage when the device supplies a usable reading.

The app needs to stay open or minimized for monitoring and ANC Lock. It cannot measure audible noise cancellation or keep Bluetooth alive during a power loss. See the [app guide](tour-control/README.md) for permissions, storage, limitations and removal.

## Check a stock update

The [checker](tools/verify_m2.py) covers one known release for product **2085**. Use Python 3.9 or later with standard library LZMA support. Run the following from the repository root with a local directory containing the two original files listed below.

- `ota_config.json` from the [Harman 2085 release manifest](https://storage.harman.com/MyJBLHeadphones/ota/release/2085/ota_config.json)
- `JBL_Tour_One_2_App_V6.8.0_lzma.bin` from [Harman’s 6.8.0 release](https://storage.harman.com/MyJBLHeadphones/ota/release/2085/JBL_Tour_One_2_App_V6.8.0_lzma.bin)

```sh
python3 -I tools/verify_m2.py /path/to/stock-files
```

A stock ZIP with the two files under `JBL-Tour-One-M2-2085-6.8.0/` also works. Add `--fcc /path/to/internal-photos.pdf` to compare a copy of the [FCC exhibit](https://fccid.io/APITOURONEM2/Internal-Photos/Internal-Photos-6130048) with its reference digest.

The checker pins both files by size and SHA-256, verifies the manifest details, checks its MD5 and inspects 16 compressed parts in memory. It never writes the expanded image. The hosted manifest may change. A mismatch means the input differs from this snapshot. No check here establishes bootability or device signature acceptance.

## Compare storage requirements

Open [tools/flash-budget.html](tools/flash-budget.html) locally in a browser after cloning. Change the assumed flash capacity, running image size or space reserved for other data to compare three recovery scenarios. The initial 8 MiB figure comes from the main build settings. Physical capacity, flash layout and available RAM remain unconfirmed.

## Run the tests

From the repository root, run the checker tests and the Linux app tests with synthetic inputs.

```sh
python3 -m unittest discover -s tools -v
(cd tour-control && /usr/bin/python3 -m unittest -v)
```

On a desktop with the GTK dependencies installed, include the simulated GUI tests with the following command.

```sh
(cd tour-control && TOUR_TEST_GUI=1 /usr/bin/python3 -m unittest -v)
```

## Contributing

When reporting a problem, include the headset model, product ID if known, firmware version, OS, audio profile and what changed during playback. Remove Bluetooth addresses, personal aliases, serial numbers, timestamps you consider private and raw packet captures. Keep vendor files and device backups outside the repository.

TourForge source is licensed under [Apache 2.0](LICENSE). The license covers this project’s own work. JBL and Harman retain their rights in their products and firmware.
