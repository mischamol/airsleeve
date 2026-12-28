#!/bin/bash
# Compileert nqptp en shairport-sync tegen de bibliotheken van het Pi OS-image,
# in een wegwerp-overlay. Resultaat: $OUT/airplay-bins.tar
# Gebruik (root): compile.sh ROOTFS_RO OUT
set -euo pipefail
cd "$(dirname "$0")"; . ./versions.env
LOWER=$1; OUT=$2; T=$(mktemp -d /var/tmp/compile.XXXX)
mkdir -p "$OUT" "$T"/{up,work,root}
mount -t overlay overlay -o lowerdir="$LOWER",upperdir="$T/up",workdir="$T/work" "$T/root"
trap 'umount "$T/root"; rm -rf "$T"' EXIT
cat > "$T/root/compile-in.sh" <<IN
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends build-essential git autoconf automake libtool pkg-config \
  libpopt-dev libconfig-dev libasound2-dev libavahi-client-dev libssl-dev libsoxr-dev libplist-dev \
  libsodium-dev uuid-dev libgcrypt-dev xxd libplist-utils libavutil-dev libavcodec-dev libavformat-dev \
  libswresample-dev libsndfile1-dev libglib2.0-dev systemd-dev libcap2-bin >/dev/null
cd /root
git clone -q --depth 1 -b $NQPTP_TAG https://github.com/mikebrady/nqptp
git clone -q --depth 1 -b $SHAIRPORT_TAG https://github.com/mikebrady/shairport-sync
( cd nqptp; autoreconf -fi; ./configure --prefix=/usr --with-systemd-startup; make -j6; make install DESTDIR=/out )
( cd shairport-sync; autoreconf -fi
  ./configure --prefix=/usr --sysconfdir=/etc --with-alsa --with-soxr --with-avahi --with-ssl=openssl \
    --with-systemd-startup --with-airplay-2 --with-convolution --with-dbus-interface \
    --with-mpris-interface --with-metadata
  make -j6; make install DESTDIR=/out )
strip /out/usr/bin/shairport-sync /out/usr/bin/nqptp
/out/usr/bin/shairport-sync -V; /out/usr/bin/nqptp -V
ldd /out/usr/bin/shairport-sync /out/usr/bin/nqptp | awk '/=>/{print \$3}' | sort -u | xargs -n1 readlink -f | xargs -n1 dpkg -S 2>/dev/null | cut -d: -f1 | sort -u > /out-deps.txt
find /out -type f
IN
systemd-nspawn -q --resolv-conf=replace-host -D "$T/root" bash /compile-in.sh
tar -C "$T/root/out" -cf "$OUT/airplay-bins.tar" .
cp "$T/root/out-deps.txt" "$OUT/runtime-deps.txt"; cat "$OUT/runtime-deps.txt"
