# Tour Control

[← TourForge](../README.md) · [System tray](#system-tray) · [Noise control](#noise-control) · [Equalizer](#equalizer) · [Connection](#if-the-sound-drops-out) · [Diagnostics](#advanced-diagnostics) · [Firmware](#firmware)

A native GTK 4 control panel for the **JBL Tour One M2** on a Linux desktop with BlueZ, PipeWire and WirePlumber. It works locally, without a phone or account. It is an independent project with no affiliation to JBL.

## Start here

Open **Tour Control** from the applications menu after [installing the package](#installation-and-maintenance), or run `./tour-control` from the extracted folder. Pair the headphones for audio in Bluetooth Settings first. The app separately looks for the headset's low-energy control signal. Allow about 30 seconds. Close the JBL phone app and click the refresh arrow if the controls are unavailable. Audio can still work while the control link is down.

Keep Tour Control running for ANC Lock, recovery and logging. Choose **Quit Tour Control** to release the control link if your phone app needs it.

Tour Control follows the desktop light or dark theme. Use the sidebar button at the top left to show the device and pages in a narrow window. **Ctrl+1** through **Ctrl+5** switch pages, **Ctrl+R** refreshes the headset status and **Ctrl+D** marks a dropout while the window has focus.

### System tray

In version 0.2.0 and later, open the **☰** menu beside Refresh. The waveform icon stays in the system tray while Tour Control is running.

| Action | How |
| --- | --- |
| Hide the window once | **Hide in Tray** or **Ctrl+H** |
| Keep monitoring when you click **×** | Enable **Close to Tray**. This preference starts off and is saved across launches. |
| Show the window again | Choose **Show Tour Control** from the tray menu or reopen the desktop launcher. |
| Check battery or mark a dropout | Open the tray menu. It shows the latest mode and battery when available. Choose **Mark a dropout** to record an incident. |
| Stop monitoring and exit | **Quit Tour Control** in either menu, or **Ctrl+Q** in the window |

Run `tour-control --tray` after installing the Debian package, or `./tour-control --tray` from the archive or checkout. This does not enable automatic startup at login.

The tray needs a StatusNotifier host and the Dbusmenu GLib bindings (`gir1.2-dbusmenu-glib-0.4` on Ubuntu). On GNOME, enable AppIndicator support if needed. If registration fails, the window stays accessible and closing it quits. If the panel disappears while the window is hidden, the window reopens. The saved preference is a marker file at `$XDG_CONFIG_HOME/tour-control/close-to-tray`, normally under `~/.config`.

### ANC Lock

In **Noise control**, turn on **ANC Lock** to keep noise cancelling selected. The preference is saved on this computer for this headset and survives app restarts. On a new installation it starts off. It leaves the EQ, fixed level and adaptive setting alone.

- The lock watches headset notifications and checks the current mode periodically. If Ambient Aware, TalkThru or Off persists after a short delay, the app checks both links, rereads the mode, requests noise cancelling if needed, and checks the result.
- Selecting another mode in Tour Control turns the lock off. The app cannot tell a deliberate earcup press or phone command from an accidental change. For ambient listening or Smart Talk, switch the lock off first.
- The lock also checks the first reading after reconnection. While enabled it takes priority over **Restore ANC on reconnect**. It pauses when the headset's control link is down. It cannot correct Bluetooth loss or a change in audible performance if the headset keeps reporting ANC.
- To avoid repeated commands, the app allows at most three correction attempts in 30 seconds. It waits longer after failures. A change that reverses itself before the write requires no correction.

### Advanced diagnostics

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../docs/screenshots/diagnostics-dark.png">
  <img src="../docs/screenshots/diagnostics-light.png" alt="The Noise modes filter showing an ANC restoration and separate timeout counts" width="100%">
</picture>

<sub>Simulated headset · [Light view](../docs/screenshots/diagnostics-light.png) · [Dark view](../docs/screenshots/diagnostics-dark.png)</sub>

Open **Diagnostics** for live audio and control status, the selected audio profile, and a timeline of the last 350 events. Use **Mark a dropout** as soon as something sounds wrong. The time records your click. The snapshot is taken when the worker is available, so a short change might be over by then.

- **Commands** shows requests and results. Numbered headset requests distinguish a write from an already-correct setting. A confirmed change requires a fresh read of the setting. The same number on a headset reading means its value matched a write in progress.
- **Unmatched modes** counts noise mode transitions with no matching Tour Control write. The headset does not identify whether a button, another device or internal firmware triggered them. First readings after a connection and older activity are excluded.
- **ANC restores** counts verified corrections made by ANC Lock. **Audio timeouts** and **Control timeouts** count Bluetooth timeout signals for each link separately. An audio timeout may interrupt playback. A control timeout can leave playback working.
- **Incidents** includes unmatched changes, marked dropouts, link losses and errors. The timeline pairs markers and unmatched mode changes with nearby loss events within 30 seconds. It also shows any control loss up to 30 seconds before an audio timeout. Timing alone does not establish a cause.
- **Copy report** and **Save report** include all retained events in chronological order, regardless of filter. Older activity imported on the upgrade day is labelled **Earlier**. It has second precision and no command history. New entries have local timestamps with millisecond precision. Commands are numbered per app session. The report excludes audio, Bluetooth addresses, raw packets and EQ curves. Review it before sharing. Nothing is sent automatically.

### Battery monitoring

Open **Diagnostics → Battery** to see the last fresh level, charging status and voltage. In **Timeline**, choose **Battery** to compare samples with link losses and marked dropouts. The log shows the age of the last available reading beside those incidents. The app keeps listening while minimized.

- The headset reports a charging flag with its percentage. **Not charging** means the last valid flag was clear. **Unknown** means there is no fresh flag. A percentage labelled **Linux** comes from BlueZ and cannot establish charging status. A disconnected headset may start charging without sending an update.
- **Not reported** means Tour Control found no unambiguous readable voltage source on the verified control link. **Unavailable** means there is no valid current reading. The app does not infer a voltage from the percentage, nominal rating or undocumented bytes. It never uses a missing value as a reading of zero volts.
- The app listens for battery notifications. Every 30 seconds it checks for a readable voltage and requests a battery update if the last JBL reading is over 25 seconds old. **Refresh** and **Mark a dropout** also request an update on an active control link. Earlier values expire after 45 seconds. The voltage and level can have different timestamps.
- Reports include initial readings, changes in level or charging status, changes in voltage availability and voltage shifts of at least 25 mV. With regular notifications, unchanged readings are logged about every five minutes. These are logging intervals, not electrical limits. A missing reading cannot establish the cause of a shutdown.

On a Tour One M2 with firmware 6.8.0, a read-only check after unplugging confirmed a battery level and a clear charging flag. Automatic updates arrived ten seconds apart. Both Bluetooth battery services exposed only Battery Level, and the remaining fields of the JBL battery reply were all `FF`. Positive charging and voltage readings were tested with simulations. This feature makes no changes to the headset's charging behavior. JBL's [safety instructions](https://device.report/manual/4604435) advise taking off the headphones while charging.

### If the sound drops out

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../docs/screenshots/connection-dark.png">
  <img src="../docs/screenshots/connection-light.png" alt="Bluetooth profile, automatic reconnect and an example activity log" width="100%">
</picture>

<sub>Simulated headset · [Light view](../docs/screenshots/connection-light.png) · [Dark view](../docs/screenshots/connection-dark.png)</sub>

1. Click **Mark a dropout** as soon as possible. Open **Diagnostics** and choose **Incidents**. The marker records the time, current PipeWire profile and Bluetooth stereo stream state. If available, the app also asks the headset for its noise mode and strength. A brief interruption may be over before the app reads it.
2. If the headphones still show **Connected** but playback is stuck, choose **Restart stereo**. Confirm the brief interruption. It reconnects the JBL stereo profile only. If the whole headset is disconnected, use **Connect** instead.
3. For recurring interruptions, try **SBC** under **Audio profile** for a session, then compare with **SBC-XQ** or **AAC** if available. A profile change can briefly interrupt playback. Call profiles use the headset mic and can sound different. Check the recording device in your chat app if the profile switches unexpectedly.
4. Use **Connection → Copy activity** for a shorter log. The view shows up to 30 entries and the copy includes the last 100. No microphone audio, playback content, or app names are recorded.

**Reconnect on timeout** is on by default. It retries the paired audio connection up to three times, at about 3, 10 and 25 seconds after Linux reports a Bluetooth link timeout. This requires the BlueZ disconnection reason. Other reasons, including remote power-off, local disconnects, suspend and unknown causes, do not schedule retries. A streaming timeout while the link stays up is a separate case. **Restore ANC on reconnect** is opt-in. It reselects noise cancelling after a loss and return of the audio connection. It does not continuously override the earcup buttons.

### Noise control

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../docs/screenshots/noise-control-dark.png">
  <img src="../docs/screenshots/noise-control-light.png" alt="ANC Lock with noise cancelling selected and fixed strength set to 4 of 7" width="100%">
</picture>

<sub>Simulated headset · [Light view](../docs/screenshots/noise-control-light.png) · [Dark view](../docs/screenshots/noise-control-dark.png)</sub>

Select **Noise cancelling** and turn **Adaptive ANC** off to use a fixed level from 0 to 7. A value of 4 is a useful starting point. Turn the switch back on to restore automatic adjustment. **Ambient Aware** has its own slider. **Smart Talk** can temporarily engage TalkThru when you speak. The wear sensor controls automatic play and pause. Under **Connection**, check **Auto power off** if the headphones turn off after inactivity.

### Equalizer

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../docs/screenshots/equalizer-dark.png">
  <img src="../docs/screenshots/equalizer-light.png" alt="The Warm preset displayed on the ten-band equalizer before applying it" width="100%">
</picture>

<sub>Simulated headset · [Light view](../docs/screenshots/equalizer-light.png) · [Dark view](../docs/screenshots/equalizer-dark.png)</sub>

Drag the ten handles in half-decibel steps or choose a preset. The line shows the gains you selected. It does not measure the acoustic response of the headphones. **Apply to headset** writes the curve to the headset. **Revert** discards your edits. **Load original** loads the first compatible curve saved for these headphones on this computer. Click **Apply to headset** to restore it. Changing spatial sound and low volume EQ takes effect immediately, independently of the ten bands.

Settings written to the headphones can affect other paired devices. The app reads back requested changes and reports mismatches. It cannot measure the audible result. EQ editing requires the supported ten-band, 48 kHz peak-filter layout. Custom curves reuse the current header and calibration. This app does not perform acoustic calibration or firmware updates. ANC Lock runs on the PC. JBL documents [firmware updates through the JBL Headphones app](https://www.youtube.com/watch?v=LRJNV5U1Uho).

### Firmware

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../docs/screenshots/firmware-dark.png">
  <img src="../docs/screenshots/firmware-light.png" alt="Firmware page showing a simulated 2085 headset, unavailable hardware installation and virtual rollback results" width="100%">
</picture>

**Firmware** shows the product ID and installed version reported by the connected headset. **Run simulation** tests a settings update on a virtual board in memory. It checks interrupted writes, damaged data and rollback after an unconfirmed trial. It sends no device commands. The [ARM controller tests](../embedded/README.md) are separate.

There is no installable custom firmware for the M2 in this release. We have not verified boot recovery or a fix for the intermittent dropouts. Experimental firmware can permanently disable or damage a headset. Use it at your own risk. To the extent permitted by law, contributors accept no liability for damage or loss. See [license sections 7 and 8](../LICENSE).

## Installation and maintenance

This checkout runs directly on Ubuntu 26.04 using system Python 3.10 or later, PyGObject, [GTK 4.16 or later](https://docs.gtk.org/gtk4/css-properties.html), [libadwaita 1.6 or later](https://gnome.pages.gitlab.gnome.org/libadwaita/doc/1.6/css-variables.html) with the Python introspection bindings, Pycairo, BlueZ, PipeWire and WirePlumber. The desktop needs the usual permission to use Bluetooth through BlueZ. No root privileges are needed to run it.

Choose a download from [GitHub Releases](https://github.com/storm-ace/TourForge/releases/latest). Save `SHA256SUMS` alongside it. In that folder, run `sha256sum --check --ignore-missing SHA256SUMS` and check for `OK` beside your filename.

**Debian or Ubuntu** · Open the `.deb` in your package installer or use `sudo apt install ./tour-control_0.2.0_all.deb` with the filename of your download. Open **Tour Control** from your applications menu. Run `tour-control --version` to check the installed version or `sudo apt remove tour-control` to uninstall it. A previous per-user launcher can take precedence over the system entry. Remove that older shortcut as described below if it still opens the old folder.

**Linux archive or source** · Extract the folder on a Linux filesystem. Open a terminal alongside the executable and run the following commands. The menu launcher is optional.

```sh
/usr/bin/python3 install-launcher
/usr/bin/python3 tour-control
```

The archive launcher creates a per-user desktop entry and icon. Re-run it if the folder moves. To uninstall, quit the app and remove `applications/net.stormace.TourControl.desktop` and `icons/hicolor/scalable/apps/net.stormace.TourControl.svg` under `$XDG_DATA_HOME` (normally `~/.local/share`).

Local settings, diagnostics, activity and the original EQ are stored together under `$XDG_STATE_HOME/tour-control` (normally `~/.local/state/tour-control`). Keep that directory if you want to retain the original EQ. Removing the app does not undo changes made to the headphones.

### Headset photo

To match the screenshots, save [JBL’s black Tour One M2 photo](https://global.jbl.com/dw/image/v2/BFND_PRD/on/demandware.static/-/Sites-masterCatalog_Harman/default/dw0a74a507/JBL_TOUR_One_M2_ProductImage_Hero_Black.png?sh=535&sw=535) as `~/.local/share/tour-control/tour-one-m2.png` and reopen Tour Control. Create the directory first. If set, `$XDG_DATA_HOME` replaces `~/.local/share`. The archive and checkout also look for `assets/tour-one-m2.png` beside the executable. You can use your own PNG.

The app reads the photo locally and never downloads it. If the file is missing or unreadable, the sidebar starts with the model name and connection status. Git ignores the local PNG.

### Checks

```sh
/usr/bin/python3 -m unittest -v
TOUR_TEST_GUI=1 /usr/bin/python3 -m unittest -v
```

The second command includes the GTK interaction test and requires a display. Both use simulated hardware. Lock tests cover unexpected changes, a change that resolves itself, manual overrides, rejected commands, rate limits and recovery after lost controls. GUI tests include the timeline filters and report file export. Development checks with a real Tour One M2 on firmware 6.8.0 covered identity, battery, settings, EQ readout, PipeWire profile detection and a switch to fixed ANC at level 4, confirmed after reopening the control connection. A real Bluetooth timeout was detected during development. Linux reconnected within two seconds, before the first retry. The app now waits for the audio profile to settle and checks for a fresh control address. EQ writes and restore, profile switching, other settings changes, manual stereo restart and the app’s actual retry attempts still need live confirmation. The cause of intermittent cutouts remains open.

### Protocol references

Battery decoding follows [Volume's Tour One M2 battery observations](https://github.com/xinutec/volume/blob/main/protocol/src/main/kotlin/org/xinutec/volume/protocol/JblBattery.kt). Optional voltage reads use the [Bluetooth Battery Service](https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/BAS_v1.1/out/en/index-en.html) and the [GATT Specification Supplement](https://btprodspecificationrefs.blob.core.windows.net/gatt-specification-supplement/GATT_Specification_Supplement.pdf). The app only looks for Battery Energy Status (`0x2BF0`) or Voltage (`0x2B18`) within a single, identified Battery Service (`0x180F`). It skips ambiguous services.

The Bluetooth implementation checks the advertised product and classic address tag, then verifies the product, name and full paired address on the device information response before enabling writes. It uses the independent [PairFree protocol notes](https://github.com/Omega-Destroyer/PairFree/blob/main/docs/jbl/PROTOCOL.md), [Volume's Tour One M2 notes](https://github.com/xinutec/volume), the [BlueZ Device API](https://manpages.debian.org/unstable/bluez/org.bluez.Device.5.en.html) and observations from a physical headset. See also the [JBL Tour One M2 quick start guide](https://support.jbl.com/on/demandware.static/-/Sites-masterCatalog_Harman/default/dw4b017401/pdfs/JBL_TOUR_One_M2_QSG_Multilingual.pdf).
