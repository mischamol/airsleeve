#!/bin/bash
# Updates AirSleeve itself on a Raspberry Pi that already runs it. Settings are kept.
#   sudo ./install.sh                 restarts AirPlay and the local screen
#   sudo ./install.sh --no-restart    leaves that to the user; the GUI shows what still has to restart
set -euo pipefail
cd "$(dirname "$0")"; . build/versions.env
[ "$(id -u)" = 0 ] || { echo "Run this with sudo."; exit 1; }
[ -f /etc/airsleeve-release ] || { echo "This is not an AirSleeve system."; exit 1; }
rsync -rl --chmod=D755,F644 rootfs/ /
chmod 755 /usr/lib/airsleeve/{genconf,helper,kiosk,server.py,compile,build-shairport,update}; chmod 440 /etc/sudoers.d/airsleeve
rm -f /usr/lib/airsleeve/update-shairport /etc/systemd/system/airsleeve-update.service  # from 0.1.1
echo "AirSleeve $IMAGE_VERSION" > /etc/airsleeve-release
systemctl daemon-reload
if [ "${1:-}" = --no-restart ]; then
  systemctl restart airsleeve
else
  rm -f /run/airsleeve/kiosk.json; systemctl restart airsleeve shairport-sync
  for _ in $(seq 20); do [ -f /run/airsleeve/kiosk.json ] && break; sleep 0.5; done
  systemctl try-restart airsleeve-kiosk
fi
echo "AirSleeve $IMAGE_VERSION is installed."
