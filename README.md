<h1 align="center">
  <img src="docs/assets/tourforge.svg" alt="TourForge" width="100%">
</h1>

<p align="center">
  <strong>Control your JBL Tour One M2 on Linux.</strong><br>
  Tune your sound, keep noise cancelling on and trace Bluetooth dropouts from your desktop.
</p>

<p align="center">
  <a href="#quick-start"><img src="docs/assets/platform.svg" alt="Linux with GTK 4.16 or later"></a>
  <a href="tour-control/README.md#installation-and-maintenance"><img src="docs/assets/python.svg" alt="Python 3.10 or later"></a>
  <a href="LICENSE"><img src="docs/assets/license.svg" alt="Apache License 2.0"></a>
</p>

<p align="center">
  <a href="https://github.com/storm-ace/TourForge/releases/latest"><strong>Download for Linux</strong></a> &nbsp;·&nbsp;
  <a href="#quick-start">Quick start</a> &nbsp;·&nbsp;
  <a href="tour-control/README.md">App guide</a> &nbsp;·&nbsp;
  <a href="#track-a-dropout">Diagnostics</a> &nbsp;·&nbsp;
  <a href="#firmware-research">Firmware research</a> &nbsp;·&nbsp;
  <a href="https://github.com/storm-ace/TourForge/issues">Issues</a>
</p>

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="tour-control/README.md#noise-control">
        <picture>
          <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/noise-control-dark.png">
          <img alt="Noise control with ANC Lock on, fixed strength 4 of 7 and Smart Talk off" src="docs/screenshots/noise-control-light.png" width="100%">
        </picture>
      </a>
      <br><strong>Noise control</strong><br>
      Choose fixed or adaptive ANC. Turn on ANC Lock to restore noise cancelling after a mode change.
    </td>
    <td width="50%" valign="top">
      <a href="tour-control/README.md#equalizer">
        <picture>
          <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/equalizer-dark.png">
          <img alt="Ten-band equalizer previewing the Warm preset before applying it to the headset" src="docs/screenshots/equalizer-light.png" width="100%">
        </picture>
      </a>
      <br><strong>Ten-band equalizer</strong><br>
      Adjust a preset in half-decibel steps, apply it to the headset or reload your first saved curve.
    </td>
  </tr>
</table>

<sub>Screenshots use simulated headset data and an <a href="tour-control/README.md#headset-photo">optional local photo</a> from JBL. Select a screenshot for the full-size view.</sub>

<a name="run-tour-control"></a>

## Quick start

