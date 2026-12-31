Tour Control for the JBL Tour One M2
https://github.com/storm-ace/TourForge

Debian package
  Launch Tour Control from the applications menu or run tour-control.
  Use your package manager to remove it.

Linux archive
  Extract the entire folder and run ./tour-control from that folder.
  For a menu entry run ./install-launcher and keep the folder in place.
  Requires system Python 3.10+, PyGObject, Pycairo, GTK 4.16+, libadwaita
  1.6+, the corresponding GI bindings, BlueZ, PipeWire with Bluetooth
  support, pw-dump and WirePlumber with wpctl.

Pair your headphones in Bluetooth Settings before opening the app.
Close the JBL phone app if the separate control link cannot connect.
Keep Tour Control running to monitor dropouts and use ANC Lock.

System tray
  Press Ctrl+H to hide the window or enable Close to Tray in the menu.
  Open the waveform icon to see status, mark a dropout or show the app.
  Ctrl+Q or Quit Tour Control stops monitoring. Use --tray to start hidden.
  The tray needs a StatusNotifier host and Dbusmenu GLib bindings
  (gir1.2-dbusmenu-glib-0.4 on Ubuntu). Without a tray the window opens
  normally. Automatic startup at login is unchanged.

The Firmware tab tests a policy update in memory on a virtual board.
This release cannot install or change headset firmware. Hardware recovery
is unverified. Experimental firmware can permanently disable or damage
your headset. Use it at your own risk. To the extent permitted by law,
contributors accept no liability for damage or loss. See the Apache 2.0
license for the warranty disclaimer and limitation of liability.

For the optional photo, save your PNG as
~/.local/share/tour-control/tour-one-m2.png and reopen the app.
If set, XDG_DATA_HOME replaces ~/.local/share.

Guide and removal instructions
https://github.com/storm-ace/TourForge/blob/main/tour-control/README.md
