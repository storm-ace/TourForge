#!/bin/bash
# Check both public downloads without installing anything on the host.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
cd "$(dirname "$0")/.."
version=$(tour-control/tour-control --version | cut -d' ' -f3)
out=${1:-dist}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
(cd "$out" && sha256sum --strict -c SHA256SUMS)
deb=$out/tour-control_${version}_all.deb
test "$(dpkg-deb -f "$deb" Package)" = tour-control
test "$(dpkg-deb -f "$deb" Version)" = "$version"
dpkg-deb -x "$deb" "$tmp/deb"
tar -xzf "$out/tour-control-$version-linux.tar.gz" -C "$tmp"
archive=$tmp/tour-control-$version
share=$tmp/deb/usr/share
app=$share/tour-control
test "$("$tmp/deb/usr/bin/tour-control" --version)" = "Tour Control $version"
test "$("$archive/tour-control" --version)" = "Tour Control $version"
diff -r "$app/tourcontrol" "$archive/tourcontrol"
cmp "$app/assets/style.css" "$archive/assets/style.css"
cmp "$app/assets/tour-control.svg" "$archive/assets/tour-control.svg"
cmp tour-control/tourcontrol/tray.py "$app/tourcontrol/tray.py"
dpkg-deb -f "$deb" Depends | grep -q 'gir1.2-dbusmenu-glib-0.4'
cmp "$app/tour-control" "$archive/tour-control"
cmp LICENSE "$archive/LICENSE"
cmp LICENSE "$share/doc/tour-control/copyright"
cmp "$archive/assets/tour-control.svg" "$share/icons/hicolor/scalable/apps/net.stormace.TourControl.svg"
test -z "$(find "$tmp" \( -name '*.bin' -o -name '*.png' -o -name '*.json' -o -name '*.log' -o -name '*.zip' \) -print -quit)"
desktop-file-validate "$share/applications/net.stormace.TourControl.desktop"
XDG_DATA_HOME="$tmp/menu" "$archive/install-launcher"
desktop-file-validate "$tmp/menu/applications/net.stormace.TourControl.desktop"
echo "Verified both packages for Tour Control $version"