Download [Tour Control for Linux](https://github.com/storm-ace/TourForge/releases/latest) and pair your **JBL Tour One M2** in Bluetooth Settings.

| Download | How to run |
| --- | --- |
| Debian or Ubuntu `.deb` | Open with your package installer and launch **Tour Control**. Requires GTK 4.16+ and libadwaita 1.6+. |
| Linux `.tar.gz` | Extract the whole folder and run `./tour-control` inside it. Install the system dependencies below first. |

The [installation guide](tour-control/README.md#installation-and-maintenance) covers checksum verification and removal. To run directly from source, use

```sh
git clone https://github.com/storm-ace/TourForge.git
cd TourForge/tour-control
/usr/bin/python3 tour-control
```

<details>
<summary><strong>Linux requirements and optional desktop launcher</strong></summary>

Tour Control uses the system Python bindings. The app has been tested on Ubuntu 26.04.

| Component | Requirements |
| --- | --- |
| Desktop | GTK 4.16+, libadwaita 1.6+, PyGObject and Pycairo |
| Runtime | Python 3.10+ and the GTK and libadwaita introspection bindings |
| Bluetooth and audio | BlueZ, PipeWire and WirePlumber |
| [System tray](tour-control/README.md#system-tray) | StatusNotifier host and Dbusmenu GLib bindings |

For the archive or source checkout, run `./install-launcher` alongside the executable to add a per-user menu entry. The Debian package installs its own launcher.

See the [installation guide](tour-control/README.md#installation-and-maintenance) for settings, local storage and removal.

</details>

Allow about 30 seconds for the separate control link to connect. If audio works but the controls stay unavailable, close the JBL phone app and press <kbd>Ctrl</kbd> + <kbd>R</kbd> to refresh.

> [!TIP]
> Press <kbd>Ctrl</kbd> + <kbd>H</kbd> to [hide Tour Control in the tray](tour-control/README.md#system-tray) while ANC Lock and monitoring keep running. This feature requires 0.2.0 or a newer checkout. ANC Lock can only respond to reported changes in listening mode.

## Track a dropout

Press <kbd>Ctrl</kbd> + <kbd>D</kbd> while the app has focus, or click **Mark a dropout**. Open **Diagnostics → Incidents** to compare your marker with nearby Bluetooth events and listening mode changes.

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="tour-control/README.md#if-the-sound-drops-out">
        <picture>
          <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/connection-dark.png">
          <img alt="Connection page showing the SBC-XQ audio profile, automatic reconnect and an example activity log" src="docs/screenshots/connection-light.png" width="100%">
        </picture>
      </a>
      <br><strong>Connection</strong><br>
      Switch audio profiles, restart stereo or let Tour Control retry after an audio timeout.
    </td>
    <td width="50%" valign="top">
      <a href="tour-control/README.md#advanced-diagnostics">
        <picture>
          <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/diagnostics-dark.png">
          <img alt="Simulated diagnostics with separate timeout counts, battery level and one confirmed ANC restoration" src="docs/screenshots/diagnostics-light.png" width="100%">
        </picture>
      </a>
      <br><strong>Diagnostics</strong><br>
      Compare audio and control timeouts, review ANC changes and export a local report.
    </td>
  </tr>
</table>

A control timeout can leave audio playing. The [battery panel](tour-control/README.md#battery-monitoring) shows voltage only when the headset supplies a usable reading. The tested M2 reported battery level and charging status only.

## Firmware research

The [custom controller](embedded/README.md) runs on an emulated ARM board. Open [Firmware → Run simulation](tour-control/README.md#firmware) to test a policy update and rollback in memory. The app reads your headset’s product and version automatically once connected.

The stock firmware tools run offline and never connect to the headset. The [hardware and recovery notes](docs/tour-one-m2.md) cover product IDs, the stock update, charging and open questions.

> [!IMPORTANT]
> The Linux downloads contain no headset firmware or flashing utility. Recovery after a failed boot remains unverified. A settings reset erases pairings and does not establish a firmware restore path.

<a name="check-a-stock-update"></a>

<details>
<summary><strong>Check a stock update</strong> · Tour One M2, product 2085, firmware 6.8.0</summary>

The [checker](tools/verify_m2.py) requires Python 3.9+ with standard library LZMA support. Keep the two original files together in a local directory outside the repository.

- [Harman release manifest](https://storage.harman.com/MyJBLHeadphones/ota/release/2085/ota_config.json) — `ota_config.json`
- [Harman application update](https://storage.harman.com/MyJBLHeadphones/ota/release/2085/JBL_Tour_One_2_App_V6.8.0_lzma.bin) — `JBL_Tour_One_2_App_V6.8.0_lzma.bin`

From the repository root, run the checker with the directory path.

```sh
python3 -I tools/verify_m2.py /path/to/stock-files
```

A stock ZIP with the two files under `JBL-Tour-One-M2-2085-6.8.0/` also works. Add `--fcc /path/to/internal-photos.pdf` to compare a copy of the [FCC exhibit](https://fccid.io/APITOURONEM2/Internal-Photos/Internal-Photos-6130048) with its reference digest.

The checker compares sizes and SHA-256 digests, verifies the manifest details, checks its MD5 and inspects 16 compressed parts in memory. It never writes the expanded image. The hosted manifest may change. A mismatch means the input differs from this snapshot. These checks cannot establish bootability or device signature acceptance.

</details>

<a name="compare-storage-requirements"></a>

<details>
<summary><strong>Compare storage requirements</strong> · Interactive flash calculator</summary>

Open [tools/flash-budget.html](tools/flash-budget.html) locally in a browser after cloning. Change the assumed flash capacity, running image size or space reserved for other data to compare three recovery scenarios. The initial 8 MiB figure comes from the main build settings. Physical capacity, flash layout and available RAM remain unconfirmed.

</details>

## Contributing

[Report an issue](https://github.com/storm-ace/TourForge/issues/new) with your headset model, product ID if known, firmware version, OS, audio profile and what changed during playback. Review exported reports before sharing. Omit Bluetooth addresses, personal aliases, serial numbers, private timestamps and raw captures.

<a name="run-the-tests"></a>

<details>
<summary><strong>Run the tests</strong> · Simulated hardware</summary>

Run these commands from the repository root.

```sh
python3 -m unittest discover -s tools -v
(cd tour-control && /usr/bin/python3 -m unittest -v)
```

On a desktop with the GTK dependencies installed, include the GUI tests with the following command.

```sh
(cd tour-control && TOUR_TEST_GUI=1 /usr/bin/python3 -m unittest -v)
```

Build and verify the Linux packages with `packaging/build-release.sh` and `packaging/check-release.sh`. These use Bash, GNU tar, dpkg-deb, Git and desktop-file-utils. See [the emulator guide](embedded/README.md) for the separate ARM tests.

</details>

---

TourForge is an independent project licensed under [Apache 2.0](LICENSE). It is unaffiliated with JBL or Harman. The JBL product photo shown in the screenshots is excluded from the project license. JBL and Harman retain their rights to their products, artwork and firmware.
