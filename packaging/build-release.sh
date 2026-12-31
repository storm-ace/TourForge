#!/bin/bash
# Build the installed and unpack-and-run editions from the same file list.
set -euo pipefail
umask 022
export LC_ALL=C
cd "$(dirname "$0")/.."
version=$(tour-control/tour-control --version | cut -d' ' -f3)
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
export SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-$(git log -1 --format=%ct)}
out=${1:-dist}
mkdir -p "$out"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
base=tour-control-$version
deb=tour-control_${version}_all.deb
archive=$base-linux.tar.gz
root=$tmp/debian
app=$root/usr/share/tour-control
icon=net.stormace.TourControl
install -Dm755 tour-control/tour-control "$app/tour-control"
install -d "$app/tourcontrol"
install -m644 tour-control/tourcontrol/{__init__,app,art,bluetooth,controller,diagnostics,firmware,linux,protocol,tray}.py "$app/tourcontrol/"
install -Dm644 tour-control/assets/style.css "$app/assets/style.css"
install -m644 tour-control/assets/tour-control.svg "$app/assets/"

install -d "$root/DEBIAN" "$root/usr/bin"
ln -s ../share/tour-control/tour-control "$root/usr/bin/tour-control"
install -Dm644 "packaging/$icon.desktop" "$root/usr/share/applications/$icon.desktop"
install -Dm644 tour-control/assets/tour-control.svg "$root/usr/share/icons/hicolor/scalable/apps/$icon.svg"
install -Dm644 LICENSE "$root/usr/share/doc/tour-control/copyright"
install -m644 packaging/README.txt "$root/usr/share/doc/tour-control/"
cat >"$root/DEBIAN/control" <<EOF
Package: tour-control
Version: $version
Section: sound
Priority: optional
Architecture: all
Maintainer: storm-ace <25710168+storm-ace@users.noreply.github.com>
Homepage: https://github.com/storm-ace/TourForge
Depends: python3 (>= 3.10), python3-gi, python3-gi-cairo, python3-cairo, gir1.2-dbusmenu-glib-0.4, gir1.2-gtk-4.0 (>= 4.16), gir1.2-adw-1 (>= 1.6), bluez, pipewire, pipewire-bin, libspa-0.2-bluetooth, wireplumber
Description: Linux desktop controls for the JBL Tour One M2
 Adjust noise cancellation, edit the ten-band EQ and review Bluetooth
 dropout reports in a native GTK application.
EOF
dpkg-deb --root-owner-group -Zxz --threads-max=1 --build "$root" "$out/$deb"

cp -a "$app" "$tmp/$base"
install -m755 tour-control/install-launcher "$tmp/$base/"
install -m644 LICENSE packaging/README.txt "$tmp/$base/"
tar -C "$tmp" --sort=name --format=gnu --owner=0 --group=0 --numeric-owner \
    --mtime="@$SOURCE_DATE_EPOCH" -cf - "$base" | gzip -n >"$out/$archive"
(cd "$out" && sha256sum "$deb" "$archive" >SHA256SUMS && sha256sum -c SHA256SUMS)
