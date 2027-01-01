#!/bin/bash
# Updates AirSleeve itself on a Raspberry Pi that already runs it. Settings are kept.
#   sudo ./install.sh                 restarts AirPlay and the local screen
#   sudo ./install.sh --no-restart    leaves that to the user; the GUI shows what still has to restart
set -euo pipefail
cd "$(dirname "$0")"; . build/versions.env
[ "$(id -u)" = 0 ] || { echo "Run this with sudo."; exit 1; }
[ -f /etc/airsleeve-release ] || { echo "This is not an AirSleeve system."; exit 1; }
# Packages that older versions did not have
NEED=(); for p in ffmpeg:ffmpeg mount.cifs:cifs-utils; do command -v "${p%:*}" >/dev/null || NEED+=("${p#*:}"); done
if [ ${#NEED[@]} -gt 0 ]; then
  echo "Installing ${NEED[*]}"; export DEBIAN_FRONTEND=noninteractive; L=$(mktemp -d /run/airsleeve-lists.XXXX); trap 'rm -rf "$L"' EXIT; chmod 755 "$L"
  O=(-qq -o Dir::State::Lists="$L" -o Dir::Cache::pkgcache= -o Dir::Cache::srcpkgcache= -o Acquire::GzipIndexes=true)
  apt-get "${O[@]}" update; apt-get "${O[@]}" install -y --no-install-recommends "${NEED[@]}" >/dev/null; apt-get clean
fi
rsync -rl --chmod=D755,F644 rootfs/ /
chmod 755 /usr/lib/airsleeve/{genconf,helper,kiosk,server.py,compile,build-shairport,update,media.py,usb,splash.py,scan.py}; chmod 440 /etc/sudoers.d/airsleeve
rm -f /usr/lib/airsleeve/update-shairport /etc/systemd/system/airsleeve-update.service  # from 0.1.1
echo "AirSleeve $IMAGE_VERSION" > /etc/airsleeve-release
systemctl daemon-reload; systemd-tmpfiles --create /etc/tmpfiles.d/airsleeve.conf || true; udevadm control --reload
udevadm trigger --action=add --subsystem-match=block --property-match=ID_BUS=usb
# While it plays, the media service goes on with the old version and restarts itself afterwards.
systemctl enable -q --now airsleeve-media airsleeve-goodbye
systemctl enable -q airsleeve-splash
# The standard cron jobs do nothing, because systemd timers do that work. Cron stays on if the user added a job.
own_jobs() {
  [ -z "$(ls -A /var/spool/cron/crontabs 2>/dev/null)" ] || return 0
  ! dpkg -V cron cron-daemon-common 2>/dev/null | grep -q ' /etc/cron' || return 0
  local f; for f in /etc/cron.{d,hourly,daily,weekly,monthly}/*; do [ ! -e "$f" ] || dpkg -S "$f" >/dev/null 2>&1 || return 0; done
  return 1
}
own_jobs || systemctl mask -q --now cron.service || true
# No rainbow picture before our own logo
B=/boot/firmware/config.txt; [ ! -f $B ] || grep -q '^disable_splash=' $B || { cp $B $B.new; printf '\n[all]\ndisable_splash=1\n' >> $B.new; sync; mv $B.new $B; }
if [ "${1:-}" = --no-restart ]; then
  systemctl restart airsleeve
else
  rm -f /run/airsleeve/kiosk.json; systemctl restart airsleeve shairport-sync
  for _ in $(seq 20); do [ -f /run/airsleeve/kiosk.json ] && break; sleep 0.5; done
  systemctl try-restart airsleeve-kiosk
fi
echo "AirSleeve $IMAGE_VERSION is installed."
