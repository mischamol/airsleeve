#!/bin/bash
# Builds the AirSleeve image. Runs as root on Debian/Pi OS arm64 (for example in build/vm.sh).
#   build-image.sh BASE.img OUTPUT_DIR
set -euo pipefail
BASE=$(readlink -f "$1"); mkdir -p "$2"; OUT=$(readlink -f "$2")
cd "$(dirname "$0")"; . ./versions.env; SRC=$(readlink -f ..)
IMG=$OUT/work.img; M=/mnt/airsleeve
cleanup() { mountpoint -q $M/boot/firmware && umount $M/boot/firmware; mountpoint -q $M && umount $M; [ -n "${LOOP:-}" ] && losetup -d "$LOOP"; true; }
trap cleanup EXIT
for x in git rsync parted partx zerofree systemd-nspawn e2fsck; do
  command -v $x >/dev/null || { echo "Missing: $x. Run: apt install git rsync parted zerofree e2fsprogs systemd-container xz-utils"; exit 1; }
done
step() { echo "=== $(date +%T) $*"; }

step "Copy of Pi OS Lite, enlarged to build in"
cp --sparse=always "$BASE" "$IMG"; truncate -s 5500M "$IMG"
parted -s "$IMG" resizepart 2 100%
LOOP=$(losetup -fP --show "$IMG"); e2fsck -fp "${LOOP}p2" >/dev/null || true; resize2fs "${LOOP}p2" >/dev/null 2>&1
mkdir -p $M; mount "${LOOP}p2" $M; mount "${LOOP}p1" $M/boot/firmware

[ -f "$OUT/airplay-bins.tar" ] || { step "Compiling"; ./compile.sh $M "$OUT"; }

step "Packages"
cp "$OUT/runtime-deps.txt" $M/root/deps.txt
cat > $M/root/in.sh <<'IN'
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
printf '#!/bin/sh\nexit 101\n' > /usr/sbin/policy-rc.d; chmod +x /usr/sbin/policy-rc.d
# A player needs no compilers, headers or debug tools; brcm, mediatek and realtek firmware stays.
# gcc-*-base stays: libgcc-s1 (and so everything) depends on it.
apt-get purge -y -qq --autoremove $(dpkg-query -W -f='${db:Status-Abbrev}${Package}\n' | sed -n 's/^ii //p' \
  | grep -E '^(gdb|mkvtoolnix|rpi-connect-lite|firmware-atheros|firmware-libertas|build-essential|man-db|manpages.*|python3-typeshed|(gcc|g\+\+|cpp)(-.*)?|linux-(headers|kbuild)-.*)$' \
  | grep -vE '^gcc-[0-9]+-base$') >/dev/null
apt-get update -qq
apt-get install -y -qq --no-install-recommends $(cat /root/deps.txt) libsndfile1 alsa-utils avahi-daemon rsync libcap2-bin \
  python3-aiohttp python3-dbus-fast labwc wlr-randr chromium ffmpeg cifs-utils fonts-inter fonts-droid-fallback libgl1-mesa-dri >/dev/null
rm -f /usr/sbin/policy-rc.d
IN
systemd-nspawn -q --resolv-conf=replace-host -D $M bash /root/in.sh

step "Shairport Sync, log2ram and AirSleeve"
tar -C $M --no-same-owner --keep-directory-symlink -xf "$OUT/airplay-bins.tar"
L=$(mktemp -d); git -c advice.detachedHead=false clone -q --depth 1 -b "$LOG2RAM_TAG" https://github.com/azlux/log2ram "$L"
mkdir -p $M/usr/local/bin
install -m755 "$L/log2ram" $M/usr/local/bin/log2ram
install -m644 "$L"/log2ram.service "$L"/log2ram-daily.service "$L"/log2ram-daily.timer $M/etc/systemd/system/
install -m644 "$L/log2ram.conf" $M/etc/log2ram.conf; install -m644 "$L/log2ram.logrotate" $M/etc/logrotate.d/log2ram
sed -i 's/^SIZE=.*/SIZE=64M/; s/^#NOTIFICATION=true/NOTIFICATION=false/' $M/etc/log2ram.conf
rm -rf "$L"
rsync -rl --chmod=D755,F644 "$SRC/rootfs/" $M/
chmod 755 $M/usr/lib/airsleeve/{genconf,helper,kiosk,server.py,compile,build-shairport,update,media.py,usb,splash.py,scan.py}; chmod 440 $M/etc/sudoers.d/airsleeve
echo "AirSleeve $IMAGE_VERSION" > $M/etc/airsleeve-release

