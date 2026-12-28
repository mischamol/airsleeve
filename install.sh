#!/bin/bash
# Updates AirSleeve itself on a Raspberry Pi that already runs it. Settings are kept.
#   sudo ./install.sh
set -euo pipefail
cd "$(dirname "$0")"; . build/versions.env
[ "$(id -u)" = 0 ] || { echo "Run this with sudo."; exit 1; }
[ -f /etc/airsleeve-release ] || { echo "This is not an AirSleeve system."; exit 1; }
rsync -rl --chmod=D755,F644 rootfs/ /
chmod 755 /usr/lib/airsleeve/{genconf,helper,kiosk,server.py,compile,update-shairport}; chmod 440 /etc/sudoers.d/airsleeve
echo "AirSleeve $IMAGE_VERSION" > /etc/airsleeve-release
systemctl daemon-reload; systemctl restart airsleeve shairport-sync; systemctl try-restart airsleeve-kiosk
echo "AirSleeve $IMAGE_VERSION is installed."
