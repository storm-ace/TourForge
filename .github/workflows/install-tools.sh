#!/bin/bash
# Keep the release runner independent of unrelated third-party package indexes.
set -euo pipefail
list="$RUNNER_TEMP/tourforge-ubuntu.list"
for suite in noble noble-updates noble-security; do
    echo "deb [signed-by=/usr/share/keyrings/ubuntu-archive-keyring.gpg] https://archive.ubuntu.com/ubuntu $suite main universe"
done >"$list"
options=(-o "Dir::Etc::sourcelist=$list" -o Dir::Etc::sourceparts=-
         -o Acquire::Languages=none -o Acquire::Retries=1 -o Acquire::https::Timeout=20)
sudo apt-get "${options[@]}" update
sudo env DEBIAN_FRONTEND=noninteractive apt-get "${options[@]}" install -y --no-install-recommends "$@"