cat > $M/root/in.sh <<'IN'
set -euo pipefail
getent group shairport-sync >/dev/null || groupadd -r shairport-sync
id shairport-sync 2>/dev/null || useradd -r -M -g shairport-sync -s /usr/sbin/nologin -G audio shairport-sync
id nqptp 2>/dev/null || useradd -r -M -s /usr/sbin/nologin -U nqptp
useradd -r -M -d /var/lib/airsleeve -s /usr/sbin/nologin -U -G audio,video,netdev,systemd-journal airsleeve
useradd -r -M -d /run/airsleeve-kiosk -s /usr/sbin/nologin -U -G video,render,input kiosk
setcap cap_net_bind_service=+ep /usr/bin/nqptp
visudo -cq
# On
systemctl enable -q nqptp shairport-sync airsleeve airsleeve-media airsleeve-kiosk airsleeve-splash airsleeve-goodbye airsleeve-firstboot avahi-daemon log2ram log2ram-daily.timer
systemctl set-default -q multi-user.target
# Off: periodic writers and services a player does not need
# (masked, because systemd re-enables disabled services on first boot)
systemctl mask -q userconfig.service bluetooth.service udisks2.service apt-daily.timer apt-daily-upgrade.timer dpkg-db-backup.timer \
  e2scrub_all.timer e2scrub_reap.service cron.service \
  systemd-networkd.service systemd-networkd.socket systemd-networkd-wait-online.service  # NetworkManager handles the network
# Hostname (Imager can override it)
echo airsleeve > /etc/hostname; sed -i 's/^127\.0\.1\.1.*/127.0.1.1\tairsleeve/' /etc/hosts
# Temporary directories in RAM
sed -i '/^tmpfs/d' /etc/fstab
printf 'tmpfs /tmp tmpfs defaults,noatime,nosuid,nodev,size=30%% 0 0\ntmpfs /var/tmp tmpfs defaults,noatime,nosuid,nodev,size=10%% 0 0\n' >> /etc/fstab
sed -i 's/\(\sext4\s\+\)defaults,noatime/\1defaults,noatime,commit=120/' /etc/fstab
# Boot configuration for HATs
printf '# Managed by AirSleeve (Settings > Output).\ndtoverlay=\n' > /boot/firmware/airsleeve.txt
grep -q '^include airsleeve.txt' /boot/firmware/config.txt || printf '\n[all]\ninclude airsleeve.txt\n' >> /boot/firmware/config.txt
grep -q '^disable_splash=' /boot/firmware/config.txt || printf '\n[all]\ndisable_splash=1\n' >> /boot/firmware/config.txt  # no rainbow before our own logo
sed -i 's/console=tty1/console=tty3 quiet loglevel=3 vt.global_cursor_default=0 consoleblank=0/' /boot/firmware/cmdline.txt
# Check that every overlay in the HAT list exists
python3 - <<'P'
import json, os
h = json.load(open("/usr/lib/airsleeve/hats.json"))
miss = [x["overlay"] for x in h if not os.path.exists(f"/boot/firmware/overlays/{x['overlay']}.dtbo")]
assert not miss, miss
print(len(h), "HATs, all overlays present")
P
/usr/bin/shairport-sync -V; /usr/bin/nqptp -V
# Clean up
apt-get clean; rm -rf /var/lib/apt/lists/* /var/cache/apt/*.bin /usr/share/doc/*/changelog* /usr/share/man/* /var/log/journal/* /root/in.sh /root/deps.txt
find /var/log -type f -delete; rm -f /etc/ssh/ssh_host_*
# 'uninitialized' marks a first boot: only then does Pi OS create SSH keys and grow the partition.
echo uninitialized > /etc/machine-id; chmod 444 /etc/machine-id
IN
systemd-nspawn -q --resolv-conf=replace-host -D $M bash /root/in.sh
rm -f $M/root/in.sh; grep -qx uninitialized $M/etc/machine-id; du -xsh $M | cut -f1; fstrim $M || true

step "Shrinking"
umount $M/boot/firmware $M
e2fsck -fp "${LOOP}p2" >/dev/null || true
resize2fs -M "${LOOP}p2" >/dev/null 2>&1
eval "$(dumpe2fs -h "${LOOP}p2" 2>/dev/null | awk -F: '/^Block count/{print "BC="$2+0} /^Block size/{print "BS="$2+0}')"
BC=$((BC + 200*1024*1024/BS)); START=$(partx -go START -n 2 "$LOOP"); END=$((START + BC*BS/512 - 1))
resize2fs "${LOOP}p2" $BC >/dev/null 2>&1
zerofree "${LOOP}p2"; losetup -d "$LOOP"; LOOP=
echo Yes | parted ---pretend-input-tty "$IMG" unit s resizepart 2 ${END}s >/dev/null 2>&1
truncate -s $(((END + 1) * 512)) "$IMG"
LOOP=$(losetup -fP --show "$IMG"); e2fsck -fn "${LOOP}p2"; losetup -d "$LOOP"; LOOP=
mv "$IMG" "$OUT/airsleeve-$IMAGE_VERSION.img"; ls -lh "$OUT"
step "Done"
