#!/bin/bash
# Compiles nqptp and shairport-sync against the libraries of the Pi OS image,
# in a throwaway overlay. Result: $OUT/airplay-bins.tar
# Usage (root): compile.sh ROOTFS_RO OUT
set -euo pipefail
cd "$(dirname "$0")"; . ./versions.env
LOWER=$1; OUT=$2; T=$(mktemp -d /var/tmp/compile.XXXX)
mkdir -p "$OUT" "$T"/{up,work,root}
mount -t overlay overlay -o lowerdir="$LOWER",upperdir="$T/up",workdir="$T/work" "$T/root"
trap 'umount "$T/root"; rm -rf "$T"' EXIT
install -m755 ../rootfs/usr/lib/airsleeve/compile "$T/root/compile"
systemd-nspawn -q --resolv-conf=replace-host -D "$T/root" bash /compile "$NQPTP_TAG" "$SHAIRPORT_TAG"
chroot "$T/root" ldd /out/usr/bin/shairport-sync /out/usr/bin/nqptp | awk '/=>/{print $3}' | sort -u | xargs -n1 chroot "$T/root" readlink -f \
  | xargs -n1 chroot "$T/root" dpkg -S 2>/dev/null | cut -d: -f1 | sort -u > "$OUT/runtime-deps.txt"
tar -C "$T/root/out" -cf "$OUT/airplay-bins.tar" .
cat "$OUT/runtime-deps.txt"
